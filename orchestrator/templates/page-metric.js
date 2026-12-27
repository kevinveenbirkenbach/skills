  const metricView = {id: null, dom: null};
  const metricShown = () => Boolean(metricView.dom) && metricView.dom.card.isConnected;

  /**
   * @param {string} id a RATE_METRICS id: Resources shows its Details card (220), the chart of the window with its
   * average and peak, scrolled into view.
   */
  function openMetric(id) {
    metricView.id = id;
    if (!document.getElementById("sheet").hidden) {
      closeSheet();
    }
    if (ui.screen === "resources" && metricShown()) {
      drawMetricCard();
      revealMetric();
      return;
    }
    go("resources", null);
  }

  function revealMetric() {
    if (metricShown() && metricView.id !== null) {
      metricView.dom.card.scrollIntoView({block: "start", behavior: calm.matches ? "auto" : "smooth"});
    }
  }

  /**
   * @returns {Object} {card, button}: the Details card of Resources, hidden until a metric is picked, and the toolbar
   * button that shows or hides it.
   */
  function metricCard() {
    const title = h("span", {class: "res-title res-metric-title"});
    const picker = h("div", {class: "segmented res-metric-pick", role: "group", "aria-label": "Metric"},
      RATE_METRICS.map(([id, name, label]) => h("button", {type: "button", class: "icon-only", "data-metric": id, ...named(label), on: {click: () => {
        metricView.id = id;
        drawMetricCard();
      }}}, icon(name))));
    const close = iconBtn("bi-x-lg", "Close the details", "btn small ghost res-metric-close", () => {
      metricView.id = null;
      drawMetricCard();
    });
    const stats = h("dl", {class: "res-metric-stats"});
    const plot = h("div", {class: "res-plot res-metric-plot"});
    const note = h("p", {class: "muted res-metric-note"});
    const steer = h("a", {class: "btn small soft icon-only res-metric-steer", href: Nav.hashOf("rules", "strip"),
      ...named("Controls › Strip", "Controls › Strip: which fields the status strip shows and the unit of its counts are set there")}, icon("bi-segmented-nav"));
    const span = h("div", {class: "res-metric-settings", role: "group", "aria-label": "Window", "data-view-choice": ""}, ...timeSection());
    const card = h("section", {class: "card res-panel res-metric", "aria-label": "Metric details", hidden: true},
      h("div", {class: "res-head"}, title, picker, h("span", {class: "spacer"}), steer, close), stats, plot, note, span);
    const button = h("button", {type: "button", class: "btn small soft icon-only res-metric-open", "aria-pressed": "false", ...named("Strip details", "Strip details: one metric's chart, average and peak over a chosen window"), on: {click: () => {
      if (metricView.id === null) {
        openMetric(settings.rates.metrics[0]);
      } else {
        metricView.id = null;
        drawMetricCard();
      }
    }}}, icon("bi-sliders"));
    metricView.dom = {card, button, title, picker, stats, plot, note};
    if (metricView.id !== null) {
      window.setTimeout(() => {
        drawMetricCard();
        revealMetric();
      }, 0);
    }
    return {card, button};
  }

  function metricPeak(kind, value) {
    return kind === "count" ? `${compactCount(value)}/h` : percentOf(Math.round(value * 10) / 10);
  }

  function metricDetailChart(metric, points, size) {
    const [id, , label, kind] = metric;
    const data = resourceView.data;
    const span = {from: data.since, to: Math.max(data.until, data.since + 60)};
    const frame = resourceFrame({kind: "metric", label: `${label} over ${windowName()}`}, span, size, false);
    frame.svg.setAttribute("data-metric", id);
    if (kind === "count") {
      const y = resourceScale(frame, [0, Math.max(1, ...points.map(([, value]) => value))], compactCount, "left");
      frame.svg.append(s("path", {class: "res-line res-metric-line", "data-points": points.length, d: resourceSteps(frame, y, points)}, s("title", {}, `${label} per hour`)));
      return frame.svg;
    }
    const y = resourceScale(frame, [0, 50, 100], percentOf, "left");
    resourceBackdrop(frame, y, [], span);
    resourceLines(frame, y, [{id: `metric:${id}`, name: label, kind, tone: "res-metric-line", label: `${label} %`, points}]);
    return frame.svg;
  }

  function drawMetricCard() {
    const dom = metricView.dom;
    if (!metricShown()) {
      return;
    }
    dom.card.hidden = metricView.id === null;
    dom.button.setAttribute("aria-pressed", String(metricView.id !== null));
    if (metricView.id === null) {
      return;
    }
    const metric = metricOf(metricView.id);
    const [id, name, label, kind] = metric;
    const chosen = settings.rates;
    const period = periodOf(chosen.period);
    dom.card.dataset.metric = id;
    dom.title.replaceChildren(icon(name), h("span", {}, label));
    for (const button of dom.picker.children) {
      button.setAttribute("aria-pressed", String(button.dataset.metric === id));
    }
    const points = stripPoints(id, resourceView.data);
    const peak = points.length ? Math.max(...points.map(([, value]) => value)) : null;
    const average = rateText(rateEntry(id, period), kind, kind === "count" ? unitOf(period) : "");
    dom.stats.replaceChildren(...[["window", "Window", windowName()], ["average", "Average", average], ["peak", "Peak", peak === null ? "n/a" : metricPeak(kind, peak)]]
      .map(([key, term, value]) => h("div", {"data-stat": key}, h("dt", {}, term), h("dd", {}, value))));
    dom.plot.hidden = false;
    const box = dom.plot.getBoundingClientRect();
    const size = {width: Math.round(box.width), height: Math.round(box.height)};
    const drawn = resourceView.data !== null && points.length > 0 && !resourceSmall(size);
    dom.plot.replaceChildren(...(drawn ? [metricDetailChart(metric, points, size)] : []));
    dom.plot.hidden = resourceView.data !== null && !points.length;
    dom.note.hidden = drawn;
    dom.note.textContent = resourceView.data === null ? "Loading the samples …" : points.length ? "" : `The sampler keeps no samples of ${label}; the average counts its records in the window.`;
    drawTime();
  }
