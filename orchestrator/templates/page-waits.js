  const waitsView = {tick: 0, open: new Set()};
  const WAITS_WHY = "Waits on you: Waits on Operator, Match and the Stream act on it";

  const waitsPlan = () => {
    const inbox = state.inbox || [];
    const called = inbox.map((item) => (item.agent ? {...item, agent: nameOf(agentKey(item.agent))} : item));
    return {...Waits.plan(state.tasks, called), items: Waits.open(inbox)};
  };

  /**
   * @param {Object[]} parents the rows a waiting row may hang under here.
   * @param {Object[]} shown the rows the Tasks filter lets through.
   * @returns {Object} Waits.arrange() over the page's rows; the Tasks filter decides a row the register rows lack.
   */
  function waitsLaid(parents, shown) {
    const query = TaskQuery.parse(taskView.q);
    const context = taskQueryContext();
    return Waits.arrange(waitsPlan(), parents, shown, state.tasks, (row) => TaskQuery.matches(query, row, context));
  }

  /**
   * @param {string} label the hand's name for a screen reader and its tooltip.
   * @returns {HTMLElement} the waving hand (234): waveHands() shows ✋ and 👋 in turn, under prefers-reduced-motion it
   * stands still.
   */
  function wavingHand(label) {
    return h("span", {class: "waits-hand", role: "img", "aria-label": label, title: label}, Waits.hand(waitsView.tick, calm.matches));
  }

  function waveHands() {
    waitsView.tick += 1;
    const glyph = Waits.hand(waitsView.tick, calm.matches);
    for (const node of document.querySelectorAll(".waits-hand")) {
      if (node.textContent !== glyph) {
        node.textContent = glyph;
      }
    }
  }

  /**
   * @param {Object} item an open operator row of the inbox.
   * @returns {HTMLElement} what it asks: a decision's question as text, else its command on one line through the chip
   * of 215, whole on click.
   */
  const waitsWhat = (item) => (item.check === "decision" ? (strange(item.agent) ? asWritten : h)("span", {class: "waits-question"}, revealedLines(item.title)) : commandChip(item.command || item.title, "waits-cmd"));

  const openWaits = (event) => {
    event.stopPropagation();
    go("inbox", null);
  };

  /**
   * @param {Object} item an open operator row of the inbox.
   * @param {boolean} sub whether it hangs under its task.
   * @returns {HTMLElement} its row among the tasks (234): the waving hand, the orange Waits on you pill and edge, its id,
   * Open to Waits on Operator, where it is acted on, and what it asks.
   */
  function waitsEntry(item, sub) {
    const decision = item.check === "decision";
    return h("li", {class: sub ? "waits-row waits-sub-row" : "task-row waits-row", "data-operator": item.id, title: `${WAITS_WHY}.${item.blocked ? ` ${item.blocked}` : ""}`},
      h("div", {class: "head-row"}, wavingHand(`${item.id} waits on you`), pill("Waits on you", "warn"), decision ? pill("Decision", KIND_TONES.decision) : null, cliPill(item),
        h("code", {class: "task-id"}, revealed(item.id)), h("span", {class: "spacer"}),
        iconBtn("bi-box-arrow-up-right", `Open ${item.id}`, "btn small ghost waits-open", openWaits, `Open ${item.id} in Waits on Operator`)),
      waitsWhat(item));
  }

  /**
   * @param {string} task the task the rows hang under.
   * @param {Object[]} [items] its waiting operator rows.
   * @returns {Object} {badge, list}: the waving 🙋 badge with the count, a button that opens and shuts the sub-list of
   * the rows, shut until a click opens it and kept so across redraws; both null without rows.
   */
  function waitsUnder(task, items) {
    if (!items || !items.length) {
      return {badge: null, list: null};
    }
    const id = `waits-under-${task}`;
    const shut = !waitsView.open.has(task);
    const label = `${items.length} waiting on you under ${task}`;
    const list = h("ol", {class: "waits-sub", id, hidden: shut, "aria-label": label}, items.map((item) => waitsEntry(item, true)));
    const flip = (event) => {
      event.stopPropagation();
      const opening = list.hidden;
      list.hidden = !opening;
      event.currentTarget.setAttribute("aria-expanded", String(opening));
      if (opening) {
        waitsView.open.add(task);
      } else {
        waitsView.open.delete(task);
      }
    };
    const badge = h("button", {type: "button", class: "pill waits-badge", "data-tone": "warn", "data-waits": String(items.length), "aria-expanded": String(!shut), "aria-controls": id,
      ...named(label, `${label}: a click shows or hides them`), on: {click: flip}}, wavingHand(label), String(items.length));
    return {badge, list};
  }
