  const diffsTab = {dom: null};

  async function saveDiffs(next, words) {
    if (await saveSettings({...settings, space: savedSpace(), diffs: next})) {
      toast(words, [], true);
      drawDiffs();
      drawMatch();
      drawInbox();
    }
  }

  function currentDiffs() {
    return {...Object.fromEntries(DiffModes.KINDS.map(([kind]) => [kind, DiffModes.DEFAULT])), threshold: DiffModes.THRESHOLD, ...(settings.diffs || {})};
  }

  /**
   * @param {string} kind a card kind of DiffModes.KINDS.
   * @param {string} label its name.
   * @param {string} glyph its icon.
   * @param {object} diffs the current settings.diffs.
   * @returns {HTMLElement} the kind's row: its name and one icon per mode of DiffModes.MODES, each with its meaning in
   * the tooltip; a click saves the mode to the hub at once.
   */
  function diffKindRow(kind, label, glyph, diffs) {
    const modes = h("div", {class: "segmented diff-modes", role: "group", "aria-label": `${label} diffs`}, DiffModes.MODES.map(([mode, name, glyphName, hint]) => h("button", {
      type: "button", class: "icon-only", "data-mode": mode, "aria-pressed": String(diffs[kind] === mode), ...named(`${label}: ${name}`, `${name}: ${hint}`),
      on: {click: () => saveDiffs({...diffs, [kind]: mode}, `${label} diffs: ${name}`)},
    }, icon(glyphName))));
    return h("div", {class: "diff-kind", "data-kind": kind}, h("span", {class: "diff-kind-name", title: `${label} cards: when their diff shows`}, icon(glyph), label), modes);
  }

  function drawDiffs() {
    if (!diffsTab.dom) {
      return;
    }
    const diffs = currentDiffs();
    const threshold = h("input", {type: "number", class: "field", min: "1", max: "100000", step: "1", value: String(diffs.threshold), ...named("Fold above lines", "A diff over this many changed lines starts folded, whatever the mode")});
    threshold.addEventListener("change", () => {
      const lines = Number(threshold.value);
      if (Number.isInteger(lines) && lines >= 1 && lines <= 100000) {
        saveDiffs({...diffs, threshold: lines}, `Diffs fold above ${lines} lines`);
      }
    });
    diffsTab.dom.replaceChildren(...DiffModes.KINDS.map(([kind, label, glyph]) => diffKindRow(kind, label, glyph, diffs)),
      h("label", {class: "diff-kind"}, h("span", {class: "diff-kind-name"}, icon("bi-rulers"), "Fold above"), threshold));
  }

  /**
   * @returns {HTMLElement} the Diffs tab of Controls (requirements 182 and 231): per card kind when its diff shows.
   */
  function diffsPanel() {
    diffsTab.dom = h("div", {class: "stack diff-kinds"});
    drawDiffs();
    return h("section", {class: "stack diffs-panel", "aria-label": "Diffs"}, diffsTab.dom);
  }
