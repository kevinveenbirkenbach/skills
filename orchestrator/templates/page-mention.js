  const MENTION_HOVER_MS = 400;
  const mentionPicks = new WeakMap();
  const mentionHover = {timer: 0};
  const mentionRoster = () => Mentions.roster(people(), state.presence || {}, HUMAN);
  const mentionTasks = () => state.tasks.filter((row) => row.kind === "task");
  const mentionName = (key) => (people()[key] ? nameOf(key) : "");

  /**
   * @param {HTMLElement} field a field slashBind() serves.
   * @param {string} shown the word the field shows, such as "@Main 2.0".
   * @param {string} wire the token it stands for, such as "@<session id>".
   */
  function mentionKeep(field, shown, wire) {
    const picks = mentionPicks.get(field) || new Map();
    picks.set(shown, wire);
    mentionPicks.set(field, picks);
  }

  /**
   * @param {HTMLElement} field a field slashBind() serves.
   * @returns {Array<{shown, wire}>} the agents picked into the field, for Mentions.tokens().
   */
  function mentionPicksOf(field) {
    return [...(mentionPicks.get(field) || new Map())].map(([shown, wire]) => ({shown, wire}));
  }

  /**
   * @param {HTMLElement} field a field slashBind() serves.
   * @returns {string} its text as stored and sent: every agent picked into it as @<session id>.
   */
  function mentionWire(field) {
    return Mentions.encode(field.value, mentionPicksOf(field));
  }

  /**
   * @param {HTMLTextAreaElement} field a field slashBind() serves.
   * @param {string} wire a text as mentionWire() gives it; the field shows it with its agents by name.
   */
  function fieldFill(field, wire) {
    Mentions.picksOf(wire, mentionName).forEach((pick) => mentionKeep(field, pick.shown, pick.wire));
    field.value = Mentions.named(wire, mentionName);
  }

  function mentionOpen(node) {
    const anchor = () => (node.isConnected ? node : null);
    if (node.dataset.mention === "agent") {
      if (ui.agent !== node.dataset.id) {
        openAgent(node.dataset.id, anchor, null, true);
      }
    } else {
      taskSelect(node.dataset.id, anchor, null);
    }
  }

  /**
   * @param {string} kind agent or task.
   * @param {string} id its session id or task id.
   * @param {string} label what the mention shows.
   * @param {string} hint its tooltip.
   * @returns {HTMLElement} the mention: a pointer resting on it opens the agent menu or the task card, a click at once.
   */
  function mentionNode(kind, id, label, hint) {
    return h("button", {type: "button", class: "linkish mention", "data-mention": kind, "data-id": id, title: hint, on: {
      click: (event) => {
        event.stopPropagation();
        window.clearTimeout(mentionHover.timer);
        mentionOpen(event.currentTarget);
      },
      pointerenter: (event) => {
        const node = event.currentTarget;
        window.clearTimeout(mentionHover.timer);
        if (event.pointerType !== "touch") {
          mentionHover.timer = window.setTimeout(() => mentionOpen(node), MENTION_HOVER_MS);
        }
      },
      pointerleave: () => window.clearTimeout(mentionHover.timer),
    }}, label);
  }

  /**
   * @param {string} text a message as stored, or a radio row.
   * @param {string} [wire] the stored text a row the hub relayed came from; the row names its agents, which this text
   * holds as @<session id>.
   * @returns {Array<Node|string>} text with every known agent and register task as a mentionNode(); unknown ones stay
   * text.
   */
  function mentionNodes(text, wire) {
    const found = Mentions.tokens(text, wire ? Mentions.picksOf(wire, mentionName) : []);
    if (!found.length) {
      return [text];
    }
    const tasks = new Map(state.tasks.map((row) => [row.task, row]));
    const out = [];
    let at = 0;
    for (const token of found) {
      const row = token.kind === "task" ? tasks.get(token.id) : null;
      const name = token.kind === "agent" ? mentionName(token.id) : "";
      const node = name ? mentionNode("agent", token.id, revealed(`@${name}`), revealed(`Open ${name}`)) : row ? mentionNode("task", token.id, `#${token.id}`, revealed(titleOf(row))) : null;
      if (node) {
        out.push(text.slice(at, token.start), node);
        at = token.end;
      }
    }
    out.push(text.slice(at));
    return out.filter((part) => part !== "");
  }
