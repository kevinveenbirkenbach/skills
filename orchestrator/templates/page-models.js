  const models = {view: null, problem: "", dom: null};

  async function fetchModels() {
    const found = await getJson("/api/models");
    Object.assign(models, found.ok && found.data ? {view: found.data, problem: ""} : {problem: found.text.slice(0, 200) || "The models did not load."});
    drawModels();
  }

  async function saveModels(change, words) {
    const saved = await saveSettings({...settings, space: savedSpace(), ...change});
    if (saved) {
      toast(words, [], true);
    }
    if (saved !== false) {
      fetchModels();
    }
  }

  /**
   * @param {Object} entry one harness of a resolved purpose: tier, effort, model and, for a checked class, red.
   * @param {string} key tier or model.
   * @returns {Array} the value route.py spawns with and, for a checked class, the value its one escalation on red
   * spawns with (330).
   */
  function spawnedValue(entry, key) {
    const shown = (value) => value || h("span", {class: "muted"}, "unset");
    return entry.red ? [shown(entry[key]), h("span", {class: "muted"}, " → "), shown(entry.red[key]), h("span", {class: "muted"}, " on red")] : [shown(entry[key])];
  }

  /**
   * @param {Object} view the /api/models answer.
   * @returns {HTMLElement} every purpose with the tier and effort its work class sets and its model per harness as
   * route.py spawns them, a checked class's escalation on red beside them, read-only: the work classes are edited
   * under Rules › Routing (350).
   */
  function modelMatrix(view) {
    const head = h("tr", {}, h("th", {scope: "col"}, "Purpose"), h("th", {scope: "col"}, "Tier"), h("th", {scope: "col"}, "Effort"), view.harnesses.map((harness) => h("th", {scope: "col"}, harness)));
    const rows = Object.entries(view.resolved).map(([purpose, harnesses]) => h("tr", {"data-purpose": purpose}, h("th", {scope: "row"}, purpose),
      h("td", {"data-field": "tier"}, spawnedValue(harnesses[view.harnesses[0]], "tier")), h("td", {"data-field": "effort"}, harnesses[view.harnesses[0]].effort),
      view.harnesses.map((harness) => h("td", {"data-harness": harness}, spawnedValue(harnesses[harness], "model")))));
    const body = h("tbody", {});
    const pages = pagedInto("models-matrix", body, rows);
    return h("div", {class: "stack-tight"}, h("p", {class: "muted models-source"}, "Tier and effort come from the work classes; edit them under Rules › Routing."),
      h("div", {class: "data-scroll"}, h("table", {class: "table models-matrix"}, h("thead", {}, head), body)), pages);
  }

  function tierMap(view) {
    const rows = Object.entries(view.config.tiers).map(([owner, mapping]) => h("tr", {}, h("th", {scope: "row"}, owner),
      view.tiers.map((tier) => h("td", {}, tier in mapping ? h("input", {class: "field", name: `model-${owner}-${tier}`, "data-no-history": "a model id is edited in place, never recalled", "aria-label": `${owner} ${tier} model`, placeholder: owner in view.shipped && view.shipped[owner][tier] ? `matrix: ${view.shipped[owner][tier]}` : "", value: mapping[tier]}) : h("span", {class: "muted"}, view.claude_tiers[tier] || "-")))));
    return h("div", {class: "data-scroll"}, h("table", {class: "table models-tiers"}, h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Provider"), view.tiers.map((tier) => h("th", {scope: "col"}, tier)))), h("tbody", {}, rows)));
  }

  function formModels(blocks, view) {
    const fields = new Map(blocks.flatMap((block) => [...block.querySelectorAll("[name]")]).map((field) => [field.name, field]));
    return {tiers: Object.fromEntries(Object.entries(view.config.tiers).map(([owner, mapping]) => [owner, Object.fromEntries(Object.keys(mapping).map((tier) => [tier, fields.get(`model-${owner}-${tier}`).value.trim()]))]))};
  }

  const CELL_FIELDS = {tier: "tier", effort: "effort", pin: "pin", agent: "place", job: "job"};

  /**
   * @param {Object} view the /api/routing answer.
   * @param {Object} draft the routing setting being edited.
   * @returns {HTMLElement[]} one row per work class of view.defaults (350): the matrix's classes with tier, effort, pin,
   * agent place and job place, review-lens's small review with its tier and effort, and the hub's own classes with
   * tier and effort; a field shows the key the draft sets, else "inherit" with its default, and takes a value equal to
   * the default as set, so the class keeps it when the matrix changes. A part of a review shows that its effort comes
   * from the occasion, which nothing here sets (479).
   */
  function classRows(view, draft) {
    const none = () => h("td", {class: "muted"}, ROUTING_NONE);
    return Object.entries(view.defaults).flatMap(([name, defaults]) => {
      const saved = draft.general.classes[name] || {};
      const shipped = (view.matrix.classes || {})[name];
      const pick = (prefix, key, label, values, [set, base]) => h("td", {}, routingSelect(`${prefix}${CELL_FIELDS[key]}-${name}`, label, values, set[key], base[key] === null ? ROUTING_NONE : base[key]));
      const effort = (prefix, label, cells) => (view.efforts.includes(cells[1].effort) ? pick(prefix, "effort", `${label} effort`, view.efforts, cells) : h("td", {class: "muted"}, `by ${cells[1].effort}`));
      const sizes = (prefix, label, cells, tiers) => [pick(prefix, "tier", `${label} tier`, tiers, cells), effort(prefix, label, cells)];
      if (!shipped) {
        return [h("tr", {"data-class": name}, h("th", {scope: "row"}, name), sizes("", name, [saved, defaults], [...view.tiers, view.local]), none(), h("td", {class: "muted"}, view.local), none(),
          liveCells(null))];
      }
      const row = h("tr", {"data-class": name}, h("th", {scope: "row", "data-tip": shipped.task}, name), sizes("", name, [saved, defaults], view.tiers),
        h("td", {}, pinField(view, `pin-${name}`, `${name} pin`, saved.pin, `harness:model, inherit ${defaults.pin ? defaults.pin : ROUTING_NONE}`)),
        pick("", "agent", `${name} agent place`, view.places, [saved, defaults]), pick("", "job", `${name} job place`, view.jobs, [saved, defaults]), liveCells(view.live[name]));
      if (!defaults.small) {
        return [row];
      }
      return [row, h("tr", {"data-class": name, "data-size": "small"}, h("th", {scope: "row"}, `${name} small`), sizes("small-", `${name} small`, [saved.small || {}, defaults.small], view.tiers),
        none(), none(), none(), liveCells(null))];
    });
  }

  function matrixTable(view, draft) {
    const head = ["Class", "Tier", "Effort", "Pin", "Agent", "Job", "Runs", "Success", "Tokens per run", "Minutes per run"].map((label) => h("th", {scope: "col"}, label));
    return h("div", {class: "data-scroll"}, h("table", {class: "table routing-matrix", "aria-label": "Routing matrix"}, h("thead", {}, h("tr", {}, head)), h("tbody", {}, classRows(view, draft))));
  }

  /**
   * @param {Map} fields the form's fields by name.
   * @param {string} prefix the prefix of the cell's field names, "" or "small-".
   * @param {string} name the work class.
   * @param {string[]} keys the cell's keys.
   * @returns {Object} the keys whose field the operator set, a value equal to the default among them; a field left on
   * "inherit" or an empty pin is left out, so its key follows the matrix or the hub's default (350).
   */
  function setKeys(fields, prefix, name, keys) {
    const field = (key) => fields.get(`${prefix}${CELL_FIELDS[key]}-${name}`);
    return Object.fromEntries(keys.filter((key) => field(key) && field(key).value.trim()).map((key) => [key, field(key).value.trim()]));
  }

  /**
   * @param {Object} setting the routing setting.
   * @param {string} name a work class.
   * @param {Object} wanted the keys to move the class to.
   * @param {Object} defaults the class's cell with nothing set.
   * @returns {Object} a copy of setting whose class takes each wanted key that differs from its default and drops one
   * equal to it, which then follows the matrix again (350); the class is left out once it sets nothing.
   */
  function classChange(setting, name, wanted, defaults) {
    const others = Object.fromEntries(Object.entries(setting.general.classes).filter(([key]) => key !== name));
    const kept = Object.entries(setting.general.classes[name] || {}).filter(([key]) => !(key in wanted));
    const cell = Object.fromEntries([...kept, ...Object.entries(wanted).filter(([key, value]) => value !== defaults[key])]);
    return {...setting, general: {...setting.general, classes: Object.keys(cell).length ? {...others, [name]: cell} : others}};
  }

  /**
   * @param {Object} view the /api/models answer.
   * @param {Object} row one discovered source that deviates.
   * @returns {Object|null} the routing setting with the row's work class on the tier whose claude-code model is the
   * row's, with the row's effort, a key equal to the class's default unset (classChange()), null when no tier resolves
   * to it; saving it asks for the passkey (332).
   */
  function adopted(view, row) {
    const tier = Object.keys(view.hub_tiers).find((name) => view.claude_tiers[view.hub_tiers[name]] === row.model);
    if (!tier) {
      return null;
    }
    return classChange(settings.routing, row.purpose, {tier, ...(view.efforts.includes(row.effort) ? {effort: row.effort} : {})}, view.defaults[row.purpose]);
  }

  function deviations(view) {
    const rows = view.discovered.filter((row) => row.deviates);
    if (!rows.length) {
      return h("p", {class: "muted"}, "Every discovered source matches the models setting.");
    }
    return h("ul", {class: "models-deviations", "aria-label": "Deviations"}, rows.map((row) => {
      const next = row.adoptable ? adopted(view, row) : null;
      return h("li", {class: "models-deviation", "data-source": row.source, "data-purpose": row.purpose}, h("strong", {}, row.source), ` ${row.purpose}: ${row.value} (resolved ${row.resolved}) `,
        row.adoptable && h("button", {type: "button", class: "btn small", disabled: !next, "data-tip": next ? "Move this work class there under Rules › Routing" : "No claude-code tier resolves to this model",
          on: {click: () => saveModels({routing: next}, `${row.purpose} adopted`)}}, "Adopt"));
    }));
  }

  function drawModels() {
    if (!models.dom) {
      return;
    }
    const view = models.view;
    if (!view) {
      models.dom.replaceChildren(h("p", {class: models.problem ? "audit-warn" : "muted", role: models.problem ? "alert" : null}, models.problem || "Loading models."));
      return;
    }
    const blocks = [modelMatrix(view), h("div", {class: "stack-tight"}, h("h3", {}, "Tiers"), tierMap(view)), h("div", {class: "stack-tight"}, h("h3", {}, "Deviations"), deviations(view))];
    const form = pagedBlocks("models", h("form", {class: "settings stack models-form", "aria-label": "Models"}), blocks,
      [h("div", {class: "toolbar"}, h("button", {type: "submit", class: "btn primary icon-only", "aria-label": "Save models", "data-tip": "Save models"}, icon("bi-floppy")))], {});
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      saveModels({models: formModels(blocks, view)}, "Models saved");
    });
    models.dom.replaceChildren(...(models.problem ? [h("p", {class: "audit-warn", role: "alert"}, models.problem)] : []), ...(view.note ? [h("p", {class: "audit-warn models-note", role: "status"}, view.note)] : []), form);
  }

  /**
   * @returns {HTMLElement} Controls → Models (213): purpose by harness with the tier and effort its work class sets,
   * read-only (350), the editable tier map per provider, and the discovered sources that deviate, a matrix source with
   * an adopt action that moves its work class under Rules › Routing.
   */
  function modelsPanel() {
    models.dom = h("div", {class: "stack"});
    window.setTimeout(fetchModels, 0);
    return h("section", {class: "stack models-panel", "aria-label": "Models"}, models.dom);
  }
