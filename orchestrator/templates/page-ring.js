  /**
   * @param {number|null} overall the overall percentage, null while a formula metric is missing.
   * @param {Array} subs the points subsOf() or fromChips() gives.
   * @param {string} name what the ring scores, for its aria-label.
   * @returns {HTMLElement} the ring: the overall value on a red to green arc; hover or focus shows the points orbiting it, which fade FADE_MS after the pointer leaves; a point with a reason opens its detail on click, one without has no click target.
   */
  function scoreRing(overall, subs, name) {
    const shown = overall === null ? null : Math.round(overall);
    const detail = h("div", {class: "score-detail", role: "status", hidden: true});
    const points = subs.map((sub, index) => {
      const words = `${sub.label} ${Math.round(sub.value)}${sub.source ? `, from ${sub.source}` : ""}`;
      const placed = (node) => tinted(tinted(tinted(node, "--i", String(index)), "--n", String(subs.length)), "--point-tone", ScoreRing.tone(sub.good));
      if (!sub.reason) {
        return placed(h("span", {class: "score-point", role: "img", "data-metric": sub.metric, "aria-label": words, title: words}, sub.emoji));
      }
      const open = (event) => {
        event.stopPropagation();
        const same = !detail.hidden && detail.dataset.metric === sub.metric;
        detail.hidden = same;
        detail.dataset.metric = sub.metric;
        detail.replaceChildren(h("strong", {}, `${sub.emoji} ${sub.label} ${Math.round(sub.value)}`), h("span", {}, sub.reason), h("em", {}, sub.source || ""));
      };
      return placed(h("button", {type: "button", class: "score-point has-reason", "data-metric": sub.metric, "aria-label": `${words}: show why`, title: words, on: {click: open}}, sub.emoji));
    });
    const orbit = h("div", {class: "score-orbit", "aria-label": `Sub-scores of ${name}`}, points);
    const node = tinted(tinted(h("div", {class: "score-ring", tabindex: 0, "data-overall": shown === null ? "" : String(shown), "aria-label": `${name}: overall ${shown === null ? "not scored yet" : `${shown} %`}`},
      h("span", {class: "score-ring-value"}, shown === null ? "–" : String(shown)), orbit, detail), "--ring-tone", ScoreRing.tone(shown)), "--ring-fill", String(shown === null ? 0 : shown));
    let fade = null;
    const show = () => {
      window.clearTimeout(fade);
      node.classList.add("orbiting");
    };
    const hide = () => {
      window.clearTimeout(fade);
      fade = window.setTimeout(() => node.classList.remove("orbiting"), ScoreRing.FADE_MS);
    };
    node.addEventListener("mouseenter", show);
    node.addEventListener("focusin", show);
    node.addEventListener("mouseleave", hide);
    node.addEventListener("focusout", hide);
    node.addEventListener("click", (event) => event.stopPropagation());
    return node;
  }
