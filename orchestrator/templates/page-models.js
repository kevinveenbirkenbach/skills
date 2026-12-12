  const models = {view: null, problem: "", dom: null};

  async function fetchModels() {
    const found = await getJson("/api/models");
    Object.assign(models, found.ok && found.data ? {view: found.data, problem: ""} : {problem: found.text.slice(0, 200) || "The models did not load."});
    drawModels();
  }

  async function saveModels(next, words) {
    const saved = await saveSettings({...settings, space: savedSpace(), models: next});
    if (saved) {
      toast(words, [], true);
    }
    if (saved !== false) {
      fetchModels();
    }
  }

  function modelSelect(name, label, values, current) {
    return h("select", {class: "field", name, "aria-label": label}, values.map((value) => h("option", {value, selected: value === current}, value)));
  }

  function modelMatrix(view) {
    const head = h("tr", {}, h("th", {scope: "col"}, "Purpose"), h("th", {scope: "col"}, "Tier"), h("th", {scope: "col"}, "Effort"), view.harnesses.map((harness) => h("th", {scope: "col"}, harness)));
    const rows = Object.entries(view.config.purposes).map(([purpose, entry]) => h("tr", {"data-purpose": purpose}, h("th", {scope: "row"}, purpose),
      h("td", {}, modelSelect(`tier-${purpose}`, `${purpose} tier`, view.tiers, entry.tier)), h("td", {}, modelSelect(`effort-${purpose}`, `${purpose} effort`, view.efforts, entry.effort)),
      view.harnesses.map((harness) => h("td", {"data-harness": harness}, view.resolved[purpose][harness].model || h("span", {class: "muted"}, "unset")))));
    return h("div", {class: "data-scroll"}, h("table", {class: "table models-matrix"}, h("thead", {}, head), h("tbody", {}, rows)));
  }

  function tierMap(view) {
    const rows = Object.entries(view.config.tiers).map(([owner, mapping]) => h("tr", {}, h("th", {scope: "row"}, owner),
      view.tiers.map((tier) => h("td", {}, tier in mapping ? h("input", {class: "field", name: `model-${owner}-${tier}`, "data-no-history": "a model id is edited in place, never recalled", "aria-label": `${owner} ${tier} model`, value: mapping[tier]}) : h("span", {class: "muted"}, view.claude_tiers[tier] || "-")))));
    return h("div", {class: "data-scroll"}, h("table", {class: "table models-tiers"}, h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Provider"), view.tiers.map((tier) => h("th", {scope: "col"}, tier)))), h("tbody", {}, rows)));
  }

  function formModels(blocks, view) {
    const fields = new Map(blocks.flatMap((block) => [...block.querySelectorAll("[name]")]).map((field) => [field.name, field]));
    const value = (name) => fields.get(name).value;
    return {
      purposes: Object.fromEntries(Object.keys(view.config.purposes).map((purpose) => [purpose, {tier: value(`tier-${purpose}`), effort: value(`effort-${purpose}`)}])),
      tiers: Object.fromEntries(Object.entries(view.config.tiers).map(([owner, mapping]) => [owner, Object.fromEntries(Object.keys(mapping).map((tier) => [tier, value(`model-${owner}-${tier}`).trim()]))])),
    };
  }

  /**
   * @param {Object} view the /api/models answer.
   * @param {Object} row one discovered source that deviates.
   * @returns {Object|null} the models setting with the row's purpose on the claude-code tier whose model is the row's,
   * null when no tier resolves to it.
   */
  function adopted(view, row) {
    const tier = view.tiers.find((name) => view.claude_tiers[name] === row.model);
    if (!tier) {
      return null;
    }
    const effort = view.efforts.includes(row.effort) ? row.effort : view.config.purposes[row.purpose].effort;
    return {...view.config, purposes: {...view.config.purposes, [row.purpose]: {tier, effort}}};
  }

  function deviations(view) {
    const rows = view.discovered.filter((row) => row.deviates);
    if (!rows.length) {
      return h("p", {class: "muted"}, "Every discovered source matches the models setting.");
    }
    return h("ul", {class: "models-deviations", "aria-label": "Deviations"}, rows.map((row) => {
      const next = adopted(view, row);
      return h("li", {class: "models-deviation", "data-source": row.source, "data-purpose": row.purpose}, h("strong", {}, row.source), ` ${row.purpose}: ${row.value} (resolved ${row.resolved}) `,
        row.adoptable && h("button", {type: "button", class: "btn small", disabled: !next, title: next ? "" : "No claude-code tier resolves to this model", on: {click: () => saveModels(next, `${row.purpose} adopted`)}}, "Adopt"));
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
      [h("div", {class: "toolbar"}, h("button", {type: "submit", class: "btn primary icon-only", "aria-label": "Save models", "data-tip": "Save models"}, icon("bi-floppy")))]);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      saveModels(formModels(blocks, view), "Models saved");
    });
    models.dom.replaceChildren(...(models.problem ? [h("p", {class: "audit-warn", role: "alert"}, models.problem)] : []), form);
  }

  /**
   * @returns {HTMLElement} Controls → Models (213): purpose by harness with tier and effort, the tier map per
   * provider, and the discovered sources that deviate, each with an adopt action.
   */
  function modelsPanel() {
    models.dom = h("div", {class: "stack"});
    window.setTimeout(fetchModels, 0);
    return h("section", {class: "stack models-panel", "aria-label": "Models"}, models.dom);
  }
