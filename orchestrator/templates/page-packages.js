  const PACKAGES_ROUTE = "/api/packages";
  const PACKAGES_EVERY = 30000;
  const PACKAGE_PAUSE = 10;
  const PACKAGE_PAGES = "artifacts/package";
  const packagesPage = {data: null, problem: "", seen: "", open: "", texts: {}, typed: {}, dom: null, timer: 0};

  const typesPackage = () => packagesPage.dom !== null && packagesPage.dom.contains(document.activeElement) && document.activeElement.matches("textarea");

  /**
   * @returns {Promise<void>} once the packages are read again, and drawn if something but the time of a later look
   * changed and nobody types.
   */
  async function fetchPackages() {
    const found = await getJson(PACKAGES_ROUTE);
    const news = found.ok && found.data ? {data: found.data, problem: ""} : {problem: fail(found)[0]};
    const looked = Boolean(news.data) && news.data.at !== null;
    const seen = JSON.stringify([{...news.data, at: looked}, news.problem]);
    if (seen !== packagesPage.seen && !typesPackage()) {
      Object.assign(packagesPage, news, {seen});
      drawPackages();
    }
  }

  async function fetchPackageText(row) {
    const found = await sendJson(`${PACKAGES_ROUTE}/text`, {topic: row.topic});
    packagesPage.texts[row.topic] = {mark: row.fingerprint, texts: found.ok ? found.data : null, problem: found.ok ? "" : fail(found)[0], at: nowSeconds()};
    drawPackages();
  }

  /**
   * @returns {Object|null} the texts of the package once they are here, null while they are on their way; a read that
   * failed PACKAGE_PAUSE ago or longer starts again.
   */
  function packageTexts(row) {
    const held = packagesPage.texts[row.topic];
    if (held && held.mark === row.fingerprint && !(held.problem && nowSeconds() - held.at >= PACKAGE_PAUSE)) {
      return held;
    }
    packagesPage.texts[row.topic] = {mark: row.fingerprint, texts: null, problem: "", at: nowSeconds()};
    fetchPackageText(row);
    return null;
  }

  async function switchAnswers(stopped) {
    const label = "Answers of the lines";
    const signed = stopped ? {proof: null} : await signedProof(`${PACKAGES_ROUTE}/answers/sign`, {stopped}, label, undefined, [SignItems.items.answers(stopped)]);
    if (!signed) {
      return;
    }
    const done = await sendJson(`${PACKAGES_ROUTE}/answers`, {stopped, proof: signed.proof});
    toast(label, done.ok ? [stopped ? "Stopped, also those that wait" : "They go on"] : fail(done), done.ok);
    fetchPackages();
  }

  const packageLight = (glyph, found) => h("p", {class: "package-light", "data-tone": found.tone}, icon(glyph), h("span", {}, found.words));

  /**
   * @param {Object} row a package.
   * @param {Object} question {title, text} of it.
   * @returns {HTMLElement} the question and a field whose words go to the line that owns the topic, with a passkey.
   */
  function packageQuestion(row, question) {
    const key = `${row.topic} ${question.title}`;
    const field = h("textarea", {class: "field", rows: "2", "aria-label": `Your answer to: ${question.title}`, "data-no-history": "one answer typed once", on: {input: () => {
      packagesPage.typed[key] = field.value;
    }}});
    field.value = key in packagesPage.typed ? packagesPage.typed[key] : "";
    const tell = async () => {
      if (field.value.trim() && await rejectSigned([{to: row.owner, class: "call", text: Packages.reply(row, question.title, field.value.trim()), upload: "", voice: ""}])) {
        delete packagesPage.typed[key];
        field.value = "";
      }
    };
    return h("li", {class: "stack-tight"}, asWritten("strong", {}, question.title), question.text ? asWritten("p", {class: "package-words"}, question.text) : null, field,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small accept", "data-tell": question.title, "data-tip": `Goes to ${row.owner}, the line that ordered this work, with your passkey`, on: {click: tell}}, icon("bi-key"), "Tell its line")));
  }

  function packageAnswer(answer) {
    const [words, tone] = Packages.ANSWERS[answer.state];
    return h("li", {"data-answer": answer.state}, h("strong", {}, answer.by), " ", pill(words, tone), " ", when(answer.at), h("p", {class: "package-words"}, answer.text), answer.reason ? h("p", {class: "muted"}, answer.reason) : null);
  }

  const packageCut = (texts, name) => (texts.more.includes(name) ? h("p", {class: "muted"}, "It is longer; the rest lies in the package.") : null);

  function packageGlance(row) {
    const [words, tone] = Packages.standing(row, nowSeconds());
    const ways = Packages.ways(row);
    const reported = Packages.checks(row);
    return h("section", {class: "card package-card", "aria-label": "At a glance"}, packageLine(row, words, tone),
      packageLight("bi-robot", Packages.light(row.tests)), packageLight("bi-github", Packages.proof(row.pull)),
      reported.length ? h("p", {class: "muted"}, `The agent reports ${reported.join(", ")}.`) : null,
      row.kept ? null : h("p", {}, "Its file is deleted; the record of that stays on the computer it lay on."),
      ways.length ? h("p", {class: "package-ways"}, ways.map((way) => h("a", {class: "btn small soft", href: way.url, target: "_blank", rel: "noopener noreferrer"}, icon("bi-github"), way.words))) : null,
      row.private ? h("div", {class: "stack-tight", "data-private": ""}, h("p", {}, "It holds a private finding. That opens only on the computer the package lies on:"), h("code", {class: "package-words"}, Packages.privately(row))) : null);
  }

  /**
   * @param {string} name what the section is called on its page and its dot.
   * @param {HTMLElement[]} rows its entries.
   * @returns {HTMLElement} a section that pages them.
   */
  function packageSection(name, rows) {
    const list = h("ul", {class: "package-list"});
    return h("section", {class: "card package-card", "aria-label": name}, h("h3", {}, name), list, pagedInto(`artifacts/package:${name}`, list, rows));
  }

  /**
   * @returns {HTMLElement[]} the pages of an open package, every word of the agent as plain text.
   */
  function packageSections(row, texts) {
    const files = `${texts.files.length} ${texts.files.length === 1 ? "file" : "files"}`;
    const names = texts.files.map((file) => `${file.path} +${file.added} −${file.removed}`).join("\n");
    return [
      packageGlance(row),
      h("section", {class: "card package-card", "aria-label": "Handover"}, h("h3", {}, "Handover"), asWritten("pre", {class: "package-text", tabindex: "0", "aria-label": `Handover of ${row.topic}`}, texts.handover ? texts.handover : "It brings none."), packageCut(texts, "HANDOVER.md")),
      h("section", {class: "card package-card", "aria-label": "Code"}, h("h3", {}, `Code: ${files}`), asWritten("pre", {class: "package-text", tabindex: "0", "aria-label": `Changes of ${row.topic}`}, `${names}\n\n${texts.patch}`), packageCut(texts, "commits.patch")),
      texts.questions.length ? packageSection("Questions", texts.questions.map((question) => packageQuestion(row, question))) : null,
      row.answers.length ? packageSection("Answers", row.answers.map(packageAnswer)) : null,
      h("section", {class: "card package-card", "aria-label": "Settings"}, h("h3", {}, "Settings"), Packages.settings(row.settings).map((line) => h("p", {}, line))),
    ].filter(Boolean);
  }

  function packageBody(row) {
    if (row.held.length && !row.lifted) {
      return h("section", {class: "card package-card", "data-held": ""}, h("p", {}, "Something in it looks like a secret, so nobody sees it. A card on Match asks you for a new credential."), h("ul", {}, row.held.map((place) => h("li", {}, h("code", {}, place)))));
    }
    const found = packageTexts(row);
    if (found !== null && found.problem) {
      return packageUnread(row, found.problem);
    }
    return found === null || found.texts === null ? h("p", {class: "muted"}, "Reading …") : sectionPages(PACKAGE_PAGES, packageSections(row, found.texts));
  }

  function packageUnread(row, problem) {
    const again = () => {
      delete packagesPage.texts[row.topic];
      openPackage(row.topic);
    };
    return h("section", {class: "card package-card", "data-unread": ""}, h("p", {role: "status"}, problem), h("div", {class: "actions"}, h("button", {type: "button", class: "btn small soft", "data-again": "", on: {click: again}}, icon("bi-arrow-clockwise"), "Try again")));
  }

  const packageLine = (row, words, tone) => h("p", {class: "package-line"}, pill(words, tone), ` Version ${row.version}, ${Packages.STATES[row.state]}, `, when(row.at), [row.owner, row.repository, row.reason].filter(Boolean).map((part) => ` · ${part}`).join(""));

  /**
   * @param {string} topic the package to open, "" for the list.
   */
  function openPackage(topic) {
    packagesPage.open = topic;
    delete leafPages[PACKAGE_PAGES];
    drawPackages();
    const next = packagesPage.dom.querySelector(topic ? "[data-back]" : ".package-turn");
    if (next) {
      next.focus({preventScroll: true});
    }
  }

  function packageEntry(row) {
    const [words, tone] = Packages.standing(row, nowSeconds());
    return h("article", {class: "card package-card", "data-topic": row.topic, "aria-label": `Package of ${row.topic}`},
      h("h3", {}, h("button", {type: "button", class: "package-turn", on: {click: () => openPackage(row.topic)}}, h("span", {}, row.topic), icon("bi-chevron-right"))), packageLine(row, words, tone));
  }

  const packagesTrouble = () => [packagesPage.problem, packagesPage.data.error].filter(Boolean).join(" ");
  const noPackages = () => (packagesPage.data.at === null ? "This computer has not looked for packages yet." : "No cloud agent handed in a package yet.");

  /**
   * @returns {HTMLElement} the packages on Home: where each one stands, with a link that opens it on its page.
   */
  function packagesTile() {
    homeFetch("packages", fetchPackages);
    const {data, problem} = packagesPage;
    if (data === null) {
      return problem ? emptyState("No packages", problem) : homeWait("Reading the packages …");
    }
    const trouble = packagesTrouble();
    return h("div", {class: "stack"}, trouble ? h("p", {role: "status"}, trouble) : null, data.packages.length ? h("ul", {class: "package-list"}, data.packages.map(packageTile)) : emptyState("No packages", noPackages()));
  }

  function packageTile(row) {
    const [words, tone] = Packages.standing(row, nowSeconds());
    const turn = () => {
      packagesPage.open = row.topic;
      delete leafPages[PACKAGE_PAGES];
    };
    return h("li", {"data-topic": row.topic}, h("a", {href: "#artifacts/packages", on: {click: turn}}, row.topic), packageLine(row, words, tone));
  }

  const refusedRow = (row) => h("article", {class: "card package-card", "data-refused": row.name}, h("h3", {}, h("code", {}, row.name)), h("p", {class: "package-line"}, row.old ? pill("old shape", "info") : pill("not taken", "warn"), " ", when(row.at), " · ", asWritten("span", {}, row.reason)));

  function packagesHead() {
    const {stopped, free} = packagesPage.data;
    const trouble = packagesTrouble();
    const going = free ? `A line answers the questions of its agent by itself, at most ${free} times. Each later answer asks you.` : "Each answer of a line to its agent asks you.";
    const words = stopped ? "You stopped the answers of the lines; what they write waits here." : going;
    return h("div", {class: "card package-card"}, h("h2", {}, "Packages of the cloud agents"), h("p", {class: "muted"}, words), trouble ? h("p", {role: "status"}, trouble) : null,
      h("div", {class: "actions"}, h("button", {type: "button", class: stopped ? "btn small accept" : "btn small soft", "data-answers": stopped ? "go" : "stop", "data-tip": stopped ? "Lines answer their agents again, with your passkey" : "No line answers its agent until you let them, with your passkey", on: {click: () => switchAnswers(!stopped)}}, icon(stopped ? "bi-play" : "bi-stop"), stopped ? "Let answers go on" : "Stop all answers")));
  }

  function packagesList() {
    const {packages, refused} = packagesPage.data;
    const list = h("div", {class: "stack"});
    return [packagesHead(), packages.length ? null : h("p", {class: "muted", "data-none": ""}, noPackages()), list, pagedInto("artifacts/packages", list, [...packages.map(packageEntry), ...refused.map(refusedRow)])];
  }

  function packageOpened(row) {
    return [h("div", {class: "card package-ways"}, h("button", {type: "button", class: "btn small soft", "data-back": "", on: {click: () => openPackage("")}}, icon("bi-chevron-left"), "All packages"), h("h2", {}, row.topic)), packageBody(row)];
  }

  /**
   * @returns {HTMLElement} the view Packages of Artifacts; it reads its list again while it stands open.
   */
  function packagesScreen() {
    const box = h("div", {class: "packages-panel stack"});
    packagesPage.dom = box;
    window.clearInterval(packagesPage.timer);
    packagesPage.timer = window.setInterval(() => (box.isConnected ? fetchPackages() : window.clearInterval(packagesPage.timer)), PACKAGES_EVERY);
    window.setTimeout(() => {
      drawPackages();
      fetchPackages();
    }, 0);
    return h("div", {class: "graph"}, PageBar.tools("artifacts", boxHead("Packages", "art-head", keyBtn("artifacts-reload", "bi-arrow-clockwise", "Reload", "btn small soft", fetchPackages, "Reload: read the packages again"))), h("div", {class: "tree-panel", "data-panel": "artifacts/packages"}, box));
  }

  function drawPackages() {
    const {dom, data, problem, open} = packagesPage;
    if (!dom || !dom.isConnected) {
      return;
    }
    if (data === null) {
      dom.replaceChildren(emptyState(problem ? "No packages" : "Reading the packages …", problem));
      return;
    }
    const row = data.packages.find((found) => found.topic === open);
    const back = dom.contains(document.activeElement) && document.activeElement.hasAttribute("data-back");
    dom.replaceChildren(...(row ? packageOpened(row) : packagesList()).filter(Boolean));
    if (back && row) {
      dom.querySelector("[data-back]").focus({preventScroll: true});
    }
  }
