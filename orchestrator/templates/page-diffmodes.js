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
      h("label", {class: "diff-kind"}, h("span", {class: "diff-kind-name"}, icon("bi-rulers"), "Fold above"), threshold), neverRow(diffs));
  }

  /**
   * @param {object} diffs the current settings.diffs.
   * @returns {HTMLElement} the never-diff list: one glob per line (* any run of characters, ? one, matched against the
   * whole path, case-insensitively); a binary file it lists never shows a patch, only its size and sha256, and Accept
   * signs it bound by the reviewed tree. A change saves the list to the hub, which mirrors it to the diff builders.
   */
  function neverRow(diffs) {
    const never = h("textarea", {class: "field never-diff", rows: "6", spellcheck: "false", "data-no-history": "a settings list is edited in place, never recalled", ...named("Never diff", "One glob per line, e.g. *.glb or assets/models/*: a binary file it matches never shows a patch, only its size and sha256; a file that reads as text, or a listed kind without its magic bytes, always shows")});
    never.value = (diffs.never || []).join("\n");
    never.addEventListener("change", () => {
      const globs = [...new Set(never.value.split("\n").map((line) => line.trim()).filter(Boolean))];
      saveDiffs({...diffs, never: globs}, `Never diff: ${globs.length} globs`);
    });
    return h("label", {class: "diff-kind never-diff-row"}, h("span", {class: "diff-kind-name"}, icon("bi-eye-slash"), "Never diff"), never);
  }

  /**
   * @returns {HTMLElement} the Diffs tab of Controls (requirements 182 and 231): per card kind when its diff shows, the
   * fold threshold and the never-diff list.
   */
  function diffsPanel() {
    diffsTab.dom = h("div", {class: "stack diff-kinds"});
    drawDiffs();
    return h("section", {class: "stack diffs-panel", "aria-label": "Diffs"}, diffsTab.dom);
  }
