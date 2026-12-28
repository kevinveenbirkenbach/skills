  const boardOpen = new Set(BoardRules.kept(stored(STORE.boardFold, null)).cards);
  const FOLD_STOPS = "button, summary, details, select, input, a, .kanban-handle, .kanban-more";

  const cardId = BoardRules.idOf;

  /**
   * @param {Object} row a card.
   * @returns {HTMLElement} the small sign with the kind of its worker (480): Operator, Internal, Remote, Subagent or
   * External.
   */
  function workerSign(row) {
    const kind = BoardRules.workerOf(row, kanban.known);
    const [, word, glyph] = BoardRules.WORKERS.find(([id]) => id === kind);
    return h("span", {class: "worker-sign", "data-worker": kind, "data-tip": revealed(`${word}${row.worker && row.worker !== "-" ? `: ${row.worker}` : ""}`)}, icon(glyph), h("span", {}, word));
  }

  function flipCard(node, id) {
    const open = !boardOpen.has(id);
    boardOpen[open ? "add" : "delete"](id);
    keep(STORE.boardFold, {...boardFold(), cards: [...boardOpen]});
    node.dataset.open = String(open);
    node.querySelector(":scope > .kanban-more").hidden = !open;
    for (const mark of node.querySelectorAll(":scope > .head-row > [data-opens]")) {
      mark.setAttribute("aria-expanded", String(open));
    }
    if (open) {
      node.scrollIntoView({block: "nearest"});
    }
    kanban.relink();
  }

  /**
   * @param {Event} event the toggle of a card's menu.
   * Lifts the box of an opened menu above the cells, which scroll and would cut it, and places it beside its button
   * within the window.
   */
  function floatMenu(event) {
    const menu = event.currentTarget;
    const box = menu.querySelector(":scope > .menu-box");
    if (!menu.isConnected) {
      return;
    }
    if (!menu.open) {
      if (box.matches(":popover-open")) {
        box.hidePopover();
      }
      return;
    }
    box.popover = "manual";
    box.showPopover();
    const button = menu.getBoundingClientRect();
    const {width, height} = box.getBoundingClientRect();
    const within = (at, size, whole) => `${Math.max(8, Math.min(at, whole - size - 8))}px`;
    box.style.left = within(button.right - width, width, window.innerWidth);
    box.style.top = within(button.bottom + 4, height, window.innerHeight);
  }

  /**
   * @param {Object} row a card.
   * @returns {Object} the attributes that open and fold it in its place, by a click or Enter; events of its buttons,
   * links and opened part stay with them.
   */
  function openAttrs(row) {
    const id = cardId(row);
    const flip = (event) => flipCard(event.currentTarget, id);
    return {tabindex: 0, "data-open": String(boardOpen.has(id)), "data-focus": `card:${id}`, on: {
      click: (event) => !event.target.closest(FOLD_STOPS) && flip(event),
      keydown: (event) => {
        if ((event.key === "Enter" || event.key === " ") && event.target === event.currentTarget) {
          event.preventDefault();
          flip(event);
        }
      },
    }};
  }

  const SUB_MODEL = /^subagent\b[^(]*\(([^)]{1,40})\)/i;

  /**
   * @param {Object} row a card.
   * @returns {number|null} the last sign of life of its worker in epoch seconds: the one the card names, the newest
   * heartbeat, else the last change.
   */
  function lifeOf(row) {
    if (Number.isFinite(row.seen)) {
      return row.seen;
    }
    return Object.hasOwn(state.beats, row.worker) ? state.beats[row.worker] : Number.isFinite(row.updated) ? row.updated : null;
  }

  /**
   * @param {Object} row a card.
   * @returns {string} the model it runs on: the one its row or its worker's name tells, else that of its session; "" for
   * an unknown one.
   */
  function modelOf(row) {
    const sub = SUB_MODEL.exec(String(row.worker));
    if (row.model || sub) {
      return row.model ? row.model : sub[1];
    }
    const key = row.worker ? agentKey(row.worker) : "";
    return Object.hasOwn(kanban.models, key) ? kanban.models[key] : "";
  }

  const modelWords = (model) => (model ? revealed(model) : "not told");

  function workerWords(row) {
    if (row.remote) {
      return row.remote.owner ? `ordered by ${row.remote.owner}` : "ordered by nobody named";
    }
    if (row.parent) {
      return `helper of ${row.parent}`;
    }
    return row.worker && row.worker !== "-" ? row.worker : "nobody";
  }

  /**
   * @param {Object} row a card.
   * @param {Array} links its link and button nodes, null for none.
   * @returns {HTMLElement} what stands first in an opened card: task, worker, model, last sign of life and its links.
   */
  function cardFacts(row, links) {
    const seen = lifeOf(row);
    const given = links.filter(Boolean);
    return h("div", {class: "card-facts"}, meta([["Task", revealed(row.task)], ["Worker", revealed(workerWords(row))], ["Model", modelWords(modelOf(row))], ["Last sign of life", seen === null ? "none" : `${Kanban.span(state.now - seen)} ago`]]),
      given.length ? h("div", {class: "actions card-links"}, given) : null);
  }

  /**
   * @param {Object} row a card of a source that takes a drop.
   * @returns {Object} the events of its drag, which dropSrc() ends.
   */
  function sourceDrag(row) {
    return {dragstart: srcDrag(row), dragend: () => {
      kanban.dragging = null;
    }};
  }

  /**
   * @param {string} url an https address.
   * @param {string} label its words.
   * @param {string} glyph its icon.
   * @returns {HTMLElement|null} a link that opens beside the hub; null for another kind of address.
   */
  function cardLink(url, label, glyph) {
    return /^https:\/\//.test(String(url)) ? h("a", {class: "btn small soft", href: url, target: "_blank", rel: "noopener noreferrer"}, icon(glyph), label) : null;
  }

  const cardButton = (label, glyph, hint, run) => h("button", {type: "button", class: "btn small soft", ...named(label, hint), on: {click: run}}, icon(glyph), label);

  /**
   * @param {Object} row an agent task's row.
   * @returns {Array} its links: the task sheet, its pull requests by reference or branch.
   */
  function taskLinks(row) {
    const pulls = kanban.github.filter((one) => (row.refs || []).includes(SourceEdit.refOf(one)) || (one.kind === "pr" && row.branch !== "-" && one.branch === row.branch));
    const known = state.tasks.some((one) => one.task === row.task);
    return [known ? cardButton("Open task", "bi-box-arrow-up-right", `Open ${row.task}: priority, WSJF, RASCI and signed changes`, () => taskSheet(row.task)) : null, ...pulls.map((one) => cardLink(one.url, revealed(one.task), "bi-github"))];
  }

  /**
   * @param {Object} row a card.
   * @param {Object|null} mark its live helpers {name, live, text, full, helpers}: text the "n of limit" of its session in
   * model units (329), empty for a remote agent; null without any.
   * @returns {Object} {mark, list}: a button with their number that opens the card, and in the opened card the list with
   * the task and the model of each.
   */
  function helperMark(row, mark) {
    if (!mark || !mark.live) {
      return {mark: null, list: null};
    }
    const count = `${mark.live} ${mark.live === 1 ? "subagent" : "subagents"}`;
    const units = mark.text ? `, ${mark.text} units of the limit per session${mark.full ? "; at its limit, the next one waits" : ""}` : "";
    const button = h("button", {type: "button", class: "pill helper-mark", "data-opens": "", "data-wip": mark.session, "data-wip-full": String(mark.full), "data-helpers": String(mark.live), "data-tone": mark.full ? "bad" : null, "aria-expanded": String(boardOpen.has(cardId(row))),
      ...named(revealed(`${mark.name}: ${count}`), revealed(`${mark.name}: ${count} at work${units}; opens the card with the list`)), on: {click: (event) => flipCard(event.currentTarget.closest(".kanban-card"), cardId(row))}},
    icon(mark.full ? "bi-cone-striped" : "bi-cpu"), String(mark.live), mark.text ? h("span", {class: "helper-units"}, `· ${mark.text}`) : null);
    const list = h("ul", {class: "helper-list", "aria-label": revealed(`Subagents of ${mark.name}`)}, mark.helpers.map((one) => h("li", {}, icon("bi-cpu"), h("span", {class: "helper-task"}, revealed(one.task)), pill(one.model ? revealed(one.model) : "model not told", "neutral"))));
    return {mark: button, list};
  }

  /**
   * @param {Object} row a card.
   * @param {string[]} place [lane, column].
   * @param {Object} parts {look: its KANBAN_STATES key, name: its class, attrs, on, head, more}: on its own events, head
   * the nodes beside its id, more those of the opened card.
   * @returns {HTMLElement} the card: sign, id and marks in its first line, its title in the second.
   */
  function plainCard(row, place, parts) {
    const [lane, column] = place;
    const open = openAttrs(row);
    const look = KANBAN_STATES.find((entry) => entry.key === parts.look);
    return stateTint(h("li", {class: `task-card kanban-card ${parts.name}`, "data-lane": lane, "data-column": column, "data-card-state": look.key, "data-tip": revealed(`${row.task}: ${BoardRules.nameOf(column)}`), ...parts.attrs, ...open, on: {...open.on, ...parts.on}},
      h("div", {class: "head-row"}, workerSign(row), h("code", {class: "task-id"}, revealed(row.task)), parts.head),
      h("span", {class: "kanban-title", "data-full": revealed(row.title)}, revealed(row.title)),
      h("div", {class: "kanban-more", hidden: !boardOpen.has(cardId(row))}, parts.more)), look);
  }

  const REMOTE_LOOKS = {waits: "operator", queued: "queued", done: "ended"};
  const REMOTE_FAULTS = ["start failed", "failed", "broken", "wrong user"];

  /**
   * @param {Object} row a BoardRules.remoteCard().
   * @returns {HTMLElement|null} what the approved waiting list says of it: what it waits for, and why it goes to a finished
   * session or to a new one; null for an agent no list started.
   */
  function queueFacts(row) {
    const told = row.remote.queue ? [["Waits for", row.remote.queue.reason], ["Session", row.remote.queue.why]].filter(([, words]) => words) : [];
    return told.length ? meta(told) : null;
  }

  /**
   * @param {Object} row a BoardRules.remoteCard().
   * @param {string} lane its lane id.
   * @param {string} column its column.
   * @returns {HTMLElement} the card of a remote agent: its state, its helpers and, opened, its session, its pull request
   * and what it asks.
   */
  function remoteBoardCard(row, lane, column) {
    const shown = CloudBoard.stateOf(row.remote);
    const look = REMOTE_FAULTS.includes(shown) ? "blocked" : shown === "silent" ? "stale" : Object.hasOwn(REMOTE_LOOKS, column) ? REMOTE_LOOKS[column] : "running";
    const helpers = helperMark(row, {session: row.task, name: row.task, live: row.helpers.length, text: "", full: false, helpers: row.helpers});
    const asked = row.remote.questions.map((one) => h("li", {}, revealedLines(one.text)));
    const onAgents = () => {
      go("agents", null);
      cloudOpen(row.remote.topic);
    };
    const links = [cardLink(row.session, "Open session", "bi-cloud"), row.pull ? cardLink(row.pull.url, CloudBoard.pullWords(row.pull), "bi-github") : null, row.remote.listed === false ? null : cardButton("On page Agents", "bi-people", `Open ${row.task} among the cloud agents`, onAgents)];
    return plainCard(row, [lane, column], {look, name: "remote-card", on: null, attrs: {"data-remote": row.remote.topic, "data-remote-state": shown}, head: [helpers.mark, pill(shown, look === "blocked" ? "bad" : look === "operator" ? "warn" : "neutral")],
      more: [cardFacts(row, links), queueFacts(row), helpers.list, asked.length ? h("ul", {class: "remote-asks", "aria-label": "What it asks"}, asked) : null]});
  }

  /**
   * @param {Object} row a card of BoardRules.helperCards().
   * @param {string} lane its lane id.
   * @param {string} column its column.
   * @returns {HTMLElement} the card of a helper, which names the one it works for.
   */
  function helperBoardCard(row, lane, column) {
    return plainCard(row, [lane, column], {look: "running", name: "helper-card", on: null, attrs: {"data-helper-of": row.parent}, head: [h("span", {class: "muted helper-of"}, icon("bi-arrow-return-right"), revealed(row.parent))], more: [cardFacts(row, [])]});
  }

  /**
   * @param {Object} row a session of BoardRules.seated() without a task of its own.
   * @param {string} lane its lane id.
   * @param {string} column its column.
   * @returns {HTMLElement} its card, which carries its helpers.
   */
  function sessionBoardCard(row, lane, column) {
    const helpers = helperMark(row, kanban.helpers[row.task]);
    return plainCard(row, [lane, column], {look: "running", name: "session-card", on: null, attrs: {"data-session": row.task}, head: [helpers.mark], more: [cardFacts(row, []), helpers.list]});
  }
