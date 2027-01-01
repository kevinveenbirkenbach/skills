  const reviewDrawn = new WeakMap();

  const reviewMark = (spec, word) => h("span", {class: "pill review-state", "data-tone": spec.tone}, icon(spec.icon), word);

  /**
   * @param {Object} lens a lens {name, state, minutes, reason} of a review run.
   * @returns {HTMLElement} its row: the icon and word of its state, its name, its minutes and the reason of a skipped one.
   */
  function reviewLens(lens) {
    return h("li", {class: "review-lens", "data-lens": revealed(lens.name), "data-state": lens.state},
      reviewMark(ReviewRuns.LENSES[lens.state], lens.state), h("span", {class: "review-lens-name"}, revealed(lens.name)), h("span", {class: "review-minutes"}, ReviewRuns.minutes(lens.minutes)), lens.reason ? h("span", {class: "review-reason"}, revealed(lens.reason)) : null);
  }

  /**
   * @param {Object} run a stamped review run.
   * @returns {HTMLElement} its verdict and when it got its stamp.
   */
  function reviewVerdict(run) {
    const at = Date.parse(run.stamped) / 1000;
    return h("p", {class: "review-line"}, h("span", {class: "pill review-state", "data-tone": ReviewRuns.VERDICTS[run.verdict]}, icon(ReviewRuns.RUNS.stamped.icon), revealed(run.verdict)),
      h("span", {}, "Review stamped ", Number.isFinite(at) ? when(at) : ReviewRuns.NONE));
  }

  /**
   * @param {Object} run a review run.
   * @returns {HTMLElement} the strip of a Match card whose commits the run reviews (351): for a stamped run its verdict,
   * else its state, the RAM it booked against the most it took, the wait chip of a waiting one and one row per lens.
   */
  function reviewStrip(run) {
    if (run.state === "stamped") {
      return h("div", {class: "review-strip", role: "group", "aria-label": "Review run", "data-run-state": run.state}, reviewVerdict(run));
    }
    const spec = ReviewRuns.RUNS[run.state];
    return h("div", {class: "review-strip", role: "group", "aria-label": "Review run", "data-run-state": run.state},
      h("p", {class: "review-line"}, h("strong", {}, "Review"), run.state === "waiting" ? h("span", {class: "pill review-state review-wait", "data-tone": "warn"}, icon(spec.icon), revealed(ReviewRuns.waits(run))) : reviewMark(spec, spec.word),
        h("span", {class: "review-ram"}, `RAM booked / peak ${ReviewRuns.ram(run, bytesText)}`)),
      run.lenses.length ? h("ul", {class: "review-lenses", "aria-label": "Lenses"}, run.lenses.map(reviewLens)) : null);
  }

  /**
   * @param {HTMLElement} slot the review slot of a Match card.
   * @param {Object} card its card.
   * Draws the strip of the run that reviews what the card sends, nothing without one, and leaves a slot alone whose run
   * did not change.
   */
  function fillReview(slot, card) {
    const run = ReviewRuns.matched(card, state.review_runs || []);
    const sig = JSON.stringify(run);
    if (reviewDrawn.get(slot) !== sig) {
      reviewDrawn.set(slot, sig);
      slot.replaceChildren(...(run ? [reviewStrip(run)] : []));
    }
  }

  /**
   * @param {Object} card a Match card.
   * @returns {HTMLElement} its review slot, which paintReviews() keeps up to date, so a lens that goes on never redraws
   * the card under the operator's hands.
   */
  function reviewSlot(card) {
    const slot = h("div", {class: "review-slot", "data-review-card": card.id});
    fillReview(slot, card);
    return slot;
  }

  function paintReviews(cards) {
    for (const slot of document.querySelectorAll("[data-review-card]")) {
      const card = cards.get(slot.dataset.reviewCard);
      if (card) {
        fillReview(slot, card);
      }
    }
  }

  /**
   * @returns {Object[]} the review runs the queue holds, without those whose job the Queue page hides: a hidden agent's
   * and one the shared filter's Status and Kind leave out.
   */
  function shownReviewRuns() {
    const shown = new Set(shownQueueJobs().map((job) => job.id));
    const known = new Set((state.queue_jobs || []).map((job) => job.id));
    return ReviewRuns.line(state.review_runs || []).filter((run) => (known.has(run.job) ? shown.has(run.job) : agentRowShown(run.session, run.agent)));
  }

  function reviewRow(run) {
    const texts = ReviewRuns.cells(run, bytesText);
    const drawn = {agent: () => agentLink(run.agent), state: () => reviewMark(ReviewRuns.RUNS[run.state], ReviewRuns.RUNS[run.state].word)};
    return h("tr", {role: "row", "data-run": run.id, "data-run-state": run.state}, ReviewRuns.COLUMNS.map(([key, label]) => h("td", {role: "cell", "data-column": key, "data-label": label}, drawn[key] ? drawn[key]() : revealed(texts[key]))));
  }

  /**
   * @param {HTMLElement} slot the slot above the jobs of the Queue tab.
   * Draws the Reviews group (351): one row per run the queue holds, sorted by place, with the ReviewRuns.COLUMNS; an
   * empty slot while it holds none.
   */
  function drawReviewGroup(slot) {
    const runs = shownReviewRuns();
    const sig = JSON.stringify(runs);
    if (reviewDrawn.get(slot) === sig) {
      return;
    }
    reviewDrawn.set(slot, sig);
    slot.replaceChildren(...(runs.length ? [h("section", {class: "queue-group review-group", "data-group": "reviews", "aria-label": "Reviews"}, h("h3", {}, "Reviews"),
      h("table", {class: "review-table", role: "table", "aria-label": "Review runs by place"}, h("thead", {role: "rowgroup"}, h("tr", {role: "row"}, ReviewRuns.COLUMNS.map(([key, label]) => h("th", {role: "columnheader", scope: "col", "data-column": key}, label)))),
        h("tbody", {role: "rowgroup"}, runs.map(reviewRow))))] : []));
  }
