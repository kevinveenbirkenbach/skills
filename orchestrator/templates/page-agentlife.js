  const LIFE_STORE = "kvb-orchestrator.agent-life";
  const lifeView = {choice: AgentLife.valid(stored(LIFE_STORE, null)), all: false, loud: false, memo: null};

  /**
   * @returns {Object} the choice the plan cuts by: every agent after Show all, the silent ones too while the silence
   * toggle is off, else the stored choice.
   */
  function lifeChoice() {
    if (lifeView.all) {
      return {follow: false, span: null, subagents: true};
    }
    return lifeView.loud ? {...lifeView.choice, follow: false, span: null} : lifeView.choice;
  }

  /**
   * @returns {string} the general time window's name, such as "6 d", or "all".
   */
  function windowSpanName() {
    const preset = PRESETS.find(([seconds]) => seconds === ui.preset);
    return preset ? preset[1] : spanName(ui.preset);
  }

  /**
   * @returns {string} the lifetime's name: the window's while the choice follows it, else the picked span's.
   */
  function lifeSpanName() {
    const span = AgentLife.lifetime(lifeView.choice, ui.preset);
    return span === Infinity ? "all" : spanName(span);
  }

  /**
   * @returns {Object} AgentLife.plan() of the hub's graph nodes under the stored choice (262), kept until the nodes,
   * the choice, the window or the minute change.
   */
  function agentLife() {
    const nodes = state.graph ? state.graph.nodes : [];
    const sig = JSON.stringify([lifeChoice(), ui.preset, Math.floor(state.now / 60)]);
    if (!lifeView.memo || lifeView.memo.nodes !== nodes || lifeView.memo.sig !== sig) {
      lifeView.memo = {nodes, sig, plan: AgentLife.plan(nodes, lifeChoice(), ui.preset, state.now)};
    }
    return lifeView.memo.plan;
  }

  /**
   * @param {...string} keys an agent's name, node id or session id; empty ones are skipped.
   * @returns {boolean} whether every named agent shows under the lifetime and subagent choice.
   */
  const agentShown = (...keys) => keys.filter(Boolean).every((key) => AgentLife.shown(agentLife(), key));

  const PICK_KEY = "agent";
  const pickView = {q: null, life: null, query: null, hits: new Map(), drawn: ""};
  const AGENT_QUERY = {views: () => ["stream", "tasks/queue", "radio", "match", "agents/orbit", "agents/chord", "agents/swimlane"], keys: [PICK_KEY]};

  /**
   * @returns {string} the shared filter's agent: tokens as one query (TaskQuery.appliedQuery()), "" without one.
   */
  const pickedQuery = () => TaskQuery.appliedQuery(taskView.q, [PICK_KEY]);

  /**
   * @param {string[]} keys the agent a row or chart node belongs to, by name, node id or session id; none for a row of
   * no agent, which counts as "-".
   * @returns {boolean} whether the shared filter's agent: tokens (255) let it through, everything while it holds none:
   * a name the graph knows the agent by, or the parent a folded subagent counts for, meets every token, a comma
   * within one token being OR, as on the Tasks views (128).
   */
  function agentPicked(keys) {
    const life = agentLife();
    if (pickView.q !== taskView.q || pickView.life !== life) {
      const text = pickedQuery();
      Object.assign(pickView, {q: taskView.q, life, query: text ? TaskQuery.parse(text) : null, hits: new Map()});
    }
    if (!pickView.query) {
      return true;
    }
    return (keys.length ? keys : ["-"]).some((key) => {
      if (!pickView.hits.has(key)) {
        const owner = AgentLife.ownerOf(life, key);
        const names = [key, owner, ...[...life.keys].filter(([, id]) => id === owner).map(([name]) => name)];
        pickView.hits.set(key, names.some((name) => TaskQuery.matches(pickView.query, {worker: name, roles: {}}, {me: HUMAN, subagents: true})));
      }
      return pickView.hits.get(key);
    });
  }

  /**
   * @param {...string} keys the agent a Stream, Queue, Match or Radio row belongs to, by name, node id or session id.
   * @returns {boolean} whether the row shows: a silent agent's rows go, a folded subagent's stay with its parent, and
   * the shared filter's agent: values hold (agentPicked()).
   */
  const agentRowShown = (...keys) => keys.filter(Boolean).every((key) => AgentLife.rowShown(agentLife(), key)) && agentPicked(keys.filter(Boolean));

  /**
   * @returns {Object[]} the graph nodes the charts draw: those of agents the lifetime and subagent choice show and the
   * shared filter's agent: values pick (agentPicked()), the Operator in the middle always.
   */
  const lifeNodes = () => (state.graph ? state.graph.nodes : []).filter((node) => agentShown(node.id) && (node.kind === "operator" || agentPicked([node.id])));

  /**
   * @returns {string} what changes whenever an area draws its agents differently: the hidden agents and the shared
   * filter's agent: tokens.
   */
  const lifeSig = () => JSON.stringify([[...agentLife().hidden.keys()], pickedQuery()]);

  /**
   * @param {Object} next the new choice, stored in this browser; Show all ends with it.
   */
  function setLife(next) {
    lifeView.choice = AgentLife.valid(next);
    lifeView.all = false;
    lifeView.loud = false;
    keep(LIFE_STORE, lifeView.choice);
    redrawLife();
  }

  function showAllAgents() {
    lifeView.all = true;
    redrawLife();
  }

  /**
   * @param {boolean} on whether the silence cut hides the agents silent beyond the lifetime again.
   */
  function setSilence(on) {
    lifeView.loud = !on;
    lifeView.all = false;
    redrawLife();
  }

  /**
   * @returns {number} 1 while the silence cut hides an agent, else 0: the filters the agent lifetime adds to the
   * filter badge (decision 8).
   */
  const lifeActive = () => (agentLife().silent > 0 ? 1 : 0);

  function redrawLife() {
    render(true);
    drawStream();
    drawQueueJobs();
    drawLog();
    Funnel.paint();
  }

  function redrawPicked() {
    const drawn = pickedQuery();
    if (drawn === pickView.drawn) {
      return;
    }
    pickView.drawn = drawn;
    if (ui.views.agents !== "3d") {
      stage();
    }
    drawStream();
    drawQueueJobs();
    drawLog();
  }

  function pickBoot() {
    pickView.drawn = pickedQuery();
    ViewStore.on(SHARED_FILTER, redrawPicked);
  }

  /**
   * @returns {null} nothing: the hidden agents show only in the filter menu (decision 8), so the areas that still
   * call it draw no line.
   */
  const lifeLine = () => null;

  /**
   * @returns {HTMLElement} the filter menu's silence entry (decision 8): "Silent > 1 d: N hidden" with its toggle,
   * then Show all.
   */
  function silentRow() {
    const toggle = h("input", {type: "checkbox", role: "switch", "data-life-pick": "silent", checked: !lifeView.all && !lifeView.loud, on: {change: (event) => setSilence(event.target.checked)}});
    return h("div", {class: "agent-life-silent", role: "status"},
      h("label", {class: "check"}, toggle, h("span", {class: "task-filter-word"}, AgentLife.silentLabel(agentLife(), lifeSpanName()))),
      h("button", {type: "button", class: "btn small ghost agent-life-all", disabled: lifeView.all, ...named("Show all", "Show all: every agent, subagents too, until you change Active within"), on: {click: showAllAgents}}, "Show all"));
  }

  /**
   * @returns {HTMLElement} the "Active within" row of the filter's Agents section (262): Follow time window naming
   * its span, the chips 24 h to 30 d, a custom span in hours, the Subagents switch and the silence entry.
   */
  function lifeRow() {
    const choice = lifeView.choice;
    const pick = (id, label, pressed, next) => h("button", {type: "button", class: "chip", "data-life-pick": id, "aria-pressed": String(pressed), on: {click: () => setLife(next)}}, label);
    const chips = AgentLife.CHIPS.map(([seconds, label]) => pick(String(seconds), label, !choice.follow && choice.span === seconds, {...choice, follow: false, span: seconds}));
    const custom = !choice.follow && !AgentLife.CHIPS.some(([seconds]) => seconds === choice.span);
    const hours = h("input", {type: "number", min: 1, step: 1, class: "field agent-life-hours", "data-life-pick": "custom", "aria-label": "Custom span in hours", "data-no-history": "a span in hours", value: custom ? String(Math.round(choice.span / 3600)) : "", on: {change: (event) => {
      const value = Number(event.target.value);
      if (Number.isFinite(value) && value > 0) {
        setLife({...choice, follow: false, span: Math.round(value * 3600)});
      }
    }}});
    const sub = h("label", {class: "check agent-life-sub"}, h("input", {type: "checkbox", "data-life-pick": "subagents", checked: choice.subagents, on: {change: (event) => setLife({...choice, subagents: event.target.checked})}}), h("span", {class: "task-filter-word"}, "Subagents"));
    return h("div", {class: "agent-life", role: "group", "aria-label": "Active within"},
      h("span", {class: "agent-life-title"}, "Active within"),
      h("div", {class: "chips"}, pick("follow", `Follow time window (${windowSpanName()})`, choice.follow, {...choice, follow: true}), ...chips),
      h("label", {class: "agent-life-custom", "data-picked": String(custom)}, hours, h("span", {class: "muted"}, "h")),
      sub, silentRow());
  }
