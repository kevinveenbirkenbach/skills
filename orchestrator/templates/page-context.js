  const ctxMenu = {node: null, back: null, checks: [], mark: null};
  const CTX_MARK = {position: "fixed", zIndex: "54", pointerEvents: "none", outline: "2px solid var(--accent)", outlineOffset: "-1px", borderRadius: "6px", background: "color-mix(in srgb, var(--accent) 10%, transparent)"};
  const CTX_MARK_LABEL = {position: "absolute", top: "0", left: "0", padding: "2px 6px", borderRadius: "0 0 6px 0", background: "var(--accent)", color: "var(--card)", fontSize: "var(--fs-xs)", fontWeight: "600", whiteSpace: "nowrap"};
  const CTX_FIELDS = ["INPUT", "TEXTAREA", "SELECT"];
  const CTX_ITEMS = '[role="menuitem"], [role="menuitemcheckbox"], [role="menuitemradio"]';
  const CTX_MATCH = '.graph.match, .match-bar, .hidden-eye[data-page="match"]';
  const CTX_GAP = 8;
  const CTX_MODIFIERS = ["Shift", "Control", "Alt", "Meta"];
  const CTX_OPENS = {task: "Open task", message: "Open message", artifact: "Open artifact"};
  const ctxAttr = (...names) => (node) => names.map((name) => node.getAttribute(name)).find(Boolean) || null;
  const ctxField = (node) => Boolean(node.isContentEditable) || CTX_FIELDS.includes(node.tagName);
  const ctxInside = (node) => Boolean(ctxMenu.node) && ctxMenu.node.contains(node);
  const ctxCopyItem = (label, text) => ({label, hint: text, run: () => ctxCopy(text)});

  function ctxAgentOf(node) {
    const raw = ctxAttr("data-agent", "data-face", "data-name", "data-session")(node);
    return raw && raw !== HUMAN ? agentKey(raw) : null;
  }

  function ctxPinOf(node) {
    return node.matches(Panels.HOSTS) ? Panels.targetOf(node) : null;
  }

  const ctxAskOf = (node) => (node.matches('.match-card[data-kind="ask"]') && node.dataset.card.startsWith("ask:") ? node.dataset.card.slice("ask:".length) : null);
  const ctxPinEntry = (target) => (target.id && !target.refused ? Panels.lookup(target.kind, target.id, target.view) : null);
  const ctxEntryOf = (ref) => state.inbox.find((entry) => keyOf(entry) === ref) || null;
  const ctxArtifactOf = (id) => (tree.model ? tree.model.byId.get(id) || null : null);

  /**
   * @param node - the element marked with the task.
   * @param id - the task slug.
   * @returns the task's entries: on a stale board card (data-stale-actions, Prune.cardActions) Prune and Keep first,
   * then Open task for a register task and Copy task id.
   */
  function ctxTaskItems(node, id) {
    const known = state.tasks.some((row) => row.task === id);
    const stale = (node.getAttribute("data-stale-actions") || "").split(" ");
    const actions = {
      prune: {label: "Prune", hint: `${id}: set stopped at once, ${undoWords()}`, run: () => sweepTask(id)},
      keep: {label: "Keep", hint: `${id}: rasci.py keep, the task stays open and leaves the stale count`, run: () => keepStale(id)},
    };
    return [...Prune.CARD_ACTIONS.filter((action) => stale.includes(action)).map((action) => actions[action]), ...(known ? [{label: "Open task", hint: id, run: () => taskSheet(id)}] : []), ctxCopyItem("Copy task id", id)];
  }

  /**
   * @param node - the element marked with the agent.
   * @param key - the agent's key.
   * @returns Copy name, then Priority (305, decision 4): one step of the cycle Absolute → Flexible → Normal, signed
   * once 1.5 s after the last step as a click on the avatar in the agent order; its hint names the current and the next
   * mode.
   */
  function ctxAgentItems(node, key) {
    const name = nameOf(key);
    const mode = agentPriority(name);
    return [ctxCopyItem("Copy name", name), {label: "Priority", hint: `${priorityLabel(mode)} → ${priorityLabel(priorityAfter(mode))}, signed 1.5 s after the last step`, run: () => setAgentPriority(name)}];
  }

  function ctxBranchItems(node, name) {
    const ref = `branch:${node.getAttribute("data-repo")}\u0000${name}`;
    const open = ctxArtifactOf(ref) ? [{label: "Open branch", hint: name, run: () => artSelect(ref)}] : [];
    return [...open, ctxCopyItem("Copy branch name", name), {label: "Explain", hint: "what each mark of a branch means", run: () => openSheet("Explain", glossarySections(), false)}];
  }

  function ctxPathItems(node, path) {
    return [...feedbackItems(node), ...(path === "-" ? [] : [ctxCopyItem("Copy path", path)])];
  }

  function ctxEntryItems(node, ref) {
    const item = ctxEntryOf(ref);
    return item ? [{label: "Open entry", hint: item.title, run: () => openItem(item)}, ctxCopyItem("Copy id", item.id)] : [];
  }

  function ctxPickItems(node, id) {
    const found = ctxArtifactOf(id);
    if (found) {
      return [{label: "Open artifact", hint: found.label, run: () => artSelect(id)}];
    }
    const sub = state.graph.nodes.find((entry) => entry.id === id && entry.kind === "subagent");
    return sub ? [{label: "Open parent agent", hint: labelOf(sub.parent), run: () => select(id)}] : [];
  }

  function ctxPickTitle(id) {
    const found = ctxArtifactOf(id) || state.graph.nodes.find((entry) => entry.id === id);
    return found ? found.label : id;
  }

  function ctxOpenItems(node, target) {
    const entry = Object.hasOwn(CTX_OPENS, target.kind) ? ctxPinEntry(target) : null;
    return entry ? [{label: CTX_OPENS[target.kind], hint: entry.title, run: () => HOME_OPENERS[target.kind](Panels.raw(target.id), target.id)}] : [];
  }

  function ctxAreaName(node, pin, entry) {
    if (pin.kind === Panels.AREA && node.getAttribute("data-area")) {
      return node.getAttribute("data-area");
    }
    return entry ? entry.title : node.getAttribute("aria-label") || "This area";
  }

  /**
   * @param target - the element a right-click or the menu key hit.
   * @returns [{node, pin, entry, name}]: every pinnable area (Panels.AREAS) from target up, innermost first, one per pin;
   * name is a data-area's own value, else the pin's title; entry is null for a refused pin.
   */
  function ctxAreas(target) {
    const found = [];
    for (let node = target; node; node = node.parentElement) {
      const pin = node.matches(Panels.AREAS) ? Panels.targetOf(node) : null;
      const entry = pin ? ctxPinEntry(pin) : null;
      if ((entry || (pin && pin.refused)) && !found.some((seen) => seen.pin.kind === pin.kind && seen.pin.id === pin.id)) {
        found.push({node, pin, entry, name: ctxAreaName(node, pin, entry)});
      }
    }
    return found;
  }

  /**
   * @param areas - what ctxAreas gives.
   * @returns the entries "Pin to Home › <area>", or "Unpin from Home › <area>" for a pinned one, innermost area first:
   * each pins or unpins only its area and outlines it on the page while hovered or focused; a refused one names why
   * and pins nothing.
   */
  function ctxAreaItems(areas) {
    return areas.map(({node, pin, entry, name}) => {
      if (!entry) {
        return {label: `Pin to Home › ${name}`, hint: `not possible, ${pin.refused}`, area: {node, name}, run: () => toast("Not pinned", [`Pin to Home is not possible: ${pin.refused}.`], false)};
      }
      const pinned = Panels.has(homePins(), pin.kind, pin.id);
      return {label: `${pinned ? "Unpin from Home" : "Pin to Home"} › ${name}`, hint: pinned ? "on Home now: a click unpins only this area" : "pin only this area, without the rest of the page",
        area: {node, name}, run: () => homePress(pin.kind, pin.id, entry.title, pin.view)};
    });
  }

  function ctxTileItems(node, key) {
    const hint = `${node.querySelector(".home-title").textContent}: zoom its content`;
    return [
      {label: "Zoom in", hint: `${hint} (+)`, run: () => homeZoomBy(key, 1)},
      {label: "Zoom out", hint: `${hint} (-)`, run: () => homeZoomBy(key, -1)},
      {label: `Reset zoom (${homeZoom(key)} %)`, hint: `${hint} (0)`, run: () => homeZoomBy(key, 0)},
      homeBar(key) ? {label: "Hide title bar", hint: "show only the floating move, open and unpin icons on hover", run: () => homeBarToggle(key)}
        : {label: "Show title bar", hint: "keep grip, title, open and unpin visible on this tile", run: () => homeBarToggle(key)},
    ];
  }

  /**
   * @param node - the row of a message the hub sent for the operator (data-sent, its ledger id).
   * @param id - the ledger id.
   * @returns Use again, which fills the composer with the message's text, channel and recipient and sends nothing;
   * none for a message of a channel the composer does not offer.
   */
  function ctxSentItems(node, id) {
    const message = state.messages.find((row) => row.id === id);
    const entry = message ? sentOf(message) : null;
    return entry && CHANNELS.some(([channel]) => channel === entry.channel) ? [{label: "Use again", hint: "fill the composer with its text, channel and recipient; nothing is sent", run: () => useAgain(entry, node)}] : [];
  }

  /**
   * @param node - an answer chip of a cloud (data-answer).
   * @param text - its answer.
   * @returns Forget, which drops the answer from the store, every open cloud and the history.
   */
  function ctxAnswerItems(node, text) {
    return [{label: "Forget", hint: "drop this answer from the cloud and the history of this browser", run: () => answerForget(node.getAttribute("data-answer-kind"), text)}];
  }

  const CTX_KINDS = [
    {kind: "task", id: ctxAttr("data-task"), title: (id) => `Task ${id}`, items: ctxTaskItems},
    {kind: "agent", id: ctxAgentOf, title: (key) => nameOf(key), items: ctxAgentItems},
    {kind: "branch", id: ctxAttr("data-branch"), title: (name) => `Branch ${name}`, items: ctxBranchItems},
    {kind: "ancestry", id: ctxAttr("data-ancestry"), title: (path) => `Repository ${path}`, items: (node, path) => ancestryPinItems(node, path)},
    {kind: "path", id: ctxAttr("data-path"), title: (path) => path, items: ctxPathItems},
    {kind: "entry", id: ctxAttr("data-ref"), title: (ref) => ctxEntryOf(ref).title, items: ctxEntryItems},
    {kind: "rule", id: ctxAttr("data-rule", "data-entry"), title: (id) => `Rule ${id}`, items: (node, id) => [ctxCopyItem("Copy rule", id)]},
    {kind: "pick", id: ctxAttr("data-pick"), title: ctxPickTitle, items: ctxPickItems},
    {kind: "pin", id: ctxPinOf, title: (target) => (ctxPinEntry(target) || {title: "Home pin"}).title, items: ctxOpenItems},
    {kind: "tile", id: (node) => (node.matches(".home-tile[data-pin]") ? node.dataset.pin : null), title: (key) => `Tile ${key}`, items: ctxTileItems},
    {kind: "sent", id: ctxAttr("data-sent"), title: () => "Sent message", items: ctxSentItems},
    {kind: "answer", id: ctxAttr("data-answer"), title: () => "Earlier answer", items: ctxAnswerItems},
    {kind: "ask", id: ctxAskOf, title: () => "Ask card", items: (node, id) => [{label: ALLOW_TITLE, hint: "build a regex rule from this command and sign it", run: () => openAllowWizard(id)}]},
  ];

  /**
   * @param target - the element a right-click or the menu key hit.
   * @returns [{kind, id, node, entry}]: per kind of CTX_KINDS the nearest marked element from target up, nearest first.
   */
  function ctxFound(target) {
    const found = [];
    for (let node = target; node; node = node.parentElement) {
      for (const entry of CTX_KINDS.filter((kind) => !found.some((seen) => seen.kind === kind.kind))) {
        const id = entry.id(node);
        if (id) {
          found.push({kind: entry.kind, id, node, entry});
        }
      }
    }
    return found;
  }

  function ctxOwn(found, items) {
    const groups = found.map((seen) => ({seen, items: items.filter((item) => item.scope === seen.kind && item.id === seen.id)})).filter((group) => group.items.length);
    const flat = groups.flatMap((group) => group.items);
    return {title: groups.length ? groups[0].seen.entry.title(groups[0].seen.id) : "", items: flat.filter((item, index) => flat.findIndex((other) => other.label === item.label) === index)};
  }

  /**
   * @param target - the element the menu is for.
   * @returns [{scope, title, items}]: the element's own items ending in Pin to Home › each nested area under the
   * pointer, innermost first, inside Match its Show filter, then the current tab's, the Sky ones (167), then the
   * general ones; empty sections left out.
   */
  function ctxSections(target) {
    const found = ctxFound(target);
    const provided = found.flatMap((seen) => seen.entry.items(seen.node, seen.id).map((item) => ({...item, scope: seen.kind, id: seen.id})));
    const items = [...paletteItems(), ...provided];
    const own = ctxOwn(found, items);
    const pins = ctxAreaItems(ctxAreas(target));
    const tab = Nav.TABS.find(([id]) => id === Nav.tabOf(ui.screen));
    return [
      {scope: "element", title: own.title || (pins.length ? "Home pin" : ""), items: [...own.items, ...pins]},
      {scope: "match-show", title: "Show", items: target.closest(CTX_MATCH) ? matchShowItems() : []},
      ...(tab ? [{scope: tab[0], title: tab[1], items: items.filter((item) => item.scope === tab[0])}] : []),
      {scope: "sky", title: "Sky", items: items.filter((item) => item.scope === "sky")},
      {scope: "general", title: "General", items: items.filter((item) => item.scope === "general")},
    ].filter((section) => section.items.length);
  }

  async function ctxCopy(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied", [revealed(text)], true);
    } catch {
      toast("Not copied", ["The browser refused the clipboard."], false);
    }
  }

  function ctxNode() {
    if (!ctxMenu.node) {
      ctxMenu.node = h("div", {class: "ctx-menu", role: "menu", "aria-label": "Context menu", tabindex: -1, hidden: true, on: {keydown: ctxKeys}});
      document.body.append(ctxMenu.node);
    }
    return ctxMenu.node;
  }

  function ctxUnmark() {
    if (ctxMenu.mark) {
      ctxMenu.mark.remove();
      ctxMenu.mark = null;
    }
  }

  /**
   * @param area - {node, name}: the page element a Pin to Home entry pins and the name the outline shows.
   */
  function ctxMark(area) {
    ctxUnmark();
    if (!area.node.isConnected) {
      return;
    }
    const box = area.node.getBoundingClientRect();
    const tag = h("span", {class: "ctx-area-label"}, revealed(area.name));
    const mark = h("div", {class: "ctx-area-mark", "aria-hidden": "true"}, tag);
    Object.assign(mark.style, CTX_MARK, {left: `${box.left}px`, top: `${box.top}px`, width: `${box.width}px`, height: `${box.height}px`});
    Object.assign(tag.style, CTX_MARK_LABEL);
    document.body.append(mark);
    ctxMenu.mark = mark;
  }

  /**
   * @param item - {label, hint, run, face, key, area}; with checked, a function telling whether it is ticked now, it is
   * a checkbox whose click keeps the menu open, a radio entry of its group with radio true; key, the id of its
   * Shortcuts.TABLE entry, shows its keys right-aligned; area, {node, name} of a page element, outlines it while the
   * entry is hovered or focused.
   * @returns the menu entry.
   */
  function ctxItem(item) {
    const check = typeof item.checked === "function";
    const marks = item.area ? {mouseenter: () => ctxMark(item.area), focus: () => ctxMark(item.area), mouseleave: ctxUnmark, blur: ctxUnmark} : {};
    const node = h("button", {type: "button", role: check ? (item.radio ? "menuitemradio" : "menuitemcheckbox") : "menuitem", tabindex: -1, class: "ctx-item", title: revealed(item.hint), ...(check ? {"aria-checked": String(item.checked())} : {}), on: {click: () => ctxRun(item), ...marks}}, check ? h("span", {class: "ctx-check", "aria-hidden": "true"}, icon("bi-check-lg")) : null,
      item.face ? ringedFace(item.face, false, {named: false}) : null, h("span", {class: "ctx-label"}, revealed(item.label)), h("span", {class: "muted"}, revealed(item.hint)), item.key ? h("kbd", {class: "ctx-key"}, Shortcuts.shown(item.key)) : null);
    if (check) {
      ctxMenu.checks.push([node, item]);
    }
    return node;
  }

  function ctxGroup(section, index) {
    return [index ? h("div", {role: "separator", class: "ctx-rule"}) : null,
      h("div", {role: "group", class: "ctx-group", "aria-label": revealed(section.title), "data-scope": section.scope}, h("div", {class: "ctx-head", "aria-hidden": "true"}, revealed(section.title)), section.items.map(ctxItem))];
  }

  function ctxPlace(node, at) {
    node.style.left = "0px";
    node.style.top = "0px";
    const box = node.getBoundingClientRect();
    const below = at.y + box.height + CTX_GAP <= window.innerHeight;
    node.style.left = `${Math.max(CTX_GAP, Math.min(at.x, window.innerWidth - box.width - CTX_GAP))}px`;
    node.style.top = `${Math.max(CTX_GAP, Math.min(below ? at.y : at.y - box.height, window.innerHeight - box.height - CTX_GAP))}px`;
  }

  /**
   * @param sections - what ctxSections gives.
   * @param at - {x, y}, the viewport point the menu opens at; it moves inside the viewport when it would run past it.
   */
  function ctxShow(sections, at) {
    const node = ctxNode();
    ctxMenu.checks = [];
    node.replaceChildren(...sections.flatMap(ctxGroup).filter(Boolean));
    node.hidden = false;
    ctxPlace(node, at);
    const first = node.querySelector(CTX_ITEMS);
    if (first) {
      first.focus({preventScroll: true});
    }
  }

  function ctxOpen(target, at) {
    closeMenus(null);
    ctxMenu.back = document.activeElement;
    diffView.hit = target;
    ctxShow(ctxSections(target), at);
  }

  function ctxClose(restore) {
    ctxUnmark();
    if (!ctxMenu.node || ctxMenu.node.hidden) {
      return;
    }
    const back = ctxMenu.back;
    const node = ctxMenu.node;
    Object.assign(ctxMenu, {back: null, node: null, checks: []});
    node.classList.add("closing");
    node.hidden = true;
    vanish(node);
    if (restore && back && back.isConnected && typeof back.focus === "function") {
      back.focus({preventScroll: true});
    }
    if (node.contains(document.activeElement)) {
      document.activeElement.blur();
    }
  }

  function ctxRun(item) {
    if (typeof item.checked === "function") {
      item.run();
      ctxMenu.checks.forEach(([node, check]) => node.setAttribute("aria-checked", String(check.checked())));
      return;
    }
    ctxClose(true);
    item.run();
  }

  /**
   * @param keep - the menu a click landed in, as closeMenus gets it; the context menu stays open when it is that menu.
   */
  function ctxDismiss(keep) {
    if (ctxMenu.node && ctxMenu.node !== keep) {
      ctxClose(ctxMenu.node.contains(document.activeElement));
    }
  }

  function ctxKeys(event) {
    if (event.currentTarget !== ctxMenu.node) {
      return;
    }
    const items = [...ctxMenu.node.querySelectorAll(CTX_ITEMS)];
    const at = items.indexOf(document.activeElement);
    const moves = {ArrowDown: at + 1, ArrowUp: Math.max(at, 0) - 1, Home: 0, End: items.length - 1};
    if (Object.hasOwn(moves, event.key)) {
      items[(moves[event.key] + items.length) % items.length].focus();
    } else if (event.key === "Enter" || event.key === " ") {
      items[Math.max(at, 0)].click();
    } else if (CTX_MODIFIERS.includes(event.key)) {
      return;
    } else {
      ctxClose(true);
    }
    event.preventDefault();
    event.stopPropagation();
  }

  function ctxContextMenu(event) {
    const target = event.target;
    if (!(target instanceof Element) || event.defaultPrevented) {
      return;
    }
    if (ctxInside(target)) {
      event.preventDefault();
      return;
    }
    if (event.shiftKey || ctxField(target)) {
      return;
    }
    event.preventDefault();
    ctxOpen(target, {x: event.clientX, y: event.clientY});
  }

  function ctxKeydown(event) {
    const pressed = event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey);
    const target = document.activeElement;
    if (!pressed || event.ctrlKey || event.altKey || event.metaKey || !(target instanceof Element) || ctxField(target) || ctxInside(target)) {
      return;
    }
    event.preventDefault();
    const box = target.getBoundingClientRect();
    ctxOpen(target, {x: box.left, y: box.bottom});
  }
