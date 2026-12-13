  const TINT_STREAM_KINDS = {review: "commit", ask: "ask", decision: "decision", operator: "command", rule: "rule", register: "task"};
  const tintText = (value) => (typeof value === "string" ? value : "");

  /**
   * @param {string} source a source key of the filter.
   * @returns {string} its words in the Source filter, the key itself for one it does not list.
   */
  const tintSourceWord = (source) => (GitHubInbox.SOURCES.find(([key]) => key === source) || [source, source])[1];

  /**
   * @param {string} kind a kind key.
   * @returns {string} its words in the Kind filter of the task views or of the Match kinds, the key itself else.
   */
  const tintKindWord = (kind) => (Object.hasOwn(KIND_WORDS, kind) ? KIND_WORDS[kind] : (MATCH_KINDS[kind] || [kind])[0]);

  /**
   * @param {string} source a source key.
   * @param {string} kind a kind key, "" for none.
   * @param {string} type the type that picks the poles (CardTint.polesOf()).
   * @param {Object} place {repo, worktree, branch}, any of them missing or not a text where unknown.
   * @returns {Object} the CardTint look of a card.
   */
  function tintLook(source, kind, type, place) {
    return {source, sourceWord: tintSourceWord(source), kind, kindWord: kind ? tintKindWord(kind) : "", type,
      repo: tintText(place.repo), worktree: tintText(place.worktree), branch: tintText(place.branch)};
  }

  /**
   * @param {Object} card a Match card, an agent's or a GitHub one.
   * @returns {Object} its CardTint look: an agent card is of source agents with its Match kind and all four poles, a
   * GitHub card of source prs or issues without a kind of its own, with owner and repository.
   */
  function matchTintLook(card) {
    if (card.github) {
      return tintLook(card.kind === "pr" ? "prs" : "issues", "", card.kind, card);
    }
    return tintLook("agents", card.kind, card.kind, card);
  }

  /**
   * @param {Object} entry a Stream entry.
   * @returns {Object} its CardTint look: a GitHub event of source prs or issues with owner and repository, any other
   * entry of source agents with the kind its entry kind stands for (TINT_STREAM_KINDS), and the place its ref names.
   */
  function streamTintLook(entry) {
    const ref = entry.ref || {};
    if (entry.kind === "github") {
      return tintLook(ref.item === "pr" ? "prs" : "issues", "", tintText(ref.item), ref);
    }
    const kind = entry.kind === "operator" && ref.check === "decision" ? "decision" : TINT_STREAM_KINDS[entry.kind] || "";
    return tintLook("agents", kind, kind, ref);
  }

  /**
   * @param {HTMLElement} node a card or a feed row.
   * @param {Object} tint CardTint.tintOf() of it.
   * @param {?HTMLElement} tipped the element whose tooltip names the tint, kept when it already has one.
   * @returns {HTMLElement} node with data-tint (its source), data-tint-kind, data-poles (how many poles show) and the
   * custom properties of the tint, which style-tint.css paints (266).
   */
  function paintTint(node, tint, tipped) {
    node.dataset.tint = tint.source;
    node.dataset.tintKind = tint.kind;
    node.dataset.poles = String(tint.poles.length);
    Object.entries(tint.vars).forEach(([name, value]) => node.style.setProperty(name, value));
    if (tipped && !tipped.title) {
      tipped.title = revealed(tint.tip);
    }
    return node;
  }

  /**
   * @param {HTMLElement} article a Match card on the deck.
   * @param {Object} card its card.
   * @returns {HTMLElement} the article tinted by source and kind, its head carrying the four poles and the tooltip.
   */
  const tintCard = (article, card) => paintTint(article, CardTint.tintOf(matchTintLook(card)), article.querySelector(":scope > .match-head"));

  /**
   * @param {HTMLElement} row a row of the Stream.
   * @param {Object} entry its entry.
   * @returns {HTMLElement} the row tinted by source and kind with its poles and the tooltip.
   */
  const tintEntry = (row, entry) => paintTint(row, CardTint.tintOf(streamTintLook(entry)), row);

  /**
   * @param {number} hue the hue of a source or a kind.
   * @returns {HTMLElement} the swatch of its card tint, beside its checkbox in a filter menu.
   */
  function tintSwatch(hue) {
    const swatch = h("span", {class: "tint-swatch", "aria-hidden": "true"});
    swatch.style.setProperty("--swatch-hue", String(hue));
    return swatch;
  }
