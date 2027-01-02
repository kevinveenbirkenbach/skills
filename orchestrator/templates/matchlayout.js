  /**
   * @param {Object} card an agent Match card.
   * @returns {?HTMLElement} the score group of its head (382): a commit card's ring when its score block holds an
   * overall score, then its metric chips but the overall one the ring already shows; a free score line without chips
   * as one pill; null for a card without a score, never an empty ring.
   */
  function matchScore(card) {
    const metrics = card.metrics || [];
    const scored = card.kind === "commit" && metrics.length ? ScoreRing.fromChips(metrics) : null;
    const ring = scored && scored.overall !== null ? scoreRing(scored.overall, scored.subs, card.title) : null;
    const chips = metrics.filter((metric) => !ring || metric.id !== "score");
    const shown = chips.length ? h("ul", {class: "match-metrics", "aria-label": "Scores"}, chips.map((metric) => h("li", {class: "match-metric", "data-metric": metric.id, title: revealed(`${metric.label}: ${metric.value}`)},
      h("span", {"aria-hidden": "true"}, metric.emoji), h("span", {class: "match-metric-label"}, metric.label), h("strong", {}, revealed(metric.value)))))
      : card.score && !metrics.length ? h("span", {class: "pill", "data-tone": "neutral"}, revealed(card.score)) : null;
    return ring || shown ? h("div", {class: "match-score", "aria-label": "Score"}, ring, shown) : null;
  }

  /**
   * @returns {HTMLElement} the size button of a card head (393 decision 3): a click, or Shift+F on the Match page, moves
   * Normal, Wide, Full and back to Normal (cycleSize()); its icon shows the current mode, one dot per mode the step.
   */
  function sizeButton() {
    const [mode, home] = [sizeMode(), matchHome()];
    const face = MatchSize.face(mode, home);
    return h("button", {type: "button", class: "btn small ghost match-size", "data-mode": mode, ...named(face.label, home ? face.tip : Shortcuts.hint("match-full", face.tip)), on: {click: cycleSize}},
      icon(face.icon), h("span", {class: "match-size-dots", "aria-hidden": "true"}, face.dots.map((dot) => h("i", {"data-mode": dot.mode, "data-on": String(dot.on)}))));
  }

  /**
   * @param {?Object} card an agent Match card, null for a head without Audit: a GitHub, release or file-mode head.
   * @returns {HTMLElement} the head's tool group of equal round buttons (393 decision 4): the size button, then Audit,
   * which opens the card's audit database rows and which a bind card lacks; drawMatch() puts the eye between them.
   */
  function matchTools(card) {
    const audited = card && card.kind !== "bind" ? h("button", {type: "button", class: "btn small ghost icon-only match-audit", ...named("Audit", `Audit: the audit database rows of ${card.id}`), on: {click: (event) => {
      event.stopPropagation();
      audit.q = card.id;
      go(AUDIT_VIEW[0], null);
    }}}, icon("bi-receipt")) : null;
    const group = h("div", {class: "match-tools", role: "group", "aria-label": "Card tools"}, sizeButton(), audited);
    return group;
  }

  /**
   * @param {Object} card an agent Match card.
   * @returns {HTMLElement[]} what it is about (382): its title in full and wrapped (393 decision 1), the hub's cut title
   * only without a full one, a command card's reason in one sentence, a decision's question as questionParts(), then a commit card's message without its subject line, which the title already shows, or
   * an ask card's message file.
   */
  function matchLead(card) {
    const lines = (card.message || "").split("\n");
    const body = card.kind === "commit" && [card.title, card.title_full].includes(lines[0].trim()) ? lines.slice(1).join("\n").replace(/^\s*\n/, "") : card.message;
    const title = card.kind === "command" ? card.title : card.title_full || card.title;
    return [...(card.kind === "decision" ? questionParts(title, "h2", "match-title", card.agent) : [h("h2", {class: "match-title"}, revealed(title))]),
      card.kind === "commit" && body ? h("pre", {class: "commit-message", title: "The commit message approval.py commit records, bound by the review digest"}, revealedLines(body)) : null,
      card.kind === "ask" && card.message ? h("pre", {class: "commit-message"}, revealedLines(card.message)) : null];
  }

  /**
   * @param {Object} card a command card.
   * @returns {string} its reason without the sentence its title shows already, "" for none.
   */
  function restOfReason(card) {
    const reason = card.reason || "";
    return reason.startsWith(card.title) ? reason.slice(card.title.length).trim() : reason;
  }

  /**
   * @param {string} reason why a card is there, as its agent wrote it, "" or "-" for none.
   * @returns {?HTMLElement} it drawn like the question of a card, so its links and files open with a click, in one box that scrolls, so the command follows close behind a long reason.
   */
  const reasonParts = (reason) => (reason && reason !== "-" ? h("div", {class: "match-reasons"}, questionParts(reason, "p", "match-reason", "")) : null);

  /**
   * @param {Object} card an agent Match card.
   * @returns {HTMLElement[]} where it lives and what binds it (382): the place row, a resolution's upstream warning, a
   * commit card's parent, the files a commit card shows no patch of and why (card.unshown), a stale card's reason, and
   * why the last approval of a command card did not start it (card.refused), and why a commit question can only be
   * answered in the editor (card.undrawn), and the lenses of its review read in the cloud (530), each null where it does not apply.
   */
  function matchFacts(card) {
    const counted = card.kind === "commit" && card.view === "resolution" && card.upstream ? card.upstream : "";
    return [placeRow(card),
      counted ? h("p", {class: "commit-upstream", "data-tone": "warn", "data-view": card.view, title: `Bound by the review digest: ${card.upstream}`}, icon("bi-exclamation-triangle"), SignItems.viewWords(card.parent || "", card.view, card.upstream)) : null,
      card.kind === "commit" ? h("p", {class: "muted commit-parent", "data-view": card.view || null, title: `The parent commit the diff is drawn against, bound by the review digest: ${card.parent || "none, first commit"}`}, (counted ? `merge of ${card.parent.split(" ").slice(1).map((sha) => sha.slice(0, 12)).join(", ")} into ${card.parent.slice(0, 12)}` : SignItems.viewWords(card.parent || "", card.view || "", "")) || (card.parent ? `parent ${card.parent.slice(0, 12)}` : "first commit")) : null,
      card.unshown ? h("p", {class: "commit-unshown", "data-tone": "warn"}, icon("bi-eye-slash"), revealed(card.unshown)) : null,
      card.stale ? h("p", {class: "match-stale"}, icon("bi-exclamation-triangle"), revealed(card.stale_reason)) : null,
      card.refused ? h("p", {class: "match-stale match-refused"}, icon("bi-arrow-counterclockwise"), revealed(`Not started: ${card.refused}`)) : null,
      card.undrawn ? h("p", {class: "match-stale match-undrawn"}, icon("bi-eye-slash"), revealed(`${card.undrawn}.`)) : null,
      card.cloud_lenses ? h("p", {class: "muted match-cloud-lenses"}, icon("bi-cloud"), ` Read in the cloud: ${card.cloud_lenses.join(", ")}`) : null];
  }
