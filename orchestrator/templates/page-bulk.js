  const BULK_OVER = "kvb-orchestrator.match-bulk-over";
  const BULK_HINT = "Accept selected commit cards: a sheet lists what each selected commit card carries, then one passkey signature accepts them all without their seen walk";
  const bulkView = {picked: new Set(), watched: false, slot: null, approval: ""};

  const bulkOver = () => BulkSheet.threshold(stored(BULK_OVER, undefined));
  const bulkOn = () => grantMode() === GRANT_SELECT;
  const bulkCards = () => (Array.isArray(matchView.cards) ? matchView.cards : []).filter((card) => BulkSheet.selectable(card) && !acceptGate(card).disabled);
  const bulkChosen = () => bulkCards().filter((card) => bulkView.picked.has(card.id));

  function bulkWatch() {
    if (!bulkView.watched) {
      bulkView.watched = true;
      bulkView.approval = JSON.stringify(ViewStore.get("approval"));
      ViewStore.on("approval", (approval) => {
        const next = JSON.stringify(approval);
        if (next === bulkView.approval) {
          return;
        }
        bulkView.approval = next;
        bulkPaint();
        drawMatch(true);
      });
    }
  }

  /**
   * @param {Object} card a Match card.
   * @returns {?HTMLElement} in Select mode the checkbox that adds a selectable commit card to the bulk accept or takes
   * it out; null for every other card and outside Select mode.
   */
  function bulkBox(card) {
    bulkPaint();
    if (!bulkOn() || !BulkSheet.selectable(card)) {
      return null;
    }
    const box = h("input", {type: "checkbox", class: "match-bulk-check", "aria-label": `Select ${card.title}`, on: {change: (event) => {
      if (event.target.checked) {
        bulkView.picked.add(card.id);
      } else {
        bulkView.picked.delete(card.id);
      }
      drawMatch(true);
    }}});
    box.checked = bulkView.picked.has(card.id);
    return h("label", {class: "pill match-bulk-pick", "data-tip": "Select: this commit card joins Accept selected commit cards"}, box, "Select");
  }

  /**
   * @returns {HTMLElement} the slot of the Match bar that bulkPaint() fills.
   */
  function bulkBar() {
    bulkView.slot = h("span", {class: "match-bulk-slot"});
    bulkPaint();
    return bulkView.slot;
  }

  function bulkPaint() {
    bulkWatch();
    if (!bulkView.slot) {
      return;
    }
    const count = bulkChosen().length;
    bulkView.slot.replaceChildren(...(bulkOn() ? [h("button", {type: "button", class: "btn small primary match-bulk-accept", ...named(`Accept selected commit cards (${count})`, BULK_HINT), on: {click: bulkSheet}}, icon("bi-check2-all"), `Accept selected commit cards (${count})`)] : []));
  }

  /**
   * @param {Object} card a selected card.
   * @returns {HTMLElement} its row of the sheet: title, files in total, from a merge parent, moved, the rest, then every
   * risky path and every path with a masked block the accept signs unrevealed, each under its own label.
   */
  function bulkRow(card) {
    const found = BulkSheet.tally(card, DiffModes.risky, maskedBlocks);
    const fact = (name, value) => h("div", {class: "bulk-fact", "data-fact": name}, h("dt", {}, name), h("dd", {}, String(value)));
    const listed = (name, label, paths) => (paths.length ? h("div", {class: `bulk-list bulk-${name}`}, h("p", {class: "muted bulk-list-label"}, `${label}: ${paths.length}`),
      h("ul", {class: "mini", "aria-label": label}, paths.map((path) => h("li", {}, revealed(path))))) : null);
    return h("li", {class: "bulk-card", "data-card": card.id},
      h("div", {class: "row"}, pill(card.gate ? `gate ${card.gate}` : "commit", card.gate && card.gate !== "pass" ? "bad" : "ok"), h("strong", {}, revealed(card.title))),
      h("dl", {class: "bulk-facts"}, fact("total", found.total), fact("parent", found.parent), fact("moved", found.moved), fact("rest", found.rest), fact("risky", found.risky.length), fact("masked", found.masked.length)),
      listed("risky", "Risky files", found.risky), listed("masked", "Masked, signed unrevealed", found.masked));
  }

  function bulkSheet() {
    const chosen = bulkChosen();
    const limit = h("input", {type: "number", min: "1", step: "1", class: "field bulk-over", value: String(bulkOver()), "aria-label": "Threshold in files"});
    const over = h("button", {type: "button", class: "btn small", on: {click: () => {
      keep(BULK_OVER, BulkSheet.threshold(Number(limit.value)));
      BulkSheet.over(bulkCards(), bulkOver()).forEach((id) => bulkView.picked.add(id));
      drawMatch(true);
      bulkSheet();
    }}}, `Select all cards over ${bulkOver()} files`);
    const confirm = h("button", {type: "button", class: "btn primary bulk-confirm", disabled: !chosen.length || ui.busy, on: {click: () => {
      closeSheet();
      bulkAccept(chosen);
    }}}, `Accept ${chosen.length}`);
    openSheet(`Accept selected: ${chosen.length}`, [h("p", {class: "muted"}, `One passkey signature accepts every card below, red-gate ones included, without their seen walk. After the click ${undoWords()}.`),
      h("div", {class: "row bulk-threshold"}, limit, over), h("ul", {class: "mini bulk-cards"}, chosen.map(bulkRow)),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), confirm)], true);
  }

  /**
   * @param {Object[]} cards the selected cards: one submit() signs an approval of every card's review, so each gets
   * the proof a single Accept gives; their files count as opened and revealed (BulkSheet.walked()), and once signed the
   * cards leave the deck as after a release (settleRelease()); one that needed no answer any more leaves it without a
   * word to its agent (signPairs()).
   */
  async function bulkAccept(cards) {
    const pairs = cards.map((card) => [card, {verdict: "accept", feedback: "", label: "", hash: card.hash, card, risk: true, noted: false}]);
    const walked = BulkSheet.walked(cards, matchOpenKey);
    const view = {...judgedCards(pairs), opened: new Set([...diffView.opened, ...walked]), revealed: new Set([...revealedKeys(), ...walked])};
    const signed = await signPairs(pairs, `Accept selected: ${decisionWords(cards.length)}`, new Map(cards.map((card) => [card.ref, card.title])), view);
    if (!signed) {
      drawMatch(true);
      return;
    }
    cards.forEach((card) => bulkView.picked.delete(card.id));
    await settleRelease(signed);
  }
