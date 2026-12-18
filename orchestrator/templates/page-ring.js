  /**
   * @param {number|null} overall the overall percentage, null while a formula metric is missing.
   * @param {Array} subs the points subsOf() or fromChips() gives.
   * @param {string} name what the ring scores, for its aria-label.
   * @returns {HTMLElement} the ring: the overall value on a red to green arc; hover or focus shows the points orbiting it, which fade FADE_MS after the pointer leaves; the orbit pauses while the pointer is over the ring or a detail is open. A point with a reason opens its detail on click, anchored below the ring with an arrow up at it and kept inside the nearest clipping box; ×, Esc, a press outside the ring or a second click on the same point closes it, another point swaps its content. A point without a reason has no click target.
   */
  function scoreRing(overall, subs, name) {
    const shown = overall === null ? null : Math.round(overall);
    const detail = h("div", {class: "score-detail", role: "status", hidden: true});
    const close = () => {
      if (detail.contains(document.activeElement)) {
        node.focus({preventScroll: true});
      }
      detail.hidden = true;
      node.classList.remove("open");
      document.removeEventListener("keydown", escape, true);
      document.removeEventListener("pointerdown", outside, true);
    };
    const escape = (event) => {
      if (event.key !== "Escape") {
        return;
      }
      if (node.isConnected) {
        event.stopPropagation();
        event.preventDefault();
      }
      close();
    };
    const outside = (event) => {
      if (!node.contains(event.target)) {
        close();
      }
    };
    const bounds = () => {
      let box = node.parentElement;
      while (box && getComputedStyle(box).overflowX === "visible") {
        box = box.parentElement;
      }
      return box ? box.getBoundingClientRect() : {left: 0, right: document.documentElement.clientWidth};
    };
    const place = () => {
      detail.style.setProperty("--shift", "0px");
      const box = detail.getBoundingClientRect();
      const room = bounds();
      const shift = Math.min(0, room.right - ScoreRing.EDGE_PX - box.right) || Math.max(0, room.left + ScoreRing.EDGE_PX - box.left);
      detail.style.setProperty("--shift", `${Math.round(shift)}px`);
    };
    const points = subs.map((sub, index) => {
      const words = `${sub.label} ${Math.round(sub.value)}${sub.source ? `, from ${sub.source}` : ""}`;
      const placed = (point) => tinted(tinted(tinted(point, "--i", String(index)), "--n", String(subs.length)), "--point-tone", ScoreRing.tone(sub.good));
      if (!sub.reason) {
        return placed(h("span", {class: "score-point", role: "img", "data-metric": sub.metric, "aria-label": words, title: words}, sub.emoji));
      }
      const open = (event) => {
        event.stopPropagation();
        if (!detail.hidden && detail.dataset.metric === sub.metric) {
          close();
          return;
        }
        detail.dataset.metric = sub.metric;
        detail.replaceChildren(h("button", {type: "button", class: "score-detail-close", "aria-label": "Close", "data-tip": "Close", on: {click: close}}, icon("bi-x")),
          h("strong", {}, `${sub.emoji} ${sub.label} ${Math.round(sub.value)}`), h("span", {}, sub.reason), h("em", {}, sub.source || ""));
        detail.hidden = false;
        node.classList.add("open");
        place();
        document.addEventListener("keydown", escape, true);
        document.addEventListener("pointerdown", outside, true);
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
    node.addEventListener("mouseenter", () => {
      node.classList.add("held");
      show();
    });
    node.addEventListener("focusin", show);
    node.addEventListener("mouseleave", () => {
      node.classList.remove("held");
      hide();
    });
    node.addEventListener("focusout", hide);
    node.addEventListener("click", (event) => event.stopPropagation());
    return node;
  }
