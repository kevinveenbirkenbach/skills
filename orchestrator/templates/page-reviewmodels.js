  /**
   * @param {Object} saved {lines}: the review section of the settings (requirement 159).
   * @returns {Object} {root, value}: the line limit's field and a reader of what it holds now; the models of a review
   * stand in the routing table (requirement 479).
   */
  function reviewModels(saved) {
    const lines = h("input", {class: "field review-lines", type: "number", min: 1, max: 100000, step: 1, value: saved.lines, required: true, "aria-label": "MEDIUM above this many changed lines"});
    const root = h("section", {class: "review-models"}, h("h3", {}, "Code review"),
      h("p", {class: "muted"}, "kvb-code-review picks SMALL for a push of few lines, MEDIUM for more lines or a risky path, FULL for a merge into the default branch or a release. The model of each part of a review is a row of Rules › Routing."),
      h("label", {}, "MEDIUM above lines", lines));
    return {root, value: () => ({lines: Number(lines.value)})};
  }
