  /**
   * @returns {Array<Object>} the released rows with their ReleaseStates.rowState() (204) read from the inbox now, their
   * stamp (230) and settled, the time a done row was first seen done; a done row leaves RELEASE_FADE ms after that, a
   * failed one keeps its exit code, also once the inbox drops its item, until dismissed, and one that never started
   * leaves at once, as its card comes back into the deck with the reason (cardsBack()). A check follows every
   * RELEASE_TICK ms while a row waits, is signed or runs, else when the next done row fades or the release card's
   * linger ends.
   */
  function releasedRows() {
    const now = Date.now();
    const rows = [...matchView.released].map(([id, row]) => {
      const item = row.phase === "key" ? null : state.inbox.find((entry) => keyOf(entry) === id);
      const found = row.failed || ReleaseStates.rowState(row.phase, row.card.kind === "command", item);
      row.failed = found.name === "failed" ? found : null;
      row.settled = found.name === "done" ? row.settled || now : 0;
      return {...row, state: found, stamp: ReleaseStates.stamp(found)};
    });
    const faded = rows.filter((row) => row.settled && now - row.settled >= RELEASE_FADE);
    const refused = rows.filter((row) => row.state.name === "refused");
    [...faded, ...refused].forEach((row) => matchView.released.delete(row.card.id));
    if (refused.length) {
      cardsBack(refused.map((row) => row.card));
    }
    const kept = rows.filter((row) => !faded.includes(row) && !refused.includes(row));
    const open = kept.some(({state: found}) => found.name !== "done" && found.name !== "failed");
    const wake = Math.min(open ? RELEASE_TICK : Infinity, ...kept.filter((row) => row.settled).map((row) => row.settled + RELEASE_FADE - now), matchView.lingers > now ? matchView.lingers - now : Infinity);
    window.clearTimeout(matchView.releaseTick);
    matchView.releaseTick = Number.isFinite(wake) ? window.setTimeout(() => drawMatch(), Math.max(0, wake)) : null;
    return kept;
  }

  /**
   * @param {Array<Object>} cards the released cards whose jobs never started.
   * Names each and reads the deck again, which lists them with the reason (card.refused).
   */
  function cardsBack(cards) {
    cards.forEach((card) => toast(`Not started: ${rowTitle(card)}`, ["Its card comes back into the deck and says why."], false));
    fetchMatch(true);
  }

  /**
   * @param {Object} card a released card.
   * @param {Object} found its ReleaseStates.rowState().
   * @returns {HTMLElement} its state pill with the decision select's size (273), a plain status without a button's
   * role, click or key; the ✋ Needs you stamp (277) instead while its job waits for the operator, which keeps its click.
   */
  function releasePill(card, found) {
    const needs = found.name === "needs" ? needsOf(card.ref) : null;
    return needs ? needsStamp(needs, "pill match-release-state match-verdict-size")
      : h("span", {class: "pill match-release-state match-verdict-size", "data-tone": found.tone, "data-moving": String(Boolean(found.moving)), role: "status", ...named(found.label)}, releaseChip(found));
  }

  /**
   * @param {Object} row a releasedRows() row.
   * @returns {HTMLElement} its row on the release card: its releasePill() sits in the decision column, and a failed
   * row's Dismiss takes the column of Back to the stack.
   */
  function releasedRow({card, state: found}) {
    const [kindName, kindTone, kindIcon] = MATCH_KINDS[card.kind] || [card.kind, "neutral", "bi-collection"];
    const slot = () => h("span", {class: "match-decision-slot", "aria-hidden": "true"});
    const dismiss = found.name === "failed" ? iconBtn("bi-x-lg", "Dismiss", "btn small ghost match-release-dismiss", () => {
      matchView.released.delete(card.id);
      drawMatch(true);
    }, `Dismiss: ${rowTitle(card)} leaves the release card`) : slot();
    return h("li", {class: "match-decision", "data-card": card.id, "data-release": found.name, "data-manual": String(found.name === "needs" || found.name === "failed"), "data-focused": String(matchView.releaseAt === card.id)},
      h("div", {class: "row"}, agentFace(card.agent || "-", false), h("span", {class: "pill match-decision-kind", "data-tone": kindTone, "data-tip": kindName}, icon(kindIcon), h("span", {class: "match-decision-kind-name"}, kindName)),
        h("strong", {class: "match-decision-title", "data-full": revealed(rowTitle(card))}, revealed(rowTitle(card))), slot(), releasePill(card, found), slot(), dismiss));
  }

  /**
   * @param {Object} found a ReleaseStates.rowState().
   * @returns {Array<HTMLElement|string>} the pill's content: the turning key alone for an iconOnly state (222), else
   * its mark and its pill word (273), the mark the hub's hourglass with running sand for the moving state, its symbol
   * for every other.
   */
  function releaseChip(found) {
    if (found.iconOnly) {
      return [icon("bi-key", "turning-key")];
    }
    const mark = found.moving ? h("span", {class: "release-glass", "aria-hidden": "true"}, glassFace()) : h("span", {"aria-hidden": "true"}, found.symbol);
    return [mark, h("span", {class: "match-verdict-text"}, found.pill)];
  }

  /**
   * @param {Array<object>} cards the cards in stack order.
   * @param {number} open how many cards wait undecided behind it.
   * @param {Array<Object>} shown the releasedRows() of this draw.
   * @returns {object} card: the release card, front card of the deck with one row per card (230), its decision until
   * the release and its release state after; actions: its row of the deck, Cancel on the left, Skip, Release on the
   * right; its moves (D or a right swipe releases, A, W or a left swipe skips to the next card, Shift+D runs
   * acceptRisks()) mirrored in matchView.release for the keys.
   */
  function releaseCard(cards, open, shown) {
    const picked = decided(cards);
    const plan = releasePlan(picked);
    const held = plan.held.length;
    const bad = plan.bad.length;
    const count = plan.lone.length + plan.rest.length + plan.dismissals.length + plan.gone.length + matchView.backlog.length;
    const badWhy = plan.bad.map(([card, decision]) => `${rowTitle(card)}: ${unreleasable(card, decision)}`).join("\n");
    const heldWhy = `Left out: ${held === 1 ? "one red-gate commit waits" : `${held} red-gate commits wait`} for your risk accept or its way back to the stack.\n${plan.held.map(([card]) => rowTitle(card)).join("\n")}`;
    const signatures = plan.lone.length ? `${plan.lone.length === 1 ? "The risk-accepted commit gets its own" : `Each of the ${plan.lone.length} risk-accepted commits gets its own`} passkey signature first, then one signature releases the rest` : "One passkey signature releases every decision";
    const run = () => releaseMatch(cards);
    const skip = open ? () => {
      logStep(RELEASE);
      toBack(RELEASE);
      drawMatch(true);
    } : null;
    const leftOut = [...(held ? [`${heldWhy}\nShift+D accepts every waiting risk.`] : []), ...(bad ? [`Left out until changed or dropped:\n${badWhy}`] : [])].join("\n");
    const releaseHint = count ? `Release (swipe right): ${signatures}; after each signature ${undoWords()}.${leftOut ? `\n${leftOut}` : ""}` : leftOut || "Nothing to release yet.";
    const rows = ReleaseStates.rowsByCard(shown, picked);
    const button = ReleaseStates.buttonState(shown.map(({state}) => state.name), count);
    const word = button.name === "release" ? "Release" : button.iconOnly ? button.label : `${button.symbol} ${button.label}`;
    const buttonHint = button.name === "release" ? releaseHint : button.iconOnly ? button.label : `${button.label}: one signature at a time, the rows show each state.`;
    const release = matchAct("match-release", "bi-key", word, revealed(buttonHint), button.disabled || matchView.releasing || !count || Boolean(held), button.disabled || held ? null : run, "match-accept", Boolean(button.iconOnly));
    release.dataset.state = button.name;
    release.setAttribute("aria-disabled", String(Boolean(bad) || button.disabled));
    const skipHint = open ? `Skip: on to the next card, the release card to the back (A, swipe left); Backspace undoes the last step` : "Skip: no other card waits";
    const cancel = matchAct("match-drop", "bi-x-lg", "Cancel", revealed(bad ? `Cancel: drop the ${bad === 1 ? "row" : `${bad} rows`} that cannot be released, and their cards leave the deck.\n${badWhy}` : "Cancel: no row is blocked, nothing to drop."), !bad, () => dropUnreleasable(plan.bad));
    const article = h("article", {class: "card match-card front match-release-card match-overview", "data-card": "release", "aria-label": "Release card: the decisions"},
      h("header", {class: "match-head"}, matchTools(null), h("h2", {class: "match-title"}, icon("bi-key"), "Release"),
        h("p", {class: "muted match-release-hint"}, [count ? "D or a right swipe releases" : "", held ? "Shift+D accepts every waiting risk" : "", open ? "A, Q or a left swipe skips to the next card" : "", "Backspace undoes the last step."].filter(Boolean).join("; "))),
      h("div", {class: "match-body data-scroll"},
        h("p", {class: "muted"}, "Nothing has run yet. Accepted commits get the operator's signature for their exact tree, accepted commands run once as jobs under Waits on Operator, accepted asks are granted, every picked option and every rejection goes to its agent by radio call, every dropped expired card or failed row is dismissed in the hub for every browser without a message."),
        rows.length ? h("ol", {class: "match-decisions"}, rows.map((row) => (row.released ? releasedRow(row.released) : overviewRow(row.card, row.decision)))) : h("p", {class: "muted"}, "No decision yet."),
        matchView.backlog.length ? h("p", {class: "match-backlog", "data-tip": revealed(matchView.backlog.map((card) => `${card.agent || "-"}: ${card.title}: ${backlogWhy(card)}`).join("\n"))}, `↩ ${matchView.backlog.length} only their agents can fix go back to them with this release`) : null));
    paint(article, "release");
    matchView.release = {accept: (count || bad) && !held ? run : null, reject: skip, later: skip, acceptAll: () => acceptRisks(plan.held)};
    draggable(article, matchView.release, () => false);
    return {card: article, actions: h("div", {class: "match-actions"}, cancel, matchAct("match-skip", "bi-arrow-up", "Skip", skipHint, !skip, skip, "match-later"), release)};
  }

  /**
   * @param {object} card a decided card.
   * Logs the step for Backspace and withdraws that one card's verdict.
   */
  function withdrawVerdict(card) {
    logStep(card.id);
    matchView.decisions.delete(card.id);
    refusedIds.delete(card.ref);
  }

  /**
   * @param {object} card a decided card of the release overview.
   * Withdraws its verdict and makes it the front card; every other verdict and the rest of the order stay.
   */
  function reopenCard(card) {
    withdrawVerdict(card);
    toFront(card.id);
    drawMatch(true);
  }
