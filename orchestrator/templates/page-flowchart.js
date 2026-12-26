  const FLOW_KEYS = {mode: "burn.mode", kinds: "burn.flowKinds"};
  const flowChartView = {mode: FlowTime.mode(stored(FLOW_KEYS.mode, null)), kinds: FlowTime.kindsOf(stored(FLOW_KEYS.kinds, null)), url: "", data: null, box: null};
  const flowMode = () => flowChartView.mode === "flow" || flowChartView.mode === "flowtime";

  function pickBurnMode(id) {
    flowChartView.mode = FlowTime.mode(id);
    keep(FLOW_KEYS.mode, flowChartView.mode);
    drawTasks();
  }

  function pickFlowKind(id, on) {
    const picked = on ? [...flowChartView.kinds, id] : flowChartView.kinds.filter((kind) => kind !== id);
    flowChartView.kinds = FlowTime.kindsOf(picked);
    keep(FLOW_KEYS.kinds, flowChartView.kinds);
    drawTasks();
  }

  function burnModeControl() {
    return h("div", {class: "segmented", role: "group", "aria-label": "Burn chart mode"}, FlowTime.MODES.map(([id, label]) => h("button", {
      type: "button", class: "btn small", "data-burn-mode": id, "aria-pressed": String(flowChartView.mode === id), on: {click: () => pickBurnMode(id)},
    }, label)));
  }

  function flowKindControl() {
    return h("div", {class: "plan-group", role: "group", "aria-label": "Flow kinds"}, FlowTime.KINDS.map((kind) => h("label", {class: "check"},
      h("input", {type: "checkbox", "data-flow-kind": kind.id, checked: flowChartView.kinds.includes(kind.id), on: {change: (event) => pickFlowKind(kind.id, event.target.checked)}}), kind.label)));
  }

  function flowBands(svg, data) {
    const edges = FlowTime.stacked(data.bands);
    const top = Math.max(1, ...edges.map((point) => point.queued));
    const {x, y} = burnAxis(svg, data.since, data.until, top, BURN.right);
    for (const [name, label, colour] of [...FlowTime.BANDS].reverse()) {
      const line = edges.map((point) => `L${fixed(x(point.t))},${fixed(y(point[name]))}`).join(" ");
      const last = edges.length ? edges[edges.length - 1] : null;
      svg.append(s("path", {class: "flow-band", "data-band": name, "--band": colour, d: last ? `M${fixed(x(edges[0].t))},${fixed(y(0))} ${line} L${fixed(x(last.t))},${fixed(y(0))} Z` : ""},
        s("title", {}, `${label}: ${last ? last[name] - (name === "queued" ? last.running : name === "running" ? last.done : 0) : 0}`)));
    }
    return h("div", {class: "legend"}, FlowTime.BANDS.map(([name, label, colour]) => h("span", {class: "burn-key flow-key", "data-band": name, "--band": colour}, label)));
  }

  function flowDots(svg, data) {
    const dots = FlowTime.dots(data.records);
    const lines = (data.summary.all || {}).flow || {};
    const most = Math.max(60, ...dots.map((dot) => dot.flow), ...FlowTime.LINES.map((name) => lines[name] || 0));
    const [size, unit] = FlowTime.UNITS.find(([step]) => most >= step * 2) || FlowTime.UNITS[FlowTime.UNITS.length - 1];
    const {x, y} = burnAxis(svg, data.since, data.until, most / size, BURN.right);
    for (const name of FlowTime.LINES.filter((line) => typeof lines[line] === "number")) {
      const at = fixed(y(lines[name] / size));
      svg.append(s("line", {class: "flow-line", "data-line": name, "data-value": lines[name], x1: BURN.left, x2: BURN.width - BURN.right, y1: at, y2: at}, s("title", {}, `${name}: ${FlowTime.span(lines[name])}`)),
        s("text", {class: "axis flow-line-label", x: BURN.width - BURN.right, y: at, dy: "-0.3em", "text-anchor": "end"}, `${name} ${FlowTime.span(lines[name])}`));
    }
    const tints = Object.fromEntries(FlowTime.KINDS.map((kind) => [kind.id, kind.colour]));
    for (const dot of dots) {
      svg.append(s("circle", {class: "flow-dot", "data-kind": dot.kind, "data-id": dot.id, "--dot": tints[dot.kind], cx: fixed(x(Math.max(data.since, dot.done))), cy: fixed(y(dot.flow / size)), r: 4}, s("title", {}, dot.tip)));
    }
    return h("div", {class: "legend"}, FlowTime.KINDS.filter((kind) => flowChartView.kinds.includes(kind.id)).map((kind) => h("span", {class: "burn-key flow-key", "data-kind": kind.id, "--dot": kind.colour}, kind.label)),
      h("span", {class: "muted"}, `${dots.length} finished, flow time in ${unit}`));
  }

  function flowDrawn(data) {
    const time = flowChartView.mode === "flowtime";
    const svg = s("svg", {class: `chart burn flow-chart k-${flowChartView.mode}`, viewBox: `0 0 ${BURN.width} ${BURN.height}`, role: "img",
      "aria-label": time ? "Flow time: one dot per finished item; hover a dot for its wait and work time" : "Flow: queued, running and done items as stacked bands"});
    const legend = time ? flowDots(svg, data) : flowBands(svg, data);
    return [svg, legend, h("p", {class: "muted"}, `${data.records.length} items of the shown kinds in the time window`)];
  }

  async function flowFetch(url) {
    const result = await getJson(url);
    if (flowChartView.url !== url) {
      return;
    }
    flowChartView.data = result.ok && result.data ? result.data : null;
    if (flowChartView.box) {
      flowChartView.box.replaceChildren(...(flowChartView.data ? flowDrawn(flowChartView.data) : [h("p", {class: "muted", role: "alert"}, `No flow records: ${result.status} ${result.text}`.trim())]));
    }
  }

  const answersView = {summary: null, at: 0};
  const WAITS_REFRESH = 60000;

  function waitsHead() {
    const head = h("p", {class: "muted home-waits-head", "data-waits": ""}, FlowTime.answers(answersView.summary));
    if (Date.now() - answersView.at >= WAITS_REFRESH) {
      answersView.at = Date.now();
      getJson(FlowTime.query(FlowTime.OPERATOR_KINDS, null, "")).then((result) => {
        if (result.ok && result.data) {
          answersView.summary = result.data.summary;
          head.textContent = FlowTime.answers(answersView.summary);
        }
      });
    }
    return head;
  }

  const deckAnswers = {url: "", at: 0, summary: null};

  /**
   * @param {HTMLElement} node the Match deck head's answer field.
   * @param {Object[]} cards the cards the deck deals.
   * Fills node with FlowTime.deckAnswer() over the dealt cards' flow kinds (333 decision 4); /api/flow is asked again
   * once those kinds change or WAITS_REFRESH passed, and an answer for kinds no longer shown is dropped.
   */
  function matchAnswers(node, cards) {
    const kinds = FlowTime.matchKinds(cards);
    const url = kinds.length ? FlowTime.query(kinds, null, "") : "";
    if (url !== deckAnswers.url) {
      Object.assign(deckAnswers, {url, at: 0, summary: null});
    }
    node.textContent = FlowTime.deckAnswer(deckAnswers.summary);
    if (url && Date.now() - deckAnswers.at >= WAITS_REFRESH) {
      deckAnswers.at = Date.now();
      getJson(url).then((result) => {
        if (result.ok && result.data && deckAnswers.url === url) {
          deckAnswers.summary = result.data.summary;
          node.textContent = FlowTime.deckAnswer(deckAnswers.summary);
        }
      });
    }
  }

  /**
   * @param {Object[]} items open inbox items, each with ts in epoch seconds.
   * @returns {Object[]} them the longest waiting first.
   */
  const slowestFirst = (items) => [...items].sort((a, b) => (a.ts || 0) - (b.ts || 0));

  async function agentFlow(name, holder) {
    const result = await getJson(FlowTime.query(null, null, name));
    holder.textContent = FlowTime.profile(result.ok && result.data ? result.data.summary : null);
  }

  function flowChart() {
    const url = FlowTime.query(flowChartView.kinds, [state.since, state.until], FlowTime.scopeAgent(taskView.scope, lineHolders()));
    flowChartView.box = h("div", {class: "burn-box flow-box", "data-mode": flowChartView.mode}, flowChartView.data ? flowDrawn(flowChartView.data) : h("p", {class: "muted"}, "Loading flow records…"));
    if (flowChartView.url !== url) {
      flowChartView.url = url;
      flowFetch(url);
    }
    return flowChartView.box;
  }
