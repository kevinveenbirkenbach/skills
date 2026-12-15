  const PRIORITY_RELOADS = [2000, 5000, 10000];
  const PRIORITY_SETTLE = 1500;
  const priorityCycle = {};

  function reloadPriority() {
    PRIORITY_RELOADS.forEach((ms) => window.setTimeout(() => {
      queueTab.at = 0;
      fetchQueue();
    }, ms));
  }

  /**
   * @returns {Array|null} the priority rules the hub read last; reads them when none were read in QUEUE_REFRESH.
   */
  function priorityRules() {
    if (Date.now() - queueTab.at >= QUEUE_REFRESH) {
      fetchQueue();
    }
    return queueTab.priority;
  }

  /**
   * @param {string[]|null} argv a `queue.py priority set|rm` argv, null for no change.
   * @param {string} label what the passkey prompt and the toast name.
   * @returns {Promise<boolean>} whether the hub handed the change to the runner; the rules then read again.
   */
  async function signPriority(argv, label) {
    if (!argv || !(await signQueue([argv], label))) {
      return false;
    }
    reloadPriority();
    return true;
  }

  /**
   * @returns {string[]} the avatar cycle (305, decision 9): every profile queue.py lists in its order, then normal.
   */
  const priorityModes = () => QueueTab.profileCycle(queueTab.data);

  /**
   * @param {string} mode a profile name or normal.
   * @returns {string} the mode one step further in priorityModes(), Absolute → Flexible → own profiles → Normal →
   * Absolute (305, decisions 4 and 9); a mode the cycle lacks steps to its first.
   */
  const priorityAfter = (mode) => {
    const modes = priorityModes();
    return modes[(modes.indexOf(mode) + 1) % modes.length];
  };

  /**
   * @param {string} mode a profile name or normal.
   * @returns {string} its label: the PRIORITY label of a preset or normal, else the profile's own name.
   */
  const priorityLabel = (mode) => (QueueTab.priorityOf(mode).mode === mode ? QueueTab.priorityOf(mode).label : mode);

  /**
   * @param {string} name an agent's name.
   * @returns {string} the mode the agent shows: the one its cycle waits to sign, the one it signed until queue.py
   * lists it or the last reload passed, else its own rule.
   */
  function agentPriority(name) {
    const listed = QueueTab.agentMode(priorityRules(), name, priorityModes());
    const cycle = priorityCycle[name];
    if (cycle && cycle.until && (listed === cycle.mode || Date.now() >= cycle.until)) {
      delete priorityCycle[name];
      return listed;
    }
    return cycle ? cycle.mode : listed;
  }

  /**
   * @param {string} name an agent's name.
   * @returns {string} the mode the agent moves to: one step further than agentPriority() (305, decision 4). The passkey
   * signs once, PRIORITY_SETTLE ms after the last call, only the final mode against the mode the hub stands at; a
   * final mode equal to it signs nothing, and a call after the signature starts a new cycle. The agent order, its
   * avatar and the face menu all cycle this way.
   */
  function setAgentPriority(name) {
    const held = priorityCycle[name];
    const from = held && !held.until ? held.signed : agentPriority(name);
    const cycle = {mode: priorityAfter(agentPriority(name)), signed: from, timer: 0, until: 0};
    window.clearTimeout(held ? held.timer : 0);
    priorityCycle[name] = cycle;
    cycle.timer = window.setTimeout(async () => {
      cycle.timer = 0;
      const argv = QueueTab.agentArgv([{agent: name, mode: cycle.signed}], name, cycle.mode, priorityModes());
      const done = argv !== null && (await signPriority(argv, `Priority ${name}: ${priorityLabel(cycle.mode)}`));
      if (priorityCycle[name] !== cycle) {
        priorityCycle[name].signed = done ? cycle.mode : priorityCycle[name].signed;
      } else if (done) {
        cycle.until = Date.now() + PRIORITY_RELOADS[PRIORITY_RELOADS.length - 1];
      } else {
        delete priorityCycle[name];
      }
      drawAgentOrder();
    }, PRIORITY_SETTLE);
    drawAgentOrder();
    return cycle.mode;
  }

  /**
   * @param {string} name an agent's name.
   * @param {string} mode the profile or normal the agent dialog's menu picked (353).
   * @returns {Promise<boolean>} whether the passkey signed it at once, a pending avatar cycle dropped; the avatar then
   * shows mode until queue.py lists it or the last reload passed, as after a cycle.
   */
  async function pickAgentPriority(name, mode) {
    const held = priorityCycle[name];
    const from = held && !held.until ? held.signed : agentPriority(name);
    window.clearTimeout(held ? held.timer : 0);
    delete priorityCycle[name];
    const argv = mode === from ? null : QueueTab.agentArgv([{agent: name, mode: from}], name, mode, priorityModes());
    const done = argv !== null && (await signPriority(argv, `Priority ${name}: ${priorityLabel(mode)}`));
    if (done) {
      priorityCycle[name] = {mode, signed: mode, timer: 0, until: Date.now() + PRIORITY_RELOADS[PRIORITY_RELOADS.length - 1]};
    }
    drawAgentOrder();
    return done;
  }

  /**
   * @param {string} name an agent's name.
   * @returns {HTMLElement} the agent's avatar component (ringedFace()) in the agent order (305, decision 4), ringed with
   * principalRings(), its rank badge in its own column beside the face (312, decision 4); a click moves it one step
   * through the cycle (setAgentPriority()), the tooltip names the agent, the rings, the sandbox probe result its agent
   * reports (283) and the next mode.
   */
  function prioritySwitch(name) {
    const mode = agentPriority(name);
    const rings = principalRings(name);
    const tip = `${name} · ${AvatarRings.of(rings).tip} · click: ${priorityLabel(priorityAfter(mode))}, signed 1.5 s after the last click`;
    return h("button", {type: "button", class: "agent-face priority-face", "data-priority-agent": name, "data-priority": mode, "data-focus": `face:${name}`, "aria-label": tip, "data-tip": tip,
      on: {click: (event) => {
        event.stopPropagation();
        setAgentPriority(name);
      }}}, ringedFace(name, false, {rings, named: false, badge: AvatarBadge.CONTEXTS.column}));
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {HTMLElement|null} the 🔒 or 🔀 badge of its priority with the deciding rule as tooltip (285), null for a
   * normal job.
   */
  function priorityBadge(job) {
    const mark = QueueTab.priorityBadge(job);
    return mark ? h("span", {class: "queue-priority", "data-priority": mark.mode, role: "img", ...named(mark.title)}, mark.text) : null;
  }

  /**
   * @param {string} name agent, kind or subkind.
   * @param {string[]} values the picker's choices.
   * @returns {HTMLElement} the picker of the new rule's scope, "any" for none, holding queueTab.draft.
   */
  function priorityPicker(name, values) {
    return h("label", {class: "queue-setting"}, h("span", {class: "muted"}, name[0].toUpperCase() + name.slice(1)),
      h("select", {class: "field", "data-priority-pick": name, "aria-label": `Rule ${name}`, on: {change: (event) => {
        queueTab.draft[name] = event.target.value;
      }}}, h("option", {value: "", selected: !queueTab.draft[name]}, "any"), values.map((value) => h("option", {value, selected: queueTab.draft[name] === value}, revealed(value)))));
  }

  /**
   * @param {Object} rule a rule of QueueTab.priorityRules().
   * @returns {HTMLElement} its row: the scopes, the mode switch, which signs `priority set` with the rule's scopes, and
   * a remove button, which signs `priority rm`.
   */
  function priorityRuleRow(rule) {
    const scope = {agent: rule.agent, kind: rule.kind, subkind: rule.subkind};
    return h("li", {class: "queue-priority-rule", "data-rule-scope": rule.label, "data-mode": rule.mode},
      h("strong", {}, revealed(rule.label)),
      h("div", {class: "segmented priority-switch", role: "group", ...named(`Mode of ${rule.label}`)}, QueueTab.PRIORITY.map((spec) => h("button", {type: "button", "data-mode": spec.mode, "aria-pressed": String(rule.mode === spec.mode),
        ...named(`${spec.label}: ${rule.label}`, spec.hint), on: {click: () => spec.mode !== rule.mode && signPriority(QueueTab.priorityArgv(scope, spec.mode), `Priority ${rule.label}: ${spec.label}`)}}, icon(spec.icon), h("span", {class: "priority-word"}, spec.label)))),
      h("button", {type: "button", class: "btn small ghost icon-only", "data-rule-remove": rule.label, ...named(`Remove ${rule.label}`, "Remove: its jobs fall back to the next matching rule or normal"),
        on: {click: () => signPriority(QueueTab.priorityRmArgv(scope), `Remove priority ${rule.label}`)}}, icon("bi-trash")));
  }

  /**
   * @returns {HTMLElement} Tasks › Queue › Controls › Priority (285, decision 7; 316): every rule with its scopes, mode
   * switch and remove, then agent, kind and subkind pickers with a mode switch that add one rule; kind and subkind rules
   * are set only here, an agent's own rule also in the agent order and the face menu.
   */
  function prioritySection() {
    const rules = QueueTab.priorityRules(queueTab.priority);
    const pickers = QueueTab.priorityPickers(queueTab.data, state.agent_order, queueTab.priority);
    const add = async () => {
      if (await signPriority(QueueTab.priorityArgv(queueTab.draft, queueTab.draft.mode), "Add priority rule")) {
        queueTab.draft = {agent: "", kind: "", subkind: "", mode: queueTab.draft.mode};
        drawQueue();
      }
    };
    const modes = h("div", {class: "segmented priority-switch", role: "group", ...named("Mode of the new rule")}, QueueTab.PRIORITY.map((spec) => h("button", {type: "button", "data-mode": spec.mode,
      "aria-pressed": String(queueTab.draft.mode === spec.mode), ...named(spec.label, spec.hint), on: {click: () => {
        queueTab.draft.mode = spec.mode;
        drawQueue();
      }}}, icon(spec.icon), h("span", {class: "priority-word"}, spec.label))));
    return h("section", {class: "queue-group", "data-group": "priority", "aria-label": "Priority"}, h("h3", {}, "Priority"),
      h("p", {class: "muted"}, "Absolute: every other job but a light one waits behind its jobs. Flexible: its jobs lead and reserve their share; the others backfill inside the band. A job's own Start now beats every rule; among rules the most specific decides."),
      queueTab.priority === null ? h("p", {class: "muted"}, "The installed queue.py has not listed its priority rules.") : rules.length ? h("ul", {class: "mini queue-priority-rules", "aria-label": "Priority rules"}, rules.map(priorityRuleRow)) : h("p", {class: "muted"}, "No priority rule"),
      h("div", {class: "queue-settings queue-priority-add", role: "group", "aria-label": "New priority rule"}, priorityPicker("agent", pickers.agents), priorityPicker("kind", pickers.kinds), priorityPicker("subkind", pickers.subkinds), modes,
        h("button", {type: "button", class: "btn small primary", "data-priority-add": "", ...named("Add rule", "Add rule: one passkey signs queue.py priority set with the picked scopes and mode"), on: {click: add}}, icon("bi-plus-lg"), "Add rule")));
  }
