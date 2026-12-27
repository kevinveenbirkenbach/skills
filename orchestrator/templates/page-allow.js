  const ALLOW_CLASSES = {literal: "literal", number: "any number", sha: "any sha", word: "any word", path: "any path below"};
  const ALLOW_PLACEHOLDERS = {number: "‹number›", sha: "‹sha›", word: "‹word›"};
  const ALLOW_TITLE = "Allow like this…";
  const ALLOW_WAND = "Allow like this";
  const ALLOW_ASK = "What should be allowed?";
  const ALLOW_FORM = "readonly:";
  const ALLOW_RECOMMENDED = "recommended";
  const ALLOW_EXAMPLES = 2;
  const ASSIST_POLL = 1000;
  const ASSIST_WAIT = 75000;
  const ASSIST_HISTORY = 3;
  const ASSIST_MESSAGE = 500;
  const ALLOW_TABS = [
    {key: "narrow", label: "Narrow", describe: "Exactly this command, word for word", chained: "Each of these commands, word for word, alone or chained in any order",
      picks: (words) => words.map(() => "literal")},
    {key: ALLOW_RECOMMENDED, label: "Recommended", describe: "This command with any number or sha in it", picks: (_words, base) => base},
    {key: "wide", label: "Wide", describe: "This command with any file below its folders and any other arguments", picks: (words, base) => words.map((word, index) => {
      if (!index || word.starts || word.text.startsWith("-")) {
        return base[index];
      }
      return word.classes.includes("path") ? "path" : word.classes.includes("word") ? "word" : base[index];
    })},
  ];

  /**
   * @param {Object} card an ask card of Match.
   * @returns {HTMLElement} the wand in the corner of the card's Command box (232); a click opens openAllowWizard() for
   * the card's ask.
   */
  const allowWand = (card) => h("button", {type: "button", class: "btn small ghost icon-only match-allow", "data-allow-similar": "", ...named(ALLOW_WAND), on: {click: () => openAllowWizard(card.ref)}}, icon("bi-magic"));

  /**
   * @param {string} ask the id of the ask whose command the wizard generalises.
   */
  async function openAllowWizard(ask) {
    const first = await sendJson("/api/rules/suggest", {ask, picks: null, tool: null, scope: null, agents: null});
    if (!first.ok || !first.data) {
      toast("Wizard not opened", fail(first), false);
      return;
    }
    openSheet(ALLOW_TITLE, allowWizard(ask, first.data, await allowTabs(ask, first.data, first.data.scope)), true);
  }

  /**
   * @param {string} ask the id of the ask.
   * @param {Object} data the first answer of POST /api/rules/suggest.
   * @param {string} scope the scope every tab is counted under, the one the hub drafted first.
   * @returns {Promise<Array<Object>>} the tabs {key, label, describe, picks, data}: the 👁 Read-only tab first when the
   * catalogue has a form the command fits (picks ALLOW_FORM plus its id), then Narrow, Recommended and Wide, a tab with
   * the Recommended picks dropped; only tabs whose regex the hub accepts.
   */
  async function allowTabs(ask, data, scope) {
    const base = JSON.stringify(data.picks);
    const chain = data.words.some((word, index) => index && word.starts);
    const drafts = ALLOW_TABS.map((tab) => ({...tab, describe: chain && tab.chained ? tab.chained : tab.describe, picks: tab.picks(data.words, data.picks)}))
      .filter((tab) => tab.key === ALLOW_RECOMMENDED || JSON.stringify(tab.picks) !== base);
    const form = data.readonly[0];
    const tabs = form ? [{key: "readonly", label: "👁 Read-only", describe: form.title, picks: `${ALLOW_FORM}${form.id}`}, ...drafts] : drafts;
    const answers = await Promise.all(tabs.map((tab) => sendJson("/api/rules/suggest", {ask, picks: tab.picks, tool: null, scope, agents: null})));
    return tabs.map((tab, index) => ({...tab, data: answers[index].ok ? answers[index].data : null})).filter((tab) => tab.data && !tab.data.problem);
  }

  /**
   * @param {Object} word {text, classes, directory} of one word of the command.
   * @param {string} pick the word's pick: a class of ALLOW_CLASSES, or path:<directory>.
   * @returns {string} what the rule reads at the word: the word itself for a literal, else its class as a placeholder.
   */
  function allowPlaceholder(word, pick) {
    const [name, ...rest] = pick.split(":");
    if (name === "literal") {
      return word.text;
    }
    return name === "path" ? `‹path below ${(rest.length ? rest.join(":") : word.directory) || "/"}›` : ALLOW_PLACEHOLDERS[name];
  }

  /**
   * @param {Array<Object>} words the command's word rows.
   * @param {Array<string>|string} picks one pick per word, or a read-only form's ALLOW_FORM pick.
   * @param {?Object} form the read-only form the picks name, null for a pick list.
   * @returns {HTMLElement} the rule's command: the form's sentence, or the words as a line of tokens, the variable ones
   * marked and shown as their placeholder, an "or" before each later segment of a chain, which the rule allows one by one.
   */
  const allowTokens = (words, picks, form) => (form ? h("span", {class: "allow-tokens allow-form-sentence"}, h("span", {class: "allow-token variable"}, revealed(form.sentence)))
    : h("span", {class: "allow-tokens"}, words.map((word, index) => [index && word.starts ? h("span", {class: "allow-or"}, "or") : null,
      h("span", {class: picks[index] === "literal" ? "allow-token" : "allow-token variable"}, revealed(allowPlaceholder(word, picks[index])))])));

  /**
   * @param {Object} word {text, classes, directory} of one word of the command.
   * @param {string} pick the word's first pick.
   * @param {Function} changed runs after a pick or a directory edit.
   * @returns {Object} {node, pick, set}: the word's chip with its class menu and, for a path, the directory; what reads
   * the pick back and what sets it.
   */
  function allowChip(word, pick, changed) {
    const current = {name: "literal"};
    const chip = h("button", {type: "button", class: "allow-chip", "aria-haspopup": "menu", "aria-expanded": "false", "aria-label": revealed(`Word ${word.text}`)});
    const menu = h("span", {class: "allow-chip-menu", role: "menu", hidden: true}, word.classes.map((value) => h("button", {type: "button", role: "menuitem", class: "allow-class", "data-class": value, on: {click: () => {
      set(value);
      chip.focus();
      changed();
    }}}, ALLOW_CLASSES[value])));
    const directory = word.classes.includes("path") ? h("input", {class: "field", type: "text", "aria-label": revealed(`Directory of ${word.text}`), value: word.directory, "data-history": "rule-scope", on: {input: () => {
      paint();
      changed();
    }}}) : null;
    const below = directory ? h("span", {class: "allow-dir"}, directory) : null;
    const read = () => (current.name === "path" ? `path:${directory.value}` : current.name);
    function paint() {
      chip.textContent = revealed(allowPlaceholder(word, read()));
      chip.classList.toggle("variable", current.name !== "literal");
      chip.dataset.class = current.name;
      if (below) {
        below.hidden = current.name !== "path";
      }
    }
    function set(value) {
      const [name, ...rest] = value.split(":");
      current.name = word.classes.includes(name) ? name : "literal";
      if (directory) {
        directory.value = rest.length ? rest.join(":") : word.directory;
      }
      menu.hidden = true;
      chip.setAttribute("aria-expanded", "false");
      paint();
    }
    chip.addEventListener("click", () => {
      menu.hidden = !menu.hidden;
      chip.setAttribute("aria-expanded", String(!menu.hidden));
    });
    set(pick);
    return {node: h("li", {class: "allow-word"}, chip, menu, below), pick: read, set};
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
    out.fresh.replaceChildren(...data.new.map((item) => h("li", {}, commandChip(item.command), h("span", {class: "muted"}, revealed(item.cwd)))));
  }

  /**
   * @param {Object} data a suggest answer.
   * @returns {Array<string>} the distinct other commands among the recent asks the rule would newly allow; the ask's
   * own command stays out, so the dialog shows it once (237).
   */
  const allowAllowed = (data) => (data.matched === null ? [] : [...new Set(data.new.map((item) => item.command))].filter((command) => command !== data.command));

  /**
   * @param {string} mark ✅ or ❌.
   * @param {string} command a recent ask's command.
   * @returns {HTMLElement} the example on one line: the mark, then the command on its one-line chip (232).
   */
  const allowLine = (mark, command) => h("li", {class: "allow-line"}, h("span", {class: "allow-mark", "aria-hidden": "true"}, mark), commandChip(command, "allow-example"));

  /**
   * @param {Object} env {name: value} of the variables the ask's command sets behind env, as the hub drafted them.
   * @param {Array<Object>} refused {name, reason} of each variable the command sets that no rule may cover, which the
   * wizard never offers.
   * @param {Function} changed runs after a value glob edit.
   * @returns {Object} {node, read}: under Variables one value glob field per drafted variable and each refused one with
   * its reason, null for none (378); what reads the fields back as the rule's env.
   */
  function allowEnv(env, refused, changed) {
    const rows = Object.entries(env || {}).map(([name, value]) => ({name, field: h("input", {class: "field", type: "text", value, "data-env": name, "data-history": "rule-env", "aria-label": revealed(`Value of ${name}`), on: {input: changed}})}));
    const never = refused || [];
    return {
      node: rows.length || never.length ? h("fieldset", {class: "allow-env", "aria-label": "Variables"}, h("legend", {}, "Variables"),
        h("p", {class: "muted"}, "The rule allows only these variables, each with a value its glob matches."),
        rows.map((row) => h("label", {class: "allow-env-row"}, h("code", {}, revealed(`${row.name}=`)), row.field)),
        never.length ? h("ul", {class: "allow-env-refused", "aria-label": "Never covered"}, never.map((entry) => h("li", {"data-refused-env": entry.name}, h("code", {}, revealed(entry.name)), revealed(`: ${entry.reason}`)))) : null) : null,
      read: () => Object.fromEntries(rows.map((row) => [row.name, row.field.value])),
    };
  }

  /**
   * @param {Object} env {name: value glob} of the rule's variables.
   * @returns {Array<HTMLElement>} one chip per variable, its value quoted, so a value holding a blank or a = never
   * reads as a second variable.
   */
  const allowEnvChips = (env) => Object.entries(env).map(([name, value]) => h("span", {class: "allow-token variable", "data-env-chip": name}, revealed(`${name}=${JSON.stringify(value)}`)));

  /**
   * @param {Object} parts {agents, where, date, env, words, picks, form, data}: whom the rule applies to, its scope in
   * words as the hub words it, its last day or "" for none, its {name: value glob} variables, the command's word rows
   * with their picks, the chosen read-only form or null, and the suggest answer.
   * @returns {Array<HTMLElement>} the rule as a sentence (202), a read-only form's refusals, then up to two ✅ asks it
   * allows and two ❌ near misses.
   */
  function allowSentence(parts) {
    const allowed = allowAllowed(parts.data).slice(0, ALLOW_EXAMPLES);
    const refused = (parts.data.refused || []).slice(0, ALLOW_EXAMPLES);
    const until = parts.date ? `until ${parts.date}` : "forever";
    const variables = allowEnvChips(parts.env);
    return [
      h("p", {class: "allow-sentence-line"}, revealed(`Allows ${parts.agents} ${parts.where} ${until}${variables.length ? " with " : ""}`), variables.length ? h("span", {class: "allow-tokens allow-env-chips"}, variables) : null, ": ",
        allowTokens(parts.words, parts.picks, parts.form)),
      parts.form ? h("p", {class: "muted allow-refuses"}, revealed(`Never: ${parts.form.refuses.join(", ")}.`)) : null,
      allowed.length ? h("ul", {class: "allow-allowed", "aria-label": "Allowed"}, allowed.map((command) => allowLine("✅", command))) : null,
      refused.length ? h("ul", {class: "allow-refused", "aria-label": "Refused"}, refused.map((command) => allowLine("❌", command))) : null,
    ].filter(Boolean);
  }

  /**
   * @param {Object} tab a tab of allowTabs().
   * @param {Function} choose runs with the tab when it is clicked.
   * @returns {HTMLElement} the tab: its label; what it allows and how many recent asks sit in its tooltip.
   */
  function allowTab(tab, choose) {
    const count = tab.data.matched ? `allows ${tab.data.matched} of the last ${tab.data.of} asks` : "no other recent ask";
    return h("button", {type: "button", role: "tab", class: "allow-tab", "data-tab": tab.key, "aria-selected": "false", title: revealed(`${tab.describe}: ${count}`), on: {click: () => choose(tab)}}, tab.label);
  }

  /**
   * @param {string} job the id of an assistant job of POST /api/rules/assist.
   * @returns {Promise<Object>} its reply {status, picks, reason, tokens, problem} once it ended, or a timeout problem.
   */
  async function assistReply(job) {
    for (let waited = 0; waited < ASSIST_WAIT; waited += ASSIST_POLL) {
      const answer = await getJson(`/api/rules/assist/${job}`);
      if (answer.ok && answer.data && !["queued", "running"].includes(answer.data.status)) {
        return answer.data;
      }
      await new Promise((done) => window.setTimeout(done, ASSIST_POLL));
    }
    return {status: "failed", picks: null, reason: "", tokens: null, problem: "No answer within the wait; is the runner up?"};
  }

  /**
   * @param {Object} found an assistant reply with picks.
   * @param {Object} proposed the suggest answer for its picks.
   * @param {Object} dialog the wizard's {data, rule, use} of allowDescribe().
   * @param {Function} used runs after "Use this" applied the reply.
   * @returns {Array<HTMLElement>} the reply in plain words (237): its sentence, the rule it leads to as a sentence, up
   * to two ✅ asks it allows that the current rule does not and two ❌ the current rule allows that it does not, and
   * one "Use this" button.
   */
  function allowProposal(found, proposed, dialog, used) {
    const before = new Set(allowAllowed(dialog.data()));
    const after = allowAllowed(proposed);
    const gained = after.filter((command) => !before.has(command)).slice(0, ALLOW_EXAMPLES);
    const lost = [...before].filter((command) => !after.includes(command)).slice(0, ALLOW_EXAMPLES);
    const use = h("button", {type: "button", class: "btn small primary allow-use", on: {click: () => {
      dialog.use(found.picks, proposed);
      used();
    }}}, "Use this");
    return [
      h("p", {class: "allow-suggestion-reason"}, revealed(found.reason)),
      h("p", {class: "allow-suggestion-rule"}, "Rule: ", dialog.rule(found.picks, proposed)),
      gained.length || lost.length ? h("ul", {class: "allow-changes", "aria-label": "Changes against the current rule"}, gained.map((command) => allowLine("✅", command)), lost.map((command) => allowLine("❌", command)))
        : h("p", {class: "muted allow-changes"}, "Allows the same recent asks as the current rule."),
      use,
    ];
  }

  /**
   * @param {string} ask the id of the ask.
   * @param {Object} dialog {pick, data, count, rule, use}: the wizard's current picks, its current suggest answer, what
   * counts picks through POST /api/rules/suggest (null when the hub refuses them), what renders picks as the rule's
   * command and what applies picks to the dialog and recounts.
   * @returns {Object} {node, settings, fill}: the "What should be allowed?" field with the ✨ assistant (203, 237); the
   * harness and model selects for the experts fold; what writes a tab's words into the field unless the operator
   * edited it. ✨ sends the field's words to the assistant; nothing runs before. It never signs or creates a rule.
   */
  function allowDescribe(ask, dialog) {
    const text = h("input", {class: "field allow-describe-text", type: "text", maxlength: ASSIST_MESSAGE, "aria-label": ALLOW_ASK, "data-history": "allow-assistant", "data-expand": ""});
    const harness = h("select", {class: "field", "aria-label": "Harness"});
    const model = h("select", {class: "field", "aria-label": "Model"});
    const answer = h("div", {class: "allow-suggestion", "aria-live": "polite"});
    const spark = h("button", {type: "button", class: "btn small ghost icon-only allow-spark", ...named("Ask the assistant", "✨ Ask the assistant for a rule that fits these words; it only suggests, you sign")}, icon("bi-stars"));
    const state = {choices: null, edited: false, history: []};
    const models = () => {
      const entry = state.choices.find((choice) => choice.name === harness.value);
      model.replaceChildren(...(entry ? entry.models : []).map((name) => h("option", {value: name}, name)));
    };
    const load = async () => {
      if (state.choices) {
        return;
      }
      const found = await getJson("/api/rules/assist");
      state.choices = found.ok && found.data ? found.data.harnesses.filter((entry) => entry.installed) : [];
      harness.replaceChildren(...state.choices.map((entry) => h("option", {value: entry.name, disabled: !entry.models.length}, entry.models.length ? entry.name : `${entry.name}: fill review.harnesses.${entry.name}.models`)));
      const first = state.choices.find((entry) => entry.models.length);
      if (first) {
        harness.value = first.name;
        models();
      }
    };
    const show = (nodes, tokens) => {
      answer.replaceChildren(...nodes);
      if (tokens === null || tokens === undefined) {
        answer.removeAttribute("title");
      } else {
        answer.title = `${tokens} tokens`;
      }
    };
    const refused = (words) => show([h("p", {class: "allow-suggestion-problem"}, revealed(words))], null);
    const request = async () => {
      spark.disabled = true;
      await load();
      if (!harness.value || !model.value) {
        refused("No installed harness with a model; fill Rules → review models.");
        spark.disabled = false;
        return;
      }
      const said = text.value.trim();
      const started = await sendJson("/api/rules/assist", {ask, harness: harness.value, model: model.value, picks: dialog.pick(), message: said, history: state.history.slice(-ASSIST_HISTORY)});
      const found = started.ok && started.data ? await assistReply(started.data.job) : {picks: null, reason: "", tokens: null, problem: fail(started).join(" ")};
      state.history.push({message: said, reply: found.problem || found.reason});
      const proposed = found.picks ? await dialog.count(found.picks) : null;
      if (proposed) {
        show(allowProposal(found, proposed, dialog, () => {
          text.value = found.reason;
          state.edited = true;
          [...answer.children].forEach((child) => vanish(child));
        }), found.tokens);
      } else {
        refused(`Not used: ${found.problem || "the hub refused the suggested rule"}`);
      }
      spark.disabled = false;
    };
    harness.addEventListener("change", models);
    text.addEventListener("input", () => {
      state.edited = true;
    });
    text.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        request();
      }
    });
    spark.addEventListener("click", request);
    return {
      node: h("div", {class: "allow-describe"}, h("label", {class: "allow-describe-field"}, h("span", {class: "allow-describe-label"}, ALLOW_ASK), h("span", {class: "allow-describe-row"}, text, spark)), answer),
      settings: h("div", {class: "allow-assistant-pick"}, h("label", {}, "Assistant harness", harness), h("label", {}, "Assistant model", model)),
      fill: (words) => {
        if (!state.edited) {
          text.value = words;
        }
      },
    };
  }

  /**
   * @param {string} ask the id of the ask.
   * @param {Object} data the first answer of POST /api/rules/suggest, with the ask's tool, the scopes the hub offers
   * and the one it drafted, the variables it drafted, words, the default picks and the read-only forms the command
   * fits.
   * @param {Array<Object>} tabs allowTabs() of the ask.
   * @returns {Array<HTMLElement>} the dialog in one column (237): "What should be allowed?" with the ✨ assistant, the
   * rule as a sentence with its ✅ and ❌ examples, the tabs, the variables (allowEnv()), the word chips folded behind
   * "Adjust words", the regex, tool, scope and assistant settings folded behind "For experts", then the scope chips,
   * applies-to, the Time-bound switch, active and Sign, which stays off with its reason while the rule would not allow
   * its own ask (261).
   */
  function allowWizard(ask, data, tabs) {
    const tool = h("input", {class: "field", type: "text", "aria-label": "Tool", value: data.tool, "data-history": "rule-tool"});
    const scope = allowScope(data.scopes, data.scope, () => recount());
    const env = allowEnv(data.env, data.refused_env, () => recount());
    const target = targetSelect("Applies to", null);
    const expiry = allowExpiry(() => {
      speak();
      judge();
    });
    const enabled = h("input", {type: "checkbox", checked: true});
    const out = {regex: h("code", {"data-regex": ""}), problem: h("p", {class: "allow-problem", "data-problem": "", "aria-live": "polite"}), live: h("p", {class: "muted", "data-live-count": "", "aria-live": "polite"}), fresh: h("ul", {class: "allow-new", "data-new": ""})};
    const sentence = h("div", {class: "allow-sentence", "aria-live": "polite"});
    const current = {pattern: data.problem ? "" : data.pattern, data, form: data.form, own: false};
    const create = h("button", {type: "submit", class: "btn primary", "data-sign": "", disabled: true}, "Sign rule");
    const reason = h("p", {class: "muted allow-sign-reason", "data-sign-reason": "", "aria-live": "polite"});
    let timer = 0;
    let ticket = 0;
    let verdict = 0;
    const pick = () => (current.form ? `${ALLOW_FORM}${current.form.id}` : rows.map((row) => row.pick()));
    const draft = (picks) => ({ask, picks, tool: tool.value.trim(), scope: scope.read(), agents: ruleAgents("ask", target.value), env: env.read()});
    const fields = () => ({kind: "ask", tool: tool.value.trim(), pattern: current.pattern, scope: scope.read(), expires: allowEnd(expiry.date(), data.never), agents: ruleAgents("ask", target.value), env: env.read(), syntax: "regex", ask});
    const speak = () => {
      const agents = target.selectedOptions && target.selectedOptions[0] ? target.selectedOptions[0].textContent : "every agent";
      sentence.replaceChildren(...allowSentence({agents, where: current.data.where, date: expiry.date(), env: env.read(), words: data.words, picks: rows.map((row) => row.pick()), form: current.form, data: current.data}));
    };
    const judge = async () => {
      verdict += 1;
      const mine = verdict;
      current.own = false;
      create.disabled = true;
      reason.textContent = "";
      if (!current.pattern) {
        return;
      }
      const result = await sendJson("/api/rules/match", fields());
      if (mine !== verdict) {
        return;
      }
      current.own = result.ok;
      create.disabled = !result.ok;
      reason.textContent = result.ok ? "" : revealed(`Sign stays off: ${result.text || fail(result).join(" ")}`);
    };
    const shown = (answer) => {
      current.data = answer;
      current.pattern = answer.problem ? "" : answer.pattern;
      allowShow(answer, out);
      speak();
      judge();
    };
    const recount = () => {
      verdict += 1;
      [current.own, create.disabled] = [false, true];
      speak();
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        ticket += 1;
        const mine = ticket;
        const result = await sendJson("/api/rules/suggest", draft(pick()));
        if (mine !== ticket) {
          return;
        }
        if (result.ok && result.data) {
          shown(result.data);
        } else {
          current.pattern = "";
          out.problem.textContent = `Refused: ${fail(result).join(" ")}`;
          out.live.dataset.matched = "";
          judge();
        }
      }, DRAFT_DELAY);
    };
    const buttons = [];
    const select = (picks) => {
      const key = JSON.stringify(picks);
      const tab = tabs.find((each) => JSON.stringify(each.picks) === key);
      buttons.forEach((button) => button.setAttribute("aria-selected", String(Boolean(tab) && button.getAttribute("data-tab") === tab.key)));
    };
    const apply = (picks, answer) => {
      if (typeof picks === "string") {
        current.form = answer.form;
      } else {
        current.form = null;
        picks.forEach((value, index) => rows[index].set(value));
      }
      select(picks);
    };
    const adjusted = () => {
      current.form = null;
      select(pick());
      recount();
    };
    const rows = data.words.map((word, index) => allowChip(word, data.picks[index], adjusted));
    const describe = allowDescribe(ask, {
      pick,
      data: () => current.data,
      count: async (picks) => {
        const result = await sendJson("/api/rules/suggest", draft(picks));
        return result.ok && result.data && !result.data.problem ? result.data : null;
      },
      rule: (picks, answer) => allowTokens(data.words, picks, typeof picks === "string" ? answer.form : null),
      use: (picks, answer) => {
        apply(picks, answer);
        recount();
      },
    });
    const choose = (tab) => {
      apply(tab.picks, tab.data);
      shown(tab.data);
      describe.fill(tab.describe);
    };
    tabs.forEach((tab) => buttons.push(allowTab(tab, choose)));
    shown(data);
    const first = tabs.find((tab) => tab.key === ALLOW_RECOMMENDED) || tabs[0];
    if (first) {
      choose(first);
    } else {
      recount();
    }
    const adjust = h("details", {class: "allow-adjust"}, h("summary", {}, "Adjust words"),
      h("p", {class: "muted"}, "Click a word to pick what may vary; grey words stay as they are."), h("ol", {class: "allow-words", "aria-label": "Words of the command"}, rows.map((row) => row.node)));
    const experts = h("details", {class: "allow-experts"}, h("summary", {}, "For experts"),
      h("p", {class: "allow-regex"}, "Regex: ", out.regex), h("p", {class: "muted"}, "Newly allowed:"), out.fresh,
      h("div", {class: "allow-globs"}, h("label", {}, "Tool (glob)", tool), h("label", {}, "Scope", scope.field)), describe.settings);
    const form = h("form", {class: "rule-form allow-form", "aria-label": ALLOW_TITLE},
      describe.node, sentence, out.problem, out.live,
      buttons.length ? h("div", {class: "allow-tabs", role: "tablist", "aria-label": "Preset rules"}, buttons) : null,
      env.node, adjust, experts, scope.node,
      h("label", {}, "Applies to", target),
      expiry.node,
      h("div", {class: "allow-sign"}, reason, h("label", {class: "check"}, enabled, "active"), create));
    experts.addEventListener("input", recount);
    target.addEventListener("change", recount);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (current.pattern && current.own && (await createRule(fields(), enabled.checked))) {
        closeSheet();
      }
      await load();
    });
    return [form];
  }
