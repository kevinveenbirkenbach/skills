  const agentLines = {view: null, models: null, problem: "", dom: null, pane: null, drafts: new Map(), helperDrafts: new Map(), signed: new Map(), days: null, daysProblem: "", daysDom: null};
  const AGENT_LINES_ROUTE = "/api/agent-settings";
  const AGENT_DAYS_ROUTE = "/api/agent-days";
  const AGENT_LINES_LOOKS = [2500, 6000, 15000];
  const agentLineKey = (row) => `${row.kind} ${row.name}`;
  const agentLineHeld = (row) => AgentLines.held(agentLines.view.lines[row.kind], row.name) || {};
  const agentLineSet = (row) => (agentLines.signed.has(agentLineKey(row)) ? agentLines.signed.get(agentLineKey(row)).line : agentLineHeld(row));
  const agentLineNow = (row) => agentLines.drafts.get(agentLineKey(row)) || agentLineSet(row);

  /**
   * @param {boolean} last the last look after a signature: what the runner has not written by now shows as it is.
   */
  async function fetchAgentLines(last) {
    const [lines, models] = await Promise.all([getJson(AGENT_LINES_ROUTE), getJson("/api/models")]);
    if (lines.ok && lines.data) {
      Object.assign(agentLines, {view: lines.data, models: models.ok ? models.data : null, problem: lines.data.problem});
      for (const [key, {row, line}] of agentLines.signed) {
        if (last || AgentLines.same(agentLineHeld(row), line)) {
          agentLines.signed.delete(key);
        }
      }
    } else {
      agentLines.problem = fail(lines)[0];
    }
    drawAgentLines();
    drawAgentLinePane();
  }

  /**
   * @param {Object[]} changes one {row, line} per line of AgentLines.rows() that changes, an empty line for the way back.
   * @param {string} label what the passkey prompt and the toast name.
   * Signs every change under one passkey; the runner then writes them, and the page looks a few times for the result.
   */
  async function signAgentLines(changes, label) {
    const argvs = changes.map(({row, line}) => AgentLines.argv(row.kind, row.name, line));
    const items = argvs.map((argv) => ({kind: AgentLines.KIND, argv}));
    const proof = await proofFor(items, label, undefined, argvs.map((argv) => SignItems.items.agentLine(argv)));
    if (proof === null) {
      return;
    }
    const result = await sendJson(AGENT_LINES_ROUTE, {items, proof: proof.proof});
    toast(result.ok ? label : `${label}: not changed`, result.ok ? ["→ runner; its console says how it ended"] : fail(result), result.ok);
    if (result.ok) {
      for (const change of changes) {
        agentLines.drafts.delete(agentLineKey(change.row));
        agentLines.signed.set(agentLineKey(change.row), change);
      }
      AGENT_LINES_LOOKS.forEach((wait, at) => window.setTimeout(() => fetchAgentLines(at === AGENT_LINES_LOOKS.length - 1), wait));
    }
    fetchAgentLines(false);
  }

  /**
   * @param {Object} changes per type of helper {tier, effort}, "" for a value that follows the matrix.
   * Moves the cells of Rules › Routing through the one signed save of the settings, so no second place holds them.
   */
  async function saveHelperLines(changes) {
    const defaults = agentLines.models.defaults;
    const next = Object.entries(changes).reduce((setting, [name, cell]) => classChange(setting, name, Object.fromEntries(["tier", "effort"].map((key) => [key, cell[key] || defaults[name][key]])), defaults[name]), settings.routing);
    const saved = await saveSettings({...settings, space: savedSpace(), routing: next});
    if (saved) {
      Object.keys(changes).forEach((name) => agentLines.helperDrafts.delete(name));
      toast("Helper types saved", ["They take effect at once, for the next helper"], true);
    }
    if (saved !== false) {
      fetchAgentLines(false);
    }
  }

  /**
   * @param {string} label the name a screen reader reads.
   * @param {Array[]} options [value, words] of each choice.
   * @param {string} current the value it shows, one no table names any more stays on offer.
   * @param {string} fallback what the default is, in words.
   * @param {Function} take gets the picked value, "" for the default.
   * @returns {HTMLElement} the selector.
   */
  function agentLineSelect(label, options, current, fallback, take) {
    const all = !current || options.some(([value]) => value === current) ? options : [...options, [current, `${current} (in no table any more)`]];
    return h("select", {class: "field", "aria-label": label, on: {change: (event) => take(event.target.value)}},
      h("option", {value: "", selected: !current}, `default: ${fallback}`), all.map(([value, words]) => h("option", {value, selected: value === current}, words)));
  }

  /**
   * @param {Object} row one of AgentLines.rows().
   * @param {Function} changed runs after each change of a value.
   * @returns {Object} {model, effort, compact}: the controls of the line; a change is a draft until it is signed. The
   * lowest notch of the slider is the default, and a screen reader hears the size with its unit. The size of a cloud
   * agent has no control here, only the place that sets it.
   */
  function agentLineControls(row, changed) {
    const {models, efforts, sizes} = agentLines.view;
    const now = agentLineNow(row);
    const take = (key) => (value) => {
      const next = AgentLines.filled({...agentLineNow(row), [key]: value});
      agentLines.drafts[AgentLines.same(next, agentLineSet(row)) ? "delete" : "set"](agentLineKey(row), next);
      changed();
    };
    const pairs = (values) => values.map((value) => [value, value]);
    const name = revealed(row.label);
    const model = agentLineSelect(`${name}: model`, pairs(models), now.model || "", AgentLines.DEFAULTS.model, take("model"));
    const effort = agentLineSelect(`${name}: effort`, pairs(efforts), now.effort || "", AgentLines.DEFAULTS.effort, take("effort"));
    if (row.kind === "cloud") {
      return {model, effort, compact: agentNoSize("cloud")};
    }
    const shown = h("output", {}, AgentLines.sizeText(now.compact));
    const slider = h("input", {type: "range", min: String(sizes[0] - AgentLines.STEP), max: String(sizes[1]), step: String(AgentLines.STEP), value: String(AgentLines.notch(now.compact, sizes)),
      "aria-label": `${name}: compacts at`, "aria-valuetext": AgentLines.sizeText(now.compact), on: {input: (event) => {
        const size = AgentLines.sizeOf(Number(event.target.value), sizes);
        shown.replaceChildren(AgentLines.sizeText(size));
        event.target.setAttribute("aria-valuetext", AgentLines.sizeText(size));
        take("compact")(size);
      }}});
    return {model, effort, compact: h("span", {class: "line-size"}, slider, shown)};
  }

  const agentNoSize = (kind) => h("a", {class: "line-no-size", href: AgentLines.SOURCES[kind], target: "_blank", rel: "noopener noreferrer", "data-tip": AgentLines.SIZE_HINTS[kind]}, AgentLines.NO_SIZE[kind]);
  const agentLineWaits = (row) => (agentLines.signed.has(agentLineKey(row)) ? pill("signed, the runner writes it", "warn") : null);

  /**
   * @param {Object} found {compact, effort}: the settings files that beat a line.
   * @returns {HTMLElement[]} one line per file, as nothing on this page changes what stands there.
   */
  function agentLineBeaten(found) {
    return [["compact", "Size"], ["effort", "Effort"]].filter(([key]) => found[key]).map(([key, word]) => h("p", {class: "line-beaten", "data-beaten": key}, icon("bi-exclamation-triangle"), ` ${word}: ${revealed(AgentLines.beaten(key, found[key]))}`));
  }

  function agentLineBack(row, cls) {
    return h("button", {type: "button", class: `btn small ghost ${cls}`, disabled: !Object.keys(agentLineSet(row)).length, "aria-label": `${revealed(row.label)}: back to the default`, "data-tip": "Takes the line away, signed with the passkey: the default counts from the next start on",
      on: {click: () => signAgentLines([{row, line: {}}], `Settings of ${revealed(row.label)} back to the default`)}}, icon("bi-arrow-counterclockwise"), " Default");
  }

  const agentLineCell = (label, ...content) => h("td", {"data-label": label}, h("div", {class: "line-cell"}, ...content));

  function agentLineRow(row, changed) {
    const controls = agentLineControls(row, changed);
    const force = AgentLines.inForce(agentLines.view, row);
    const cost = AgentLines.measured(row.kind === "agent" ? AgentLines.held(agentLines.view.agents, row.name) : undefined);
    const own = AgentLines.beatenHere(agentLines.view, row);
    return h("tr", {"data-line": agentLineKey(row)}, h("th", {scope: "row", "data-tip": AgentLines.WHY[row.kind] || null}, revealed(row.label), agentLineWaits(row)),
      agentLineCell("Model", controls.model), agentLineCell("Effort", controls.effort), agentLineCell("Compacts at", controls.compact),
      agentLineCell("In force", h("span", {}, revealed(AgentLines.forceText(force))), cost && h("span", {class: "muted"}, cost), agentLineBeaten(own)),
      agentLineCell("Takes effect", AgentLines.NEXT), agentLineCell("Way back", agentLineBack(row, "line-back")));
  }

  function helperLineRow(helper, changed) {
    const drafted = () => (agentLines.helperDrafts.has(helper.name) ? agentLines.helperDrafts.get(helper.name) : {tier: helper.tier, effort: helper.effort});
    const now = drafted();
    const take = (key) => (value) => {
      const next = {...drafted(), [key]: value};
      agentLines.helperDrafts[next.tier === helper.tier && next.effort === helper.effort ? "delete" : "set"](helper.name, next);
      changed();
    };
    const effort = helper.efforts.length ? agentLineSelect(`Helper ${helper.name}: effort`, helper.efforts, now.effort, helper.defaults.effort, take("effort")) : h("span", {class: "muted"}, `by ${helper.defaults.effort}`);
    const back = h("button", {type: "button", class: "btn small ghost line-back", disabled: !helper.tier && !helper.effort, "aria-label": `Helper ${helper.name}: back to the default`, "data-tip": "The class follows the routing matrix again, signed with the passkey",
      on: {click: () => saveHelperLines({[helper.name]: {tier: "", effort: ""}})}}, icon("bi-arrow-counterclockwise"), " Default");
    const chosen = helper.tiers.find(([tier]) => tier === helper.tier);
    const force = [chosen ? chosen[1] : helper.defaults.tier, helper.effort ? helper.effort : helper.defaults.effort];
    return h("tr", {"data-line": `helper ${helper.name}`}, h("th", {scope: "row", "data-tip": AgentLines.WHY.helper}, `Helper: ${helper.name}`),
      agentLineCell("Model", agentLineSelect(`Helper ${helper.name}: model`, helper.tiers, now.tier, helper.defaults.tier, take("tier"))), agentLineCell("Effort", effort), agentLineCell("Compacts at", agentNoSize("helper")),
      agentLineCell("In force", force.join(" · ")), agentLineCell("Takes effect", AgentLines.NOW), agentLineCell("Way back", back));
  }

  /**
   * @param {HTMLElement} box what is drawn again.
   * @param {Array} nodes its new content, null for a part left out.
   * Keeps the keyboard where it was: on the control with the same name, else, as when that one is off now, on the box.
   */
  function agentLinesInto(box, nodes) {
    const held = box.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") || "" : null;
    box.replaceChildren(...nodes.filter(Boolean));
    if (held !== null) {
      ([...box.querySelectorAll("[aria-label]")].find((node) => node.getAttribute("aria-label") === held && !node.disabled) || box).focus({preventScroll: true});
    }
  }

  /**
   * @param {string} words one change in words, such as line.
   * @param {Function} count () => how many changes wait.
   * @param {Function} run signs them.
   * @returns {Function} gives the button that signs every waiting change, null while none waits.
   */
  function agentLinesSign(words, count, run) {
    return () => (count() ? h("button", {type: "button", class: "btn small primary", "data-lines-sign": words, on: {click: run}}, icon("bi-fingerprint"), ` Sign ${count()} changed ${words}${count() === 1 ? "" : "s"}`) : null);
  }

  function agentLinesTable() {
    const rows = AgentLines.rows(agentLines.view, agentNames());
    const helpers = agentLines.models ? AgentLines.helpers(agentLines.models, settings.routing.general.classes) : [];
    const lines = agentLinesSign("line", () => agentLines.drafts.size, () => {
      const changes = rows.filter((row) => agentLines.drafts.has(agentLineKey(row))).map((row) => ({row, line: agentLines.drafts.get(agentLineKey(row))}));
      signAgentLines(changes, changes.length === 1 ? `Settings of ${revealed(changes[0].row.label)}` : `Settings of ${changes.length} lines`);
    });
    const cells = agentLinesSign("helper type", () => agentLines.helperDrafts.size, () => saveHelperLines(Object.fromEntries(agentLines.helperDrafts)));
    const bar = h("div", {class: "toolbar lines-bar", "aria-live": "polite"});
    const changed = () => bar.replaceChildren(...[lines(), cells()].filter(Boolean));
    changed();
    const body = h("tbody", {});
    const pages = pagedInto("rules/agents", body, [...rows.map((row) => agentLineRow(row, changed)), ...helpers.map((helper) => helperLineRow(helper, changed))]);
    const head = ["Agent", "Model", "Effort", "Compacts at", "In force", "Takes effect", "Way back"].map((label) => h("th", {scope: "col"}, label));
    return [bar, h("table", {class: "table lines-table", "aria-label": "Settings per agent"}, h("thead", {}, h("tr", {}, head)), body), pages];
  }

  const agentLinesProblem = () => (agentLines.problem ? h("p", {class: "pill", "data-tone": "bad", role: "alert"}, revealed(agentLines.problem)) : null);

  function drawAgentLines() {
    if (!agentLines.dom || !agentLines.dom.isConnected) {
      return;
    }
    if (!agentLines.view) {
      agentLines.dom.replaceChildren(agentLinesProblem() || h("p", {class: "muted"}, "Loading the settings."));
      return;
    }
    const beaten = agentLineBeaten(agentLines.view.beaten || {});
    agentLinesInto(agentLines.dom, [
      agentLinesProblem(),
      h("p", {class: "muted"}, "A signed line takes effect at the next start of the agent. In a terminal, start it with the command its own dialog shows. A changed type of helper takes effect at once, for the next helper."),
      beaten.length ? h("div", {class: "lines-beaten", role: "note"}, beaten, h("p", {class: "muted"}, "Take it out of that file to let the lines count. An agent the hub starts reads no settings file.")) : null,
      agentLines.view.measured.problem ? h("p", {class: "muted", "data-measured": ""}, agentLines.view.measured.problem) : null,
      ...agentLinesTable(),
    ]);
  }

  /**
   * @returns {HTMLElement} Controls › Agents (501): one table with model, effort and the size at which a session compacts,
   * a line per agent, for the agents started from the hub, the cloud agents and each type of helper, each with the value in
   * force, when a change takes effect and the way back to the default.
   */
  function agentLinesPanel() {
    agentLines.dom = h("div", {class: "stack", tabindex: "-1"});
    window.setTimeout(() => fetchAgentLines(false), 0);
    return h("section", {class: "card stack lines-panel", "aria-label": "Agents"}, agentLines.dom);
  }

  /**
   * @param {string} name the agent of the open dialog.
   * @returns {HTMLElement} the pane of the dialog's Settings tab, filled once the settings are read.
   */
  function agentLinePane(name) {
    agentLines.pane = {name, box: h("div", {class: "agent-pane agent-line", "data-pane": "settings", tabindex: "-1", hidden: true}, h("p", {class: "muted"}, "Loading the settings."))};
    fetchAgentLines(false);
    return agentLines.pane.box;
  }

  function drawAgentLinePane() {
    if (!agentLines.pane || !agentLines.pane.box.isConnected) {
      return;
    }
    const {name, box} = agentLines.pane;
    if (!agentLines.view) {
      box.replaceChildren(...[agentLinesProblem()].filter(Boolean));
      return;
    }
    const row = {kind: "agent", name, label: name};
    const sign = h("button", {type: "button", class: "btn small primary", "data-line-sign": "", "aria-label": `Sign the settings of ${revealed(name)}`, on: {click: () => signAgentLines([{row, line: agentLineNow(row)}], `Settings of ${revealed(name)}`)}}, icon("bi-fingerprint"), " Sign");
    const changed = () => {
      sign.disabled = !agentLines.drafts.has(agentLineKey(row));
    };
    const controls = agentLineControls(row, changed);
    changed();
    const force = AgentLines.inForce(agentLines.view, row);
    const field = (key, label) => h("div", {class: "line-field", "data-field-of": key}, h("h3", {}, label), controls[key], h("p", {class: "muted"}, `In force: ${revealed(force[key])}. Default: ${AgentLines.DEFAULTS[key]}.`));
    const cost = AgentLines.measured(AgentLines.held(agentLines.view.agents, name)), {problem} = agentLines.view.measured;
    agentLinesInto(box, [
      agentLinesProblem(),
      field("model", "Model"), field("effort", "Effort"), field("compact", "Compacts at"),
      ...agentLineBeaten(AgentLines.beatenBy(agentLines.view, row)),
      h("p", {"data-line-cost": ""}, cost ? `Measured ${cost}` : problem ? problem : "No measurement of this agent yet."),
      h("p", {}, "A change takes effect at the ", h("strong", {"data-takes-effect": ""}, AgentLines.NEXT), "."),
      ...(revealed(name) === name ? [h("p", {}, "In a terminal, start the agent with:"), commandChip(AgentLines.command(name))] : []),
      h("div", {class: "toolbar"}, sign, agentLineBack(row, "line-back"), agentLineWaits(row)),
    ]);
    placePopup();
  }

  async function fetchAgentDays() {
    const found = await getJson(AGENT_DAYS_ROUTE);
    Object.assign(agentLines, found.ok && found.data ? {days: found.data, daysProblem: found.data.problem} : {daysProblem: fail(found)[0]});
    drawAgentDays();
  }

  const AGENT_DAY_CELLS = [["model", "Model"], ["steps", "Steps"], ["tokens", "Tokens"], ["cost", "Cost"], ["pauses", "Pauses"], ["stood", "Standstill"], ["failures", "Failures"]];

  function agentDayRow(line) {
    if (!line.agent) {
      return h("tr", {"data-day": line.day}, h("th", {scope: "row"}, line.day), h("td", {class: "muted", colspan: String(AGENT_DAY_CELLS.length + 2), "data-label": "Agent"}, "not measured"));
    }
    const cell = (key, label) => {
      const text = !line.cells ? "" : key === "tokens" ? compactCount(line.cells[key]) : revealed(line.cells[key]);
      return h("td", {"data-label": label, "data-cell": key}, text ? text : "–");
    };
    return h("tr", {"data-day": line.day, "data-agent": line.agent}, h("th", {scope: "row"}, line.day), h("td", {"data-label": "Agent"}, h("button", {type: "button", class: "linkish", "data-agent-open": line.agent, on: {click: (event) => openAgent(line.agent, () => event.currentTarget)}}, revealed(line.agent))),
      AGENT_DAY_CELLS.map(([key, label]) => cell(key, label)), h("td", {"data-label": "Finished", "data-cell": "finished"}, String(line.finished)));
  }

  function drawAgentDays() {
    if (!agentLines.daysDom || !agentLines.daysDom.isConnected) {
      return;
    }
    if (!agentLines.days) {
      agentLines.daysDom.replaceChildren(h("p", {class: "pill", "data-tone": "bad", role: "alert"}, revealed(agentLines.daysProblem)));
      return;
    }
    const body = h("tbody", {});
    const pages = pagedInto("resources/daily", body, AgentLines.daily(agentLines.days).map(agentDayRow));
    agentLines.daysDom.replaceChildren(agentDaysNote(), agentDaysTable(body), pages);
  }

  const agentDaysNote = () => (agentLines.daysProblem ? h("p", {class: "muted", "data-measured": ""}, revealed(agentLines.daysProblem))
    : h("p", {class: "muted"}, "Measured ", when(agentLines.days.at), ", days in UTC, every session of an agent with its helpers."));

  function agentDaysTable(body) {
    const head = [["Day"], ["Agent"], ...AGENT_DAY_CELLS.map(([key, label]) => [label, AGENT_DAY_HINTS[key]]), ["Finished", "Tasks of the register that ended on that day"]].map(([label, hint]) => h("th", {scope: "col", "data-tip": hint || null}, label));
    return h("table", {class: "table lines-table days-table", "aria-label": "Measurement per agent and day"}, h("thead", {}, h("tr", {}, head)), body);
  }

  const AGENT_DAY_HINTS = {
    model: "Model and effort of the last answer",
    steps: "Answers of the model",
    tokens: "Read, written to the cache and answered",
    cost: "In US dollars after the price table; at least, where a model has no price there",
    pauses: "Compactions and the time they took",
    stood: "Waiting for your answer, and of any other call what lies beyond ten minutes",
    failures: "Calls that ended with an error and answers the API refused",
  };

  /**
   * @returns {HTMLElement} Resources › Per agent (501): what the program of requirement 482 measured per agent and day.
   */
  function agentDaysScreen() {
    agentLines.daysDom = h("div", {class: "stack"}, h("p", {class: "muted"}, "Loading the measurement."));
    window.setTimeout(fetchAgentDays, 0);
    return h("div", {class: "graph resources agent-days"}, PageBar.tools("resources", boxHead("Per agent", "")), h("section", {class: "card", "data-panel": "resources/daily", "aria-label": "Per agent"}, agentLines.daysDom));
  }

  /**
   * @param {Object} size {w, h} of the tile in grid cells.
   * @returns {HTMLElement} the Home tile of Resources › Per agent: the first lines of its table under what the page says
   * about the measurement, or why there are none.
   */
  function homeAgentDays(size) {
    homeFetch("agent-days", fetchAgentDays);
    if (!agentLines.days) {
      return agentLines.daysProblem ? emptyState("No measurement", revealed(agentLines.daysProblem)) : homeWait("Reading the measurement …");
    }
    const rows = AgentLines.daily(agentLines.days).slice(0, Math.max(3, size.h * 2)).map(agentDayRow);
    return h("div", {class: "stack agent-days"}, agentDaysNote(), agentDaysTable(h("tbody", {}, rows)));
  }
