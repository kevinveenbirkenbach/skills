  /**
   * @param {number|null} overall the overall percentage, null while a formula metric is missing.
   * @param {Array} subs the points subsOf() or fromChips() gives.
   * @param {string} name what the ring scores, for its aria-label.
   * @returns {HTMLElement} the ring: the overall value on a red to green arc; hover or focus shows the points orbiting it, which stand still meanwhile and fade FADE_MS after both left. A point with a reason opens its detail on click, below the ring and inside the window, and the points stand still until it closes: by its button, by Escape in the ring or while nothing has the focus, by a press beside the ring or by a second click on the same point; one without has no click target.
   */
  function scoreRing(overall, subs, name) {
    const shown = overall === null ? null : Math.round(overall);
    const detail = h("div", {class: "score-detail", role: "status", hidden: true});
    let opener = null;
    const close = () => {
      if (detail.contains(document.activeElement)) {
        opener.focus({preventScroll: true});
      }
      detail.hidden = true;
      node.classList.remove("open");
      document.removeEventListener("keydown", escape, true);
      document.removeEventListener("pointerdown", beside, true);
    };
    const escape = (event) => {
      if (event.key !== "Escape") {
        return;
      }
      if (!node.isConnected) {
        close();
      } else if (node.contains(event.target) || event.target === document.body) {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    };
    const beside = (event) => {
      if (!node.contains(event.target)) {
        close();
      }
    };
    const place = () => {
      let frame = node.parentElement;
      while (frame !== document.documentElement && getComputedStyle(frame).overflowX === "visible") {
        frame = frame.parentElement;
      }
      const left = frame.getBoundingClientRect().left + frame.clientLeft;
      const right = Math.min(left + frame.clientWidth, window.innerWidth) - ScoreRing.EDGE_PX;
      detail.style.setProperty("--shift", "0px");
      const box = detail.getBoundingClientRect();
      const back = Math.min(0, right - box.right);
      detail.style.setProperty("--shift", `${Math.round(Math.max(back, Math.max(left, 0) + ScoreRing.EDGE_PX - box.left))}px`);
      detail.scrollIntoView({block: "nearest"});
    };
    const points = subs.map((sub, index) => {
      const words = `${sub.label} ${Math.round(sub.value)}${sub.source ? `, from ${sub.source}` : ""}`;
      const placed = (node) => tinted(tinted(tinted(node, "--i", String(index)), "--n", String(subs.length)), "--point-tone", ScoreRing.tone(sub.good));
      if (!sub.reason) {
        return placed(h("span", {class: "score-point", role: "img", "data-metric": sub.metric, "aria-label": words, title: words}, sub.emoji));
      }
      const open = (event) => {
        event.stopPropagation();
        if (!detail.hidden && detail.dataset.metric === sub.metric) {
          close();
          return;
        }
        opener = event.currentTarget;
        detail.hidden = false;
        detail.dataset.metric = sub.metric;
        detail.replaceChildren(h("strong", {}, `${sub.emoji} ${sub.label} ${Math.round(sub.value)}`), iconBtn("bi-x-lg", "Close", "btn small ghost", close), h("span", {}, sub.reason), h("em", {}, sub.source || ""));
        node.classList.add("open");
        place();
        document.addEventListener("keydown", escape, true);
        document.addEventListener("pointerdown", beside, true);
      };
      return placed(h("button", {type: "button", class: "score-point has-reason", "data-metric": sub.metric, "aria-label": `${words}: show why`, title: words, on: {click: open}}, sub.emoji));
    });
    const orbit = h("div", {class: "score-orbit", "aria-label": `Sub-scores of ${name}`}, points);
    const node = tinted(tinted(h("div", {class: "score-ring", tabindex: 0, "data-overall": shown === null ? "" : String(shown), "aria-label": `${name}: overall ${shown === null ? "not scored yet" : `${shown} %`}`},
      h("span", {class: "score-ring-value"}, shown === null ? "–" : String(shown)), orbit, detail), "--ring-tone", ScoreRing.tone(shown)), "--ring-fill", String(shown === null ? 0 : shown));
    let fade = null;
    const holds = new Set();
    const hold = (by) => {
      window.clearTimeout(fade);
      holds.add(by);
      node.classList.add("orbiting", "held");
    };
    const free = (by) => {
      holds.delete(by);
      if (!holds.size) {
        window.clearTimeout(fade);
        node.classList.remove("held");
        fade = window.setTimeout(() => node.classList.remove("orbiting"), ScoreRing.FADE_MS);
      }
    };
    node.addEventListener("mouseenter", () => hold("pointer"));
    node.addEventListener("mouseleave", () => free("pointer"));
    node.addEventListener("focusin", () => hold("focus"));
    node.addEventListener("focusout", (event) => (node.contains(event.relatedTarget) ? null : free("focus")));
    node.addEventListener("click", (event) => event.stopPropagation());
    return node;
  }
