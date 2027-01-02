  const CLOUD_ID = "cloud:";
  const CLOUD_R = {orbit: 10, lane: 6};
  const CLOUD_ROWS = 3;
  const cloudShown = () => stored(STORE.cloudShown, true) !== false;

  /**
   * @returns {Object[]} one graph node per cloud agent of the list the board shows, a subagent of the agent that
   * ordered it, with that agent's name as owner and its lane as cloud; it hangs under the Chair while the graph does
   * not know its owner. None while the switch is off, while the page shows a moment of the past or external principals
   * alone, and on any other page.
   */
  function cloudNodes() {
    const due = cloudShown() && live() && ui.screen === "agents" && scopeMode() !== HumanAgents.EXTERNAL;
    const lanes = due ? cloudBoard.data.lanes || [] : [];
    const known = new Set(state.graph.nodes.map((node) => node.id));
    return CloudBoard.groups(lanes, cloudAgentNames(), Organigram.chairman(state.claims)).flatMap(({owner, lanes: own}) => {
      const key = agentKey(owner);
      return own.map((lane) => ({id: `${CLOUD_ID}${lane.topic}`, kind: "subagent", parent: known.has(key) ? key : chairKey(), owner: revealed(owner), label: lane.topic, timeline: [], tasks: [], claims: [], cloud: lane}));
    });
  }

  /**
   * @returns {Object[]} the cloudNodes() of the agents the shared filter's agent: values pick (agentPicked()); those of
   * an agent the lifetime choice hides (agentShown()) stand under the Chair.
   */
  const lifeClouds = () => cloudNodes().filter((node) => agentPicked([node.parent])).map((node) => (agentShown(node.parent) ? node : {...node, parent: chairKey()}));

  const cloudKind = (node) => `Cloud agent of ${node.owner}`;

  /**
   * @param {Object} node one of cloudNodes().
   * @returns {Object} its fields in the 3D graph: its name with what it is, its state, the tone of a question, of
   * silence or of a start still to come, and its start, without which it takes the time of its parent there.
   */
  function cloudBall(node) {
    const shown = CloudBoard.stateOf(node.cloud);
    return {label: `${node.label} · ${kindOf(node)}`, cloud: shown, tone: CloudBoard.LOUD.includes(shown) ? "warn" : CloudBoard.runs(node.cloud) === null ? "muted" : null, ts: node.cloud.start};
  }

  /**
   * @param {number} r the radius of a circle.
   * @returns {SVGElement} the cloud sign inside it.
   */
  const cloudSign = (r) => s("use", {class: "cloud-sign", href: "#bi-cloud", x: fixed(-r * 0.7), y: fixed(-r * 0.7), width: fixed(r * 1.4), height: fixed(r * 1.4)});

  /**
   * @param {Object[]} nodes cloud agents of lifeClouds().
   * @returns {Map} by the id of the agent they stand around: how far from its middle its name is clear of them.
   */
  function cloudEdges(nodes) {
    const counts = new Map();
    nodes.forEach(({parent}) => counts.set(parent, counts.has(parent) ? counts.get(parent) + 1 : 1));
    return new Map([...counts].map(([id, count]) => [id, Space.cloudEdge(count)]));
  }

  /**
   * @param {Object[]} nodes cloud agents of lifeClouds().
   * @param {Map} spots the places of all agents by id.
   * @returns {SVGElement} their marks for Orbit and Chord, each with a line to the agent it stands around.
   */
  function cloudMarks(nodes, spots) {
    const line = (node) => {
      const [from, to] = [spots.has(node.parent) ? spots.get(node.parent) : {x: 0, y: 0}, spots.get(node.id)];
      return s("line", {class: "cloud-line", x1: fixed(from.x), y1: fixed(from.y), x2: fixed(to.x), y2: fixed(to.y)});
    };
    return s("g", {}, nodes.map(line), nodes.map((node) => nodeMark(node, {...spots.get(node.id), r: CLOUD_R.orbit}, null)));
  }

  /**
   * @returns {HTMLButtonElement} the switch that shows the cloud agents in every view of page Agents, kept in this
   * browser.
   */
  function cloudSwitch() {
    const button = h("button", {type: "button", class: "btn small icon-only", "aria-label": "Cloud agents in every view", "data-tip": "Cloud agents in every view: each one beside the agent that ordered it", "aria-pressed": String(cloudShown()), on: {click: () => {
      keep(STORE.cloudShown, !cloudShown());
      button.setAttribute("aria-pressed", String(cloudShown()));
      drawCloudViews();
    }}}, icon("bi-cloud"));
    return button;
  }

  function drawCloudViews() {
    stage();
    drawSpawn();
  }

  /**
   * @param {string} topic a cloud agent, picked in a view: the board unfolds, opens it and takes the focus.
   */
  function cloudOpen(topic) {
    keep(STORE.cloudFolded, false);
    cloudBoard.open.add(topic);
    paintCloudBoard();
    refocus(cloudBoard.dom.tree, `cloud-lane-${topic}`);
  }

  /**
   * @param {Function} middleOf (id) => the middle of the lane of an agent of the Swimlane.
   * @param {Function} x (ts) => the place of a second on its time axis.
   * @param {number[]} range [from, to], the seconds the axis spans.
   * @returns {SVGElement} a line per cloud agent in the lane of the agent that ordered it, from its start to its last
   * sign of life, with its sign at the end; one that has not started stands at the end of the axis.
   */
  function cloudLives(middleOf, x, range) {
    const place = (ts) => x(Math.min(Math.max(ts, range[0]), range[1]));
    const known = (...times) => times.find((ts) => Number.isFinite(ts));
    const lanes = new Map();
    lifeClouds().forEach((node) => lanes.set(middleOf(node.parent), [...(lanes.get(middleOf(node.parent)) || []), node]));
    return s("g", {}, [...lanes].map(([middle, nodes]) => {
      const lives = nodes.map(({cloud}) => [known(cloud.start, range[1]), known(cloud.ended, cloud.beat, cloud.start, range[1])].map(place));
      return CloudBoard.slots(lives.map(([, to]) => to), 2 * CLOUD_R.lane, CLOUD_ROWS).map((at, index) => {
        const y = middle + (at.row - 1) * 2 * CLOUD_R.lane;
        return [s("line", {class: "cloud-line", x1: fixed(lives[index][0]), x2: fixed(lives[index][1]), y1: fixed(y), y2: fixed(y)}), nodeMark(nodes[index], {x: at.x, y, r: CLOUD_R.lane}, null)];
      });
    }));
  }
