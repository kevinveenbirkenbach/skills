  const LIMIT_PROFILES = [["calm", "Calm", "bi-moon"], ["balanced", "Balanced", "bi-circle-half"], ["max", "Max", "bi-rocket-takeoff"]];
  const LIMIT_STEPS = {ArrowUp: 1, ArrowDown: -1, PageUp: 5, PageDown: -5};
  const LIMIT_FULL = 100;
  const LIMIT_AXIS = [0, LIMIT_FULL / 2, LIMIT_FULL];

  /**
   * @returns {Object} {root, metrics, levels, profiles, matrix}: the tools of the Limits leaf, a radio per metric whose
   * lines the chart draws, a checkbox per level, a symbol button per profile Calm, Balanced and Max, and the Matrix…
   * button; every choice also steers the read-only lines of the Resources chart.
   */
  function limitTools() {
    const metrics = Limits.METRICS.map((metric) => {
      const box = h("input", {type: "radio", name: "limit-metric", "data-metric": metric, "aria-label": Limits.NAMES[metric], on: {change: () => pickLimitMetric(metric)}});
      return {metric, box, row: h("label", {class: "limit-pick limit-metric", "data-tip": Limits.measures(metric)}, box, h("span", {}, Limits.NAMES[metric]))};
    });
    const levels = Limits.SHOWN.map((level) => {
      const box = h("input", {type: "checkbox", "data-level": level, "aria-label": `${Limits.SHOWN_NAMES[level]} lines`, on: {change: () => showLevel(level, box.checked)}});
      return {level, box, row: h("label", {class: "limit-pick limit-level", "data-tip": Limits.meaning(level)}, box, h("span", {class: `limit-swatch ${level}`, "aria-hidden": "true"}), h("span", {}, Limits.SHOWN_NAMES[level]))};
    });
    const profiles = LIMIT_PROFILES.map(([id, label, glyph]) => [id, label, h("button", {type: "button", class: "icon-only", "data-profile": id, "aria-pressed": "false", ...named(label), on: {click: () => chooseProfile(id, label)}}, icon(glyph))]);
    const matrix = h("button", {type: "button", class: "btn small soft icon-only limit-matrix", id: "limits-open", ...named("Matrix…", "Matrix: every lower, upper, STOP and MAYDAY value of every metric in one table"), on: {click: openLimits}}, icon("bi-table"));
    const root = h("div", {class: "limit-tools"},
      h("div", {class: "limit-group", role: "radiogroup", "aria-label": "Metric"}, metrics.map((entry) => entry.row)),
      h("div", {class: "limit-group", role: "group", "aria-label": "Lines"}, levels.map((entry) => entry.row)),
      h("div", {class: "segmented limit-profiles", role: "group", "aria-label": "Profile"}, profiles.map((entry) => entry[2])), matrix);
    return {root, metrics, levels, profiles, matrix};
  }

  /**
   * @param {PointerEvent} event a pointer event over the chart.
   * @param {SVGSVGElement} svg the chart.
   * @returns {number} the event's y in the chart's coordinates.
   */
  function limitChartY(event, svg) {
    const box = svg.getBoundingClientRect();
    return (event.clientY - box.top) * (svg.viewBox.baseVal.height / box.height);
  }

  /**
   * @param {PointerEvent} event a pointerdown on a limit line.
   * @param {SVGElement} node the line's group.
   * Grabs the line nearest to the pointer, as the hit strokes of lines a few points apart overlap.
   */
  function limitGrab(event, node) {
    if (event.button !== 0 || limitView.saving) {
      return;
    }
    event.preventDefault();
    const svg = node.ownerSVGElement;
    const at = limitChartY(event, svg);
    const gap = (line) => Math.abs(Number(line.querySelector(".res-limit-mark").getAttribute("y1")) - at);
    const grabbed = [...svg.querySelectorAll("g.res-limit")].reduce((best, line) => (gap(line) < gap(best) ? line : best), node);
    if (event.isTrusted) {
      grabbed.setPointerCapture(event.pointerId);
    }
    grabbed.setAttribute("data-dragging", "");
    limitView.drag = {node: grabbed};
  }

  /**
   * @param {PointerEvent} event a pointermove over or captured by a limit line.
   * @param {SVGElement} node the line's group.
   * @param {Object} frame the chart frame of limitFrame().
   * @param {Function} y maps a percent to the chart's y.
   * Stages the percent under the pointer in the level's own unit and redraws only that line and the tools, so the
   * capture survives.
   */
  function limitMove(event, node, frame, y) {
    if (!limitView.drag || limitView.drag.node !== node) {
      return;
    }
    const value = Limits.valueAt(limitChartY(event, node.ownerSVGElement), frame.top, frame.bottom);
    stageShare(node.getAttribute("data-metric"), node.getAttribute("data-level"), value);
    limitPaint(node, frame, y, true);
    drawLimitTools();
  }

  function limitDrop() {
    if (!limitView.drag) {
      return;
    }
    limitView.drag = null;
    drawLimits();
  }

  /**
   * @param {KeyboardEvent} event a key on a focused limit line: the arrows move it by 1 percent of the current total,
   * Page Up and Down by 5, in the level's own unit; Escape drops its staged value.
   * @param {string} metric one of Limits.METRICS.
   * @param {string} level one of Limits.LEVELS.
   */
  function limitKey(event, metric, level) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      stageLimit(metric, level, limitsHeld()[metric][level]);
    } else if (Object.hasOwn(LIMIT_STEPS, event.key)) {
      event.preventDefault();
      const shared = Limits.share(metric, limitValue(metric, level), limitTotals());
      stageShare(metric, level, Math.min(LIMIT_FULL, Math.max(0, Math.round(Number.isFinite(shared) ? shared : 0) + LIMIT_STEPS[event.key])));
    } else {
      return;
    }
    drawLimits();
  }

  function limitLine(frame, y, metric, level) {
    const node = s("g", {"data-metric": metric, "data-level": level, "data-line": level, role: "slider", tabindex: 0, "aria-valuemin": 0, "aria-valuemax": LIMIT_FULL, "aria-orientation": "vertical", on: {
      pointerdown: (event) => limitGrab(event, node),
      pointermove: (event) => limitMove(event, node, frame, y),
      pointerup: limitDrop,
      pointercancel: limitDrop,
      lostpointercapture: limitDrop,
      keydown: (event) => limitKey(event, metric, level),
    }});
    limitPaint(node, frame, y, true);
    return node;
  }

  /**
   * @param {Object} size {width, height} of the plot in px.
   * @returns {Object} {svg, top, bottom, right}: the empty chart of the picked metric's limits on a 0 to 100 % axis.
   */
  function limitFrame(size) {
    const name = Limits.NAMES[limitView.metric];
    const svg = s("svg", {class: "chart res-chart limit-chart", "data-chart": "limits", "data-metric": limitView.metric, viewBox: `0 0 ${size.width} ${size.height}`, role: "group", "aria-label": `${name} limits`});
    return {svg, top: RESOURCE.top, bottom: size.height - RESOURCE.bottom, right: size.width - RESOURCE.right};
  }

  function drawLimitTools() {
    const dom = limitView.dom;
    if (!dom) {
      return;
    }
    const data = limitView.data;
    const chosen = data ? Limits.profileOf(data.limits, data.profiles) : null;
    for (const [id, label, button] of dom.profiles) {
      const values = data && data.profiles ? data.profiles[id] : null;
      button.setAttribute("aria-pressed", String(id === chosen));
      button.disabled = !values || limitView.saving;
      button.setAttribute("data-tip", values ? `${label}: band ${values.cpu.lower} to ${values.cpu.upper} %; sets every limit at once` : `${label}: the limits are not loaded`);
    }
    for (const {metric, box} of dom.metrics) {
      box.checked = metric === limitView.metric;
    }
    const shown = limitShown();
    for (const {level, box} of dom.levels) {
      box.checked = shown[level];
    }
    dom.matrix.disabled = !data;
    dom.note.textContent = !data ? "" : data.why ? revealed(data.why) : unverifiedNote(data) || (data.limits ? "" : "No limits.json: the queue config applies");
    const review = limitReview();
    drawLimitStage(dom.stage, review);
    if (limitView.sheet && limitView.sheet.root.isConnected) {
      drawLimitStage(limitView.sheet, review);
      drawLimitCells();
    }
  }

  function drawLimitLeaf() {
    const dom = limitView.dom;
    if (!dom || !dom.plot.isConnected || limitView.drag) {
      return;
    }
    drawLimitTools();
    const box = dom.plot.getBoundingClientRect();
    const size = {width: Math.round(box.width), height: Math.round(box.height)};
    if (!(size.width > RESOURCE.left + RESOURCE.wide && size.height > RESOURCE.top + RESOURCE.bottom)) {
      [...dom.plot.children].forEach((node) => vanish(node));
      return;
    }
    const active = document.activeElement;
    const focused = active && typeof active.getAttribute === "function" ? active.getAttribute("data-line") : null;
    const frame = limitFrame(size);
    const y = resourceScale(frame, LIMIT_AXIS, percentOf, "left");
    limitMarks(frame, y, (metric, level) => limitLine(frame, y, metric, level));
    dom.plot.replaceChildren(frame.svg);
    const again = focused === null ? null : [...frame.svg.querySelectorAll("g.res-limit")].find((node) => node.getAttribute("data-line") === focused);
    if (again) {
      again.focus();
    }
  }

  /**
   * @returns {HTMLElement} the Controls › Rules › Limits leaf (requirement 313): the metric, the shown levels, the
   * profiles Calm, Balanced and Max and the matrix, the bar of staged values and the chart whose lines a drag or the
   * arrow keys stage; Save signs a looser batch with one passkey.
   */
  function limitsLeaf() {
    const tools = limitTools();
    const note = h("span", {class: "muted limit-note"});
    const stage = limitStageBar();
    const plot = h("div", {class: "res-plot limit-plot"});
    limitView.dom = {...tools, note, stage, plot};
    if (!limitView.bound) {
      window.addEventListener("resize", drawLimitLeaf);
      limitView.bound = true;
    }
    window.setTimeout(() => {
      drawLimitLeaf();
      fetchLimits();
    }, 0);
    return h("section", {class: "card stack-tight limit-leaf", "aria-label": "Limits"}, tools.root, h("div", {class: "limit-row"}, note, stage.root), plot);
  }
