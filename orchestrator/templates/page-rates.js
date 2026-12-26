  const RATES = {poll: 60, fewest: 2, most: 9};
  const RATE_PERIODS = [
    ["minute", "min", "per minute"],
    ["hour", "h", "per hour"],
    ["day", "d", "per day"],
    ["week", "wk", "per week"],
    ["month", "mo", "per month of 30 days"],
    ["year", "yr", "per year of 365 days"],
    ["total", "all", "in the whole window"],
  ];
  const RATE_METRICS = [
    ["tasks", "bi-check2-square", "Tasks done", "count"],
    ["commits", "bi-git", "Commits", "count"],
    ["krs", "bi-bullseye", "Key results met", "count"],
    ["tokens", "bi-coin", "Tokens", "count"],
    ["cpu", "bi-cpu", "CPU", "percent"],
    ["ram", "bi-memory", "RAM", "percent"],
    ["vram", "bi-gpu-card", "VRAM", "vram"],
    ["swap", "bi-arrow-left-right", "Swap", "percent"],
    ["disk", "bi-hdd", "Disk", "disk"],
  ];
  const BYTE_UNITS = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
  const STRIP_SPARK = {width: 168, height: 40, pad: 2};
  const stripNarrow = window.matchMedia("(max-width: 640px)");
  const rateView = {data: null, dom: null, steer: null, ticket: 0, at: -Infinity, day: null, dayTicket: 0, dayAt: -Infinity};
  const periodOf = (id) => RATE_PERIODS.find(([name]) => name === id) || RATE_PERIODS[1];
  const metricOf = (id) => RATE_METRICS.find(([name]) => name === id);
  const unitOf = (period) => (period[0] === "total" ? "" : period[1]);

  function bytesText(value) {
    const power = value > 0 ? Math.min(Math.floor(Math.log2(value) / 10), BYTE_UNITS.length - 1) : 0;
    return `${power ? fixed(value / 2 ** (10 * power)) : Math.round(value)} ${BYTE_UNITS[power]}`;
  }

  function countText(value) {
    if (value >= 1000) {
      return compactCount(value);
    }
    if (value >= 10 || Number.isInteger(value)) {
      return String(Math.round(value));
    }
    return value < 0.1 ? String(Number(value.toPrecision(1))) : fixed(value);
  }

  /**
   * @param entry - one metric of one period from /api/rates, or null before the first answer.
   * @param kind - the metric's kind: count, percent, vram or disk.
   * @param short - the period's short name a count is per, "" for none.
   * @returns the field text: ≈ before an estimated count, n/a without a record or sample in the window.
   */
  function rateText(entry, kind, short) {
    if (!entry) {
      return "…";
    }
    if (entry.value === null) {
      return "n/a";
    }
    if (kind === "count") {
      return `${entry.approx ? "≈ " : ""}${countText(entry.value)}${short ? `/${short}` : ""}`;
    }
    return kind === "vram" && entry.used !== null ? `${percentOf(entry.value)} · ${bytesText(entry.used)}` : percentOf(entry.value);
  }

  function rateHint(entry, metric, period) {
    const [id, , label, kind] = metric;
    const [, , per] = period;
    if (!entry) {
      return `${label} ${per}: loading`;
    }
    if (entry.value === null) {
      return `${label} ${per}: n/a, ${kind === "count" ? "no record of this kind reaches into the window" : "no sample in the window"}`;
    }
    const length = rateView.data.to - rateView.data.from;
    const covered = entry.covered !== null && entry.covered < length - 1;
    const scaled = !entry.approx ? "" : covered ? `; ≈ its records cover only the last ${spanName(entry.covered)} of the window, so the rate divides by that part` : "; ≈ the window is shorter than the hour tokens are counted in";
    const where = id === "disk" ? ` on ${entry.mount}, ${bytesText(entry.used)} of ${bytesText(entry.total)}` : "";
    const mean = kind === "count" ? "" : " on average";
    return `${label} ${per}: ${rateText(entry, kind, "")}${mean}${where}${scaled}`;
  }

  const rateEntry = (id, period) => (rateView.data ? rateView.data.rates[period[0]][id] : null);

  /**
   * @param {string} id a RATE_METRICS id.
   * @param data /api/resources of some span, or null.
   * @returns [[t, value]] the metric's samples in it: the hourly token sums for tokens, StripFields.series() for a gauge,
   * none for a count the sampler does not keep (tasks, commits, key results).
   */
  function stripPoints(id, data) {
    if (data === null) {
      return [];
    }
    return id === "tokens" ? Resources.stack(data.tokens).bars.map((bar) => [bar.t, bar.total]) : StripFields.series(id, data.samples);
  }

  /**
   * @param {string} id a RATE_METRICS id.
   * @returns {Object} {value, points, options} of its popover: points its samples of the last 24 h, value the latest
   * sample for a gauge and else the field's own value, options the StripFields.reading() options, high at
   * Resources.SATURATED for a gauge.
   */
  function stripReading(id) {
    const [, , , kind] = metricOf(id);
    const period = periodOf(settings.rates.period);
    const points = stripPoints(id, rateView.day);
    const gauge = kind !== "count";
    const last = points.length ? points[points.length - 1][1] : null;
    const value = gauge && last !== null ? percentOf(Math.round(last * 10) / 10) : rateText(rateEntry(id, period), kind, kind === "count" ? unitOf(period) : "");
    return {value, points, options: gauge ? {high: Resources.SATURATED, scale: 100} : {high: null, scale: null}};
  }

  function stripSpark(points, scale) {
    const {width, height, pad} = STRIP_SPARK;
    const end = rateView.day ? rateView.day.until : nowSeconds();
    const top = scale || Math.max(1, ...points.map(([, value]) => value));
    const x = (t) => pad + (Math.min(Math.max(t - end + StripFields.DAY, 0), StripFields.DAY) / StripFields.DAY) * (width - 2 * pad);
    const y = (value) => height - pad - (Math.min(Math.max(value / top, 0), 1) * (height - 2 * pad));
    const parts = scale ? Resources.segments(points) : [points].filter((part) => part.length);
    const paths = parts.map((part) => s("path", {class: "strip-spark-line", d: `${part.map(([t, value], index) => `${index ? "L" : "M"}${fixed(x(t))},${fixed(y(value))}`).join(" ")}${part.length === 1 ? " h1" : ""}`}));
    return s("svg", {class: "strip-spark", viewBox: `0 0 ${width} ${height}`, "data-points": points.length, role: "img", "aria-label": points.length ? `${points.length} samples of the last 24 h` : "No samples in the last 24 h"},
      s("line", {class: "strip-spark-base", x1: pad, x2: width - pad, y1: height - pad, y2: height - pad}), paths);
  }

  /**
   * @param {string} id a RATE_METRICS id.
   * @returns {Node[]} the popover of its field: the name, a 24 h sparkline, one sentence (StripFields.sentence) and
   * Details, which opens the metric's chart under Resources.
   */
  function stripPopBody(id) {
    const [, name, label] = metricOf(id);
    const read = stripReading(id);
    const words = rateView.day === null ? `${label} ${read.value}, loading the last 24 h …` : StripFields.sentence(label, read.value, read.points, read.options);
    return [
      h("div", {class: "strip-pop-head"}, icon(name), h("strong", {}, label), h("span", {class: "muted"}, "last 24 h")),
      stripSpark(read.points, read.options.scale),
      h("p", {class: "strip-sentence"}, words),
      h("button", {type: "button", class: "btn small soft strip-details", "data-metric": id, ...named("Details", `Details: the ${label} chart under Resources with its window, average, peak and settings`), on: {click: () => openMetric(id)}}, icon("bi-graph-up"), h("span", {}, "Details")),
    ];
  }

  function placeStripPop(menu) {
    placeMenuBox(menu, menu.querySelector(".strip-pop-box"));
  }

  function fillStripPops() {
    for (const menu of rateView.dom ? rateView.dom.fields.values() : []) {
      if (menu.open) {
        menu.querySelector(".strip-pop-box").replaceChildren(...stripPopBody(menu.dataset.metric));
        placeStripPop(menu);
      }
    }
    const sheet = document.querySelector("#sheet:not([hidden]) .strip-pop-sheet");
    if (sheet) {
      sheet.querySelector(".sheet-body").replaceChildren(...stripPopBody(sheet.dataset.metric));
    }
  }

  async function fetchStripDay() {
    rateView.dayTicket += 1;
    const ticket = rateView.dayTicket;
    rateView.dayAt = nowSeconds();
    const end = ui.asOf === null ? nowSeconds() : ui.asOf;
    try {
      const response = await fetch(`/api/resources?from=${Math.floor(end - StripFields.DAY)}${ui.asOf === null ? "" : `&to=${Math.ceil(end)}`}`, {cache: "no-store"});
      if (response.ok && ticket === rateView.dayTicket) {
        rateView.day = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    fillStripPops();
  }

  function stripDayDue() {
    if (nowSeconds() - rateView.dayAt >= RATES.poll) {
      fetchStripDay();
    }
  }

  /**
   * @param {string} id a RATE_METRICS id whose field was tapped at 640 px or less: its popover as a bottom sheet (220).
   */
  function openStripPopSheet(id) {
    openSheet(metricOf(id)[2], stripPopBody(id), false);
    const box = document.querySelector("#sheet > .sheet-box");
    box.classList.add("strip-sheet", "strip-pop-sheet");
    box.dataset.metric = id;
    stripDayDue();
  }

  function stripField(metric) {
    const [id, name] = metric;
    const summary = h("summary", {class: "strip-field rate", "data-metric": id, "aria-haspopup": "dialog", on: {click: (event) => {
      if (stripNarrow.matches) {
        event.preventDefault();
        openStripPopSheet(id);
      }
    }}}, icon(name), h("span", {class: "rate-value"}, "…"));
    const box = h("div", {class: "menu-box strip-pop-box", role: "dialog", "aria-label": metric[2]});
    const menu = h("details", {class: "menu strip-pop", "data-metric": id, on: {toggle: () => {
      if (menu.open) {
        box.replaceChildren(...stripPopBody(id));
        placeStripPop(menu);
        stripDayDue();
      }
    }}}, summary, box);
    return menu;
  }

  function ratesBar() {
    const host = document.getElementById("rates");
    const more = h("button", {type: "button", class: "strip-field rate-more", hidden: true, ...named("More metrics", "More metrics: the whole strip with every field"), on: {click: openStripSheet}});
    rateView.dom = {host, more, fields: new Map()};
    host.replaceChildren(more);
    window.addEventListener("resize", () => {
      fitDock();
      [...rateView.dom.fields.values()].filter((menu) => menu.open).forEach(placeStripPop);
    });
    drawRates();
  }

  /**
   * @returns {Element[]|null} the metric fields of the status strip, each shown again with the "+N" hidden and the strip
   * neither tight nor crowded; null, the strip left as it is, before the strip is drawn or while a field's pop is open.
   */
  function unfoldStrip() {
    const dom = rateView.dom;
    const nodes = dom ? [...dom.fields.values()] : [];
    if (!dom || nodes.some((node) => node.open)) {
      return null;
    }
    ["data-crowded", "data-tight"].forEach((name) => document.getElementById("strip").removeAttribute(name));
    nodes.forEach((node) => node.removeAttribute("data-fold"));
    dom.more.hidden = true;
    return nodes;
  }

  /**
   * @returns {boolean} whether the shown fields of the status strip in the bottom bar spill past its width or overlap.
   */
  function stripSpills() {
    const fields = document.getElementById("strip-fields");
    const boxes = [...fields.querySelectorAll(":scope > .strip-field, :scope > .rates > *")].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect());
    return fields.scrollWidth > fields.clientWidth + 1 || boxes.some((one, at) => boxes.slice(at + 1).some((other) => one.left < other.right - 1 && other.left < one.right - 1));
  }

  /**
   * @param {() => boolean} toolsSpill whether the page tools beside the strip leave their one row.
   * @returns {boolean} whether the status strip sits in the bottom bar, every metric field unfolded first; a cut sun line
   * then makes the strip tight, so that the line and not the tools gives up its room, and the trailing metric fields
   * fold into the "+N" while the strip or the tools still have no room.
   */
  function foldStrip(toolsSpill) {
    const dom = rateView.dom;
    const fields = document.getElementById("strip-fields");
    const nodes = unfoldStrip();
    if (!nodes || fields.closest("#sheet") || !fields.clientWidth) {
      return false;
    }
    const note = document.getElementById("sky-note");
    document.getElementById("strip").toggleAttribute("data-tight", note.scrollWidth > note.clientWidth);
    PageBar.foldTail(nodes, () => stripSpills() || toolsSpill(), (node, folded) => {
      node.setAttribute("data-fold", "");
      dom.more.hidden = false;
      dom.more.textContent = `+${folded}`;
    }, 0);
    return true;
  }

  /**
   * @param {() => boolean} toolsSpill whether the page tools beside the strip leave their one row.
   */
  function crowdStrip(toolsSpill) {
    if (stripSpills() || toolsSpill()) {
      document.getElementById("strip").setAttribute("data-crowded", "");
    }
  }

  function toggleStripMetric(id) {
    const chosen = settings.rates;
    chooseRates({...chosen, metrics: chosen.metrics.includes(id) ? chosen.metrics.filter((other) => other !== id) : [...chosen.metrics, id]});
  }

  /**
   * @returns {Element} Controls › Strip (313): which RATE_METRICS fields the status strip shows, the unit of its
   * counts and whether the top bar carries the account chip; every change is a signed settings save.
   */
  function stripControls() {
    const unit = h("select", {class: "mach-select strip-unit", ...named("Unit", "Unit: the period the strip's counts are given per"), on: {change: () => chooseRates({...settings.rates, period: unit.value})}},
      RATE_PERIODS.map(([id, short, per]) => h("option", {value: id}, `${short} · ${per}`)));
    const fields = RATE_METRICS.map(([id, name, label]) => {
      const box = h("input", {type: "checkbox", class: "mach-toggle", role: "switch", "aria-label": `${label} in the strip`, on: {change: () => toggleStripMetric(id)}});
      return {id, label, box, row: h("label", {class: "mach-control", "data-metric": id}, h("span", {class: "mach-name"}, icon(name), h("span", {class: "mach-label"}, label)), box)};
    });
    const panel = h("section", {class: "card mach-panel strip-panel", "aria-label": "Strip"},
      h("div", {class: "row mach-head"}, h("h3", {}, "Strip"), h("span", {class: "spacer"}), accountChipToggle(), unit),
      h("div", {class: "mach-controls", role: "group", "aria-label": "Strip fields"}, fields.map((field) => field.row)));
    rateView.steer = {unit, fields};
    drawStripControls();
    return panel;
  }

  function drawStripControls() {
    const dom = rateView.steer;
    if (!dom) {
      return;
    }
    const chosen = settings.rates;
    dom.unit.value = periodOf(chosen.period)[0];
    for (const {id, label, box, row} of dom.fields) {
      const on = chosen.metrics.includes(id);
      box.checked = on;
      box.disabled = on ? chosen.metrics.length <= RATES.fewest : chosen.metrics.length >= RATES.most;
      row.setAttribute("data-tip", box.disabled ? `${label}: the strip shows ${RATES.fewest} to ${RATES.most} fields` : `${label}: shown in the strip or not`);
    }
  }

  function drawRates() {
    drawStripControls();
    const dom = rateView.dom;
    if (!dom) {
      return;
    }
    const chosen = settings.rates;
    const period = periodOf(chosen.period);
    const short = unitOf(period);
    const ids = chosen.metrics.filter(metricOf);
    if (ids.join(" ") !== [...dom.fields.keys()].join(" ")) {
      dom.fields = new Map(ids.map((id) => [id, stripField(metricOf(id))]));
      dom.host.replaceChildren(...dom.fields.values(), dom.more);
    }
    const span = `${windowName()} · ${short ? `/${short}` : "all"}`;
    dom.host.dataset.window = span;
    for (const [id, menu] of dom.fields) {
      const metric = metricOf(id);
      const entry = rateEntry(id, period);
      const value = rateText(entry, metric[3], metric[3] === "count" ? short : "");
      const summary = menu.querySelector("summary");
      summary.dataset.approx = String(Boolean(entry && entry.approx));
      summary.querySelector(".rate-value").textContent = value;
      summary.setAttribute("aria-label", `${metric[2]} ${value}`);
      summary.title = `${rateHint(entry, metric, period)} · ${span} · click for the last 24 h · ${Shortcuts.shown("range-next")} next window, ${Shortcuts.shown("range-back")} the one before`;
    }
    fitDock();
    drawMetricCard();
  }

  async function chooseRates(next) {
    if (!(await saveSettings({...settings, rates: next}))) {
      drawRates();
    }
  }

  async function fetchRates() {
    rateView.ticket += 1;
    const ticket = rateView.ticket;
    rateView.at = nowSeconds();
    try {
      const response = await fetch(`/api/rates?${windowQuery()}`, {cache: "no-store"});
      if (response.ok && ticket === rateView.ticket) {
        rateView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    drawRates();
  }

  function pollRates() {
    if (!document.hidden && nowSeconds() - rateView.at >= RATES.poll) {
      fetchRates();
    }
  }
