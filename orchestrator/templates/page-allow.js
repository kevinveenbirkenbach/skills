  const ALLOW_CLASSES = {literal: "literal", number: "any number", sha: "any sha", word: "any word", path: "any path below"};
  const ALLOW_TITLE = "Allow similar commands…";
  const ALLOW_HINT = `${ALLOW_TITLE}: build a regex rule from this command and sign it (also on right-click)`;

  /**
   * @param {Object} card an ask card of Match.
   * @returns {HTMLElement} the button that opens openAllowWizard() for the card's ask.
   */
  const allowButton = (card) => h("button", {type: "button", class: "btn small ghost match-allow", "data-allow-similar": "", ...named(ALLOW_TITLE, ALLOW_HINT), on: {click: () => openAllowWizard(card.ref)}}, icon("bi-magic"), "Allow similar…");

  /**
   * @param {string} ask the id of the ask whose command the wizard generalises.
   */
  async function openAllowWizard(ask) {
    const first = await sendJson("/api/rules/suggest", {ask, picks: null, tool: null, scope: null, agents: null});
    if (!first.ok || !first.data) {
      toast("Wizard not opened", fail(first), false);
      return;
    }
    openSheet(ALLOW_TITLE, allowWizard(ask, first.data), true);
  }

  /**
   * @param {Object} word {text, classes, directory} of one word of the command.
   * @param {string} pick the word's pick: a class of ALLOW_CLASSES, or path:<directory>.
   * @returns {Object} {node, pick}: the word's row with its class select and, for a path, the directory, and what
   * reads the pick back.
   */
  function allowWordRow(word, pick) {
    const [name, ...rest] = pick.split(":");
    const select = h("select", {class: "field", "aria-label": revealed(`Word ${word.text}`)}, word.classes.map((value) => h("option", {value, selected: value === name}, ALLOW_CLASSES[value])));
    const directory = h("input", {class: "field", type: "text", "aria-label": revealed(`Directory of ${word.text}`), value: rest.length ? rest.join(":") : word.directory, "data-history": "rule-scope"});
    const sync = () => {
      directory.hidden = select.value !== "path";
    };
    select.addEventListener("change", sync);
    sync();
    return {node: h("li", {class: "allow-word"}, h("code", {}, revealed(word.text)), select, directory), pick: () => (select.value === "path" ? `path:${directory.value}` : select.value)};
  }

  /**
   * @param {Object} data what POST /api/rules/suggest answered.
   * @param {Object} out {regex, problem, live, fresh}: the nodes it shows in.
   */
  function allowShow(data, out) {
    out.regex.textContent = revealed(data.pattern);
    out.problem.textContent = data.problem ? revealed(`Refused: ${data.problem}`) : "";
    out.live.dataset.matched = data.matched === null ? "" : String(data.matched);
    out.live.textContent = data.matched === null ? "Not counted while the regex is refused." : `Would allow ${data.matched} of the last ${data.of} asks; ${data.fresh} of them no rule allows yet.`;
    out.fresh.replaceChildren(...data.new.map((item) => h("li", {}, h("code", {}, revealed(item.command)), h("span", {class: "muted"}, revealed(item.cwd)))));
  }

  /**
   * @param {string} ask the id of the ask.
   * @param {Object} data the first answer of POST /api/rules/suggest, with the ask's tool, directory, words and the
   * default picks.
   * @returns {Array<HTMLElement>} the wizard: the command's words with their class, tool, directory, applies-to and
   * expiry, the regex they build, the live count of the last asks it allows and those it newly allows, and Create.
   */
  function allowWizard(ask, data) {
    const rows = data.words.map((word, index) => allowWordRow(word, data.picks[index]));
    const tool = h("input", {class: "field", type: "text", "aria-label": "Tool", value: data.tool, "data-history": "rule-tool"});
    const scope = h("input", {class: "field", type: "text", "aria-label": "Directory", value: data.scope, "data-history": "rule-scope"});
    const target = targetSelect("Applies to", null);
    const expires = h("input", {class: "field", type: "date", value: localInput((Date.now() + 7 * DAY * 1000) / 1000).slice(0, 10), required: true});
    const enabled = h("input", {type: "checkbox", checked: true});
    const out = {regex: h("code", {"data-regex": ""}), problem: h("p", {class: "allow-problem", "data-problem": "", "aria-live": "polite"}), live: h("p", {class: "muted", "data-live-count": "", "aria-live": "polite"}), fresh: h("ul", {class: "allow-new", "data-new": ""})};
    const current = {pattern: data.problem ? "" : data.pattern};
    const create = h("button", {type: "submit", class: "btn primary", "data-sign": ""}, "Create rule");
    let timer = 0;
    let ticket = 0;
    const recount = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        ticket += 1;
        const mine = ticket;
        const result = await sendJson("/api/rules/suggest", {ask, picks: rows.map((row) => row.pick()), tool: tool.value.trim(), scope: scope.value.trim(), agents: ruleAgents("ask", target.value)});
        if (mine !== ticket) {
          return;
        }
        if (result.ok && result.data) {
          current.pattern = result.data.problem ? "" : result.data.pattern;
          allowShow(result.data, out);
        } else {
          current.pattern = "";
          out.problem.textContent = `Refused: ${fail(result).join(" ")}`;
          out.live.dataset.matched = "";
        }
        create.disabled = !current.pattern;
      }, DRAFT_DELAY);
    };
    allowShow(data, out);
    create.disabled = !current.pattern;
    const form = h("form", {class: "rule-form allow-form", "aria-label": ALLOW_TITLE},
      h("label", {}, "Tool (glob)", tool), h("label", {}, "Directory (glob)", scope), h("label", {}, "Applies to", target), h("label", {}, "Expires on", expires), h("label", {class: "check"}, enabled, "active"), create);
    form.addEventListener("input", recount);
    form.addEventListener("change", recount);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const end = Date.parse(`${expires.value}T23:59:59`) / 1000;
      const fields = {kind: "ask", tool: tool.value.trim(), pattern: current.pattern, scope: scope.value.trim(), expires: Number.isFinite(end) ? end : 0, agents: ruleAgents("ask", target.value), syntax: "regex"};
      if (current.pattern && (await createRule(fields, enabled.checked))) {
        closeSheet();
      }
      await load();
    });
    const words = h("ol", {class: "allow-words", "aria-label": "Words of the command"}, rows.map((row) => row.node));
    words.addEventListener("change", recount);
    words.addEventListener("input", recount);
    return [h("p", {class: "muted"}, "Pick per word what may vary; the regex must match the whole command, and a chained or warned command never runs by a rule."),
      words, h("p", {class: "allow-regex"}, "Regex: ", out.regex), out.problem, out.live, h("p", {class: "muted"}, "Newly allowed:"), out.fresh, form];
  }
