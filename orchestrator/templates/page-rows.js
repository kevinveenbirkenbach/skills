  const ROW_SPLIT_LEAST = 900;
  const ROW_CARD_LEAST = 420;
  const ROW_COLUMN_LEAST = 260;
  const ROW_GAP = 8;
  const ROW_FACE = 16;
  const ROW_NAMES = ".row-wait, time, .agent-name, .row-who > span.agent-link, .row-who > strong, .row-to, .row-kind, .count, .row-text";
  const rowIds = {last: 0};
  const ROW_CONTROLS = "a, button, input, select, textarea, summary, label, [contenteditable]";
  const rowListeners = new Map();

  /**
   * @param {string} name a box of rows.
   * @returns {string} the view it shows, as ViewStore rows.views keeps it per box; a value outside RowViews.VIEWS,
   * or none, reads as Lines.
   */
  const rowView = (name) => RowViews.viewOf(ViewStore.get("rows.views")[name]);

  /**
   * A row, as a page hands it to a box of rows: key names it for good; stamp is a short text that changes whenever
   * the row would draw otherwise, and sig() the whole of what it draws; ts is its time in seconds; who names the
   * agent or actor it belongs to and sender() draws that one with a face of ROW_FACE pixels, which the hub's avatar
   * then draws without a badge (look.px of ringedFace()); to names the recipient, "" for none;
   * tag() draws its kind; text is its one line, a text or nodes, of which a command is a command chip; waiting marks a
   * row that waits for the operator, alarm an alarm;
   * attrs are the attributes of its element, class included, with the class row-stacked for a whole entry whose
   * parts stand under each other, its head being a row-meta; whole() draws the whole entry with every action it
   * has; dress(node, tipped) paints the element, puts what blocks it on tipped and names its tint in data-hint, a
   * text the foot of the box shows while the pointer or the focus is on the row (rowHinted()).
   *
   * @param {string} name the box, and the key of its view in ViewStore rows.views.
   * @param {Object} words {label, list, pager, who, empty}: the name of the box for a screen reader, the class of its
   * lists (feed), the key of its pager, the word for who a row belongs to (Agent, Actor) and empty(), which draws
   * what the box says without rows.
   * @param {Function} redraw draws the page's rows anew by calling drawRowBox() again.
   * @returns {Object} the box: root is its element, which fills the height its parent gives it.
   */
  function rowBox(name, words, redraw) {
    const body = h("div", {class: "rows-body"});
    const foot = h("div", {class: "rows-foot"});
    const box = {name, words, redraw, body, foot, hint: h("span", {class: "rows-hint muted"}), root: null, rows: [], byKey: new Map(), view: "", frame: null, open: "", picked: "", group: null, marked: null,
      at: {}, reveal: "", carried: "", drawn: "", named: name, rewound: false, settling: false, nodes: new Map(), used: new Map(), shown: [], paged: null};
    box.root = h("div", {class: "rows-box card flush", "data-rows": name, role: "region", "aria-label": words.label}, body, foot);
    tinted(box.root, "--rows-face", String(ROW_FACE));
    box.root.addEventListener("click", (event) => rowClick(box, event));
    box.root.addEventListener("keydown", (event) => rowKey(box, event));
    box.root.addEventListener("focusin", (event) => rowFocused(box, event));
    ["pointerover", "focusin", "pointerleave", "focusout"].forEach((name) => box.root.addEventListener(name, (event) => rowHinted(box, event)));
    return box;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Event} event a pointerover or focusin inside the box, or a pointerleave or focusout of it.
   * Writes the hint of the row under the pointer or the focus into the foot. A tooltip beside a row of the last line
   * would open over the pager, so this hint never is one. It stays while the pointer rests in the foot, where a hint
   * the foot cuts shows whole and can be copied (data-full).
   */
  function rowHinted(box, event) {
    const left = event.type === "pointerleave" || event.type === "focusout";
    if (!left && box.foot.contains(event.target)) {
      return;
    }
    const held = left ? null : event.target.closest("[data-hint]");
    const hint = held && box.body.contains(held) ? held.dataset.hint : "";
    box.hint.textContent = hint;
    box.hint.toggleAttribute("data-full", Boolean(hint));
    if (hint) {
      box.hint.dataset.full = hint;
    }
  }

  /**
   * @param {Object} box a box of rows.
   * Makes its next draw start anew, as after the page asked for another set of rows: every list on its first page,
   * and a pick that is gone gives way to the first row.
   */
  function rowRewind(box) {
    Object.keys(leafRooms).filter((key) => key === box.words.pager || key.startsWith(`${box.words.pager}/`)).forEach(roomRewind);
    box.rewound = true;
    if (box.frame) {
      box.frame.page = 0;
    }
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Function} onward (attrs) => the attributes of the button that the key of the next view presses, as
   * keyAttrs() of the page's Shortcuts.TABLE entry gives them.
   * @param {Function} back the same for the key of the previous view.
   * @returns {Object} {node, fill}: one group of icon buttons, one per view, the shown one pressed; fill() sets it to
   * the view of the box's name, as after the page gave the box another name, and keeps the focus on its button.
   */
  function rowSwitch(box, onward, back) {
    const node = h("div", {class: "segmented row-switch", role: "group", "aria-label": "View"});
    const pick = (id) => fadeTransition(() => ViewStore.update("rows.views", (views) => ({...views, [box.name]: id})), box.root);
    let filled = "";
    const fill = () => {
      const view = rowView(box.name);
      const held = node.contains(document.activeElement) ? document.activeElement.dataset.view : "";
      filled = `${box.name}/${view}`;
      node.replaceChildren(...RowViews.VIEWS.map(([id, label, glyph]) => {
        const keyed = id === RowViews.step(view, 1) ? onward : id === RowViews.step(view, -1) ? back : (attrs) => attrs;
        return h("button", {type: "button", class: "icon-only", "data-view": id, "aria-pressed": String(id === view), ...keyed(named(label)), on: {click: () => pick(id)}}, icon(glyph));
      }));
      if (held) {
        node.querySelector(`[data-view="${held}"]`).focus({preventScroll: true});
      }
    };
    if (rowListeners.has(box.words.pager)) {
      rowListeners.get(box.words.pager)();
    }
    rowListeners.set(box.words.pager, ViewStore.on("rows.views", () => {
      if (node.isConnected && filled !== `${box.name}/${rowView(box.name)}`) {
        fill();
        box.redraw();
      }
    }));
    fill();
    return {node, fill};
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} row one of its rows.
   * @param {string} form how the row shows: line, card, brick or pane.
   * @param {Function} build () => its element in that form.
   * @returns {Element} the element of the last draw while the row and whether it is open are unchanged, so a redraw
   * keeps what was typed and focused inside it; else a new one.
   */
  function rowNode(box, row, form, build) {
    const id = `${form}:${row.key}`;
    if (box.used.has(id)) {
      return box.used.get(id).node;
    }
    const sig = `${box.open === row.key}|${row.sig()}`;
    const was = box.nodes.get(id);
    const node = was && was.sig === sig ? was.node : build();
    box.used.set(id, {sig, node});
    box.shown.push(row.key);
    return node;
  }

  const rowWaits = (row) => h("span", {class: "row-flag"}, row.waiting ? h("span", {class: "row-wait", role: "img", ...named("Waits for you")}, icon("bi-hourglass-split")) : null);
  const rowCorner = (row) => (row.waiting ? h("span", {class: "row-flag row-corner"}, rowWaits(row).firstChild) : null);
  const rowRoute = (row) => h("span", {class: "row-who"}, row.sender(), row.to ? [icon("bi-arrow-right"), h("span", {class: "row-to"}, row.to)] : null);
  const rowStop = (row, cls, open) => ({...row.attrs, class: `${row.attrs.class} ${cls} row-stop${open ? " open" : ""}`, "data-row": row.key, "data-stop": `row:${row.key}`, tabindex: "-1"});
  const rowCount = (count) => `${count} ${count === 1 ? "entry" : "entries"}`;

  /**
   * @param {Element} node a part of a stop that the open entry repeats: its head, the head of a column, a lane's name.
   * @returns {Element} the part with its controls out of the tab order, so a list keeps one tab stop; the pointer
   * still reaches them, and the open entry offers them to the keyboard.
   */
  function rowQuiet(node) {
    node.querySelectorAll(`${ROW_CONTROLS}, [tabindex]`).forEach((inner) => inner.setAttribute("tabindex", "-1"));
    return node;
  }

  /**
   * @param {...Node} parts what the head of a stop holds.
   * @returns {Element} the head, its one line (rowQuiet()).
   */
  const rowHead = (...parts) => rowQuiet(h("div", {class: "row-head"}, parts));

  /**
   * @param {boolean|null} open whether the stop shows what it holds, null for a stop that opens nothing in place.
   * @param {number} level 1, or 2 for a stop listed under another one.
   * @returns {Object} the attributes of a stop that opens in place or is picked. A list item cannot say either, so
   * the stop is an item of a tree, and rowTree() names its list as one. Right opens such a stop and Left closes it
   * (rowFolded()), as a tree promises.
   */
  const rowFold = (open, level) => ({role: "treeitem", "aria-level": String(level), ...(open === null ? {} : {"aria-expanded": String(open)})});
  const rowTree = (label) => ({role: "tree", "aria-label": label});

  /**
   * @param {...Element} holders the parts of a stop that hold what names it: its head, and the text of a brick.
   * @returns {Object} the attribute that names the stop by its line alone: whether it waits, when, who, to whom, its
   * kind, its count and its text. Without it an item of a tree is named by all it holds, the whole entry of an open
   * stop and the rings of every face included. A part that holds another one leaves the naming to that one: the
   * sender without a face is its own name, the operator's holds a face and a name.
   */
  function rowNamed(...holders) {
    const found = holders.flatMap((holder) => (holder.matches(ROW_NAMES) ? [holder] : [...holder.querySelectorAll(ROW_NAMES)]));
    const parts = found.filter((part) => !found.some((other) => other !== part && part.contains(other)));
    parts.forEach((part) => {
      rowIds.last += 1;
      part.id = `row-name-${rowIds.last}`;
    });
    return {"aria-labelledby": parts.map((part) => part.id).join(" ")};
  }

  /**
   * @param {Element} node a stop.
   * @param {number} at its index among the stops of its level, from 0.
   * @param {number} of how many stops that level holds.
   * @returns {Element} the stop, which says where it stands if it is an item of a tree: a page holds only some of
   * the items, so the document alone would count them per page.
   */
  function rowPlaced(node, at, of) {
    if (node.getAttribute("role") === "treeitem") {
      node.setAttribute("aria-posinset", String(at + 1));
      node.setAttribute("aria-setsize", String(of));
    }
    return node;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} row one of its rows.
   * @returns {Element} the row on one line: time, small face, sender → recipient, kind and its text, cut where the
   * line ends; the open row holds the whole entry under the line.
   */
  function rowLine(box, row) {
    const open = box.open === row.key;
    const tag = h("span", {class: "row-kind"}, row.tag());
    const head = rowHead(rowWaits(row), when(row.ts), rowRoute(row), tag, h("span", {class: "row-text"}, row.text));
    const node = h("li", {...rowStop(row, "row-line", open), ...rowFold(box.frame.view === "split" ? null : open, box.frame.view === "grouped" ? 2 : 1), ...rowNamed(head)},
      head, open ? h("div", {class: "row-whole"}, row.whole()) : null);
    return row.dress(node, tag);
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} host the element that holds the part.
   * @param {string} id the part among the parts of the box's frame.
   * @param {Function} make () => its element.
   * @returns {Element} the part of that id inside host, made once per frame, so what it holds survives a redraw.
   */
  function rowPart(box, host, id, make) {
    if (!box.frame.parts.has(id)) {
      box.frame.parts.set(id, make());
      host.append(box.frame.parts.get(id));
    }
    return box.frame.parts.get(id);
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} host the element that holds the list.
   * @param {string} id the list among the parts of the box's frame, and the name of its group of stops.
   * @param {string} cls the classes of the list besides rows-list.
   * @param {string|null} tree the name of the list as a tree, whose stops are rowFold() items; null for a plain list.
   * @returns {Element} the list of that id inside host (rowPart()).
   */
  const rowList = (box, host, id, cls, tree) => rowPart(box, host, id, () => h("ol", {class: `${cls} rows-list`, "data-stops": id, ...(tree === null ? {} : rowTree(tree))}));

  /**
   * @param {Object} box a box of rows.
   * @param {Object[]} rows the rows a list shows.
   * @returns {number} the index of the row the shown page must hold, -1 for none: the row box.reveal names, else the
   * row that holds the focus.
   */
  function rowShown(box, rows) {
    const held = box.body.contains(document.activeElement) ? document.activeElement.closest("[data-row]") : null;
    const key = box.reveal || (held ? held.dataset.row : box.carried);
    return key ? rows.findIndex((row) => row.key === key) : -1;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element[]} lists the lists to fill, the first from top to bottom, then the next.
   * @param {string} key the pager key of the lists.
   * @param {Object[]} rows their rows.
   * @param {string} form line, card or brick.
   * @returns {Object} roomPage() of the rows in that form.
   */
  function rowPage(box, lists, key, rows, form) {
    const build = {line: rowLine, card: rowCard, brick: rowBrick}[form];
    return roomPage({key, boxes: lists, count: rows.length, gap: form === "card" ? ROW_GAP : 0, show: rowShown(box, rows), redraw: box.redraw,
      idOf: (at) => `${form}:${rows[at].key}${box.open === rows[at].key ? "+" : ""}`, node: (at) => rowPlaced(rowNode(box, rows[at], form, () => build(box, rows[at])), at, rows.length)});
  }

  /**
   * @param {Object} box a box of rows.
   * @param {string} view the view to draw, one of RowViews.VIEWS.
   * @returns {string} the frame that view takes at this width: List and content under ROW_SPLIT_LEAST pixels is
   * Lines.
   */
  const rowFrame = (box, view) => (view === "split" && box.root.getBoundingClientRect().width < ROW_SPLIT_LEAST ? "lines" : view);

  /**
   * @param {Object} box a box of rows.
   * @param {Object[]} rows its rows, the newest first.
   * @param {Object} how {polled, fresh, range, note, mark}: polled is true for a draw after a poll, which leaves every
   * element alone while no row, no view and no state of the box changed; fresh is true for a draw that builds every
   * row anew, as after something a row shows beyond its own data arrived, such as a loaded diff; range is [from, to]
   * in seconds, the time the rows span; note is a node for the left of the foot, or null; mark is a text that changes
   * whenever the note does.
   * @returns {boolean} whether the box drew.
   */
  function drawRowBox(box, rows, how) {
    const view = rowView(box.name);
    const frame = rowFrame(box, view);
    box.rows = rows;
    box.byKey = new Map(rows.map((row) => [row.key, row]));
    if (box.rewound || box.named !== box.name) {
      [box.rewound, box.named] = [false, box.name];
      box.picked = box.byKey.has(box.picked) ? box.picked : "";
    }
    if (how.polled && rowDrawn(box, frame, how) === box.drawn) {
      return false;
    }
    const held = box.body.contains(document.activeElement) ? document.activeElement : null;
    const stop = held ? held.closest("[data-stop]") : null;
    const lost = stop ? {id: stop.dataset.stop, row: stop.dataset.row || "", group: stop.closest("[data-stops]").dataset.stops, inner: held !== stop} : null;
    if (!box.frame || box.frame.view !== frame) {
      const body = h("div", {class: "rows-body"});
      box.body.replaceWith(body);
      box.body = body;
      box.frame = {view: frame, parts: new Map()};
      box.nodes = new Map();
      box.carried = lost ? lost.row : "";
      [box.picked, box.open] = frame === "split" ? [[box.carried, box.open, box.picked].find((key) => box.byKey.has(key)) || "", ""] : [box.picked, box.open];
    }
    box.view = view;
    box.root.dataset.view = view;
    box.root.dataset.frame = frame;
    [box.used, box.shown] = [new Map(), []];
    if (how.fresh) {
      box.nodes = new Map();
    }
    const empty = !rows.length;
    box.root.classList.toggle("rows-empty", empty);
    if (empty) {
      box.frame = null;
      box.body.replaceChildren(box.words.empty());
    }
    const draws = {lines: rowLinesView, split: rowSplitView, cards: rowCardsView, grouped: rowGroupedView, columns: rowColumnsView, timeline: rowTimelineView};
    const tall = () => [...box.body.querySelectorAll("[data-tall]")];
    const tops = tall().filter((node) => node.scrollTop).map((node) => [node.dataset.row, node.scrollTop]);
    keepTyping(box.body, () => keepScroll(box.body, () => {
      box.paged = empty ? null : draws[frame](box, how);
    }));
    tops.forEach(([key, top]) => tall().filter((node) => node.dataset.row === key).forEach((node) => Object.assign(node, {scrollTop: top})));
    box.nodes = box.used;
    [box.reveal, box.carried] = ["", ""];
    const span = box.paged && box.paged.last && frame !== "grouped" && frame !== "timeline" ? `${box.paged.first + 1}–${box.paged.last} of ${rows.length}` : "";
    footFilled(box.foot, () => [h("span", {class: "rows-note muted"}, how.note, span ? h("span", {class: "rows-span"}, span) : null), box.hint, ...(box.paged && box.paged.pager ? [box.paged.pager] : [])], box.body.querySelector('[tabindex="0"]'));
    rowStops(box, lost);
    box.drawn = rowDrawn(box, frame, how);
    return true;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {string} frame the frame it draws.
   * @param {Object} how drawRowBox()'s how.
   * @returns {string} a text that changes whenever a draw would show something else: the frame, the name and the
   * state of the box, the range, the key and stamp of every row and the whole of every row shown.
   */
  function rowDrawn(box, frame, how) {
    const shown = box.shown.map((key) => (box.byKey.has(key) ? box.byKey.get(key).sig() : "")).join("\u0001");
    return [frame, box.name, box.open, box.picked, box.group, JSON.stringify(box.marked), how.range.map(Math.round).join("-"), how.mark, box.rows.map((row) => `${row.key}:${row.stamp}`).join("|"), shown].join("\u0002");
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object|null} lost {id, row, group, inner}: the stop that held the focus before the draw, the key of its
   * row or "", the group of stops it stood in and whether the focus was on a control inside it; null when the focus
   * was elsewhere.
   * Gives every group of stops one tab stop, the one the group last had, else its first; and gives the focus back to
   * the stop that held it; when that stop is gone, to the stop that holds its row in the new view (the row, its
   * group or its mark), else to the group's tab stop.
   */
  function rowStops(box, lost) {
    box.body.querySelectorAll("[data-stops]").forEach((group) => {
      const stops = [...group.querySelectorAll("[data-stop]")];
      const kept = stops.find((node) => node.dataset.stop === box.at[group.dataset.stops]) || stops[0];
      stops.forEach((node) => node.setAttribute("tabindex", node === kept ? "0" : "-1"));
    });
    if (!lost || box.body.contains(document.activeElement)) {
      return;
    }
    const group = box.body.querySelector(`[data-stops="${CSS.escape(lost.group)}"]`) || box.body.querySelector("[data-stops]");
    const stops = group ? [...group.querySelectorAll("[data-stop]")] : [];
    const row = box.byKey.get(lost.row);
    const holds = (node) => node.dataset.row === row.key || node.dataset.group === row.who || (node.dataset.mark !== undefined && node.dataset.mark.split("\u0001").includes(row.key));
    const again = stops.find((node) => node.dataset.stop === lost.id) || (row && stops.find(holds)) || stops.find((node) => node.getAttribute("tabindex") === "0");
    if (again) {
      box.settling = true;
      again.focus({preventScroll: true});
      box.settling = false;
    }
  }

  /**
   * @param {Object} box a box of rows.
   * @param {FocusEvent} event a focusin inside it.
   * Makes the focused stop the tab stop of its group. In List and content the focus picks its row, unless the box
   * itself moved the focus there after a draw (rowStops()): what the right side shows only changes by the operator.
   */
  function rowFocused(box, event) {
    const stop = event.target.closest("[data-stop]");
    if (stop && stop === event.target) {
      const group = stop.closest("[data-stops]");
      box.at[group.dataset.stops] = stop.dataset.stop;
      group.querySelectorAll('[data-stop][tabindex="0"]').forEach((node) => node.setAttribute("tabindex", "-1"));
      stop.setAttribute("tabindex", "0");
      if (!box.settling && box.frame && box.frame.view === "split" && stop.dataset.row && box.picked !== stop.dataset.row) {
        box.picked = stop.dataset.row;
        box.redraw();
      }
    }
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} marked {who, keys} of a mark that is picked or let go.
   * Makes the next draw of the Timeline keep the lane of that mark on its page of lanes, if the page shows it now:
   * the entries of a mark take room from the lanes and give it back, so the lanes are paged anew whenever a mark is
   * picked or let go. A lane on another page stays there, so a page the operator turned to is not undone.
   */
  function rowLaneHeld(box, marked) {
    const shown = [...box.body.querySelectorAll("[data-lane]")].some((lane) => lane.dataset.lane === marked.who);
    box.carried = shown ? marked.keys.find((key) => box.byKey.has(key)) || "" : "";
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} from the stop of a plain list that holds the focus.
   * @param {number} by 1 for Right, -1 for Left.
   * @param {Function} go (stop) => whether it took the focus.
   * @returns {boolean} whether the key did something, as in a tree: Right opens a closed stop; Left closes an open
   * one, and on a row listed under a group it reaches that group, on the page that holds it.
   */
  function rowFolded(box, from, by, go) {
    const open = from.getAttribute("aria-expanded");
    if (open === (by > 0 ? "false" : "true")) {
      rowAct(box, from);
      return true;
    }
    if (by > 0 || from.getAttribute("aria-level") !== "2") {
      return false;
    }
    const head = () => [...box.body.querySelectorAll("[data-group]")].find((node) => node.dataset.group === box.group);
    if (!head()) {
      box.carried = from.dataset.row;
      from.blur();
      box.redraw();
    }
    return go(head());
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} stop a stop of the box: a row, a group or a mark.
   * Does what a click or Enter on it means: a row opens or closes in place, or shows on the right in List and
   * content; a group lists or folds its rows; a mark lists the entries it stands for.
   */
  function rowAct(box, stop) {
    box.at[stop.closest("[data-stops]").dataset.stops] = stop.dataset.stop;
    if (stop.dataset.group !== undefined) {
      box.group = box.group === stop.dataset.group ? null : stop.dataset.group;
    } else if (stop.dataset.mark !== undefined) {
      const marked = {who: stop.dataset.who, keys: stop.dataset.mark.split("\u0001")};
      rowLaneHeld(box, marked);
      box.marked = box.marked && box.marked.who === marked.who && box.marked.keys.join() === marked.keys.join() ? null : marked;
      roomRewind(`${box.words.pager}/marked`);
    } else if (box.frame.view === "split") {
      box.picked = stop.dataset.row;
    } else if (!stop.classList.contains("row-card")) {
      box.open = box.open === stop.dataset.row ? "" : stop.dataset.row;
      box.reveal = stop.dataset.row;
    }
    box.redraw();
    const again = [...box.body.querySelectorAll("[data-stop]")].find((node) => node.dataset.stop === stop.dataset.stop);
    if (again) {
      again.focus({preventScroll: true});
    }
  }

  function rowClick(box, event) {
    const stop = event.target.closest("[data-stop]");
    const control = event.target.closest(ROW_CONTROLS);
    const picked = window.getSelection();
    if (!stop || (control && control !== stop && stop.contains(control)) || event.target.closest(".row-whole") || (!picked.isCollapsed && stop.contains(picked.anchorNode))) {
      return;
    }
    rowAct(box, stop);
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} from the stop that holds the focus.
   * @param {string} key an arrow key, Home, End, PageUp or PageDown.
   * @returns {boolean} whether the key moved. In a plain list up and down step through the stops and turn the page at
   * its ends, right opens a stop and left closes it (rowFolded()). Where stops stand in lanes (the columns of Cards and Columns), up and down step
   * along the lane, then turn its own pager or go on in the lane beside it, and left and right reach the lane
   * beside. On the Timeline left and right step along the marks of a lane, up and down reach the nearest mark of the
   * lane above or below. Home and End reach the ends of the lane, PageUp and PageDown turn the page.
   */
  function rowMove(box, from, key) {
    const group = from.closest("[data-stops]");
    const stops = [...group.querySelectorAll("[data-stop]")];
    const laneOf = (node) => {
      const lane = node.closest("[data-lane]");
      return lane && group.contains(lane) ? lane.dataset.lane : null;
    };
    const lanes = [...new Set(stops.map(laneOf))];
    const own = stops.filter((node) => laneOf(node) === laneOf(from));
    const beside = (by) => stops.filter((node) => laneOf(node) === lanes[lanes.indexOf(laneOf(from)) + by]);
    const paged = group.dataset.stops === "main" ? box.paged : null;
    const go = (next) => {
      if (next) {
        next.focus({preventScroll: true});
      }
      return Boolean(next);
    };
    const ends = (list, by) => (by > 0 ? list[0] : list[list.length - 1]);
    const turn = (by) => {
      if (!paged || paged.page + by < 0 || paged.page + by >= paged.pages) {
        return false;
      }
      paged.open(paged.page + by);
      return go(ends([...box.body.querySelectorAll('[data-stops="main"] [data-stop]')], by));
    };
    const laneTurn = (by) => {
      const lane = from.closest(".rows-column");
      const button = lane ? lane.querySelector(`.leaf-pager-turn[aria-label="${by > 0 ? "Next page" : "Previous page"}"]:not(:disabled)`) : null;
      if (!button) {
        return false;
      }
      button.click();
      return go(ends([...lane.querySelectorAll("[data-stop]")], by));
    };
    const by = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[key];
    const along = key === "ArrowDown" || key === "ArrowUp";
    if (!by) {
      return {Home: () => go(own[0]), End: () => go(own[own.length - 1]), PageDown: () => turn(1), PageUp: () => turn(-1)}[key]();
    }
    if (box.frame.view === "timeline" && paged) {
      const left = from.getBoundingClientRect().left;
      const near = (list) => [...list].sort((one, two) => Math.abs(one.getBoundingClientRect().left - left) - Math.abs(two.getBoundingClientRect().left - left))[0];
      return along ? go(near(beside(by))) || turn(by) : go(own[own.indexOf(from) + by]);
    }
    if (laneOf(from) === null) {
      return along ? go(stops[stops.indexOf(from) + by]) || turn(by) : rowFolded(box, from, by, go);
    }
    if (along) {
      return go(own[own.indexOf(from) + by]) || laneTurn(by) || (box.frame.view === "cards" && go(ends(beside(by), by))) || (box.frame.view === "cards" && turn(by));
    }
    const next = beside(by);
    return go(next[Math.min(own.indexOf(from), next.length - 1)]) || turn(by);
  }

  /**
   * @param {Object} box a box of rows.
   * @param {KeyboardEvent} event a keydown inside it.
   * The keyboard alone does what the pointer does: the arrows, Home, End, PageUp and PageDown move (rowMove()), Enter
   * and Space act on the stop (rowAct()), and Escape closes the open row from anywhere inside it and gives it the focus.
   */
  function rowKey(box, event) {
    const stop = event.target.closest("[data-stop]");
    if (!stop || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }
    if (event.key === "Escape") {
      if (event.target.closest("input, textarea, select, [contenteditable], details[open]")) {
        return;
      }
      const row = stop.dataset.row;
      const shut = box.open && box.open === row ? "open" : box.marked && (stop.closest('[data-stops="marked"]') || stop.getAttribute("aria-pressed") === "true") ? "marked" : "";
      if (shut) {
        event.preventDefault();
        if (shut === "marked") {
          rowLaneHeld(box, box.marked);
        }
        box[shut] = shut === "open" ? "" : null;
        box.reveal = shut === "open" ? row : "";
        box.redraw();
        const again = shut === "open" ? [...box.body.querySelectorAll("[data-row]")].find((node) => node.dataset.row === row) : box.body.querySelector('[data-stops="main"] [tabindex="0"]');
        if (again) {
          again.focus({preventScroll: true});
        }
      }
      return;
    }
    if (event.target !== stop) {
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      rowAct(box, stop);
    } else if (["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End", "PageDown", "PageUp"].includes(event.key) && !event.shiftKey) {
      rowMove(box, stop, event.key);
      event.preventDefault();
    }
  }
