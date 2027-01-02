  const THERMAL = {
    scale: [0, 55, 110], row: 22, lane: 6,
    series: [["temp_c", "package", "Package"], ["temp_min_c", "min", "Core min"], ["temp_median_c", "median", "Core median"], ["temp_second_c", "second", "Core second"], ["temp_max_c", "max", "Core max"]],
    steps: ["hold", "light"], bounds: ["upper", "lower"], metrics: ["min", "median", "second", "max"],
  };
  const thermalNumber = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
  const thermalShare = (share) => (share === null ? "–" : `${Math.round(share * 100)} %`);
  const celsiusOf = (value) => `${value} °C`;

  /**
   * @param samples - sampler rows.
   * @returns the package and the core min, median, second and max temperature as series of the thermal panel, each with the
   * last reading in its label.
   */
  function thermalSeries(samples) {
    return THERMAL.series.map(([key, name, word]) => {
      const points = samples.map((row) => [row.t, thermalNumber(row[key])]);
      const last = [...points].reverse().find(([, value]) => value !== null);
      return {id: ViewStore.id("thermal", name), kind: "thermal", name, key, points, label: `${word} ${dash(last === undefined ? null : last[1])} °C`, tone: `res-therm k-${name}`};
    });
  }

  /**
   * @param samples - sampler rows.
   * @returns one line per step, bound and metric the rows' thermal_limits name, its points the value in force at each
   * row, so a threshold changed in the range shows as a step at that minute.
   */
  function thermalLimits(samples) {
    const read = (row, step, bound, metric) => thermalNumber((((row.thermal_limits || {})[step] || {})[bound] || {})[metric]);
    return THERMAL.steps.flatMap((step) => THERMAL.bounds.flatMap((bound) => THERMAL.metrics.map((metric) => ({step, bound, metric, points: samples.map((row) => [row.t, read(row, step, bound, metric)])}))))
      .filter((line) => line.points.some(([, value]) => value !== null));
  }

  /**
   * @param samples - sampler rows.
   * @param key - thermal_step or fan_stage.
   * @param quiet - the value that draws no band.
   * @returns {from, to, value} for each run of rows holding one value of key other than quiet, to being the next
   * row's t.
   */
  function thermalBands(samples, key, quiet) {
    const found = [];
    samples.forEach((row, index) => {
      const value = row[key];
      const to = index + 1 < samples.length ? samples[index + 1].t : row.t + 60;
      const open = found[found.length - 1];
      if (value === undefined || value === null || value === quiet) {
        return;
      }
      if (open && open.value === value && open.to === row.t) {
        open.to = to;
      } else {
        found.push({from: row.t, to, value});
      }
    });
    return found;
  }

  function thermalPath(frame, y, points, stepped) {
    const top = THERMAL.scale[THERMAL.scale.length - 1];
    return Resources.segments(points).map((part) => (stepped ? resourceSteps(frame, y, part) : part.map(([t, value], index) => `${index ? "L" : "M"}${fixed(frame.x(t))},${fixed(y(Math.min(Math.max(value, 0), top)))}`).join(" "))).join(" ");
  }

  function thermalBandMarks(frame, span, samples) {
    const lanes = [["step", "thermal_step", "full", (value) => `Queue step ${value}`], ["fan", "fan_stage", 0, (value) => `Fan stage ${value}`]];
    for (const [band, key, quiet, words] of lanes) {
      for (const mark of thermalBands(samples, key, quiet)) {
        const left = frame.x(Math.max(mark.from, span.from));
        const right = frame.x(Math.min(mark.to, span.to));
        const lane = band === "step" ? {y: frame.top, height: frame.bottom - frame.top} : {y: frame.bottom - THERMAL.lane, height: THERMAL.lane};
        frame.svg.append(s("rect", {class: `res-band ${band} k-${mark.value}`, "data-band": band, "data-value": mark.value, x: fixed(left), width: fixed(Math.max(right - left, 1)), y: fixed(lane.y), height: fixed(lane.height)}, s("title", {}, words(mark.value))));
      }
    }
  }

  /**
   * @param table - the range table of /api/resources: {span, steps, fan}.
   * @returns the table below the chart: per queue step its starts, time share and the starts each metric caused, per
   * fan stage its starts and time share.
   */
  function thermalTable(table) {
    const cell = (name, value) => h("td", {"data-cell": name}, String(value));
    const steps = Object.entries(table.steps).map(([step, entry]) => h("tr", {"data-step": step}, h("th", {scope: "row"}, `Step ${step}`), cell("starts", entry.starts), cell("share", thermalShare(entry.share)),
      h("td", {"data-cell": "by"}, Object.entries(entry.by).filter(([, count]) => count).map(([metric, count]) => h("span", {"data-metric": metric, "data-count": count}, `${metric} ${count}`)))));
    const fans = Object.entries(table.fan).map(([stage, entry]) => h("tr", {"data-fan": stage}, h("th", {scope: "row"}, `Fan stage ${stage}`), cell("starts", entry.starts), cell("share", thermalShare(entry.share)), h("td", {})));
    const head = h("tr", {}, ["", "Starts", "Time share", "Started by"].map((word) => h("th", {scope: "col"}, word)));
    return h("table", {class: "mini res-thermal-table", "aria-label": "Thermal starts and time share over the range"}, h("thead", {}, head), h("tbody", {}, steps, fans));
  }

  function thermalChart(entry, parts, span, size) {
    const rows = Object.keys(parts.thermal.steps).length + Object.keys(parts.thermal.fan).length + 1;
    const frame = resourceFrame(entry, span, {width: size.width, height: Math.max(size.height - THERMAL.row * rows, RESOURCE.axis + 40)}, false);
    const y = resourceScale(frame, THERMAL.scale, celsiusOf, "left");
    thermalBandMarks(frame, span, parts.samples);
    for (const line of thermalLimits(parts.samples)) {
      frame.svg.append(s("path", {class: `res-limit-step ${line.step} ${line.bound} k-${line.metric}`, "data-step": line.step, "data-bound": line.bound, "data-metric": line.metric, d: thermalPath(frame, y, line.points, true)}, s("title", {}, `${line.step} ${line.bound} ${line.metric}`)));
    }
    const series = thermalSeries(parts.samples);
    for (const line of series.filter((item) => !parts.hidden.has(item.id))) {
      frame.svg.append(s("path", {class: `res-line ${line.tone}`, "data-id": line.id, "data-series": line.name, d: thermalPath(frame, y, line.points, false)}, s("title", {}, line.label)));
    }
    return {svg: h("div", {class: "res-thermal-wrap"}, frame.svg, thermalTable(parts.thermal)), series, path: "resources.hidden"};
  }
