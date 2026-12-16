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
   * @param {Object} card an agent Match card.
   * @returns {HTMLElement[]} what it is about (382): its title, then a commit card's message without its subject line,
   * which the title already shows, or an ask card's message file.
   */
  function matchLead(card) {
    const lines = (card.message || "").split("\n");
    const body = card.kind === "commit" && [card.title, card.title_full].includes(lines[0].trim()) ? lines.slice(1).join("\n").replace(/^\s*\n/, "") : card.message;
    return [h("h2", {class: "match-title", "data-full": revealed(card.title_full || card.title)}, revealed(card.title)),
      card.kind === "commit" && body ? h("pre", {class: "commit-message", title: "The commit message approval.py commit records, bound by the review digest"}, revealedLines(body)) : null,
      card.kind === "ask" && card.message ? h("pre", {class: "commit-message"}, revealedLines(card.message)) : null];
  }

  /**
   * @param {Object} card an agent Match card.
   * @returns {HTMLElement[]} where it lives and what binds it (382): the place row, a resolution's upstream warning, a
   * commit card's parent and a stale card's reason, each null where it does not apply.
   */
  function matchFacts(card) {
    const counted = card.kind === "commit" && card.view === "resolution" && card.upstream ? card.upstream : "";
    return [placeRow(card),
      counted ? h("p", {class: "commit-upstream", "data-tone": "warn", "data-view": card.view, title: `Bound by the review digest: ${card.upstream}`}, icon("bi-exclamation-triangle"), SignItems.viewWords(card.parent || "", card.view, card.upstream)) : null,
      card.kind === "commit" ? h("p", {class: "muted commit-parent", "data-view": card.view || null, title: `The parent commit the diff is drawn against, bound by the review digest: ${card.parent || "none, first commit"}`}, (counted ? `merge of ${card.parent.split(" ").slice(1).map((sha) => sha.slice(0, 12)).join(", ")} into ${card.parent.slice(0, 12)}` : SignItems.viewWords(card.parent || "", card.view || "", "")) || (card.parent ? `parent ${card.parent.slice(0, 12)}` : "first commit")) : null,
      card.stale ? h("p", {class: "match-stale"}, icon("bi-exclamation-triangle"), revealed(card.stale_reason)) : null];
  }
