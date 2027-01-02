  const CLOUD_POLL = 60;
  const cloudBoard = {data: JSON.parse(document.getElementById("cloud-agents").textContent), at: nowSeconds(), busy: false, dom: null, open: new Set()};

  const cloudRoom = new ResizeObserver(() => {
    const {box} = cloudBoard.dom;
    document.documentElement.style.setProperty("--cloud", `${box.hidden ? 0 : box.nextElementSibling.offsetTop - box.offsetTop}px`);
    // Exception: the leaf remembers that one row more did not fit until its overflow changes, and room the board gives back changes none.
    leafPaging.full.clear();
    fitSoon();
  });

  /**
   * @returns {Promise} settles once the board shows /api/cloud-agents anew, the list the host's GitHub timer wrote; the
   * page came with it (Islands), and the hub asks GitHub nothing. One read runs at a time, beside the list on the page.
   * A failed or hanging one keeps that list, whose age goes on, and the next state load asks again. The view below is
   * drawn again only for other cloud agents.
   */
  async function fetchCloudAgents() {
    if (cloudBoard.busy) {
      return;
    }
    const before = JSON.stringify(cloudNodes());
    cloudBoard.busy = true;
    cloudBoard.at = nowSeconds();
    try {
      const response = await fetch("/api/cloud-agents", {cache: "no-store", signal: AbortSignal.timeout(STATE_TIMEOUT)});
      if (!response.ok) {
        throw new Error(String(response.status));
      }
      cloudBoard.data = await response.json();
    } catch {
      cloudBoard.at = 0;
    }
    cloudBoard.busy = false;
    paintCloudBoard();
    if (JSON.stringify(cloudNodes()) !== before) {
      drawCloudViews();
    }
  }

  /**
   * @returns {HTMLElement} the cloud agents above the view of page Agents: one line with their counts, which folds what
   * stands below it and stays as the operator left it in this browser, beside it the switch for the view
   * (cloudSwitch()). Below it what holds for all of them (cloudNotes()), the place for orders to them, which
   * page-cloudorders.js fills, and the tree; in a narrow window what is no warning stands below the tree. It hides while
   * the host lists none and nobody looked at their rules.
   */
  function cloudBoardBox() {
    const warnings = h("ul", {class: "cloud-notes", "aria-label": "Warnings"});
    const calm = h("ul", {class: "cloud-notes cloud-calm", "aria-label": "Rules, opening and accounts"});
    const owners = h("ul", {class: "cloud-owners"});
    const tree = h("div", {class: "cloud-tree data-scroll", id: "cloud-tree"}, warnings, calm, cloudOrderBox(), owners);
    const head = h("button", {type: "button", class: "cloud-head", "aria-controls": tree.id, on: {click: () => {
      keep(STORE.cloudFolded, !tree.hidden);
      paintCloudBoard();
    }}});
    const toggle = cloudSwitch();
    const box = h("section", {class: "card cloud-board", "aria-label": "Cloud agents"}, h("div", {class: "cloud-bar"}, head, toggle), tree);
    cloudBoard.dom = {box, head, toggle, tree, warnings, calm, owners};
    cloudRoom.disconnect();
    cloudRoom.observe(box);
    paintCloudBoard();
    return box;
  }

  function drawCloudBoard() {
    if (cloudBoard.dom && cloudBoard.dom.box.isConnected && nowSeconds() - cloudBoard.at >= CLOUD_POLL) {
      fetchCloudAgents();
    }
  }

  function paintCloudBoard() {
    const {data, dom} = cloudBoard;
    if (dom === null) {
      return;
    }
    const lanes = data.lanes || [];
    const bare = CloudBoard.isBare(data);
    const folded = stored(STORE.cloudFolded, false) === true || bare;
    dom.box.hidden = data.lanes !== null && bare;
    dom.toggle.hidden = !lanes.length;
    dom.head.disabled = bare;
    dom.head.setAttribute("aria-expanded", String(!folded));
    dom.head.dataset.tip = bare ? "The GitHub timer of this host writes the list every five minutes" : `${folded ? "Show" : "Fold"} the cloud agents`;
    dom.head.replaceChildren(...cloudCounts(data, folded));
    dom.tree.hidden = folded;
    const {warnings, calm} = cloudNotes(data);
    dom.warnings.replaceChildren(...warnings);
    dom.warnings.hidden = !warnings.length;
    dom.calm.replaceChildren(...calm);
    const key = focusKey(dom.owners);
    dom.owners.replaceChildren(...CloudBoard.groups(lanes, cloudAgentNames(), Organigram.chairman(state.claims)).map(cloudOwner));
    refocus(dom.owners, key);
    paintCloudOrders();
  }

  function cloudCounts(data, folded) {
    const title = [icon(folded ? "bi-chevron-right" : "bi-chevron-down"), icon("bi-cloud"), h("strong", {}, "Cloud agents")];
    if (data.lanes === null) {
      return [...title, h("span", {}, "no list from the GitHub timer of this host")];
    }
    const {alarms, rest, age} = CloudBoard.summary(data, nowSeconds());
    return [...title, ...alarms.map(({sign, words}) => h("span", {class: "pill", "data-tone": "warn"}, icon(sign), words)), h("span", {}, revealed([...rest, age].join(" · ")))];
  }

  const cloudReset = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  const cloudFull = (until) => `full until ${cloudReset.format(stampOf(CloudBoard.epochOf(until)))}`;
  const cloudNote = (sign, words, tone) => h("li", {"data-tone": tone}, icon(sign), h("span", {}, revealed(words)));

  /**
   * @param {Object} data the payload of /api/cloud-agents.
   * @returns {Object} {warnings, calm} of what holds for all cloud agents: where main is open to them or that the look at
   * it failed, and what went wrong with the sealed postbox; else what that look found, the postbox, how many may run
   * at once, and cloudShares().
   */
  function cloudNotes(data) {
    const {gaps, calm} = CloudBoard.rulesTold(data.rules, nowSeconds());
    const failed = Boolean(data.rules && data.rules.error);
    const looked = [cloudNote("bi-lock", calm, failed ? "warn" : null)];
    const postbox = CloudBoard.postboxTold(data.postbox, nowSeconds());
    const sealed = postbox ? [cloudNote("bi-mailbox", postbox.words, postbox.failed ? "warn" : null)] : [];
    const broken = postbox !== null && postbox.failed;
    return {
      warnings: [...gaps.map((words) => cloudNote("bi-unlock", words, "warn")), ...(failed ? looked : []), ...(broken ? sealed : [])],
      calm: [...(failed ? [] : looked), ...(broken ? [] : sealed), cloudNote("bi-door-open", `opening: ${CloudBoard.STEPS[data.step]}`, null), ...cloudShares(data)],
    };
  }

  /**
   * @param {Object} data the payload of /api/cloud-agents.
   * @returns {HTMLElement[]} each account with the measured share of its week; none once the part for the handover
   * draws the accounts.
   */
  function cloudShares(data) {
    const now = nowSeconds();
    const words = (one) => [one.label, CloudBoard.count(one.agents, "agent"), one.limit_until ? cloudFull(one.limit_until) : CloudBoard.share(one, now), one.asked ? `asked to hand over ${CloudBoard.age(CloudBoard.epochOf(one.asked), now)} ago` : ""];
    return (typeof CloudAccounts === "undefined" ? data.accounts : []).map((one) => cloudNote(one.limit_until ? "bi-battery" : "bi-speedometer2", words(one).filter(Boolean).join(" · "), null));
  }

  /**
   * @returns {string[]} the names of the agents of this laptop, the present ones first; of each kind the shortest
   * first, as client/cloud_agents.py reads them, so a word means Walle Support and not Walle Support 2.
   */
  function cloudAgentNames() {
    const nearest = (names) => names.sort((one, two) => one.length - two.length || one.localeCompare(two));
    return [...nearest(state.graph.nodes.filter((node) => node.kind === "session" || node.kind === "chair").map((node) => node.label)), ...nearest(Object.values(people()).map((entry) => entry.now))];
  }

  function cloudOwner({owner, lanes}) {
    const name = people()[agentKey(owner)] ? h("button", {type: "button", class: "linkish", "aria-label": `Open ${owner}`, "data-tip": `Open ${owner}`, "data-focus": `owner:${owner}`, on: {click: openFrom(owner)}}, revealed(owner)) : h("strong", {}, revealed(owner));
    return h("li", {"data-owner": owner}, h("div", {class: "cloud-owner"}, name, counter(lanes.length)), h("ul", {class: "cloud-lanes"}, lanes.map(cloudLane)));
  }

  /**
   * @param {string} url an address the hub checked.
   * @param {string} label what a screen reader says for it.
   * @param {Array} children what the link shows.
   * @returns {HTMLAnchorElement} the link, which opens a new tab.
   */
  const cloudLink = (url, label, ...children) => h("a", {href: url, target: "_blank", rel: "noopener noreferrer", "aria-label": `${label}, opens a new tab`, "data-tip": url, "data-focus": `${label} ${url}`}, children);

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {HTMLLIElement} its line, under it the questions it asks, its own subagents and, once opened, cloudFacts().
   * Its state, texts and addresses come from its status comment, its brief, its start log and its commits.
   */
  function cloudLane(lane) {
    const shown = CloudBoard.stateOf(lane);
    const loud = CloudBoard.LOUD.includes(shown);
    const doing = cloudDoing(lane);
    const open = cloudBoard.open.has(lane.topic);
    const id = `cloud-lane-${lane.topic}`;
    const fold = h("button", {type: "button", class: "linkish cloud-topic", "aria-label": `${lane.topic}, details`, "aria-expanded": String(open), "aria-controls": id, "data-focus": id, on: {click: () => {
      cloudBoard.open[open ? "delete" : "add"](lane.topic);
      paintCloudBoard();
    }}}, icon(open ? "bi-chevron-down" : "bi-chevron-right"), icon("bi-cloud"), lane.topic);
    return h("li", {class: "cloud-lane", "data-topic": lane.topic, "data-state": shown},
      h("div", {class: "cloud-row"}, fold, h("span", {class: loud ? "pill" : "cloud-state", "data-tone": loud ? "warn" : null}, icon(CloudBoard.ICONS[shown]), shown), doing ? h("span", {class: "cloud-doing", "data-tip": doing}, doing) : null, cloudLife(lane)),
      lane.questions.map((question) => cloudQuestion(lane, question)),
      lane.subagents.length ? h("ul", {class: "cloud-subs", "aria-label": `Subagents of ${lane.topic}`}, lane.subagents.map((one) => h("li", {"data-state": one.state}, icon("bi-cpu"), `${one.state}: ${revealed(one.text)}`))) : null,
      h("div", {class: "cloud-details", id, hidden: !open}, open ? cloudFacts(lane, doing) : null));
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {Object} {short, long} of its account: the label with the share of the week it used or until when it is
   * full, unless only another agent says so, and that with the age of the measurement; "" for an agent no account is
   * known of.
   */
  function cloudAccount(lane) {
    const account = cloudBoard.data.accounts.find((one) => one.label === lane.account);
    if (!account) {
      return {short: lane.account, long: lane.account};
    }
    const now = nowSeconds();
    const measured = account.use !== null && CloudBoard.epochOf(account.use.resets) > now && ["", lane.topic].includes(account.by);
    const until = measured && lane.state === CloudBoard.LIMIT ? account.use.resets : account.limit_until;
    const short = until ? cloudFull(until) : measured ? `${Math.round(account.use.week)} %` : "";
    return {short: [lane.account, short].filter(Boolean).join(" "), long: `${lane.account}, ${CloudBoard.share(account, now)}`};
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {HTMLElement} the end of its line: its last sign of life, account, messages, package, pull request and
   * session, each as words with a sign.
   */
  function cloudLife(lane) {
    const now = nowSeconds();
    const [life, account, talk] = [CloudBoard.life(lane, now), cloudAccount(lane), CloudBoard.talk(lane.messages)];
    const sign = CloudBoard.PACKAGES[lane.package.state];
    const part = (name, words, tone, tip) => h("span", {"data-tone": tone, "data-tip": tip}, icon(name), revealed(words));
    return h("span", {class: "cloud-life"},
      lane.unread ? h("span", {}, CloudBoard.silence(lane, now)) : null,
      life ? part("bi-heart-pulse", life, lane.silent ? "warn" : null, "Its last sign of life: status, answer or push") : null,
      account.short ? part("bi-speedometer2", account.short, null, account.long) : null,
      talk ? part("bi-envelope", talk, null, null) : null,
      sign ? part(sign.sign, sign.words, sign.tone, lane.package.reason || null) : null,
      lane.pull ? cloudLink(lane.pull.url, `Pull request ${CloudBoard.pullWords(lane.pull)}`, CloudBoard.pullWords(lane.pull)) : null,
      lane.url ? cloudLink(lane.url, `Session of ${lane.topic}`, icon("bi-box-arrow-up-right")) : null);
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {string} "2/5 wires the page" or why its start failed, and how old its last words are once it pushed
   * without any; "" for none of them.
   */
  function cloudDoing(lane) {
    const step = lane.step ? `${lane.step.done}/${lane.step.total} ${lane.step.text}` : lane.reason;
    const late = lane.told !== null && lane.told < lane.pushed ? `(told ${CloudBoard.age(lane.told, nowSeconds())} ago)` : "";
    return revealed([step, late].filter(Boolean).join(" "));
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @param {Object} question one of its open questions.
   * @returns {HTMLElement} the question, whom it is for and the way the agent went on with; Answer brings its card to
   * the front of Match, and a session no answer can reach is one click away.
   */
  function cloudQuestion(lane, question) {
    const card = question.card ? question.card.status : "";
    const mine = question.to === CloudBoard.OPERATOR;
    const answer = card === "pending" ? h("button", {type: "button", class: "btn small", "aria-label": `Answer ${lane.topic}`, "data-focus": `answer:${lane.topic}:${question.id}`, on: {click: () => {
      toFront(`decision:${question.card.id}`);
      go("match", null);
    }}}, icon("bi-reply"), "Answer") : null;
    const session = mine && !answer && !CloudBoard.UNDER_WAY.includes(card) && lane.url ? cloudLink(lane.url, `Answer ${lane.topic} in its session`, "Answer in its session") : null;
    return h("p", {class: "cloud-question"}, h("strong", {}, mine ? "For you:" : "For its agent here:"), revealed(question.text), question.way ? h("span", {class: "cloud-way"}, `It went on meanwhile: ${revealed(question.way)}`) : null,
      card === "failed" ? h("strong", {}, "Your answer did not arrive.") : null, answer, session);
  }

  const cloudMessages = (messages) => h("ul", {class: "cloud-talk"}, messages.map((message) => {
    const {sign, words} = CloudBoard.markOf(message);
    return h("li", {}, icon(sign), `${CloudBoard.KINDS[message.kind]} from ${revealed(message.from)}${message.at ? ` ${CloudBoard.age(CloudBoard.epochOf(message.at), nowSeconds())} ago` : ""}: ${words}`);
  }));

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @param {string} doing cloudDoing() of it.
   * @returns {Array} what else is known of it, and the button that asks it to hand over (page-cloudorders.js).
   */
  function cloudFacts(lane, doing) {
    const since = (at) => (at === null ? "" : `${CloudBoard.age(at, nowSeconds())} ago`);
    const sign = CloudBoard.PACKAGES[lane.package.state];
    const rows = [["Now", doing], ["Goal", revealed(lane.goal)], ["Model", revealed(lane.model)], ["Account", cloudAccount(lane).long], ["Started", since(lane.start)], ["Last push", since(lane.pushed)],
      ["Status", lane.status ? lane.status.state : lane.pull ? "no status comment, so its commits tell" : ""], ["Messages", lane.messages.length ? cloudMessages(lane.messages) : ""],
      ["Package", sign ? revealed([sign.words, lane.package.reason].filter(Boolean).join(": ")) : ""], ["Repository", lane.repository], ["Branch", revealed(lane.branch)], ["Audit", revealed(lane.audit)],
      ["Session", lane.url ? cloudLink(lane.url, `Address of ${lane.topic}`, lane.url) : ""]];
    return [h("dl", {class: "meta"}, rows.map(([label, value]) => h("div", {}, h("dt", {}, label), h("dd", {}, dash(value))))), cloudHandoverButton(lane)];
  }
