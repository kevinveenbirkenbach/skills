  const USAGE_GROUPS = [["skill", "Skill"], ["tool", "Tool"], ["subagent", "Subagent"], ["repo", "Repository"], ["model", "Model"], ["agent", "Agent"], ["account", "Account"], ["hour", "Hour"], ["day", "Day"]];
  const USAGE_PERIODS = [[3600, "Last hour"], [86400, "Last 24 h"], [7 * 86400, "Last 7 days"], [30 * 86400, "Last 30 days"], [90 * 86400, "Last 90 days"]];
  const USAGE_COUNTS = [["input", "Input"], ["output", "Output"], ["cache_read", "Cache read"], ["cache_write", "Cache write"], ["total", "Total"]];
  const USAGE_COLUMNS = [["key", "Name"], ...USAGE_COUNTS, ["share", "Share"], ["cost", "Est. $"], ["hit_rate", "Cache hit rate"]];
  const USAGE_EMPTY = {skill: "(no skill)", tool: "(text only)", subagent: "(main thread)", repo: "(no repository)", model: "(no model)", agent: "(no agent)", account: "(unmapped)"};
  const USAGE_SPANS = {hour: 3600, day: 86400};
  const USAGE_CONTEXT = ["Day", "Agent", "Turns", "Median", "p90", "Compactions"];
  const USAGE_CHART = {height: 200, row: 22, label: 150, value: 64, pie: 220, glyph: 6.5, min: 280, home: 480, tones: 10, inside: 0.06};
  const USAGE_UNIT_WORDS = {tokens: "tokens", dollars: "estimated $"};
  const usageView = {data: null, ask: 0, body: null, controls: null, group: "skill", period: 86400, span: null, filters: {}, sort: {key: "total", down: true}, contextOpen: false};
  const usageCount = (value) => Resources.compact(value);
  const usageDay = new Intl.DateTimeFormat("en-GB", {dateStyle: "medium", timeZone: "UTC"});
  const usageTime = (t, group) => (group === "day" ? usageDay : absolute).format(stampOf(t));

  function usagePanel() {
    const group = h("select", {class: "field use-select", "aria-label": "Group by", title: "Group the tokens by one dimension", "data-usage-group": "", "data-view-choice": "", on: {change: () => usageGroup(group.value)}},
      USAGE_GROUPS.map(([value, label]) => h("option", {value}, label)));
    const period = h("select", {class: "field use-select", "aria-label": "Period", title: "The period the tokens fall in", "data-usage-period": "", "data-view-choice": "", on: {change: () => usagePeriod(Number(period.value))}},
      USAGE_PERIODS.map(([value, label]) => h("option", {value: String(value)}, label)));
    const body = h("div", {class: "use-body"});
    usageView.body = body;
    usageView.controls = {group, period};
    const panel = h("section", {class: "card res-panel res-usage", "data-panel": "resources-usage", "aria-label": "Usage"},
      h("div", {class: "res-head", "data-legend-slot": ""}, h("span", {class: "res-title", title: "Usage", "aria-label": "Usage"}, icon("bi-pie-chart")), h("span", {class: "acc-title"}, "Usage"), h("span", {class: "spacer"}), group, period), body);
    return {panel, body};
  }

  function usageGroup(group) {
    usageView.group = group;
    fetchUsage();
  }

  function usagePeriod(seconds) {
    usageView.period = seconds;
    usageView.span = null;
    fetchUsage();
  }

  function usageQuery() {
    const span = usageView.span || {since: Math.floor(nowSeconds() - usageView.period), until: null};
    const pairs = [["group", usageView.group], ["since", String(span.since)], ...(span.until === null ? [] : [["until", String(span.until)]]), ...Object.entries(usageView.filters)];
    return pairs.map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(value)}`).join("&");
  }

  async function fetchUsage() {
    usageView.ask += 1;
    const ask = usageView.ask;
    try {
      const response = await fetch(`/api/usage?${usageQuery()}`, {cache: "no-store"});
      if (response.ok && ask === usageView.ask) {
        usageView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    if (ask === usageView.ask) {
      drawUsage();
    }
  }

  /**
   * @param key - the clicked row's group key: a dimension's value, or the start of an hour or day.
   */
  function usageDrill(key) {
    const group = usageView.group;
    if (Object.hasOwn(USAGE_SPANS, group)) {
      usageView.span = {since: key, until: key + USAGE_SPANS[group]};
    } else {
      usageView.filters = {...usageView.filters, [group]: key};
    }
    fetchUsage();
  }

  function usageUnfilter(name) {
    if (name === "span") {
      usageView.span = null;
    } else {
      usageView.filters = Object.fromEntries(Object.entries(usageView.filters).filter(([key]) => key !== name));
    }
    fetchUsage();
  }

  function usageSort(key) {
    usageView.sort = {key, down: usageView.sort.key === key ? !usageView.sort.down : key !== "key"};
    drawUsage();
  }

  /**
   * @param rows - /api/usage rows.
   * @returns the rows ordered by usageView.sort, a null value last in either direction.
   */
  function usageSorted(rows) {
    const {key, down} = usageView.sort;
    return [...rows].sort((a, b) => {
      const left = a[key];
      const right = b[key];
      if (left === right) {
        return 0;
      }
      if (left === null || right === null) {
        return left === null ? 1 : -1;
      }
      const order = typeof left === "number" && typeof right === "number" ? left - right : String(left).localeCompare(String(right));
      return down ? -order : order;
    });
  }

  function usageName(group, key) {
    if (Object.hasOwn(USAGE_SPANS, group)) {
      return usageTime(key, group);
    }
    return key === "" ? USAGE_EMPTY[group] : key;
  }

  function usageCells(row) {
    const cost = row.cost === null ? "–" : `$${row.cost.toFixed(2)}`;
    return [
      ...USAGE_COUNTS.map(([name]) => h("td", {"data-column": name}, usageCount(row[name]))),
      h("td", {"data-column": "share"}, row.share === null ? "–" : `${row.share} %`),
      h("td", {"data-column": "cost", title: row.cost === null ? "A model without a known price counts in this row" : ""}, cost),
      h("td", {"data-column": "hit_rate"}, row.hit_rate === null ? "–" : `${Math.round(row.hit_rate * 1000) / 10} %`),
    ];
  }

  /**
   * @param key - the group key a click drills into, as a table row's.
   * @returns the click and Enter or Space handlers that drill into key.
   */
  function usageDrillOn(key) {
    const press = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        usageDrill(key);
      }
    };
    return {click: () => usageDrill(key), keydown: press};
  }

  function usageRow(row, group) {
    const label = usageName(group, row.key);
    return h("tr", {class: "use-row", tabindex: 0, "data-key": String(row.key), title: `Show only ${label}`, on: usageDrillOn(row.key)},
      h("td", {"data-column": "key"}, label), usageCells(row));
  }

  async function usagePick(key, value) {
    if (settings.usage[key] !== value && (await saveSettings({...settings, usage: {...settings.usage, [key]: value}}))) {
      drawUsage();
    }
  }

  /**
   * @returns the Table only | Bars | Pie | Timeline and the Tokens | $ switches above the Usage table; the hub
   * settings keep both picks.
   */
  function usageSwitches() {
    const pick = (key, hint) => ([value, label]) => h("button", {type: "button", [`data-use-${key}`]: value, "aria-pressed": String(settings.usage[key] === value), title: hint(label), on: {click: () => usagePick(key, value)}}, label);
    return h("div", {class: "use-switches"},
      h("div", {class: "segmented use-switch", role: "group", "aria-label": "Chart"}, UsageChart.CHARTS.map(pick("chart", (label) => `${label}: the chart above the table, the top ${UsageChart.TOP} and the rest`))),
      h("div", {class: "segmented use-switch", role: "group", "aria-label": "Unit"}, UsageChart.UNITS.map(pick("unit", (label) => `${label}: the chart values in ${label === "$" ? "estimated dollars" : "tokens"}`))));
  }

  const usageTone = (group, index) => (group.rest ? "use-rest" : `use-c${index % USAGE_CHART.tones}`);
  const usageLabel = (group, entry) => (entry.rest ? `rest (${entry.count})` : entry.key === null ? "Total" : usageName(group, entry.key));
  const usageClip = (text, room) => {
    const most = Math.max(3, Math.floor(room / USAGE_CHART.glyph));
    return text.length > most ? `${text.slice(0, most - 1)}…` : text;
  };
  const usageDrillable = (entry, label) => (entry.rest || entry.key === null ? {} : {role: "button", tabindex: 0, "aria-label": `Show only ${label}`, on: usageDrillOn(entry.key)});

  function usagePartsKey() {
    return h("div", {class: "legend use-parts", "aria-label": "Bar parts"}, UsageChart.PARTS.map(([part, words]) => h("span", {class: `p-${part}`, "data-part": part}, h("i", {class: "swatch"}), words)));
  }

  /**
   * @param data - the /api/usage response.
   * @param unit - "tokens" or "dollars".
   * @param width - the chart width in px.
   * @returns the parts key and one horizontal bar per ranked() group, stacked input, output and cache.
   */
  function usageBars(data, unit, width) {
    const {groups} = UsageChart.ranked(data, unit);
    const label = Math.min(USAGE_CHART.label, Math.round(width * 0.35));
    const left = label + 8;
    const room = Math.max(width - left - USAGE_CHART.value, 1);
    const top = Math.max(0, ...groups.map((group) => group.value));
    const row = USAGE_CHART.row;
    const height = groups.length * row + 4;
    const svg = s("svg", {class: "chart use-svg use-bars", "data-chart": "bars", viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": `Top ${UsageChart.TOP} in ${USAGE_UNIT_WORDS[unit]}`});
    groups.forEach((group, index) => {
      const y = index * row + 2;
      const name = usageLabel(data.group, group);
      const parts = UsageChart.PARTS.map(([part, words]) => `${words.toLowerCase()} ${UsageChart.format(group.parts[part], unit)}`).join(", ");
      const bar = s("g", {class: `use-bar ${usageTone(group, index)}`, "data-key": group.rest ? null : String(group.key), "data-rest": group.rest ? "" : null, "data-value": group.value, ...usageDrillable(group, name)},
        s("title", {}, `${name}: ${UsageChart.format(group.value, unit)} (${parts})${group.priced ? "" : "; a model without a known price counts as $0"}`),
        s("text", {class: "use-label", x: label, y: y + row / 2, dy: "0.35em", "text-anchor": "end"}, usageClip(name, label)));
      let at = left;
      for (const [part] of UsageChart.PARTS) {
        const wide = top > 0 ? (group.parts[part] / top) * room : 0;
        if (wide > 0) {
          bar.append(s("rect", {class: `use-part p-${part}`, "data-part": part, x: fixed(at), y: y + 3, width: fixed(Math.max(wide, 0.5)), height: row - 6}));
          at += wide;
        }
      }
      bar.append(s("text", {class: "use-value", x: fixed(at + 4), y: y + row / 2, dy: "0.35em"}, `${UsageChart.format(group.value, unit)}${group.priced ? "" : "*"}`));
      svg.append(bar);
    });
    return [usagePartsKey(), svg];
  }

  function usageArc(center, radius, from, to) {
    if (to - from >= 0.9999) {
      return `M${center - radius},${center} a${radius},${radius} 0 1,0 ${2 * radius},0 a${radius},${radius} 0 1,0 ${-2 * radius},0 Z`;
    }
    const point = (turn) => `${fixed(center + radius * Math.sin(2 * Math.PI * turn))},${fixed(center - radius * Math.cos(2 * Math.PI * turn))}`;
    return `M${center},${center} L${point(from)} A${radius},${radius} 0 ${to - from > 0.5 ? 1 : 0},1 ${point(to)} Z`;
  }

  /**
   * @param data - the /api/usage response.
   * @param unit - "tokens" or "dollars".
   * @param width - the room in px.
   * @returns a pie of the ranked() groups, a slice of at least USAGE_CHART.inside of the turn labelled with its share
   * inside, and beside it a key of every group with its share.
   */
  function usagePie(data, unit, width) {
    const list = UsageChart.slices(UsageChart.ranked(data, unit).groups);
    const size = Math.min(USAGE_CHART.pie, width);
    const center = size / 2;
    const radius = center - 4;
    const svg = s("svg", {class: "chart use-svg use-pie", "data-chart": "pie", viewBox: `0 0 ${size} ${size}`, width: size, height: size, role: "img", "aria-label": `Share per group in ${USAGE_UNIT_WORDS[unit]}`});
    const key = h("ul", {class: "use-key", "aria-label": "Shares"});
    list.forEach((slice, index) => {
      const name = usageLabel(data.group, slice);
      const tone = usageTone(slice, index);
      key.append(h("li", {class: tone, "data-key": slice.rest ? null : String(slice.key), "data-share": slice.share}, h("i", {class: "swatch"}), h("span", {class: "use-key-name"}, name), h("span", {class: "use-key-share"}, `${slice.share} %`)));
      if (slice.to <= slice.from) {
        return;
      }
      svg.append(s("path", {class: `use-slice ${tone}`, "data-key": slice.rest ? null : String(slice.key), "data-rest": slice.rest ? "" : null, "data-share": slice.share, d: usageArc(center, radius, slice.from, slice.to), ...usageDrillable(slice, name)},
        s("title", {}, `${name}: ${slice.share} % · ${UsageChart.format(slice.value, unit)}`)));
      if (slice.to - slice.from >= USAGE_CHART.inside) {
        const turn = 2 * Math.PI * ((slice.from + slice.to) / 2);
        svg.append(s("text", {class: "use-share", x: fixed(center + radius * 0.62 * Math.sin(turn)), y: fixed(center - radius * 0.62 * Math.cos(turn)), dy: "0.35em", "text-anchor": "middle"}, `${Math.round(slice.share)} %`));
      }
    });
    return [h("div", {class: "use-pie-box"}, svg, key)];
  }

  function usageBandId(group, band) {
    return band.rest ? ViewStore.id("usage", group) : ViewStore.id("usage", group, "key", String(band.key));
  }

  function usageArea(frame, y, band, times, bucket) {
    const upper = times.map((t, at) => `${at ? "L" : "M"}${fixed(frame.x(t))},${fixed(y(band.upper[at]))} L${fixed(frame.x(t + bucket))},${fixed(y(band.upper[at]))}`);
    const lower = times.map((t, at) => `L${fixed(frame.x(t + bucket))},${fixed(y(band.lower[at]))} L${fixed(frame.x(t))},${fixed(y(band.lower[at]))}`).reverse();
    return `${upper.join(" ")} ${lower.join(" ")} Z`;
  }

  /**
   * @param data - the /api/usage response.
   * @param unit - "tokens" or "dollars".
   * @param width - the chart width in px.
   * @returns the series chips and a stacked area per top group and the rest over the period, drawn on the Resources
   * time axis; the hour and day groups get one column per step instead, a click on it drilling into that step.
   */
  function usageTimeline(data, unit, width) {
    const keys = UsageChart.ranked(data, unit).groups.filter((group) => !group.rest).map((group) => group.key);
    const hidden = new Set(ViewStore.get("resources.hidden"));
    const all = UsageChart.timeline(data, unit, keys, () => false);
    const shown = UsageChart.timeline(data, unit, keys, (band) => hidden.has(usageBandId(data.group, band)));
    const tones = new Map(all.bands.map((band, index) => [usageBandId(data.group, band), usageTone(band, index)]));
    const span = {from: all.times[0], to: all.times[all.times.length - 1] + all.bucket};
    const frame = resourceFrame({kind: "timeline", label: `Usage over time in ${USAGE_UNIT_WORDS[unit]}`}, span, {width, height: USAGE_CHART.height}, false);
    const y = resourceScale(frame, [0, Math.max(shown.top, unit === "dollars" ? 0.01 : 1)], (value) => UsageChart.format(value, unit), "left");
    const single = Object.hasOwn(UsageChart.SPANS, data.group);
    for (const band of shown.bands) {
      const tone = tones.get(usageBandId(data.group, band));
      const name = usageLabel(data.group, band);
      if (!single) {
        frame.svg.append(s("path", {class: `use-band ${tone}`, "data-band": usageBandId(data.group, band), "data-key": band.rest ? null : String(band.key), "data-rest": band.rest ? "" : null, "data-total": band.total, d: usageArea(frame, y, band, shown.times, shown.bucket), ...usageDrillable(band, name)},
          s("title", {}, `${name}: ${UsageChart.format(band.total, unit)} in the period`)));
        continue;
      }
      shown.times.forEach((t, at) => {
        if (band.values[at] <= 0) {
          return;
        }
        const step = {key: t, rest: false};
        const words = usageName(data.group, t);
        frame.svg.append(s("rect", {class: `use-step ${tone}`, "data-key": String(t), "data-total": band.values[at], x: fixed(frame.x(t)), width: fixed(Math.max(frame.x(t + shown.bucket) - frame.x(t) - 1, 1)), y: fixed(y(band.upper[at])), height: fixed(Math.max(y(band.lower[at]) - y(band.upper[at]), 0.5)), ...usageDrillable(step, words)},
          s("title", {}, `${words}: ${UsageChart.format(band.values[at], unit)}`)));
      });
    }
    const chips = single ? null : LegendChips.render(all.bands.map((band) => ({id: usageBandId(data.group, band), label: `${usageLabel(data.group, band)} ${UsageChart.format(band.total, unit)}`, tone: tones.get(usageBandId(data.group, band))})), "resources.hidden", "hidden");
    return [chips, frame.svg].filter(Boolean);
  }

  const USAGE_DRAW = {bars: usageBars, pie: usagePie, timeline: usageTimeline};

  /**
   * @param data - the /api/usage response.
   * @param width - the room in px.
   * @returns the chart the hub settings pick above the table, null for Table only or without a row.
   */
  function usageChart(data, width) {
    const chart = settings.usage.chart;
    if (!Object.hasOwn(USAGE_DRAW, chart) || !data.rows.length) {
      return null;
    }
    return h("div", {class: "use-chart", "data-use-drawn": chart, "data-use-unit-drawn": settings.usage.unit}, USAGE_DRAW[chart](data, settings.usage.unit, Math.max(Math.round(width), USAGE_CHART.min)));
  }

  function usageHead() {
    return h("tr", {}, USAGE_COLUMNS.map(([key, label]) => {
      const active = usageView.sort.key === key;
      return h("th", {scope: "col", "aria-sort": active ? (usageView.sort.down ? "descending" : "ascending") : "none"},
        h("button", {type: "button", class: "use-sort", "data-sort": key, title: `Sort by ${label}`, on: {click: () => usageSort(key)}}, label));
    }));
  }

  function usageTable(data) {
    if (!data.rows.length) {
      return h("p", {class: "muted"}, "No tokens in this period and filter.");
    }
    return h("div", {class: "acc-scroll"}, h("table", {class: "acc-table use-table", "data-usage-table": ""},
      h("thead", {}, usageHead()),
      h("tbody", {}, usageSorted(data.rows).map((row) => usageRow(row, data.group))),
      h("tfoot", {}, h("tr", {class: "use-total"}, h("th", {scope: "row"}, "Total"), usageCells(data.total)))));
  }

  function usageFilters() {
    const chip = (name, words) => h("button", {type: "button", class: "btn small soft use-filter", "data-filter": name, ...named(words, `Remove the filter ${words}`), on: {click: () => usageUnfilter(name)}}, h("span", {}, words), icon("bi-x-lg"));
    const chips = Object.entries(usageView.filters).map(([name, value]) => chip(name, `${name}: ${usageName(name, value)}`));
    if (usageView.span) {
      chips.push(chip("span", `from ${absolute.format(stampOf(usageView.span.since))}`));
    }
    return chips.length ? h("div", {class: "use-filters", role: "group", "aria-label": "Filters"}, chips) : null;
  }

  function usageContext(list) {
    if (!list.length) {
      return null;
    }
    const size = (value) => (value === null ? "–" : usageCount(value));
    const fold = {toggle: (event) => {
      usageView.contextOpen = event.currentTarget.open;
    }};
    return h("details", {class: "use-context", "data-usage-fold": "", open: usageView.contextOpen, on: fold}, h("summary", {class: "acc-title", title: "Context per turn: the median and p90 context size and the compactions per day and agent"}, "Context per turn"), h("div", {class: "acc-scroll"}, h("table", {class: "acc-table use-table", "data-usage-context": ""},
      h("thead", {}, h("tr", {}, USAGE_CONTEXT.map((name) => h("th", {scope: "col"}, name)))),
      h("tbody", {}, list.map((row) => h("tr", {"data-day": row.day, "data-agent": row.agent},
        h("td", {}, usageTime(row.day, "day")), h("td", {}, row.agent), h("td", {}, String(row.turns)), h("td", {}, size(row.median)), h("td", {}, size(row.p90)), h("td", {}, String(row.compactions))))))));
  }

  /**
   * @param data - the /api/usage response, null before the first answer.
   * @param width - the room of the chart in px.
   */
  /**
   * @param {Object[]} days - {day, turns} of the period, the newest day first.
   * @returns the line that says how many turns of the agents went to mail alone.
   */
  function usageMail(days) {
    const words = days.map(({day, turns}) => `${usageDay.format(new Date(`${day}T00:00:00Z`))}: ${turns}`).join(" · ");
    const line = h("p", {class: "muted use-note", "data-mail-turns": days.map(({turns}) => turns).join(" ")}, days.length ? `Turns that only handled mail – ${words}` : "No turn of this period only handled mail.");
    FullText.tip(line, "Turns of the agents that did nothing but read or pass on messages, by UTC day");
    return line;
  }

  function usageContent(data, width) {
    if (data === null) {
      return [h("p", {class: "muted"}, "…")];
    }
    return [
      usageFilters(),
      usageSwitches(),
      usageChart(data, width),
      usageTable(data),
      data.split ? h("p", {class: "muted use-note", "data-usage-split": ""}, "A message with several tools counts under each of them, so the shares can sum above 100 %.") : null,
      h("p", {class: "muted use-note", title: data.prices.source}, `Est. $ from the list prices of ${data.prices.date}; a model without a known price shows –.`),
      usageMail(data.mail_turns),
      usageContext(data.context),
    ].filter(Boolean);
  }

  function homeUsage() {
    homeFetch("usage", fetchUsage);
    return h("div", {class: "use-body"}, usageContent(usageView.data, USAGE_CHART.home));
  }

  function drawUsage() {
    const body = usageView.body;
    if (!body || !body.isConnected) {
      return;
    }
    usageView.controls.group.value = usageView.group;
    usageView.controls.period.value = String(usageView.period);
    body.replaceChildren(...usageContent(usageView.data, body.getBoundingClientRect().width));
  }
