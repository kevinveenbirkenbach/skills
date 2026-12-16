  const DATA_LAND_TRIES = 24;
  const DATA_LAND_STEP = 250;
  const DATA_LANDED = 2400;

  function knownTargets() {
    const inbox = state.inbox || [];
    return {
      cards: new Set(inbox.map((item) => `${item.kind}:${item.id}`)),
      operator: new Set(inbox.filter((item) => item.kind === "operator").map((item) => item.id)),
      queue: new Set((state.queue_jobs || []).map((job) => job.id)),
    };
  }

  function landOn(selector, tries) {
    const node = document.querySelector(`#main ${selector}`);
    if (!node) {
      if (tries > 0) {
        window.setTimeout(() => landOn(selector, tries - 1), DATA_LAND_STEP);
      }
      return;
    }
    if (node.tagName === "DETAILS") {
      node.open = true;
    }
    node.scrollIntoView({block: "center"});
    node.classList.add("data-landed");
    window.setTimeout(() => node.classList.remove("data-landed"), DATA_LANDED);
  }

  function targetNode(found, known) {
    const place = DataLinks.resolve(found, known);
    if (!place.live) {
      return h("span", {class: "data-link data-gone", "data-target": found.kind, "data-tip": `${found.label}: gone`}, revealed(found.label));
    }
    return h("a", {class: "data-link", href: place.hash, "data-target": found.kind, "data-tip": `Open ${found.label}`, on: {click: (event) => {
      event.stopPropagation();
      if (found.kind === "card" || found.kind === "decision" || found.kind === "file") {
        toFront(found.key);
      }
      window.setTimeout(() => landOn(place.land, DATA_LAND_TRIES), 0);
    }}}, icon("bi-box-arrow-up-right"), revealed(found.label));
  }

  function actorNode(value) {
    const key = DataLinks.actorAgent(value, (who) => (people()[agentKey(who)] ? agentKey(who) : null));
    if (!key) {
      return revealed(DataGrid.shown(value));
    }
    return h("a", {class: "data-link agent-link", href: "#agents", "data-target": "agent", "data-tip": `Open ${value} in Agents`, on: {click: (event) => {
      event.stopPropagation();
      window.setTimeout(() => openAgent(key), 0);
    }}}, ringedFace(key, false, {named: false}), h("span", {class: "agent-name"}, revealed(value)));
  }

  function timeNode(ts) {
    return h("button", {type: "button", class: "linkish data-time", "data-ts": ts, "data-tip": `${stampOf(ts).toLocaleString("en-GB")}: open the Stream at that moment`, on: {click: (event) => {
      event.stopPropagation();
      setWindow(ts - 3600, ts + 60);
      go("stream", null);
    }}}, icon("bi-clock"), DataGrid.clock(ts, nowSeconds()));
  }

  function cellNode(column, value, record, known, switches) {
    if (column === "actor") {
      return actorNode(value);
    }
    if (switches.time && DataGrid.isTime(column, value)) {
      return timeNode(value);
    }
    const targets = DataLinks.targetsOf(column, value, record);
    const chips = switches.chips ? DataGrid.chips(value) : null;
    const body = chips ? h("span", {class: "data-chips"}, chips.map(([name, text]) => h("span", {class: "chip data-chip", "data-field": name}, revealed(text))))
      : revealed(DataGrid.shown(value));
    const whole = !chips && targets.some((found) => found.label === DataGrid.shown(value).trim());
    return targets.length ? [targets.map((found) => targetNode(found, known)), whole ? null : body] : body;
  }

  function fieldNode(column, value, record, known, switches) {
    if (value === null || value === undefined) {
      return h("span", {class: "muted"}, "–");
    }
    const parsed = record[column];
    if (parsed && typeof parsed === "object" && !(switches.chips && DataGrid.chips(value))) {
      return [DataLinks.targetsOf(column, value, record).map((found) => targetNode(found, known)), h("pre", {class: "data-field-json"}, revealed(JSON.stringify(parsed, null, 2)))];
    }
    return cellNode(column, value, record, known, switches);
  }
