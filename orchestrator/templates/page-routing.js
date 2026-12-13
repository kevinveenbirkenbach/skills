  const RoutingMath = (() => {
    const WEIGHTS = ["quality", "speed", "tokens"];
    const CORNERS = {quality: [120, 14], speed: [14, 196], tokens: [226, 196]};

    /**
     * @param {Object} fractions quality, speed and tokens, each 0 or more.
     * @returns {Object} the same weights in whole percent summing to 100, by largest remainder.
     */
    function rounded(fractions) {
      const total = WEIGHTS.reduce((sum, key) => sum + Math.max(0, fractions[key]), 0) || 1;
      const exact = WEIGHTS.map((key) => (Math.max(0, fractions[key]) / total) * 100);
      const whole = exact.map(Math.floor);
      const order = exact.map((value, at) => [value - whole[at], at]).sort((one, two) => two[0] - one[0] || one[1] - two[1]);
      for (let left = 100 - whole.reduce((sum, value) => sum + value, 0), at = 0; left > 0; left -= 1, at += 1) {
        whole[order[at % 3][1]] += 1;
      }
      return Object.fromEntries(WEIGHTS.map((key, at) => [key, whole[at]]));
    }

    /**
     * @param {number} x the pointer's x in the triangle's viewBox.
     * @param {number} y the pointer's y in the triangle's viewBox.
     * @returns {Object} the weights in whole percent of the nearest point inside the triangle, summing to 100.
     */
    function weightsAt(x, y) {
      const [[ax, ay], [bx, by], [cx, cy]] = WEIGHTS.map((key) => CORNERS[key]);
      const area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      const quality = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / area;
      const speed = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / area;
      return rounded({quality, speed, tokens: 1 - quality - speed});
    }

    /**
     * @param {Object} point the weights in whole percent.
     * @returns {number[]} the point's place in the triangle's viewBox.
     */
    function place(point) {
      return [0, 1].map((axis) => WEIGHTS.reduce((sum, key) => sum + (point[key] / 100) * CORNERS[key][axis], 0));
    }

    return {WEIGHTS, CORNERS, rounded, weightsAt, place};
  })();

  const routing = {view: null, problem: "", dom: null, panel: [], range: "24h", revealCloud: () => null};
  const ROUTING_NONE = "-";
  const ROUTING_PANEL = "rules/routing";
  const ROUTING_FORM = "rules/routing/form";
  const ADJUST_TRIES = 4;

  const RoutingAudit = (() => {
    const RANGES = {"1h": 3600, "24h": 86400, "7d": 604800, all: Infinity};
    const FIXED = {"no-files": "no file was named, so the secret line could not be checked", "no-scan": "leaks.py was not found, so no scan ran", default: "no secret rule matched and the leak scan found nothing"};

    /**
     * @param {Object} line a routing.jsonl decision line.
     * @returns {string} what decided it: "scan " and the finding's name, else the rule route.py named.
     */
    function ruleOf(line) {
      return line.scan ? `scan ${line.scan}` : line.rule || ROUTING_NONE;
    }

    /**
     * @param {Object[]} lines decision lines.
     * @param {string} range a RANGES key.
     * @param {number} now the time in seconds.
     * @returns {Object[]} the lines decided within range up to now, a line without a readable time only in "all".
     */
    function within(lines, range, now) {
      const since = now - RANGES[range];
      return lines.filter((line) => range === "all" || Date.parse(line.time) / 1000 >= since);
    }

    /**
     * @param {Object[]} lines decision lines.
     * @returns {Object} {where, rules}: per where and per ruleOf() the number of lines.
     */
    function counts(lines) {
      const tally = (key) => lines.reduce((found, line) => ({...found, [key(line)]: (found[key(line)] || 0) + 1}), {});
      return {where: tally((line) => line.where || ROUTING_NONE), rules: tally(ruleOf)};
    }

    /**
     * @param {Object} line a decision line.
     * @param {string[]} secrets the secret rules of the routing setting.
     * @returns {number} the place in secrets of the rule that kept line local, -1 for a scan or another rule.
     */
    function ruleIndex(line, secrets) {
      return line.scan ? -1 : secrets.indexOf(line.rule);
    }

    /**
     * @param {Object} line a decision line.
     * @returns {string} why it went where it went, naming the rule or the finding and never a value.
     */
    function explain(line) {
      const where = line.where === "cloud" ? "Cloud" : "Local";
      const rule = line.rule || "";
      if (line.scan) {
        return `${where}: the leak scan found ${line.scan} in ${line.file || "a needed file"}.`;
      }
      if (FIXED[rule]) {
        return `${where}: ${FIXED[rule]}.`;
      }
      if (rule.startsWith("smoke:")) {
        return `${where}: ${rule.slice(6)} has no passing cloud smoke test.`;
      }
      if (rule.startsWith("class:")) {
        return `${where}: the class ${rule.slice(6)} stays local.`;
      }
      return `${where}: ${line.file || "a needed file"} matches the secret rule ${rule}.`;
    }

    return {RANGES, ruleOf, within, counts, ruleIndex, explain};
  })();

  async function fetchRouting() {
    const found = await getJson("/api/routing");
    Object.assign(routing, found.ok && found.data ? {view: found.data, problem: ""} : {problem: found.text.slice(0, 200) || "The routing did not load."});
    drawRouting();
  }

  async function saveRouting(next, words) {
    const saved = await saveSettings({...settings, space: savedSpace(), routing: next});
    if (saved) {
      toast(words, [], true);
    }
    if (saved !== false) {
      fetchRouting();
    }
  }

  /**
   * @param {string[]} harnesses the harnesses with an adapter.
   * @param {string} value a pin as typed, "" for none.
   * @returns {string} why the pin is refused, "" when it is none or names a harness with adapter.
   */
  function pinProblem(harnesses, value) {
    if (!value) {
      return "";
    }
    const harness = value.includes(":") ? value.split(":", 1)[0] : "";
    return harnesses.includes(harness) ? "" : `${harness || value} has no adapter; pin one of ${harnesses.join(", ")} as harness:model`;
  }

  function pinField(view, name, label, value, placeholder) {
    const field = h("input", {class: "field", name, "aria-label": label, value: value || "", placeholder: placeholder || "harness:model", "data-no-history": "a pin is edited in place, never recalled"});
    const check = () => field.setCustomValidity(pinProblem(view.harnesses, field.value.trim()));
    field.addEventListener("input", check);
    check();
    return field;
  }

  function routingSelect(name, label, values, current, inherited) {
    const options = inherited === undefined ? [] : [h("option", {value: "", selected: current === undefined, class: "muted"}, `inherit: ${inherited}`)];
    return h("select", {class: "field", name, "aria-label": label}, options, values.map((value) => h("option", {value, selected: value === current}, String(value))));
  }

  function triangle(point, onChange) {
    const [x, y] = RoutingMath.place(point);
    const dot = s("circle", {class: "routing-point", cx: x, cy: y, r: 7, fill: "currentColor", "aria-label": "Triangle point", "aria-valuetext": `quality ${point.quality}, speed ${point.speed}, tokens ${point.tokens}`});
    const corners = RoutingMath.WEIGHTS.map((key) => s("text", {class: "routing-corner", x: RoutingMath.CORNERS[key][0], y: RoutingMath.CORNERS[key][1] + (key === "quality" ? -2 : 14), "text-anchor": "middle", fill: "currentColor"}, key[0].toUpperCase() + key.slice(1)));
    const edge = RoutingMath.WEIGHTS.map((key) => RoutingMath.CORNERS[key].join(",")).join(" ");
    const svg = s("svg", {class: "routing-triangle", viewBox: "0 -6 240 222", width: 240, height: 222, role: "group", "aria-label": "Quality, speed and tokens"}, s("polygon", {points: edge, fill: "none", stroke: "currentColor"}), corners, dot);
    const move = (event) => {
      const box = svg.getBoundingClientRect();
      const scale = 240 / box.width;
      onChange(RoutingMath.weightsAt((event.clientX - box.left) * scale, (event.clientY - box.top) * scale - 6));
    };
    svg.addEventListener("pointerdown", (event) => {
      if (event.isTrusted) {
        svg.setPointerCapture(event.pointerId);
      }
      move(event);
      const up = () => {
        svg.removeEventListener("pointermove", move);
        svg.removeEventListener("pointerup", up);
      };
      svg.addEventListener("pointermove", move);
      svg.addEventListener("pointerup", up);
    });
    return svg;
  }

  function weightsLine(point) {
    return h("p", {class: "routing-weights", "aria-live": "polite"}, RoutingMath.WEIGHTS.map((key) => h("span", {"data-weight": key}, `${key[0].toUpperCase()}${key.slice(1)} `, h("output", {name: `weight-${key}`}, String(point[key])), " % ")));
  }

  function liveCells(cell) {
    if (!cell) {
      return [h("td", {class: "muted"}, "0"), h("td", {class: "muted"}, ROUTING_NONE), h("td", {class: "muted"}, ROUTING_NONE), h("td", {class: "muted"}, ROUTING_NONE)];
    }
    const tokens = cell.tokens === null ? "unknown" : String(Math.round(cell.tokens));
    return [h("td", {}, String(cell.runs)), h("td", {}, `${Math.round(cell.ok * 100)} %`), h("td", {}, tokens), h("td", {}, cell.minutes.toFixed(1))];
  }

  function classRows(view, draft) {
    return Object.entries(view.matrix.classes || {}).map(([name, shipped]) => {
      const cell = draft.general.classes[name] || {tier: shipped.tier, effort: shipped.effort, pin: shipped.pin || null};
      return h("tr", {"data-class": name}, h("th", {scope: "row", "data-tip": shipped.task}, name),
        h("td", {}, routingSelect(`tier-${name}`, `${name} tier`, view.tiers, cell.tier)), h("td", {}, routingSelect(`effort-${name}`, `${name} effort`, view.efforts, cell.effort)),
        h("td", {}, pinField(view, `pin-${name}`, `${name} pin`, cell.pin)), liveCells(view.live[name]));
    });
  }

  function matrixTable(view, draft) {
    const head = ["Class", "Tier", "Effort", "Pin", "Runs", "Success", "Tokens per run", "Minutes per run"].map((label) => h("th", {scope: "col"}, label));
    return h("div", {class: "data-scroll"}, h("table", {class: "table routing-matrix", "aria-label": "Routing matrix"}, h("thead", {}, h("tr", {}, head)), h("tbody", {}, classRows(view, draft))));
  }

  function inheritedText(found, key) {
    const [value, level] = found ? found[key] : [undefined, "general"];
    const shown = key === "point" && value ? RoutingMath.WEIGHTS.map((weight) => Math.round(value[weight] * 100)).join("/") : Array.isArray(value) ? value.join(",") : value;
    return `${shown === undefined || shown === null ? ROUTING_NONE : shown} (${level})`;
  }

  function dropButton(label, onDrop) {
    return h("button", {type: "button", class: "btn small soft icon-only", "aria-label": `Drop ${label}`, "data-tip": `Drop ${label}`, on: {click: onDrop}}, icon("bi-x-lg"));
  }

  function profileRow(view, draft, name, entry, redraw) {
    const found = (view.effective.agents || {})[name];
    const general = draft.general;
    const ownPoint = entry.point ? RoutingMath.WEIGHTS.map((key) => entry.point[key]).join("/") : "";
    return h("tr", {"data-agent": name}, h("th", {scope: "row"}, name),
      h("td", {}, h("input", {class: "field", name: `agent-point-${name}`, "aria-label": `${name} point`, value: ownPoint, placeholder: `q/s/t, inherit ${inheritedText(found, "point")}`, pattern: "\\d{1,3}/\\d{1,3}/\\d{1,3}", "data-no-history": "numeric"})),
      h("td", {}, routingSelect(`agent-mode-${name}`, `${name} mode`, view.modes, entry.mode, inheritedText(found, "mode"))),
      h("td", {}, h("input", {class: "field", type: "number", name: `agent-lanes-${name}`, "aria-label": `${name} lanes`, min: view.lanes[0], max: view.lanes[1], value: entry.lanes ?? "", placeholder: inheritedText(found, "lanes") || String(general.lanes)})),
      h("td", {}, view.tiers.map((tier) => h("label", {class: "check"}, h("input", {type: "checkbox", name: `agent-tier-${name}-${tier}`, checked: (entry.tiers || view.tiers).includes(tier)}), ` ${tier}`))),
      h("td", {}, h("input", {class: "field", name: `agent-pins-${name}`, "aria-label": `${name} pins`, value: Object.entries(entry.pins || {}).map(([cls, pin]) => `${cls}=${pin}`).join(", "), placeholder: "class=harness:model, …", "data-no-history": "a pin is edited in place, never recalled"})),
      h("td", {}, dropButton(`the profile ${name}`, () => redraw((next) => delete next.agents[name]))));
  }

  function packageRow(view, id, entry, redraw) {
    const found = (view.effective.packages || {})[id];
    return h("tr", {"data-package": id}, h("th", {scope: "row"}, id),
      h("td", {}, routingSelect(`package-mode-${id}`, `${id} mode`, view.modes, entry.mode, inheritedText(found, "mode"))),
      h("td", {}, h("input", {class: "field", type: "number", name: `package-lanes-${id}`, "aria-label": `${id} lanes`, min: view.lanes[0], max: view.lanes[1], value: entry.lanes ?? "", placeholder: inheritedText(found, "lanes")})),
      h("td", {}, routingSelect(`package-tier-${id}`, `${id} tier`, view.tiers, entry.tier, inheritedText(found, "tier"))),
      h("td", {}, pinField(view, `package-pin-${id}`, `${id} pin`, entry.pin, `inherit ${inheritedText(found, "pin")}`)),
      h("td", {}, dropButton(`the package ${id}`, () => redraw((next) => delete next.packages[id]))));
  }

  function levelTable(label, heads, rows, adder) {
    return h("div", {class: "stack-tight"}, h("h3", {}, label),
      h("div", {class: "data-scroll"}, h("table", {class: `table routing-${label.toLowerCase().replace(/ /g, "-")}`, "aria-label": label}, h("thead", {}, h("tr", {}, heads.map((head) => h("th", {scope: "col"}, head)))), h("tbody", {}, rows))), adder);
  }

  function adder(label, onAdd) {
    const field = h("input", {class: "field", "aria-label": `New ${label}`, placeholder: `New ${label}`, "data-no-history": "a name is typed once"});
    return h("div", {class: "toolbar"}, field, h("button", {type: "button", class: "btn small", ...named(`Add ${label}`, `Add ${label}: a row for the name typed beside it, saved with the routing`), on: {click: () => field.value.trim() && onAdd(field.value.trim())}}, icon("bi-plus-lg"), `Add ${label}`));
  }

  function profileOf(fields, view, name) {
    const value = (key) => (fields.get(`agent-${key}-${name}`)?.value || "").trim();
    const found = {};
    const parts = value("point").split("/").map(Number);
    if (value("point") && parts.length === 3) {
      found.point = Object.fromEntries(RoutingMath.WEIGHTS.map((key, at) => [key, parts[at]]));
    }
    if (value("mode")) {
      found.mode = value("mode");
    }
    if (value("lanes")) {
      found.lanes = Number(value("lanes"));
    }
    const tiers = view.tiers.filter((tier) => fields.get(`agent-tier-${name}-${tier}`)?.checked);
    if (tiers.length !== view.tiers.length) {
      found.tiers = tiers;
    }
    const pins = value("pins").split(",").map((part) => part.split("=").map((side) => side.trim())).filter(([cls, pin]) => cls && pin);
    if (pins.length) {
      found.pins = Object.fromEntries(pins);
    }
    return found;
  }

  function packageOf(fields, id) {
    const value = (key) => (fields.get(`package-${key}-${id}`)?.value || "").trim();
    const found = {};
    for (const key of ["mode", "tier", "pin"]) {
      if (value(key)) {
        found[key] = value(key);
      }
    }
    if (value("lanes")) {
      found.lanes = Number(value("lanes"));
    }
    return found;
  }

  const PACKAGE_ID = /^[A-Za-z0-9][A-Za-z0-9._:/#-]{0,119}$/;
  const PACKAGE_FIELDS = ["mode", "tier", "pin"];

  /**
   * @param {Object} setting the routing setting {general, agents, packages}.
   * @param {string} id a package id.
   * @param {Object} entry {mode, tier, pin}, "" for a value left to inherit.
   * @returns {Object} a copy of setting whose packages[id] holds the set values beside its kept lanes, the package
   * dropped once it sets nothing.
   */
  function packageChange(setting, id, entry) {
    const next = JSON.parse(JSON.stringify(setting));
    const kept = next.packages[id] && next.packages[id].lanes !== undefined ? {lanes: next.packages[id].lanes} : {};
    const found = {...kept, ...Object.fromEntries(PACKAGE_FIELDS.filter((key) => entry[key]).map((key) => [key, entry[key]]))};
    if (Object.keys(found).length) {
      next.packages[id] = found;
    } else {
      delete next.packages[id];
    }
    return next;
  }

  /**
   * @param {string} task a register task id.
   * @returns {boolean} whether the spawn path carries it as `--package` (route.py resolve --package <task id>): a task id
   * the routing setting takes, not an operator row, which the hub runner runs and no subagent spawns.
   */
  const carried = (task) => typeof task === "string" && PACKAGE_ID.test(task) && !task.startsWith("operator/");

  function packageFields(box, task) {
    const view = routing.view;
    if (!view) {
      box.replaceChildren(h("p", {class: "audit-warn", role: "alert"}, routing.problem || "The routing did not load."));
      return;
    }
    const entry = view.setting.packages[task] || {};
    const found = (view.effective.packages || {})[task] || {mode: [view.setting.general.mode, "general"], tier: [undefined, "class"], pin: [undefined, "class"]};
    const mode = routingSelect(`package-mode-${task}`, `${task} mode`, view.modes, entry.mode, inheritedText(found, "mode"));
    const tier = routingSelect(`package-tier-${task}`, `${task} tier`, view.tiers, entry.tier, inheritedText(found, "tier"));
    const pin = pinField(view, `package-pin-${task}`, `${task} pin`, entry.pin, `inherit ${inheritedText(found, "pin")}`);
    const form = h("form", {class: "toolbar package-routing-form", "aria-label": `Routing of ${task}`}, mode, tier, pin,
      h("button", {type: "submit", class: "btn small primary icon-only", "aria-label": `Save routing of ${task}`, "data-tip": `Save routing of ${task}: one passkey`}, icon("bi-floppy")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.reportValidity()) {
        await saveRouting(packageChange(view.setting, task, {mode: mode.value, tier: tier.value, pin: pin.value.trim()}), `Routing of ${task} saved`);
        await fetchRouting();
        packageFields(box, task);
      }
    });
    box.replaceChildren(form);
  }

  /**
   * @param {string} task the register task of a task card or a queue job, "" for none.
   * @returns {HTMLElement|null} the package routing of that task (332 decision 3): mode, tier and pin, each inheriting
   * until set, saved as the signed routing setting under packages[task]; null where the spawn path carries no package
   * (no task, an operator row), so a card shows no field.
   */
  function packageRouting(task) {
    if (!carried(task)) {
      return null;
    }
    const box = h("div", {class: "stack-tight"});
    const details = h("details", {class: "package-routing", "data-package-routing": task}, h("summary", {class: "btn small ghost"}, icon("bi-signpost-split"), "Routing"), box);
    details.addEventListener("toggle", async () => {
      if (!details.open) {
        return;
      }
      if (!routing.view) {
        await fetchRouting();
      }
      packageFields(box, task);
    });
    return details;
  }

  /**
   * @param {HTMLElement} form the Routing form.
   * @param {Object} view the /api/routing answer.
   * @param {Object} draft the routing setting being edited, whose point the triangle set.
   * @returns {Object} the routing setting the form holds.
   */
  function formRouting(form, view, draft) {
    const fields = new Map([...form.querySelectorAll("[name]")].map((field) => [field.name, field]));
    const value = (name) => fields.get(name).value.trim();
    const classes = Object.fromEntries(Object.keys(view.matrix.classes || {}).map((name) => [name, {tier: value(`tier-${name}`), effort: value(`effort-${name}`), pin: value(`pin-${name}`) || null}]));
    return {
      general: {point: {...draft.general.point}, mode: value("routing-mode"), lanes: Number(value("routing-lanes")), classes},
      agents: Object.fromEntries(Object.keys(draft.agents).map((name) => [name, profileOf(fields, view, name)])),
      packages: Object.fromEntries(Object.keys(draft.packages).map((id) => [id, packageOf(fields, id)])),
      cloud: {start: value("cloud-start"), secrets: draft.cloud.secrets.map((_, at) => value(`secret-rule-${at}`)).filter(Boolean)},
    };
  }

  /**
   * @param {Object} view the /api/routing answer.
   * @param {Object} draft the routing setting being edited.
   * @param {Function} redraw takes a change of the setting the form holds and draws the form again.
   * @returns {HTMLElement} the cloud funnel (341): who starts a cloud session, the agent or one operator row per swarm
   * round, and the editable secret rules whose match keeps a task local, saved with the routing.
   */
  function cloudFields(view, draft, redraw) {
    const rules = draft.cloud.secrets.map((rule, at) => h("li", {"data-secret-rule": rule},
      h("input", {class: "field", name: `secret-rule-${at}`, "aria-label": `Secret rule ${at + 1}`, value: rule, required: true, maxlength: 200, "data-no-history": "a rule is edited in place, never recalled"}),
      dropButton(`the rule ${rule}`, () => redraw((next) => next.cloud.secrets.splice(at, 1)))));
    return h("div", {class: "stack-tight routing-cloud"}, h("h3", {}, "Cloud"),
      h("label", {}, "Who starts a cloud session ", routingSelect("cloud-start", "Who starts a cloud session", view.starts, draft.cloud.start)),
      h("p", {class: "muted"}, "A task stays local when a file it needs matches a secret rule or the leak scan finds a secret in it."),
      h("div", {class: "data-scroll routing-secrets-box"}, h("ol", {class: "routing-secrets", "aria-label": "Secret rules"}, rules)),
      adder("rule", (rule) => redraw((next) => {
        next.cloud.secrets = next.cloud.secrets.includes(rule) ? next.cloud.secrets : [...next.cloud.secrets, rule];
      })));
  }

  /**
   * @param {Object} line a decision line of the audit.
   * @param {string[]} secrets the secret rules of the routing setting.
   * @param {number} [tries] the passes left: the page fitter, running a frame after a turn, may split Rules › Routing
   * again and hide the field, so a pass whose field lost the focus turns and focuses once more.
   * @returns {void} turns Rules › Routing and its form to the page holding the cloud rules, then focuses the secret rule
   * that decided line; for a scan or another rule, puts the line's file into the new rule field and focuses that, so
   * the operator adjusts the rules from the decision.
   */
  function adjustRule(line, secrets, tries = ADJUST_TRIES) {
    routing.revealCloud();
    const form = routing.dom && routing.dom.querySelector("form.routing-form");
    const at = RoutingAudit.ruleIndex(line, secrets);
    const field = form && (at >= 0 ? form.querySelector(`input[name="secret-rule-${at}"]`) : form.querySelector('input[aria-label="New rule"]'));
    if (!field) {
      return;
    }
    if (at < 0 && line.file) {
      field.value = line.file;
    }
    field.scrollIntoView({block: "center"});
    field.focus();
    if (tries > 1) {
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
        if (document.activeElement !== field) {
          adjustRule(line, secrets, tries - 1);
        }
      }));
    }
  }

  function countTable(label, tally) {
    const rows = Object.entries(tally).sort((one, two) => two[1] - one[1] || one[0].localeCompare(two[0]));
    return h("table", {class: "table routing-counts", "aria-label": label}, h("thead", {}, h("tr", {}, h("th", {scope: "col"}, label), h("th", {scope: "col"}, "Decisions"))),
      h("tbody", {}, rows.map(([key, count]) => h("tr", {"data-count": key}, h("th", {scope: "row"}, key), h("td", {}, String(count))))));
  }

  /**
   * @param {Object} view the /api/routing answer, whose audit holds the decision lines of routing.jsonl.
   * @returns {HTMLElement} the routing audit (341): for the chosen range the count per where and per rule, and per
   * decision its time, task, harness, class, where, a link to the rule that decided it, why, and an Adjust rule action.
   */
  function auditPanel(view) {
    const box = h("div", {class: "stack-tight"});
    const range = routingSelect("audit-range", "Audit range", Object.keys(RoutingAudit.RANGES), routing.range);
    const draw = () => {
      const lines = RoutingAudit.within(view.audit || [], routing.range, Date.now() / 1000);
      const tally = RoutingAudit.counts(lines);
      const rows = lines.slice().sort((one, two) => String(two.time).localeCompare(String(one.time))).slice(0, 200).map((line) => h("tr", {"data-where": line.where || ROUTING_NONE},
        ["time", "task", "harness", "class", "where"].map((key) => h("td", {}, String(line[key] ?? ROUTING_NONE))),
        h("td", {}, h("a", {href: "#rules", class: "routing-audit-rule", "data-rule": RoutingAudit.ruleOf(line), on: {click: (event) => {
          event.preventDefault();
          adjustRule(line, view.setting.cloud.secrets);
        }}}, RoutingAudit.ruleOf(line))),
        h("td", {class: "muted"}, RoutingAudit.explain(line)),
        h("td", {}, h("button", {type: "button", class: "btn small soft", ...named("Adjust rule", "Adjust rule: open the secret rule that decided this line"), on: {click: () => adjustRule(line, view.setting.cloud.secrets)}}, icon("bi-pencil"), "Adjust rule"))));
      const head = ["Time", "Task", "Harness", "Class", "Where", "Rule", "Why", ""].map((label) => h("th", {scope: "col"}, label));
      box.replaceChildren(h("div", {class: "toolbar"}, countTable("Where", tally.where), countTable("Rule", tally.rules)),
        h("div", {class: "data-scroll routing-audit-box"}, h("table", {class: "table routing-audit-lines", "aria-label": "Routing decisions"}, h("thead", {}, h("tr", {}, head)), h("tbody", {}, rows))));
    };
    range.addEventListener("change", () => {
      routing.range = range.value;
      draw();
    });
    draw();
    return h("section", {class: "stack-tight routing-audit", "aria-label": "Routing audit"}, h("h3", {}, "Audit"), h("label", {}, "Range ", range), box);
  }

  function drawRouting(kept) {
    if (!routing.dom) {
      return;
    }
    const view = routing.view;
    if (!view) {
      routing.dom.replaceChildren(h("p", {class: routing.problem ? "audit-warn" : "muted", role: routing.problem ? "alert" : null}, routing.problem || "Loading routing."));
      return;
    }
    const draft = kept || JSON.parse(JSON.stringify(view.setting));
    const weights = weightsLine(draft.general.point);
    const svg = triangle(draft.general.point, (point) => {
      draft.general.point = point;
      const [x, y] = RoutingMath.place(point);
      const dot = svg.querySelector(".routing-point");
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", y);
      dot.setAttribute("aria-valuetext", `quality ${point.quality}, speed ${point.speed}, tokens ${point.tokens}`);
      RoutingMath.WEIGHTS.forEach((key) => {
        weights.querySelector(`output[name="weight-${key}"]`).textContent = String(point[key]);
      });
    });
    const general = h("div", {class: "toolbar"}, h("label", {}, "Default mode ", routingSelect("routing-mode", "Default mode", view.modes, draft.general.mode)),
      h("label", {}, "Parallel lanes ", h("input", {class: "field", type: "number", name: "routing-lanes", "aria-label": "Parallel lanes", min: view.lanes[0], max: view.lanes[1], value: draft.general.lanes})));
    let form = null;
    const redraw = (change) => {
      const next = formRouting(form, view, draft);
      change(next);
      drawRouting(next);
    };
    const profiles = levelTable("Agent profiles", ["Agent", "Point", "Mode", "Lanes", "Tiers", "Pins", ""], Object.entries(draft.agents).map(([name, entry]) => profileRow(view, draft, name, entry, redraw)),
      adder("profile", (name) => redraw((next) => {
        next.agents[name] = next.agents[name] || {};
      })));
    const packages = levelTable("Packages", ["Package", "Mode", "Lanes", "Tier", "Pin", ""], Object.entries(draft.packages).map(([id, entry]) => packageRow(view, id, entry, redraw)),
      adder("package", (id) => redraw((next) => {
        next.packages[id] = next.packages[id] || {};
      })));
    const cloud = cloudFields(view, draft, redraw);
    const blocks = [h("div", {class: "stack-tight"}, h("h3", {}, "Triangle"), svg, weights), general, matrixTable(view, draft), profiles, packages, cloud, auditPanel(view)];
    routing.revealCloud = () => {
      routingTurn(ROUTING_PANEL, routing.panel.indexOf(routing.dom));
      routingTurn(ROUTING_FORM, blocks.indexOf(cloud));
    };
    form = pagedBlocks(ROUTING_FORM, h("form", {class: "settings stack routing-form", "aria-label": "Routing"}), blocks,
      [h("div", {class: "toolbar"}, h("button", {type: "submit", class: "btn primary icon-only", "aria-label": "Save routing", "data-tip": "Save routing"}, icon("bi-floppy")))], {first: true});
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (form.reportValidity()) {
        saveRouting(formRouting(form, view, draft), "Routing saved");
      }
    });
    routing.dom.replaceChildren(...(routing.problem ? [h("p", {class: "audit-warn", role: "alert"}, routing.problem)] : []), form);
  }

  /**
   * @returns {HTMLElement} the subagent WIP limit (329): the live subagents one session and all sessions together may
   * hold, in model units, saved as the signed setting wip that the spawn gate reads through /api/wip; a per-session
   * limit above the hub-wide one is refused before the save.
   */
  function wipForm() {
    const wip = settings.wip || {per_session: 4, hub: 12};
    const field = (name, label, value, max) => h("label", {}, `${label} `, h("input", {class: "field", type: "number", name, "aria-label": label, min: 1, max, step: 1, required: true, value}));
    const form = h("form", {class: "settings stack-tight wip-form", "aria-label": "Subagent WIP limit"}, h("h3", {}, "Subagent WIP limit"),
      h("p", {class: "muted"}, "Units per live subagent: opus 1, sonnet 0.5, haiku 0.25."),
      h("div", {class: "toolbar"}, field("wip-session", "Per session", wip.per_session, 64), field("wip-hub", "Hub-wide", wip.hub, 256),
        h("button", {type: "submit", class: "btn primary icon-only", "aria-label": "Save WIP limit", "data-tip": "Save WIP limit"}, icon("bi-floppy"))));
    const [session, hub] = [form.elements["wip-session"], form.elements["wip-hub"]];
    const check = () => session.setCustomValidity(Number(session.value) > Number(hub.value) ? "The per-session limit must not exceed the hub-wide one" : "");
    session.addEventListener("input", check);
    hub.addEventListener("input", check);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      check();
      if (form.reportValidity() && await saveSettings({...settings, space: savedSpace(), wip: {per_session: Number(session.value), hub: Number(hub.value)}})) {
        toast("WIP limit saved", [], true);
      }
    });
    return form;
  }

  /**
   * @returns {HTMLElement} Rules › Routing (332): the subagent WIP limit (329), the quality, speed and tokens triangle,
   * the matrix with tier, effort, pin and live numbers per task class, the default mode and lane cap, and the agent
   * profile and package overrides with the inherited values and their level, the cloud funnel's start mode and secret
   * rules, and the routing audit (341), the last blocks of the form.
   */
  function routingPanel() {
    routing.dom = h("div", {class: "stack"});
    routing.panel = [wipForm(), routing.dom];
    window.setTimeout(fetchRouting, 0);
    return pagedBlocks(ROUTING_PANEL, h("section", {class: "stack routing-panel", "aria-label": "Routing"}), routing.panel, [], {first: true});
  }

  /**
   * @param {string} key a pagedBlocks() leaf of Rules › Routing.
   * @param {number} at the index of the block to show.
   * @returns {void} turns that leaf at once to the page holding the block, so a field in it can take the focus.
   */
  function routingTurn(key, at) {
    showRow(key, at);
    (leafPaging.redraws.get(key) || (() => null))();
  }
