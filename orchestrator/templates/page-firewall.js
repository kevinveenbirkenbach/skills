  const FIREWALL_LISTS = {"permissions.allow": "Allow", "permissions.ask": "Ask", "permissions.deny": "Deny", "sandbox.filesystem.allowWrite": "Sandbox: write", "sandbox.filesystem.denyRead": "Sandbox: no read", "sandbox.network.allowedDomains": "Sandbox: domain"};
  const LIST_TONES = {allow: "ok", ask: "warn", deny: "bad"};
  const ROW_FILTERS = [["allow", "Allow", "bi-check-circle"], ["ask", "Ask", "bi-question-circle"], ["deny", "Deny", "bi-slash-circle"], ["sandbox", "Sandbox", "bi-box-seam"]];
  const ACTION_ORDER = ["deny", "ask", "allow", "sandbox"];
  const ENTRY_HINTS = {
    allow: "Claude Code runs a matching call without asking, so it never reaches the ask ledger.",
    ask: "Claude Code asks before a matching call; the ask reaches the Orchestrator.",
    deny: "Claude Code refuses a matching call, so it never reaches the ask ledger.",
    sandbox: "Bounds what a sandboxed command may write, read or reach.",
  };
  const SETTINGS_RESULTS = {done: ["written", "ok"], refused: ["refused", "bad"], failed: ["failed", "bad"]};
  const EVERY_AGENT = "*";
  const TARGET_GONE = "gone";
  const TARGET_PICK = "";
  const SESSION_KEY = /^(?!-)[A-Za-z0-9_-]{1,128}$/;
  const CONTROL_TABS = Nav.subViews("rules").map(({id, label, icon: glyph}) => [id, label, glyph]);
  const CONTROL_LEAVES = Nav.leaves("rules");
  const CAPABILITY_WORDS = {deniedMcpServers: ["Unblock server", "Block server"], enabledPlugins: ["Enable plugin", "Disable plugin"], switches: ["Turn on", "Turn off"]};
  const TOOL_HINTS = {
    deniedMcpServers: "Off blocks the server before it loads, in every session and project.",
    enabledPlugins: "Off disables the plugin with its skills, hooks and servers.",
    switches: "Built-in features of Claude Code.",
  };
  const SWITCH_TITLES = {enableArtifact: "Artifacts"};
  const OTHER_OP = {add: "remove", remove: "add"};
  const firewall = {data: null, busy: false, staged: {}, dom: null, targets: new Set(), picks: {}, shown: new Set(ROW_FILTERS.map(([id]) => id)), open: new Set(), tab: CONTROL_LEAVES[0], missing: false};

  const knownAgents = () => Object.keys(people()).filter((key) => key !== HUMAN && SESSION_KEY.test(key)).sort();
  const firewallGroups = () => (firewall.data ? firewall.data.groups : []);
  const settingsFile = (path) => (firewall.data ? firewall.data.files.find((file) => file.path === path) : null);
  const everyAgent = (agents) => !agents || (agents.length === 1 && agents[0] === EVERY_AGENT);
  const groupOf = (agents) => firewallGroups().find((entry) => entry.members.join(",") === [...agents].sort().join(","));
  const firewallPickOf = (key) => (Object.hasOwn(firewall.picks, key) ? firewall.picks[key] : TARGET_PICK);

  function targetLabel(agents) {
    if (everyAgent(agents)) {
      return "all agents";
    }
    const group = groupOf(agents);
    return revealed(group ? `group ${group.name}` : agents.map(labelOf).join(", "));
  }

  const signedMembers = (agents) => agents.map((key) => `${labelOf(key)} (${key})`).join(", ");

  /**
   * @param {string[]} agents the session ids a payload is signed for.
   * @returns {string} the scope the passkey prompt names with every session id the signature covers: for all agents, for group X: A (s1), B (s2), for agent A (s1) or for agents A (s1), B (s2).
   */
  function scopeLabel(agents) {
    if (everyAgent(agents)) {
      return "for all agents";
    }
    const group = groupOf(agents);
    return group ? `for group ${group.name}: ${signedMembers(agents)}` : `for ${agents.length === 1 ? "agent" : "agents"} ${signedMembers(agents)}`;
  }

  /**
   * @param {Object} rule a rule as signed: kinds, tool, pattern, scope, expires in epoch seconds and agents.
   * @returns {string[]} the lines the passkey prompt shows for it: what it grants, in which directory, until when and for which sessions.
   */
  function ruleLines(rule) {
    const end = new Date(rule.expires * 1000).toISOString().slice(0, 16).replace("T", " ");
    const days = (Math.max(rule.expires - nowSeconds(), 0) / DAY).toFixed(1);
    return [`${rule.kinds.join(", ")}${rule.tool ? ` ${rule.tool}` : ""}: ${rule.pattern}`, `in ${rule.scope}`, `until ${end} UTC, in ${days} days`, scopeLabel(Object.hasOwn(rule, "agents") ? rule.agents : [EVERY_AGENT])];
  }

  /**
   * @param {Object} item a radio message item the passkey signs.
   * @returns {string[]} its whole text, which the operator reads before the passkey signs it, and its voice note.
   */
  const messageLines = (item) => [`Text: ${item.text}`, ...(item.voice ? [`with voice note ${item.voice}`] : [])];

  /**
   * @param {string} label what the operator signs.
   * @param {Object} prepared the hub's offer: payload, the signed rule itself or an approval, and enables, the signed rule an approval turns on.
   * @param {Object[]} items the items the page computed and the passkey signs.
   * @returns {string} the passkey prompt's text, with every line of ruleLines() for the rule that takes effect, the whole text of every message signed (messageLines()) and the task, whole command, directory and stated disk of every operator row signed (383), each line through revealed().
   */
  function promptText(label, prepared, items) {
    const rule = prepared.payload && prepared.payload.kind === "rule" ? prepared.payload : prepared.enables;
    const signed = [...items.filter((item) => item.kind === "message").flatMap(messageLines), ...items.filter((item) => item.kind === "operator").flatMap((item) => [`Runs ${item.id}: ${item.command}`, `In: ${item.directory}`, ...(item.need ? [`Disk: ${item.need}`] : [])])];
    return [label, ...(rule ? ruleLines(rule) : []), ...signed].map(revealed).join("\n");
  }

  const targetPill = (agents) => h("span", {class: "pill", "data-tone": "neutral", "data-agents": JSON.stringify(agents === undefined ? [EVERY_AGENT] : agents), title: "Applies to"}, targetLabel(agents));

  function targetOptions(keyed) {
    return [
      ...(keyed ? [h("option", {value: TARGET_PICK, disabled: true}, "Pick a target")] : []),
      h("option", {value: "all"}, "All agents"),
      ...knownAgents().map((key) => h("option", {value: `agent:${key}`}, revealed(`Agent ${labelOf(key)}`))),
      ...firewallGroups().map((group) => h("option", {value: `group:${group.id}`}, revealed(`Group ${group.name}`))),
    ];
  }

  function fillTargets(select) {
    const keyed = "targetKey" in select.dataset;
    const value = keyed ? firewallPickOf(select.dataset.targetKey) : select.value;
    select.replaceChildren(...targetOptions(keyed));
    const gone = value !== TARGET_PICK && ![...select.options].some((option) => option.value === value);
    if (gone) {
      select.append(h("option", {value: TARGET_GONE, disabled: true}, "Target gone: pick again"));
      select.value = TARGET_GONE;
    } else if (value !== TARGET_PICK || keyed) {
      select.value = value;
    }
    const waiting = keyed && value === TARGET_PICK;
    select.setCustomValidity(gone ? "The chosen group or agent is gone: pick the target again" : waiting ? "Pick a target first" : "");
    const scope = select.form || select.parentElement;
    for (const button of scope ? scope.querySelectorAll("[data-sign]") : []) {
      button.disabled = (gone || waiting) && !select.disabled;
    }
  }

  /**
   * @param {string} label the select's accessible name.
   * @param {string|null} key the rule set whose pick the page keeps across redraws, with no default until the operator picks; null for a select that starts on all agents.
   * @returns {HTMLSelectElement} the target select.
   */
  function targetSelect(label, key) {
    const select = h("select", {class: "field", "aria-label": label, "data-target-key": key});
    fillTargets(select);
    select.addEventListener("change", () => {
      if (key !== null) {
        firewall.picks[key] = select.value;
      }
      fillTargets(select);
    });
    firewall.targets.add(select);
    return select;
  }

  /**
   * @param {string} value the target select's value: all, agent:<session>, group:<id> or gone.
   * @returns {string[]|null} the sorted session ids the rule is signed for, ["*"] only for all, null for a gone or unknown target.
   */
  function agentsOf(value) {
    if (value.startsWith("agent:")) {
      return [value.slice("agent:".length)];
    }
    if (value.startsWith("group:")) {
      const group = firewallGroups().find((entry) => entry.id === value.slice("group:".length));
      return group ? group.members : null;
    }
    return value === "all" ? [EVERY_AGENT] : null;
  }

  /**
   * @param {string} kind the rule kind; a review rule always applies to every agent.
   * @param {string} value the target select's value.
   * @returns {string[]|null} the agents to sign; null for a group that is gone, which the hub refuses.
   */
  const ruleAgents = (kind, value) => (kind === "review" ? [EVERY_AGENT] : agentsOf(value));

  async function fetchFirewall() {
    if (firewall.busy) {
      return;
    }
    firewall.busy = true;
    try {
      const response = await fetch("/api/firewall", {cache: "no-store"});
      if (response.ok) {
        firewall.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    firewall.busy = false;
    drawFirewall();
  }

  function drawFirewall() {
    const dom = firewall.dom;
    if (!dom || !dom.bar.isConnected) {
      return;
    }
    for (const select of [...firewall.targets]) {
      if (select.isConnected) {
        fillTargets(select);
      } else {
        firewall.targets.delete(select);
      }
    }
    for (const node of document.querySelectorAll("#main [data-agents]")) {
      node.textContent = targetLabel(JSON.parse(node.dataset.agents));
    }
    const cards = {groups: groupsCard, sets: setsCard, patterns: patternsCard, settings: settingsCard, tools: toolsCard};
    for (const [part, card] of Object.entries(cards)) {
      if (dom[part].isConnected) {
        dom[part].replaceChildren(card());
      }
    }
    const count = Object.values(firewall.staged).reduce((sum, changes) => sum + changes.length, 0);
    dom.bar.hidden = !count;
    dom.bar.replaceChildren(...(count ? applyBar(count) : []));
  }

  function firewallSections() {
    firewall.dom = {tools: h("div", {}), groups: h("div", {}), sets: h("div", {}), patterns: h("div", {}), settings: h("div", {}), bar: h("div", {class: "apply-bar", role: "region", "aria-label": "Apply changes", hidden: true})};
    window.setTimeout(() => {
      drawFirewall();
      fetchFirewall();
    }, 0);
    return firewall.dom;
  }

  const controlsDom = {leaves: {}, body: null};

  /**
   * @param {string} leaf a leaf path of CONTROL_LEAVES.
   * @returns {string} its names from the first level down, joined by ›, such as Rules › GitHub skip rules.
   */
  const leafLabel = (leaf) => Nav.trail("rules", leaf).map(({current, entries}) => entries.find((entry) => entry.id === current).label).join(" › ");

  /**
   * @param {string} leaf a leaf path of CONTROL_LEAVES.
   * @returns {HTMLElement} the leaf page, built now by its builder in controlsDom.leaves; no other leaf is built, and
   * only the lists this leaf pages are drawn anew on a resize.
   */
  function controlsLeaf(leaf) {
    leafPaging.redraws.clear();
    return h("div", {class: "stack controls-leaf", role: "region", id: `controls-${leaf.split("/").join("-")}`, "aria-label": leafLabel(leaf), "data-leaf": leaf}, controlsDom.leaves[leaf]());
  }

  /**
   * @param {string} leaf a leaf path of CONTROL_LEAVES.
   * Swaps the shown leaf page for this one and draws its firewall parts.
   */
  function controlsShow(leaf) {
    firewall.tab = leaf;
    controlsDom.body.replaceChildren(controlsLeaf(leaf));
    drawFirewall();
  }

  /**
   * @param {string} view a Controls sub-view path: a first level id such as schedules or rules, or a deeper one such as
   * rules/skips; an entry with children stands for its first leaf.
   * @returns {boolean} whether the Controls page shows, so it switched to that leaf in place and the hash names it
   * (253); false leaves the switch to the route.
   */
  function controlsPick(view) {
    const leaf = Nav.leafOf("rules", view);
    if (!leaf || !controlsDom.body || !controlsDom.body.isConnected) {
      return false;
    }
    window.history.replaceState(null, "", Nav.hashOf("rules", leaf));
    controlsShow(leaf);
    return true;
  }

  /**
   * @param {Object} leaves per leaf path of CONTROL_LEAVES a function that builds the nodes it shows.
   * @param {HTMLElement} bar the Apply bar every leaf shares.
   * @returns {HTMLElement} the Controls screen: its title in the bottom bar, the page of the chosen leaf alone, built
   * lazily, and the bar; the rows of the Controls tab switch the leaves (253).
   */
  function controlsPage(leaves, bar) {
    const asked = Nav.leafOf("rules", ui.views.rules);
    if (asked) {
      firewall.tab = asked;
      ui.views.rules = null;
    }
    controlsDom.leaves = leaves;
    controlsDom.body = h("div", {class: "stack controls-body"}, controlsLeaf(firewall.tab));
    return h("div", {class: "stack fw-controls"}, PageBar.tools("rules", boxHead("Controls", "controls-head", h("h2", {class: "box-title"}, "Controls"))), controlsDom.body, bar);
  }

  /**
   * @returns {HTMLElement} the Overview tab of Controls (requirement 189): one tile per other tab with its icon, name
   * and status line; a tile opens its tab.
   */
  function controlsOverview() {
    const schedules = state.schedules && state.schedules.host ? scheduleRows() : undefined;
    const lines = ControlsOverview.summaries({rules: state.rules, schedules, diffs: settings.diffs});
    return h("div", {class: "controls-overview"}, CONTROL_TABS.filter(([id]) => id !== "overview").map(([id, label, glyph]) => h("button", {
      type: "button", class: "controls-tile card", "data-tile": id, ...named(`Open ${label}`, ControlsOverview.HINTS[id]),
      on: {click: () => controlsPick(id)},
    }, icon(glyph), h("strong", {}, label), h("span", {class: "muted controls-line"}, lines[id]))));
  }

  /**
   * @param {number} move -1 for the leaf before the open one, 1 for the one after, in CONTROL_LEAVES order; past an end
   * the other end.
   * @returns {boolean} whether the Controls page shows, so it switched to that leaf.
   */
  function controlsStep(move) {
    const at = CONTROL_LEAVES.indexOf(firewall.tab);
    return controlsPick(CONTROL_LEAVES[(at + move + CONTROL_LEAVES.length) % CONTROL_LEAVES.length]);
  }

  async function firewallPost(path, payload, label) {
    const result = await sendJson(path, payload);
    toast(result.ok ? label : `${label}: not possible`, result.ok ? [] : fail(result), result.ok);
    await fetchFirewall();
    return result.ok;
  }

  /**
   * @param {string} label the field's name, shown above the chips.
   * @param {Array} items [value, text, leading node or null] per chip.
   * @param {HTMLElement|null} empty what the field shows when items is empty.
   * @returns {Object} {node, chosen}: the field and a reader of the checked values.
   */
  function checkChips(label, items, empty) {
    const boxes = items.map(([value, text, lead]) => ({value, box: h("input", {type: "checkbox", value, "aria-label": `${label}: ${text}`, "data-tip": `${label}: ${text}`}), text, lead}));
    const node = h("div", {class: "fw-chips-field"}, h("span", {class: "fw-chips-label"}, label), items.length
      ? h("div", {class: "chips check-chips", role: "group", "aria-label": label}, boxes.map(({box, text, lead}) => h("label", {class: "chip check-chip"}, box, lead, h("span", {}, text))))
      : empty);
    return {node, chosen: () => boxes.filter(({box}) => box.checked).map(({value}) => value)};
  }

  function groupsCard() {
    const name = h("input", {class: "field", type: "text", placeholder: "builders", "aria-label": "Group name", "data-history": "firewall-group"});
    const members = checkChips("Members", knownAgents().map((key) => [key, labelOf(key), ringedFace(key, false, {named: false, px: AvatarBadge.CHIP})]), h("p", {class: "muted"}, "No agent known yet: agents appear once they post or claim work."));
    const form = h("form", {class: "fw-form", "aria-label": "New agent group"}, h("label", {}, "Name", name), members.node,
      h("button", {type: "submit", class: "btn soft", ...named("Add group", "Add group: name the chosen agents as one rule target")}, icon("bi-people"), "Add group"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      await firewallPost("/api/firewall/groups", {name: name.value.trim(), members: members.chosen().sort()}, "Group added");
    });
    const rows = pagedRows("groups", firewallGroups().map((group) => h("div", {class: "rule-row", "data-group": group.name}, h("strong", {}, revealed(group.name)), h("span", {class: "muted"}, revealed(group.members.map(labelOf).join(", "))), h("span", {class: "spacer"}),
      iconBtn("bi-trash3", "Delete group", "btn small danger", () => firewallPost(`/api/firewall/groups/${encodeURIComponent(group.id)}/delete`, {}, "Group deleted"), revealed(`Delete group ${group.name}: rules signed for it keep their agents`)))), drawFirewall);
    return h("section", {class: "card stack-tight", "aria-label": "Agent groups"}, h("h3", {}, "Agent groups"),
      h("p", {class: "muted"}, "A rule applies to one agent, a group or all agents. A group's members are signed into each rule when you sign it."),
      rows.shown.length ? h("div", {class: "mini"}, rows.shown) : h("p", {class: "muted"}, "No group yet."), rows.pager, form);
  }

  function setsCard() {
    const name = h("input", {class: "field", type: "text", placeholder: "ci", "aria-label": "Set name", "data-history": "firewall-set"});
    const days = h("input", {class: "field", type: "number", min: 1, max: 366, value: 7, "aria-label": "Days"});
    const chosen = checkChips("Rules", state.rules.map((rule) => [rule.id, revealed(`${rule.kind} ${rule.tool} ${rule.pattern}`.replace("  ", " ")), null]),
      h("p", {class: "muted"}, "No rule yet: create one under Rules with New rule, then pick it here."));
    const form = h("form", {class: "fw-form", "aria-label": "New rule set"}, h("label", {}, "Name", name), h("label", {}, "Days", days), chosen.node,
      h("button", {type: "submit", class: "btn soft", ...named("Save set", "Save set: keep the chosen rules as one named rule set")}, icon("bi-collection"), "Save set"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      await firewallPost("/api/firewall/sets", {name: name.value.trim(), days: Number(days.value), rules: chosen.chosen()}, "Rule set saved");
    });
    const sets = firewall.data ? firewall.data.sets : [];
    const rows = pagedRows("sets", sets, drawFirewall);
    return h("section", {class: "card stack-tight", "aria-label": "Rule sets"}, h("h3", {}, "Rule sets"),
      h("p", {class: "muted"}, "Take a set over as a whole for one agent, a group or all agents: each of its rules is signed with your passkey for that target."),
      rows.shown.length ? h("div", {class: "mini"}, rows.shown.map(setRow)) : h("p", {class: "muted"}, "No rule set yet."), rows.pager, form);
  }

  /**
   * @param {Object} rule a rule of a rule set as the hub lists it.
   * @returns {Object} the fields its row shows and a take-over signs: kind, tool, pattern and scope
   * (firewall.py SET_KEYS), nothing else the hub may have added.
   */
  const setRule = (rule) => ({kind: rule.kind, tool: rule.tool, pattern: rule.pattern, scope: rule.scope});

  function setRow(set) {
    const shown = set.rules.map(setRule);
    const target = targetSelect(`Take over ${set.name} for`, set.id);
    const take = h("button", {type: "button", class: "btn small soft", "data-sign": "", ...named("Take over", `Take over: sign the ${shown.length} rules of ${set.name} for the chosen agents`)}, icon("bi-box-arrow-in-down"), "Take over");
    take.addEventListener("click", async () => {
      take.disabled = true;
      await takeOver({name: set.name, days: set.days, rules: shown}, agentsOf(target.value));
      fillTargets(target);
    });
    const rules = h("ul", {class: "mini set-rules"}, shown.map((rule) => h("li", {class: "set-rule"}, revealed(`${rule.kind}${rule.tool ? ` ${rule.tool}` : ""}: ${rule.pattern} in ${rule.scope}`))));
    const row = h("div", {class: "rule-row", "data-set": set.name}, h("strong", {}, revealed(set.name)), h("span", {class: "muted"}, `${shown.length} rules, ${set.days} days`), h("span", {class: "spacer"}), target, take,
      iconBtn("bi-trash3", "Delete set", "btn small danger", () => firewallPost(`/api/firewall/sets/${encodeURIComponent(set.id)}/delete`, {}, "Rule set deleted"), revealed(`Delete set ${set.name}: its signed rules stay`)), rules);
    fillTargets(target);
    return row;
  }

  /**
   * @param {Object} set the rule set to take over as its row shows it: name, days and the setRule() of each rule.
   * @param {string[]|null} agents the target from agentsOf().
   */
  async function takeOver(set, agents) {
    if (!agents) {
      toast(`${set.name}: not taken over`, ["No target picked, or the picked group or agent is gone"], false);
      return;
    }
    const expires = Math.floor(nowSeconds()) + set.days * DAY;
    let created = 0;
    for (const rule of set.rules) {
      const fields = {...setRule(rule), expires, agents: rule.kind === "review" ? [EVERY_AGENT] : agents};
      const signed = await signedRule("/api/rules/sign", fields, `Rule set ${set.name}`, fields, () => true);
      const result = signed ? await sendJson("/api/rules", {...signed, enabled: true}) : null;
      created += signed && result.ok ? 1 : 0;
    }
    toast(`${set.name}: ${created} of ${set.rules.length} rules signed for ${targetLabel(agents)}`, [], created === set.rules.length);
    await load();
  }

  function patternsCard() {
    const patterns = pagedRows("patterns", firewall.data ? firewall.data.patterns : [], drawFirewall);
    return h("section", {class: "card stack-tight", "aria-label": "Never granted"}, h("h3", {}, "Never granted by a rule"),
      h("p", {class: "muted"}, "An ask rule never grants a command that matches one of these patterns; Claude Code asks instead."),
      h("ul", {class: "mini fw-patterns"}, patterns.shown.map((pattern) => h("li", {}, h("div", {class: "row"}, pill(pattern.label, "bad"), h("code", {}, pattern.pattern))))), patterns.pager);
  }

  function stageChange(path, change) {
    const changes = (firewall.staged[path] || []).filter((entry) => !(entry.list === change.list && entry.entry === change.entry));
    firewall.staged[path] = [...changes, change];
    drawFirewall();
  }

  function unstageChange(path, change) {
    firewall.staged[path] = (firewall.staged[path] || []).filter((entry) => entry !== change);
    if (!firewall.staged[path].length) {
      delete firewall.staged[path];
    }
    drawFirewall();
  }

  /**
   * @param {Object} file a settings file as /api/firewall lists it.
   * @returns {Object[]} one row per permissions entry and sandbox value: filter, action, tone, tool, pattern, list, entry (null for a sandbox value no list holds), hits and never.
   */
  function fileRows(file) {
    const permissions = file.groups.flatMap((group) => group.entries.map((entry) => ({filter: entry.list, action: FIREWALL_LISTS[`permissions.${entry.list}`], tone: LIST_TONES[entry.list], tool: group.tool, pattern: entry.spec, list: `permissions.${entry.list}`, entry: entry.entry, hits: entry.hits, never: entry.never})));
    const sandbox = file.sandbox.flatMap((entry) => {
      const base = {filter: "sandbox", action: FIREWALL_LISTS[entry.key] || "Sandbox", tone: "info", tool: entry.key.replace(/^sandbox\./, ""), list: entry.key, hits: null, never: ""};
      return entry.values ? entry.values.map((value) => ({...base, pattern: value, entry: value})) : [{...base, pattern: JSON.stringify(entry.value), entry: null}];
    });
    return [...permissions, ...sandbox];
  }

  const fileStatus = (file) => (file.error ? pill(file.error, "bad") : file.exists ? pill(`sha256 ${file.sha256.slice(0, 12)}`, "neutral") : pill("missing: a change creates it", "warn"));
  const byAction = (one, two) => ACTION_ORDER.indexOf(one.filter) - ACTION_ORDER.indexOf(two.filter);

  function sourceGroups() {
    return SettingsFiles.listed(firewall.data.files, firewall.missing).shown.map((file) => ({id: file.path, label: file.path, status: fileStatus(file), rows: fileRows(file)}));
  }

  function hitsCell(row) {
    if (row.never) {
      return h("span", {class: "muted", title: `The matcher never grants a command that ${row.never}`}, `never granted: ${row.never}`);
    }
    if (row.hits === null) {
      return h("span", {class: "muted", title: "Only asks reach the ledger the hits come from"}, "not seen");
    }
    return row.hits ? h("strong", {}, String(row.hits)) : ["0 ", h("span", {class: "pill", "data-tone": "warn", title: "No ask of the counted days matched this entry"}, "unused")];
  }

  const actionCell = (row) => h("span", {class: "pill", "data-tone": row.tone, title: ENTRY_HINTS[row.filter]}, row.action);

  function changeCell(group, row) {
    const editable = row.entry !== null && Object.hasOwn(FIREWALL_LISTS, row.list);
    return editable ? iconBtn("bi-dash-circle", "Remove", "btn small ghost", () => stageChange(group.id, {list: row.list, op: "remove", entry: row.entry}), `Remove: stage the removal of ${revealed(row.entry)} from ${row.list}`) : null;
  }

  /**
   * @param {Object} group the settings file the row belongs to: id and label, its path.
   * @param {Object} row a row of fileRows().
   * @returns {HTMLTableRowElement} the row: action, tool, pattern, scope, source, hits and its change button.
   */
  function ruleRow(group, row) {
    return h("tr", {"data-filter": row.filter, "data-list": row.list, "data-entry": row.entry, "data-unused": row.hits === 0},
      h("td", {}, actionCell(row)), h("td", {}, row.tool ? h("code", {}, revealed(row.tool)) : "–"), h("td", {class: "fw-pattern"}, commandChip(row.pattern)),
      h("td", {}, h("span", {class: "muted"}, "file")), h("td", {}, h("code", {class: "fw-path"}, revealed(group.label))),
      h("td", {class: "fw-hits"}, hitsCell(row)), h("td", {class: "fw-change"}, changeCell(group, row)));
  }

  function sourceBody(group) {
    const rows = group.rows.filter((row) => firewall.shown.has(row.filter)).sort(byAction);
    const open = firewall.open.has(group.id);
    const unused = rows.filter((row) => row.hits === 0).length;
    const fold = h("button", {type: "button", class: "fw-fold", "aria-expanded": String(open), on: {click: () => {
      if (open) {
        firewall.open.delete(group.id);
      } else {
        firewall.open.add(group.id);
      }
      drawFirewall();
    }}}, icon(open ? "bi-chevron-down" : "bi-chevron-right"), h("code", {class: "fw-path"}, revealed(group.label)), counter(rows.length), unused ? pill(`${unused} unused`, "warn") : null);
    const paged = pagedRows(`source:${group.id}`, open ? rows : [], drawFirewall);
    return h("tbody", {"data-source": group.id}, h("tr", {class: "fw-source"}, h("th", {colspan: 7, scope: "rowgroup"}, h("div", {class: "row"}, fold, group.status))), paged.shown.map((row) => ruleRow(group, row)),
      paged.pager ? h("tr", {class: "fw-pager-row"}, h("td", {colspan: 7}, paged.pager)) : null);
  }

  function filterChips() {
    return h("div", {class: "chips", role: "group", "aria-label": "Show rules"}, ROW_FILTERS.map(([id, label, glyph]) => h("button", {type: "button", class: "chip", "data-filter": id, "aria-pressed": String(firewall.shown.has(id)), "aria-label": label, "data-tip": `${label}: show or hide these rules`, on: {click: () => {
      if (firewall.shown.has(id)) {
        firewall.shown.delete(id);
      } else {
        firewall.shown.add(id);
      }
      drawFirewall();
    }}}, icon(glyph))));
  }

  function ruleTable() {
    const groups = sourceGroups().filter((group) => !group.rows.length || group.rows.some((row) => firewall.shown.has(row.filter)));
    if (!groups.length) {
      return h("p", {class: "muted"}, "No rule matches the chosen chips.");
    }
    const pageName = (page) => (page.length > 1 ? `${page[0].label} … ${page[page.length - 1].label}` : page[0].label);
    const sources = pagedRows("sources", groups, drawFirewall, {fixed: Nav.pageSize(window.innerHeight), label: pageName});
    const head = h("thead", {}, h("tr", {}, ["Action", "Tool", "Pattern", "Scope", "Source", `Hits (${firewall.data.days} days)`].map((label) => h("th", {scope: "col"}, label)), h("th", {scope: "col", "aria-label": "Change"})));
    return h("div", {class: "fw-table-wrap"}, h("table", {class: "fw-table", "aria-label": "Firewall rules"}, head, sources.shown.map(sourceBody)), sources.pager);
  }

  function addForm(files) {
    const file = h("select", {class: "field", "aria-label": "Settings file"}, files.map((entry) => h("option", {value: entry.path}, entry.path)));
    const list = h("select", {class: "field", "aria-label": "List"}, Object.entries(FIREWALL_LISTS).map(([value, label]) => h("option", {value}, `${label} (${value})`)));
    const entry = h("input", {class: "field", type: "text", placeholder: "Bash(make test:*)", "aria-label": "Entry", "data-history": "firewall-entry"});
    const form = h("form", {class: "fw-form", "aria-label": "Stage a settings change"}, h("label", {}, "File", file), h("label", {}, "List", list), h("label", {}, "Entry", entry),
      h("button", {type: "submit", class: "btn soft", ...named("Stage", "Stage: add the entry to the list; nothing is written before you sign")}, icon("bi-plus-lg"), "Stage"));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (entry.value.trim()) {
        stageChange(file.value, {list: list.value, op: "add", entry: entry.value.trim()});
      }
    });
    return form;
  }

  const settingsItems = () => Object.entries(firewall.staged).filter(([file]) => settingsFile(file)).map(([file, changes]) => ({kind: "settings", file, base: settingsFile(file).sha256, changes}));

  const turnsOn = (change) => (change.list === "deniedMcpServers") !== (change.op === "add");
  const stagedOf = (path, list, entry) => (firewall.staged[path] || []).find((change) => change.list === list && change.entry === entry);

  /**
   * @param {Object} change a staged change.
   * @returns {Array} its pill and text: on or off with Block server x, Enable plugin y or Turn off Artifacts for a tool, add or remove with list: entry otherwise.
   */
  function stagedWords(change) {
    const words = CAPABILITY_WORDS[change.list];
    if (!words) {
      return [pill(change.op, change.op === "add" ? "ok" : "bad"), `${change.list}: ${change.entry}`];
    }
    const on = turnsOn(change);
    return [pill(on ? "on" : "off", on ? "ok" : "bad"), `${words[on ? 0 : 1]} ${SWITCH_TITLES[change.entry] || change.entry}`];
  }

  function stagedList() {
    return h("ul", {class: "mini", "aria-label": "Staged changes"}, Object.entries(firewall.staged).flatMap(([path, changes]) => changes.map((change) => {
      const [state, words] = stagedWords(change);
      return h("li", {"data-staged": `${change.op} ${change.entry}`}, h("div", {class: "row"}, state, h("code", {}, revealed(words)), h("span", {class: "muted fw-path"}, revealed(path)), settingsFile(path) ? null : pill("file gone: not applied", "bad"), h("span", {class: "spacer"}),
        iconBtn("bi-x-circle", "Unstage", "btn small ghost", () => unstageChange(path, change), "Unstage: drop this change")));
    })));
  }

  /**
   * @param {number} count how many changes are staged, at least one.
   * @returns {HTMLElement[]} the bar's content: the folded list of staged changes, Discard and Apply, which shows the diff of the changes to a listed file and signs it.
   */
  function applyBar(count) {
    const ready = settingsItems().reduce((sum, item) => sum + item.changes.length, 0);
    const apply = h("button", {type: "button", class: "btn primary", "data-apply": "", disabled: !ready, ...keyAttrs("controls-apply", named(`Apply (${ready})`, "Apply: show the diff of every staged change to a listed file, then sign it with your passkey")), on: {click: reviewSettings}}, icon("bi-send-check"), `Apply (${ready})`);
    const discard = keyBtn("controls-discard", "bi-arrow-counterclockwise", "Discard", "btn ghost", () => {
      firewall.staged = {};
      drawFirewall();
    }, "Discard: drop every staged change");
    return [h("details", {class: "apply-list"}, h("summary", {}, `${count} staged ${count === 1 ? "change" : "changes"}`), stagedList()), h("span", {class: "spacer"}), discard, apply];
  }

  /**
   * @param {string} path the settings file the tools live in.
   * @param {Object} group a tools group: list, label, off (the op that turns a row off) and rows.
   * @param {Object} row one server, plugin or switch: name, on as the host read it, and overrides, each other settings file that sets it differently as {file, on}.
   * @returns {HTMLElement} the row with a pill per override and a switch that stages the flip, or drops the staged flip to turn it back.
   */
  function toolRow(path, group, row) {
    const staged = stagedOf(path, group.list, row.name);
    const on = staged ? turnsOn(staged) : row.on;
    const title = SWITCH_TITLES[row.name] || row.name;
    const flip = () => (staged ? unstageChange(path, staged) : stageChange(path, {list: group.list, op: row.on ? group.off : OTHER_OP[group.off], entry: row.name}));
    const overrides = row.overrides.map((other) => h("span", {class: "pill", "data-tone": "warn", "data-override": other.file, title: revealed(`${other.file} sets it ${other.on ? "on" : "off"}, which wins in that repository`)},
      `${other.on ? "on" : "off"} in ${revealed(other.file.split("/").slice(-3, -2)[0] || other.file)}`));
    return h("label", {class: "tool-row", "data-tool": row.name, "data-on": String(on), "data-staged": staged ? "" : null},
      h("span", {class: "tool-name"}, revealed(title)), overrides, staged ? pill("staged", "warn") : null, h("span", {class: "spacer"}),
      h("input", {type: "checkbox", role: "switch", class: "switch", checked: on, "aria-label": title, on: {change: flip}}));
  }

  function blockForm(path) {
    const name = h("input", {class: "field", type: "text", placeholder: "plugin:name:server", "aria-label": "Server name", "data-history": "firewall-server"});
    const form = h("form", {class: "tool-add", "aria-label": "Block another MCP server"}, name,
      h("button", {type: "submit", class: "btn soft", ...named("Block", "Block: stage a deny rule for this server name; Apply signs it")}, icon("bi-slash-circle"), "Block"));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (name.value.trim()) {
        stageChange(path, {list: "deniedMcpServers", op: "add", entry: name.value.trim()});
      }
    });
    return form;
  }

  function toolsCard() {
    const data = firewall.data;
    const tools = data ? data.tools : null;
    if (!tools) {
      return h("section", {class: "card"}, h("p", {class: "muted"}, !data ? "Loading the tools …" : data.error ? data.error : "The host view marks no ~/.claude/settings.json yet: the kvb-orchestrator-firewall unit writes it with its next run."));
    }
    const groups = tools.groups.map((group) => {
      const rows = pagedRows(`tools:${group.list}`, group.rows, drawFirewall);
      return h("div", {class: "tool-group", "data-list": group.list}, h("h4", {}, group.label), h("p", {class: "muted"}, TOOL_HINTS[group.list]),
        rows.shown.length ? h("div", {class: "tool-rows"}, rows.shown.map((row) => toolRow(tools.file, group, row))) : h("p", {class: "muted"}, "None known."), rows.pager,
        group.list === "deniedMcpServers" ? blockForm(tools.file) : null);
    });
    return h("section", {class: "card stack-tight", "aria-label": "Tools"}, h("h3", {}, "Tools"),
      h("p", {class: "muted"}, "What every agent session may load, as ~/.claude/settings.json sets it. A pill names a repository whose settings set it differently, which wins there; a .claude/settings.local.json stays unseen. A switch only stages; Apply shows the diff, you sign it with your passkey and the host writes it. Each session picks it up at its next start."),
      tools.error ? pill(tools.error, "bad") : null, h("div", {class: "tool-groups"}, groups));
  }

  function settingsCard() {
    const data = firewall.data;
    if (!data) {
      return h("section", {class: "card"}, h("p", {class: "muted"}, "Loading the settings …"));
    }
    const files = data.files;
    const rules = h("div", {class: "stack-tight", "data-section": "Rules"}, data.error ? h("p", {class: "muted"}, data.error) : null, ruleTable());
    const stage = h("div", {class: "stack-tight", "data-section": "Stage a change"},
      h("p", {class: "muted"}, `The permissions and sandbox entries of the listed settings files as the host read them, one folded group per file. Hits count the asks of the last ${data.days} days a rule matches, with the matcher of the rule request dry run; allow, deny and sandbox entries never reach the ask ledger and show not seen. A settings change shows as a diff, is signed with your passkey and is written by the host, never by an agent.`),
      files.length ? addForm(files) : null);
    return h("section", {class: "card stack-tight fw-rules", "aria-label": "Firewall rules"},
      h("div", {class: "row fw-filters"}, h("h3", {}, "Firewall rules"), filterChips(), missingToggle(SettingsFiles.listed(files, false).missing)),
      pagedBlocks("rules/settings", h("div", {class: "stack-tight"}), [rules, stage], [], {fixed: 1, label: ([block]) => block.dataset.section}));
  }

  function missingToggle(count) {
    if (!count) {
      return null;
    }
    const label = `${firewall.missing ? "hide" : "show"} ${count} missing`;
    return h("button", {type: "button", class: "btn small ghost fw-missing", "aria-pressed": String(firewall.missing),
      ...keyAttrs("firewall-missing", named(label, `${label}: settings files whose folder does not exist on this host; a change cannot create them`)), on: {click: () => {
        firewall.missing = !firewall.missing;
        drawFirewall();
      }}}, icon(firewall.missing ? "bi-eye-slash" : "bi-eye"), label);
  }

  function diffLines(text) {
    return h("pre", {class: "fw-diff"}, text.split("\n").map((line) => h("span", {class: line.startsWith("+") && !line.startsWith("+++") ? "add" : line.startsWith("-") && !line.startsWith("---") ? "del" : null}, `${revealed(line)}\n`)));
  }

  async function reviewSettings() {
    const items = settingsItems();
    const preview = await sendJson("/api/firewall/preview", {items});
    if (!preview.ok || !preview.data) {
      toast("Settings: not possible", fail(preview), false);
      await fetchFirewall();
      return;
    }
    const outcome = h("div", {class: "mini", "aria-live": "polite"});
    const confirm = h("button", {type: "button", class: "btn primary", ...named("Sign and apply", "Sign and apply: hand exactly this diff to the host with your passkey signature")}, icon("bi-pen"), "Sign and apply");
    confirm.addEventListener("click", async () => {
      confirm.disabled = true;
      if (!await applySettings(items, outcome)) {
        confirm.disabled = false;
      }
    });
    openSheet("Settings change", [
      h("p", {class: "muted"}, "The host writer checks your signature, refuses a file that changed since and writes exactly this change; it keeps every other key and a backup beside the file."),
      h("div", {class: "stack-tight", "aria-label": "Diff"}, preview.data.diffs.map((entry) => h("div", {"data-diff": entry.file}, h("code", {class: "fw-path"}, revealed(entry.file)), diffLines(entry.diff)))),
      outcome,
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), confirm),
    ], true);
  }

  async function applySettings(items, outcome) {
    const signed = await proofFor(items, "Settings", undefined, items.map((item) => SignItems.items.settings(item.file, item.base, item.changes)));
    if (signed === null) {
      outcome.replaceChildren(h("p", {class: "muted"}, "Not signed: nothing was handed over."));
      return false;
    }
    const result = await sendJson("/api/firewall/settings", {items, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast("Settings: not possible", fail(result), false);
      outcome.replaceChildren(h("p", {class: "muted"}, `${result.status} ${result.text}`.trim()));
      return false;
    }
    outcome.replaceChildren(h("p", {class: "muted", "data-firewall": result.data.id}, `Signed and handed to the host (job ${result.data.id}); the firewall unit writes now.`));
    followJob(`/api/firewall/settings/${encodeURIComponent(result.data.id)}`, outcome, Date.now(), (data) => {
      const {good, lines} = showJob(data, outcome, "file", SETTINGS_RESULTS);
      toast(`Settings: ${good ? "written" : "not everything written"}`, lines, good);
      if (good) {
        for (const item of items) {
          delete firewall.staged[item.file];
        }
      }
      fetchFirewall();
    });
    return true;
  }
