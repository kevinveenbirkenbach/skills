  const UNLINKED = new Set(["a", "option", "script", "style", "textarea", "title"]);
  const unlinked = (text) => [text];
  /**
   * @param {string} text what an element shows.
   * @returns {Array<Node|string>} UrlLinks.nodes(): text with every web address in it as a link to a new tab.
   */
  const linked = (text) => (text.includes("://") ? UrlLinks.nodes(document, text) : [text]);
  const showText = (node, text) => node.replaceChildren(...linked(text));

  /**
   * @param {Element} node the element to fill.
   * @param {Object} attrs its attributes: "on" maps event names to handlers, a key starting with -- sets that custom
   * property through tinted(), and a null, undefined or false value leaves its key out; a style key throws a
   * TypeError, as the nonce CSP drops every style attribute.
   * @param {Array} children child nodes or texts, nested arrays flattened, null, undefined and false skipped.
   * @param {Function} words what a text appends: linked() or unlinked().
   * @returns {Element} node.
   */
  function build(node, attrs, children, words) {
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "style") {
        throw new TypeError("h() refuses a style attribute, which the nonce CSP drops: pass a --name custom property a style sheet rule reads");
      }
      if (key === "on") {
        for (const [name, handler] of Object.entries(value)) {
          node.addEventListener(name, handler);
        }
      } else if (value !== null && value !== undefined && value !== false) {
        if (key.startsWith("--")) {
          tinted(node, key, String(value));
        } else {
          node.setAttribute(key, value === true ? "" : String(value));
        }
      }
    }
    for (const child of children.flat(Infinity)) {
      if (child !== null && child !== undefined && child !== false) {
        node.append(...(child instanceof Node ? [child] : words(String(child))));
      }
    }
    return node;
  }
  const h = (tag, attrs, ...children) => build(document.createElement(tag), attrs, children, UNLINKED.has(tag) ? unlinked : linked);
  const asWritten = (tag, attrs, text) => build(document.createElement(tag), attrs, [text], unlinked);

  /**
   * @param {string} agent who wrote the words of a card.
   * @returns {boolean} whether it is a cloud agent: its words are a stranger's, so no markup and no link in them works.
   */
  const strange = (agent) => String(agent).startsWith("cloud/");
  const s = (tag, attrs, ...children) => build(document.createElementNS(NS, tag), attrs, children, unlinked);
  const icon = (name, cls) => s("svg", {class: cls ? `bi ${cls}` : "bi", "aria-hidden": "true", focusable: "false"}, s("use", {href: `#${name}`}));
  const caret = () => icon("bi-caret-down-fill", "caret");
  const named = (label, hint) => ({title: hint || label, "aria-label": label});
  /**
   * @param {string} id a Shortcuts.TABLE entry of kind "press".
   * @param {Object} attrs the control's named() attributes.
   * @returns {Object} attrs with the key after the tooltip ("Reload · R") and data-shortcut, which pressKey() clicks.
   */
  const keyAttrs = (id, attrs) => ({...attrs, title: Shortcuts.hint(id, attrs.title), "data-shortcut": id});
  const keyBtn = (id, name, label, cls, run, hint) => h("button", {type: "button", class: `${cls} icon-only`, ...keyAttrs(id, named(label, hint)), on: {click: run}}, icon(name));
  const iconBtn = (name, label, cls, run, hint) => h("button", {type: "button", class: `${cls} icon-only`, ...named(label, hint), on: {click: run}}, icon(name));
  const boxHead = (label, cls, ...children) => h("div", {class: cls ? `box-head ${cls}` : "box-head", role: children.flat(Infinity).some((child) => child instanceof Node && child.getAttribute("role") === "toolbar") ? "group" : "toolbar", "aria-label": label}, ...children);
  const dash = (value) => (value === "" || value === "-" || value === null || value === undefined ? "–" : value);
  const targetsOf = (row) => Receipts.sentTo(row);
  const fixed = (value) => value.toFixed(1);
  const short = (text) => (text.length > 80 ? `${text.slice(0, 80)}…` : text);
  const btn = (label, cls, run) => h("button", {type: "button", class: cls, on: {click: run}}, label);
  const nowSeconds = () => Date.now() / 1000;
  const PICKED = "\n";
  const OTHER_LIMIT = 3000;
  const shownPick = (label) => label.split(PICKED).join(", ");

  /**
   * @param {string} label a picked label, its options joined by PICKED.
   * @returns {HTMLElement[]} one chip per picked option, so an option whose text holds a comma never reads as two.
   */
  const pickChips = (label) => label.split(PICKED).map((pick) => h("span", {class: "pill pick-chip", "data-tone": "neutral"}, revealed(pick)));

  function ago(ts) {
    const diff = ts - nowSeconds();
    const size = Math.abs(diff);
    if (size < 45) {
      return "just now";
    }
    if (size < 3600) {
      return relative.format(Math.round(diff / 60), "minute");
    }
    if (size < DAY) {
      return relative.format(Math.round(diff / 3600), "hour");
    }
    return relative.format(Math.round(diff / DAY), "day");
  }
  const stampOf = (ts) => new Date(ts * 1000);
  const when = (ts) => h("time", {"data-ts": ts, datetime: stampOf(ts).toISOString(), title: absolute.format(stampOf(ts))}, ago(ts));
  const pill = (text, tone) => h("span", {class: "pill", "data-tone": tone}, text);
  /**
   * @param {HTMLElement} node the element a stylesheet paints through a custom property.
   * @param {string} name the property, such as --label.
   * @param {string} value its value, "" to leave it unset.
   * @returns {HTMLElement} node, the property set through the CSSOM, which the nonce CSP allows unlike a style attribute.
   */
  function tinted(node, name, value) {
    if (value) {
      node.style.setProperty(name, value);
    }
    return node;
  }
  const status = (value) => pill((STATUS[value] || [value])[0], (STATUS[value] || [value, "neutral"])[1]);
  const klass = (value) => pill(CLASSES[value] || value, PILLS[value] || "neutral");
  const counter = (value) => h("span", {class: "count"}, String(value));
  const meta = (pairs) => h("dl", {class: "meta"}, pairs.map(([label, value, title]) => h("div", {}, h("dt", {}, label), h("dd", {}, h("code", {title: title ? revealed(title) : null}, revealed(dash(value)))))));
  const emptyState = (title, text) => h("div", {class: "empty"}, h("div", {class: "empty-mark", "aria-hidden": "true"}), h("h2", {}, title), h("p", {}, text));
  const live = () => ui.asOf === null;
  const alarmRows = () => state.radio.filter((row) => (row.class === "mayday" || row.class === "pan-pan") && row.ts >= state.alarm_since).reverse();
  const keyOf = (item) => `${item.kind}:${item.id}`;
  const openInbox = () => state.inbox.filter((item) => !item.answered);
  const visibleInbox = () => openInbox().filter((item) => ui.snoozed || !item.until);
  const waitingCount = () => openInbox().filter((item) => !item.until).length;
  const isGreen = (item) => item.green && !item.held && !item.until && item.kind !== "operator" && !item.raw;
  const selectable = (item) => !item.held && !item.waiver && !item.raw && item.kind !== "rule" && !(item.kind === "review" && item.gate !== "pass") && !(item.kind === "operator" && (!item.runnable || item.on_card)) && !(item.kind === "decision" && !item.recommended);
  const entryOf = (item, verb, label) => ({kind: item.kind, id: item.id, verb, label, sha256: item.sha256 || "", ...(verb === "approve" && item.kind === "operator" ? SignItems.needEntry(item) : {})});

  function tick() {
    for (const node of document.querySelectorAll("time[data-ts]")) {
      node.textContent = ago(Number(node.dataset.ts));
    }
    const updated = document.getElementById("updated");
    updated.classList.toggle("offline", ui.offline);
    updated.textContent = ui.offline ? "No connection" : live() ? "Live" : "As of";
    document.querySelector("#strip-date .strip-value").textContent = absolute.format(stampOf(live() ? state.now : state.until));
    pollRates();
    pollAccountChip();
  }

  const presenceOf = (key) => {
    const value = (state.presence || {})[key];
    return Object.hasOwn(PRESENCE, value) && !look.hidden.has(value) ? value : null;
  };
  const presenceMark = (key, labelled) => {
    const value = presenceOf(key);
    return value ? h("span", {class: "presence", "data-state": value, "data-tone": PRESENCE[value][2], role: "img", ...named(PRESENCE[value][0])}, icon(PRESENCE[value][1], "glyph"), labelled ? PRESENCE[value][0] : null) : null;
  };
  const presenceGlyph = (key, x, y, size) => {
    const value = presenceOf(key);
    return value ? s("g", {class: "presence", "data-state": value, "data-tone": PRESENCE[value][2], transform: `translate(${fixed(x)} ${fixed(y)})`},
      s("title", {}, PRESENCE[value][0]), s("rect", {class: "presence-dot", x: fixed(-size * 0.65), y: fixed(-size * 0.65), width: fixed(size * 1.3), height: fixed(size * 1.3), rx: fixed(size * 0.65)}),
      s("g", {class: "glyph"}, s("use", {href: `#${PRESENCE[value][1]}`, x: fixed(-size / 2), y: fixed(-size / 2), width: fixed(size), height: fixed(size)}))) : null;
  };
  const isAgent = (name) => Boolean(name) && name !== "-" && name !== "all" && name !== HUMAN;
  const person = (name) => (isAgent(name) ? h("button", {type: "button", class: "linkish", title: revealed(`Open ${name}`), on: {click: () => openAgent(name)}}, revealed(name)) : dash(name));
  const openFrom = (name) => (event) => {
    event.stopPropagation();
    const self = event.currentTarget;
    openAgent(name, () => (self.isConnected ? self : null));
  };
  const agentLink = (name, big, cls, look) => (isAgent(name)
    ? h("button", {type: "button", class: "linkish agent-link", title: revealed(`Open ${Object.hasOwn(people(), name) ? nameOf(name) : name}${HumanAgents.originNote(people()[agentKey(name)])}`), on: {click: openFrom(name)}}, ringedFace(name, big, look), h("span", {class: cls || "agent-name"}, revealed(Object.hasOwn(people(), name) ? nameOf(name) : name)))
    : h("span", {class: "agent-link"}, ringedFace(name || "-", big, look), h("span", {class: cls || "agent-name"}, dash(name))));
  const agentFace = (name, big, look) => (isAgent(name) ? h("button", {type: "button", class: "agent-face", ...named(revealed(`Open ${Object.hasOwn(people(), name) ? nameOf(name) : name}${HumanAgents.originNote(people()[agentKey(name)])}`)), on: {click: openFrom(name)}}, ringedFace(name, big, look)) : ringedFace(name || "-", big, look));
  const people = () => state.people || {};
  const labelOf = (key) => (people()[key] || {name: String(key).replace(/^name:/, "")}).name;
  const nameOf = (key) => (people()[key] || {now: String(key).replace(/^name:/, "")}).now;
  const agentKey = (who) => (people()[who] ? who : (Object.entries(people()).find(([, entry]) => entry.now === who) || Object.entries(people()).find(([, entry]) => entry.names.includes(who)) || [who])[0]);
  const agentRank = (...names) => AgentOrder.rank(state.agent_order, names.filter(Boolean).flatMap((who) => [who, nameOf(agentKey(who))]));
  const byAgentOrder = (a, b) => AgentOrder.by(agentRank)(a, b);
  const agentPriorityTip = (...names) => AgentOrder.tip(agentRank(...names), state.agent_order.length);
  const chairKey = () => (state.graph.nodes.find((node) => node.kind === "chair") || {id: HUMAN}).id;
  const readLabel = (reader) => Receipts.label(reader, (ts) => absolute.format(stampOf(ts)));
  const readerRow = (row) => {
    const {shown, hidden} = Receipts.strip(row);
    const avatar = (reader) => {
      const who = people()[reader.session] ? reader.session : reader.name;
      return h("button", {type: "button", class: "reader", "data-session": reader.session, "data-acked": String(reader.acked), ...named(readLabel(reader)), on: {click: openFrom(who)}}, ringedFace(who, false, {px: AvatarBadge.CHIP}), reader.acked ? h("span", {class: "ack", "aria-hidden": "true"}, icon("bi-check2-all")) : null);
    };
    const more = hidden.length ? h("span", {class: "readers-more", role: "img", ...named(`${hidden.length} more readers`, [...shown, ...hidden].map(readLabel).join("\n"))}, `+${hidden.length}`) : null;
    return shown.length ? h("div", {class: "readers", role: "group", "aria-label": `Read by ${shown.length + hidden.length}`}, shown.map(avatar), more) : null;
  };
  const stamp = (life) => [life.born ? `🐣 ${life.born}` : "", life.died ? `🪦 ${life.died}` : ""].filter(Boolean).join(" · ");

  /**
   * @returns {SVGElement} a fresh hourglass face; a newly inserted face starts its flip and its sand from the top, so
   * matchCycle() swaps it in after every fetch and undoToast() puts one in each countdown.
   */
  function glassFace() {
    return s("svg", {class: "match-glass-face", viewBox: "0 0 24 32", "aria-hidden": "true", focusable: "false"},
      s("path", {class: "match-glass-frame", d: "M4 2h16M4 30h16M6 3c0 7 5 9 5 13s-5 6-5 13M18 3c0 7-5 9-5 13s5 6 5 13"}),
      s("path", {class: "match-glass-top", d: "M8 7h8l-4 7z"}),
      s("path", {class: "match-glass-bottom", d: "M7.5 28h9c-1.5-3.5-3.5-4.5-4.5-4.5s-3 1-4.5 4.5z"}),
      [0, 1, 2].map((grain) => s("circle", {class: "match-grain", cx: "12", cy: "15", r: "0.8", "data-grain": String(grain)})));
  }

  const VANISH_MS = 180;
  const VANISH_SLACK = 150;
  const VANISH_EDGES = ["Top", "Bottom"];
  const VANISH_SIDES = ["Left", "Right"];

  /**
   * @param {Element} el an element in the page.
   * @returns {Keyframe[]} its fade to opacity 0 from the opacity it shows now; an element in the flow also gives up its
   * room: its height (its width when it is inline) with its margins and paddings along that axis.
   */
  function vanishFrames(el) {
    const look = window.getComputedStyle(el);
    const from = {opacity: look.opacity};
    const to = {opacity: 0};
    if (look.position === "absolute" || look.position === "fixed" || look.display.startsWith("table")) {
      return [from, to];
    }
    const inline = look.display.startsWith("inline");
    const [size, edges] = inline ? ["width", VANISH_SIDES] : ["height", VANISH_EDGES];
    from[size] = `${el.getBoundingClientRect()[size]}px`;
    to[size] = "0px";
    for (const edge of edges) {
      for (const box of ["margin", "padding"]) {
        from[`${box}${edge}`] = look[`${box}${edge}`];
        to[`${box}${edge}`] = "0px";
      }
    }
    return [from, to];
  }

  /**
   * @param {Element|null} el the element to take out of the page.
   * @param {Function} [then] runs once el has left the DOM.
   * Fades el and collapses its room in VANISH_MS before it leaves the DOM; at once under prefers-reduced-motion and for
   * a detached or unrendered el. A second call on an element already leaving does nothing.
   */
  function vanish(el, then) {
    if (!el || (el.dataset && el.dataset.vanishing)) {
      return;
    }
    let gone = false;
    const done = () => {
      if (!gone) {
        gone = true;
        el.remove();
        if (then) {
          then();
        }
      }
    };
    if (!el.isConnected || typeof el.animate !== "function" || !el.getClientRects().length || calm.matches) {
      done();
      return;
    }
    el.dataset.vanishing = "true";
    el.style.overflow = "hidden";
    el.style.pointerEvents = "none";
    el.animate(vanishFrames(el), {duration: VANISH_MS, easing: "ease-in", fill: "forwards"}).finished.then(done, done);
    window.setTimeout(done, VANISH_MS + VANISH_SLACK);
  }

  const SWAP_KEYS = ["data-key", "data-item", "data-card", "data-task", "data-job", "data-ref"];
  const SWAP_KEYED = SWAP_KEYS.map((name) => `[${name}]`).join(", ");
  const swapKey = (node) => ((name) => `${name}=${node.getAttribute(name)}`)(SWAP_KEYS.find((key) => node.hasAttribute(key)));
  const swapsDue = new WeakMap();

  /**
   * @param {Array<Node|string>} nodes elements and text.
   * @returns {Set<string>} the key of every keyed element in nodes and below them, as "attribute=value" of the first
   * SWAP_KEYS attribute the element holds.
   */
  function swapKeys(nodes) {
    const keyed = nodes.filter((node) => node instanceof Element).flatMap((node) => [node, ...node.querySelectorAll(SWAP_KEYED)]).filter((node) => node.matches(SWAP_KEYED));
    return new Set(keyed.map(swapKey));
  }

  /**
   * @param {Element} box a container about to get new children.
   * @param {Array<Node|string>} nodes the new children.
   * @returns {boolean} whether a keyed element box shows now is missing from nodes, so it leaves the page; false
   * without View Transitions, for a detached or unrendered box and while a field has the focus, whose typing a
   * transition would freeze.
   */
  function swapLeaves(box, nodes) {
    if (!document.startViewTransition || !box.isConnected || !box.getClientRects().length) {
      return false;
    }
    const field = document.activeElement;
    if (field && field.matches("input, textarea, select, [contenteditable]")) {
      return false;
    }
    const next = swapKeys(nodes);
    return [...swapKeys([...box.children])].some((key) => !next.has(key));
  }

  /**
   * @param {Element} box a visible container whose children a re-render replaces.
   * @param {Array<Node|string>} nodes its new children.
   * @param {Function} [around] called as around(box, swap) in place of swap(), for a keeper such as keepTyping() or for
   * work that needs nodes in the page.
   * @param {boolean} [instant] swap at once even when a keyed child leaves, for a redraw in the same frame (250).
   * @returns {Promise} settles once box holds nodes. When a keyed child leaves and instant is off, the swap runs inside
   * fadeTransition() scoped to box, so it fades out while the page keeps taking clicks; else at once. Only the newest nodes given for box land, so a late transition never undoes a newer swap.
   */
  function fadeSwap(box, nodes, around, instant) {
    swapsDue.set(box, nodes);
    const swap = () => {
      if (swapsDue.get(box) === nodes) {
        box.replaceChildren(...nodes.filter((node) => node !== null && node !== undefined));
      }
    };
    const run = () => keepMark(box, around ? () => around(box, swap) : swap);
    if (instant || !swapLeaves(box, nodes)) {
      run();
      return Promise.resolve();
    }
    return fadeTransition(run, box);
  }

  const NOTICE_INFO_MS = 9000;
  const noticeLife = new WeakMap();
  const noticeStack = () => document.getElementById("toasts");
  const noticeOpen = (stack) => [...stack.children].filter((node) => noticeLife.has(node) && !noticeLife.get(node).closed);
  const noticeShown = (stack) => [stack, document.getElementById("bubbles")].flatMap((home) => (home ? noticeOpen(home).filter((node) => !node.classList.contains("leaving")) : []));

  /**
   * @param {Element} stack the #toasts stack.
   * Shows its "Close all" X above the notices while 2 or more are open, the speech bubbles counted (noticeShown()), and
   * hides it below that.
   */
  function noticeTally(stack) {
    let all = [...stack.children].find((node) => node.classList.contains("notice-all"));
    if (!all) {
      all = h("button", {type: "button", class: "notice-all", ...named("Close all", "Close all: every notice and the speech bubble"), on: {click: () => noticeShown(stack).forEach(closeNotice)}}, icon("bi-x-lg"), "Close all");
      stack.prepend(all);
    }
    all.hidden = noticeShown(stack).length < 2;
  }

  /**
   * @param {Element} box a notice from notice().
   * Takes it away through vanish(), stops its timer and runs its onClose once; a second call does nothing.
   */
  function closeNotice(box) {
    const life = noticeLife.get(box);
    if (!life || life.closed) {
      return;
    }
    life.closed = true;
    window.clearTimeout(life.timer);
    const stack = box.parentElement;
    vanish(box);
    if (stack && noticeStack()) {
      noticeTally(noticeStack());
    }
    if (life.onClose) {
      life.onClose();
    }
  }

  /**
   * @returns {boolean} whether Esc found an open notice in the #toasts stack; it closes the newest one.
   */
  function noticeShut() {
    const stack = noticeStack();
    const open = stack ? noticeOpen(stack) : [];
    if (!open.length) {
      return false;
    }
    closeNotice(open[open.length - 1]);
    return true;
  }

  function noticeTimer(box, ms) {
    const life = noticeLife.get(box);
    window.clearTimeout(life.timer);
    life.timer = ms > 0 ? window.setTimeout(() => closeNotice(box), ms) : 0;
  }

  /**
   * @param {Object} spec what the notice shows and does:
   *   title (string) and lines (string[]) it shows;
   *   tone "good" (info), "bad" (error) or "wait" (a running timer);
   *   timer (ms until it closes itself; absent: NOTICE_INFO_MS for "good", never for "bad" and "wait"; 0: never);
   *   body (nodes under the lines), lead (a node before the title), cls (more classes), attrs (more attributes);
   *   owners (the agents responsible for an error, handOwners()), hand (the text handed to an agent, default title and
   *   lines), hint (the tooltip of its X), onClose (runs once when the X, Esc, Close all or its timer takes it away);
   *   into (the element it joins) or loose (true: the caller places it); without both it joins the #toasts stack.
   * @returns {HTMLElement} the notice. In the stack, a notice without body whose title and lines match an open one
   * draws no second box: it takes that one's place with its ×N counted up, a fresh timer and the newest place.
   */
  function notice(spec) {
    const lines = spec.lines || [];
    const tone = spec.tone || "good";
    const stacked = !spec.into && !spec.loose;
    const home = spec.into || (stacked ? noticeStack() : null);
    const sig = stacked && !spec.body ? JSON.stringify([spec.title, lines]) : "";
    const twin = sig ? noticeOpen(home).find((node) => node.dataset.sig === sig) : null;
    const count = twin ? noticeLife.get(twin).count + 1 : 1;
    const close = h("button", {type: "button", class: "notice-close", ...named("Close", spec.hint || "Close this notice")}, icon("bi-x-lg"));
    const box = h("div", {class: ["notice", stacked ? "toast" : "", spec.cls || ""].filter(Boolean).join(" "), role: "status", "data-tone": tone, "data-sig": sig || null, ...spec.attrs},
      h("div", {class: "notice-head"}, spec.lead || (tone === "bad" ? h("span", {class: "notice-warn", "aria-hidden": "true"}) : null), h("strong", {class: "notice-title"}, spec.title), h("span", {class: "notice-count", hidden: count < 2}, count < 2 ? "" : `×${count}`),
        tone === "bad" ? handMenu(spec.hand || [spec.title, ...lines].join("\n"), spec.owners || []) : null, close),
      lines.length ? h("pre", {class: "notice-lines"}, lines.join("\n")) : null, spec.body || []);
    noticeLife.set(box, {count, timer: 0, closed: false, onClose: spec.onClose || null});
    close.addEventListener("click", () => closeNotice(box));
    if (twin) {
      const old = noticeLife.get(twin);
      old.closed = true;
      window.clearTimeout(old.timer);
      twin.replaceWith(box);
    }
    if (home) {
      home.append(box);
    }
    noticeTimer(box, spec.timer ?? (tone === "good" ? NOTICE_INFO_MS : 0));
    if (stacked) {
      noticeTally(home);
    }
    return box;
  }

  /**
   * @param {HTMLElement} box a menu box that loses the place placeMenuBox() gave it, so the style places it again.
   */
  function freeMenuBox(box) {
    for (const key of ["left", "top", "right", "bottom", "maxWidth", "maxHeight"]) {
      box.style[key] = "";
    }
    delete box.dataset.side;
  }

  /**
   * @param {HTMLDetailsElement} menu an open details.menu, the box's positioned parent.
   * @param {HTMLElement} box its menu box, placed by StripFields.place() at its summary: above it when more room lies
   * above, its right edge on the summary's in the right half of the window, always inside the window.
   */
  function placeMenuBox(menu, box) {
    freeMenuBox(box);
    const at = StripFields.place(menu.querySelector("summary").getBoundingClientRect(), {width: box.offsetWidth, height: box.offsetHeight}, {width: window.innerWidth, height: window.innerHeight});
    const home = menu.getBoundingClientRect();
    box.style.right = "auto";
    box.style.bottom = "auto";
    box.style.left = `${at.left - home.left}px`;
    box.style.top = `${at.top - home.top}px`;
    box.style.maxWidth = at.width === null ? "" : `${at.width}px`;
    box.style.maxHeight = at.height === null ? "" : `${at.height}px`;
    box.dataset.side = `${at.up ? "up" : "down"} ${at.end ? "end" : "start"}`;
  }

  /**
   * @param {HTMLElement} menu any element that changed its open state, or an open one while the window changes its
   * size: an open details.menu gets its box placed by placeMenuBox(), unless the style places it itself, as on a
   * narrow window, where it is fixed to both edges.
   */
  function menuInside(menu) {
    const box = menu.open && menu.matches("details.menu") ? menu.querySelector(":scope > .menu-box.end") : null;
    if (box && window.getComputedStyle(box).position === "absolute") {
      placeMenuBox(menu, box);
    } else if (box) {
      freeMenuBox(box);
    }
  }

  /**
   * @param {string} title the notice title.
   * @param {Array<Array<string>>} owned [agent, line] pairs, an empty agent naming none.
   * @returns {Object[]} {agent, text} per named agent in first-seen order, text being the title and that agent's lines
   * only, for handMenu().
   */
  const handContexts = [];

  /**
   * @param {string} text what the agent is to debug and fix.
   * @returns {string} "Debug and fix: <text>" with the lines every provider in handContexts adds (the front Match card's
   * ids, place and block), so the call carries the context the agent needs.
   */
  function handText(text) {
    const lines = handContexts.flatMap((provider) => provider());
    return [`Debug and fix: ${text}`, ...(lines.length ? ["", "Context:", ...lines] : [])].join("\n");
  }

  const handOwners = (title, owned) => [...new Set(owned.map(([agent]) => agent).filter(Boolean))].map((agent) => ({agent, text: [title, ...owned.filter(([who]) => who === agent).map(([, line]) => line)].join("\n")}));

  /**
   * @param {string} text the error message the agent is to debug and fix (171).
   * @param {Object[]} [owners] {agent, text} of the agents responsible for it (handOwners()): the first is preselected as
   * one button "Hand to <agent>" with its own text; the caret beside it lists the other responsible agents first, each
   * with its own text, then every other live agent with the whole text.
   * @returns {HTMLElement} the menu "Hand to an agent": it lists the live agents when it opens; a pick opens the radio as
   * a call to that agent with "Debug and fix: <text>" filled in, which the operator sends and signs as any call.
   */
  function handMenu(text, owners = []) {
    const [first, ...more] = owners;
    const summary = first
      ? h("summary", {class: "btn small hand-more", ...named("More agents", "More agents: the other responsible agents first, then every other live agent")}, caret())
      : h("summary", {class: "btn small", ...named("Hand to an agent", "Hand to an agent: a call that asks it to debug and fix this, filled in for you to send")}, icon("bi-tools"), "Hand to an agent", caret());
    const box = h("div", {class: "menu-box end hand-agents"});
    const menu = h("details", {class: "menu hand-menu"}, summary, box);
    const responsible = new Set(owners.map((owner) => owner.agent));
    const pick = (who, words, cls) => h("button", {type: "button", class: cls, "data-agent": who, on: {click: () => {
      menu.open = false;
      handTo(who, handText(words));
    }}}, who);
    menu.addEventListener("toggle", () => {
      if (menu.open) {
        const names = agentNames().filter((who) => !responsible.has(who));
        const picks = [...more.map((owner) => pick(owner.agent, owner.text, "btn small ghost hand-owner")), ...names.map((who) => pick(who, text, "btn small ghost"))];
        box.replaceChildren(...(picks.length ? picks : [h("p", {class: "muted"}, "No other agent is live to take it.")]));
        placeMenuBox(menu, box);
      }
    });
    if (!first) {
      return menu;
    }
    const hand = h("button", {type: "button", class: "btn small", "data-agent": first.agent, ...named(`Hand to ${first.agent}`, `Hand to ${first.agent}: the agent responsible for it, a call that asks it to debug and fix this, filled in for you to send`), on: {click: () => handTo(first.agent, handText(first.text))}}, icon("bi-tools"), first.agent);
    return h("span", {class: "hand-owners"}, hand, menu);
  }

  /**
   * @param {string} title the notice title.
   * @param {string[]} lines its lines.
   * @param {boolean} good info, else error.
   * @param {Object[]} [owners] the agents responsible for an error (handOwners()), offered first by its handMenu().
   * @returns {HTMLElement} the notice.
   */
  function toast(title, lines, good, owners) {
    return notice({title, lines, tone: good ? "good" : "bad", owners});
  }

  function runLines(data) {
    return (data.runs || []).flatMap((run) => [`$ ${run.command} → ${run.code}`, run.stdout.trim(), run.stderr.trim()].filter(Boolean));
  }

  function relabel(button, name, label, hint) {
    button.replaceChildren(icon(name));
    button.setAttribute("aria-label", label);
    button.title = hint || label;
  }

  function copyButton(text) {
    const button = iconBtn("bi-clipboard", "Copy", "btn small ghost", null, "Copy: to the clipboard");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text);
        relabel(button, "bi-clipboard-check", "Copied");
      } catch {
        relabel(button, "bi-x-circle", "Not possible");
      }
      window.setTimeout(() => relabel(button, "bi-clipboard", "Copy"), 1600);
    });
    return button;
  }

  const CHIP_BREAK = " ⏎ ";
  const CHIP_APPROVE = "approve";
  const CHIP_LINE = "in-line";

  /**
   * @param {string} command the whole command; each of its line breaks shows as CHIP_BREAK, so it stays one line.
   * @param {string} [cls] the class of its place, such as job-cmd or match-command; CHIP_APPROVE marks a command
   * waiting for the operator's approval, which renders whole and wrapped with its line breaks; CHIP_LINE one inside a
   * line that itself opens the whole command: it is no control, so a click on it is a click on that line.
   * @param {Object} [attrs] further attributes, such as an id.
   * @returns {HTMLElement} the command chip (215), the one rendering of a command: one line in monospace, cut with an
   * ellipsis; hover or focus shows the whole command in the full-text tooltip (158), a click or Enter opens it in the
   * highlight with Copy. The click stops at the chip, so a card around it does not open.
   */
  function commandChip(command, cls, attrs) {
    const text = String(command === null || command === undefined ? "" : command);
    const places = String(cls || "").split(" ");
    const whole = places.includes(CHIP_APPROVE);
    const shown = revealedLines(text);
    const open = (event) => {
      event.stopPropagation();
      CommandChip.show(event.currentTarget, text, shown);
    };
    const control = places.includes(CHIP_LINE) ? {} : {role: "button", tabindex: "0", "aria-haspopup": "dialog", on: {click: open, keydown: (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open(event);
      }
    }}};
    return h("code", {...attrs, ...control, class: cls ? `cmd-chip ${cls}` : "cmd-chip", "data-full": shown}, whole ? shown : revealed(text.split("\n").join(CHIP_BREAK)));
  }

  const PATH_ACTIONS = "click opens in VS Code, right-click copies the path";

  /**
   * @param {string} path a path on the operator's machine.
   * @returns {string} the link that opens it in VS Code: vscode://file plus the absolute path, every segment
   * URI-encoded and the slashes kept; "" for a relative or empty path.
   */
  function vscodeHref(path) {
    return typeof path === "string" && path.startsWith("/") ? `vscode://file${path.split("/").map(encodeURIComponent).join("/")}` : "";
  }

  /**
   * @param {string} root an absolute folder, such as a card's worktree.
   * @param {string} path a path relative to root.
   * @returns {string} path below root; "" without a root or a path.
   */
  const pathUnder = (root, path) => (root && path ? `${root.replace(/\/+$/, "")}/${path}` : "");

  /**
   * @param {string} path the full path the link names.
   * @param {Object} attrs the link's attributes besides href and its right-click handler.
   * @param {...*} children what the link shows.
   * @returns {HTMLElement|null} a link that opens path in VS Code, whose right-click copies path with ctxCopy() and
   * opens no context menu; null for a relative or empty path.
   */
  function pathLink(path, attrs, ...children) {
    const href = vscodeHref(path);
    return href ? h("a", {...attrs, href, on: {contextmenu: (event) => {
      event.preventDefault();
      ctxCopy(path);
    }}}, ...children) : null;
  }

  /**
   * @param {string} root the folder the diff was taken in: a card's worktree or directory.
   * @param {string} path the file's path relative to root.
   * @param {string} shown the text the head shows for the file.
   * @returns {HTMLElement} the file head's code.path, inside a pathLink() to root/path when root is absolute.
   */
  function pathCode(root, path, shown) {
    const full = pathUnder(root, path);
    const code = h("code", {class: "path"}, shown);
    return pathLink(full, {class: "path-link", title: `${revealed(full)}: ${PATH_ACTIONS}`}, code) || code;
  }

  const MENUS ="details.menu, details.radio-station, details.radio-notify, details.radio-device-menu, .ctx-menu";
  const MENU_LINGER = 3000;
  const ACTIONS_IN_MENU = "button, a[href], [role='button']";

  /**
   * @param {MouseEvent} event a click anywhere on the page.
   * The menu the click landed in stays open, read from the event path because a toggle chip may redraw itself away
   * before the click reaches the document; an action entry of a details.menu (a button without aria-pressed) closes it,
   * a tab of the filter panel (156) only switches its pane.
   */
  function menuClick(event) {
    const path = event.composedPath().filter((node) => node instanceof Element);
    const menu = path.find((node) => node.matches(MENUS)) || null;
    const control = path.find((node) => node.matches(`${ACTIONS_IN_MENU}, summary, label, input, select, textarea`));
    const action = Boolean(menu && menu.matches("details.menu") && control && control.matches(ACTIONS_IN_MENU) && !control.hasAttribute("aria-pressed") && control.getAttribute("role") !== "tab");
    closeMenus(action ? null : menu);
  }

  /**
   * @param {Event} event a toggle of any details element, caught on the way down.
   * An opened details.menu closes MENU_LINGER ms after a mouse or pen leaves it; coming back in time keeps it open.
   */
  function menuLinger(event) {
    const menu = event.target;
    if (!(menu instanceof HTMLDetailsElement) || !menu.matches("details.menu") || menu.dataset.linger) {
      return;
    }
    menu.dataset.linger = "on";
    let timer = 0;
    menu.addEventListener("pointerleave", (left) => {
      if (left.pointerType !== "touch" && menu.open) {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          menu.open = false;
        }, MENU_LINGER);
      }
    });
    menu.addEventListener("pointerenter", () => window.clearTimeout(timer));
    menu.addEventListener("toggle", () => {
      if (!menu.open) {
        window.clearTimeout(timer);
      }
    });
  }

  /**
   * @param {Element|null} [keep] the menu a click landed in: it stays open, and so does every menu around it, such as
   * the Tasks Actions menu holding Request choices.
   */
  function closeMenus(keep) {
    for (const menu of document.querySelectorAll(MENUS)) {
      if (menu.open && menu !== keep && !(keep && menu.contains(keep))) {
        const inside = menu.contains(document.activeElement);
        menu.open = false;
        if (inside) {
          menu.querySelector("summary").focus({preventScroll: true});
        }
      }
    }
    ctxDismiss(keep);
  }

  const sheetLeaves = [];

  /**
   * @param {Function} run called once when the open sheet closes or another sheet replaces it, before its box goes, so a
   * node lent to it, such as the status strip at 390 px (219), can return home.
   */
  const onSheetLeave = (run) => sheetLeaves.push(run);
  const sheetLeft = () => sheetLeaves.splice(0).forEach((run) => run());

  function openSheet(title, body, wide) {
    endJobLog();
    sheetLeft();
    const sheet = document.getElementById("sheet");
    const shown = revealed(title);
    sheet.replaceChildren(h("div", {class: `sheet-box${wide ? " wide" : ""}`, role: "dialog", "aria-modal": "true", "aria-label": shown},
      h("div", {class: "sheet-head"}, h("h2", {class: "panel-title"}, shown), h("span", {class: "spacer"}), iconBtn("bi-x-lg", "Close", "btn small ghost", closeSheet)),
      h("div", {class: "sheet-body"}, body)));
    sheet.hidden = false;
  }

  /**
   * @param {HTMLElement} overlay a fixed overlay such as #sheet or #palette.
   * Sets overlay hidden at once, so every check of its hidden flag sees it closed, while its boxes fade out through
   * vanish(); the closing class keeps it drawn without taking clicks until the last box has left.
   */
  function fadeShut(overlay) {
    const shut = () => {
      if (!overlay.children.length) {
        overlay.classList.remove("closing");
      }
    };
    overlay.classList.add("closing");
    overlay.hidden = true;
    [...overlay.children].forEach((box) => vanish(box, shut));
    shut();
  }

  function closeSheet() {
    endJobLog();
    sheetLeft();
    fadeShut(document.getElementById("sheet"));
    reviewDom = null;
    ui.review = null;
  }
