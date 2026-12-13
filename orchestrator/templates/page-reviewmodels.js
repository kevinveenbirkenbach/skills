  const REVIEW_TIERS = [["small", "SMALL"], ["medium", "MEDIUM"], ["full", "FULL"]];
  const REVIEW_LENSES = [["reviewer", "Reviewer (standards and legal)", ["small"]], ["standards", "Standards", ["medium", "full"]], ["legal", "Legal", ["medium", "full"]], ["skeptic", "Skeptic", ["small", "medium", "full"]], ["blocker", "Blocker skeptic", ["small", "medium", "full"]]];
  const HARNESS_NAME = /^[a-z0-9][a-z0-9-]{0,39}$/;
  const MODEL_NAME = /^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}$/;

  /**
   * @param {Object} saved {lines, harnesses, queued?}: the review section of the settings (requirements 159, 257); queued is kept as saved.
   * @returns {Object} {root, value}: the editor and a reader of the table it holds now.
   */
  function reviewModels(saved) {
    const table = JSON.parse(JSON.stringify(saved));
    const lines = h("input", {class: "field review-lines", type: "number", min: 1, max: 100000, step: 1, value: table.lines, required: true, "aria-label": "MEDIUM above this many changed lines"});
    const harness = h("select", {class: "field review-harness", "aria-label": "Harness"});
    const models = h("input", {class: "field review-model-list", type: "text", "aria-label": "Models of this harness, comma separated", "data-no-history": "a model list is edited in place, never recalled"});
    const added = h("input", {class: "field review-new-harness", type: "text", placeholder: "new harness, e.g. aider", "aria-label": "New harness name", "data-no-history": "a harness name is typed once"});
    const grid = h("div", {class: "review-grid", role: "table", "aria-label": "Model per tier and lens"});
    const note = h("p", {class: "muted", "aria-live": "polite"});
    const current = () => table.harnesses[harness.value];
    const fillHarnesses = (pick) => {
      harness.replaceChildren(...Object.keys(table.harnesses).map((name) => h("option", {value: name, selected: name === pick}, name)));
    };
    const pickCell = (tier, lens) => {
      const entry = current();
      const chosen = (entry.lenses[tier] || {})[lens] || "";
      const select = h("select", {class: "field", "aria-label": `${lens} model for ${tier}`, "data-tier": tier, "data-lens": lens},
        h("option", {value: "", selected: !chosen}, "harness default"), ...entry.models.map((model) => h("option", {value: model, selected: model === chosen}, model)));
      select.addEventListener("change", () => {
        const row = {...(entry.lenses[tier] || {})};
        if (select.value) {
          row[lens] = select.value;
        } else {
          delete row[lens];
        }
        entry.lenses[tier] = row;
      });
      return select;
    };
    const drawGrid = () => {
      const head = h("div", {class: "review-row review-head", role: "row"}, h("span", {role: "columnheader"}, "Lens"), ...REVIEW_TIERS.map(([, label]) => h("span", {role: "columnheader"}, label)));
      const rows = REVIEW_LENSES.map(([lens, label, tiers]) => h("div", {class: "review-row", role: "row"}, h("span", {role: "rowheader"}, label),
        ...REVIEW_TIERS.map(([tier]) => h("span", {role: "cell"}, tiers.includes(tier) ? pickCell(tier, lens) : h("span", {class: "muted"}, "–")))));
      grid.replaceChildren(head, ...rows);
      models.value = current().models.join(", ");
    };
    models.addEventListener("change", () => {
      const list = [...new Set(models.value.split(",").map((part) => part.trim()).filter(Boolean))];
      const bad = list.filter((model) => !MODEL_NAME.test(model));
      if (bad.length) {
        note.textContent = `Not a model name: ${bad.join(", ")}`;
        return;
      }
      const entry = current();
      entry.models = list;
      entry.lenses = Object.fromEntries(Object.entries(entry.lenses).map(([tier, row]) => [tier, Object.fromEntries(Object.entries(row).filter(([, model]) => list.includes(model)))]));
      note.textContent = "";
      drawGrid();
    });
    harness.addEventListener("change", drawGrid);
    const add = h("button", {type: "button", class: "btn small icon-only review-add-harness", "aria-label": "Add harness", "data-tip": "Add harness: the name typed beside it", on: {click: () => {
      const name = added.value.trim();
      if (!HARNESS_NAME.test(name) || table.harnesses[name]) {
        note.textContent = table.harnesses[name] ? `${name} is listed already` : "A harness name is lower case letters, digits and dashes";
        return;
      }
      table.harnesses[name] = {models: [], lenses: {}};
      added.value = "";
      note.textContent = "";
      fillHarnesses(name);
      drawGrid();
    }}}, icon("bi-plus-lg"));
    fillHarnesses(Object.keys(table.harnesses)[0]);
    drawGrid();
    const root = h("section", {class: "review-models"}, h("h3", {}, "Code review"),
      h("p", {class: "muted"}, "kvb-code-review picks SMALL for a push of few lines, MEDIUM for more lines or a risky path, FULL for a merge into the default branch or a release; here you set which model each lens runs on, per harness. A lens left on the harness default runs on that harness's own default model. The table holds model names only."),
      h("div", {class: "grid"}, h("label", {}, "MEDIUM above lines", lines), h("label", {}, "Harness", harness), h("label", {}, "Models of this harness", models)),
      grid,
      h("div", {class: "review-add"}, added, add),
      note);
    return {root, value: () => ({lines: Number(lines.value), harnesses: table.harnesses, queued: table.queued})};
  }
