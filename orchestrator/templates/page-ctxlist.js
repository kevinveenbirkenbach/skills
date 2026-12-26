  const CTX_GAP = 8;
  const CTX_MODIFIERS = ["Shift", "Control", "Alt", "Meta"];
  const CTX_RECENT = "kvb-orchestrator.ctx-recent";
  const CTX_VIEW_SCOPES = ["sky", "match-show"];
  const CTX_TURNS = {ArrowRight: 1, ArrowLeft: -1};
  const CTX_FIRST = '[data-recent], [data-scope="element"]';
  const ctxTyped = (event) => event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;

  function ctxNode() {
    if (!ctxMenu.node) {
      ctxMenu.node = h("div", {class: "ctx-menu", role: "menu", "aria-label": "Context menu", tabindex: -1, hidden: true, on: {keydown: ctxKeys}});
      document.body.append(ctxMenu.node);
    }
    return ctxMenu.node;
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
   * @param {Object} item an entry of ContextMenu.build().
   * @returns {Object} the entry whose run first puts its label on top of the recents of the open menu's object type.
   */
  function ctxRemembered(item) {
    const kind = ctxMenu.kind;
    return {...item, run: () => {
      keep(CTX_RECENT, ContextMenu.remember(stored(CTX_RECENT, {}), kind, item.label));
      return item.run();
    }};
  }

  /**
   * @param {Object} item an entry with a submenu, items.
   * @returns {HTMLElement[]} its row, which folds its submenu open or shut and keeps the menu open, and the submenu,
   * open while a filter is typed.
   */
  function ctxParent(item) {
    const sub = h("div", {role: "group", class: "ctx-sub", "aria-label": revealed(item.label), hidden: !ctxMenu.filter},
      item.items.map((child) => ctxItem(ctxRemembered({...child, section: item.section, group: item.group, icon: child.icon || item.icon}))));
    const head = h("button", {type: "button", role: "menuitem", tabindex: -1, class: "ctx-item ctx-parent", "data-scope": item.section, "data-group": item.group, "aria-haspopup": "true", "aria-expanded": String(!sub.hidden), on: {click: () => {
      sub.hidden = !sub.hidden;
      head.setAttribute("aria-expanded", String(!sub.hidden));
    }}}, h("span", {class: "ctx-icon", "aria-hidden": "true"}, icon(item.icon)), h("span", {class: "ctx-label"}, revealed(item.label)), h("span", {class: "muted"}, revealed(item.hint || "")), icon("bi-chevron-down"));
    return [head, sub];
  }

  const ctxRow = (item) => (Array.isArray(item.items) ? ctxParent(item) : ctxItem(ctxRemembered(item)));

  /**
   * @param {Object} group a group of ContextMenu.build(): {id, title, icon, danger, items}.
   * @param {number} index its place in the menu; every group after the first starts with a rule.
   * @returns {HTMLElement[]} the rule and the group with its icon heading; the dangerous group is ctx-danger.
   */
  function ctxGroup(group, index) {
    return [index ? h("div", {role: "separator", class: "ctx-rule"}) : null,
      h("div", {role: "group", class: group.danger ? "ctx-group ctx-danger" : "ctx-group", "aria-label": revealed(group.title), "data-group": group.id},
        h("div", {class: "ctx-head", "aria-hidden": "true"}, icon(group.icon), h("span", {}, revealed(group.title))), group.items.map(ctxRow))];
  }

  function ctxDraw() {
    const node = ctxMenu.node;
    ctxMenu.checks = [];
    if (ctxMenu.form === "radial") {
      ctxRadialDraw(node);
    } else {
      const groups = ContextMenu.filter(ctxMenu.groups, ctxMenu.filter);
      node.classList.remove("ctx-radial");
      const head = ctxMenu.filter ? [h("div", {class: "ctx-filter", role: "status"}, icon("bi-search"), h("span", {}, ctxMenu.filter))] : [];
      const body = groups.length ? groups.flatMap(ctxGroup) : [h("div", {class: "ctx-empty muted", role: "status"}, `No entry holds “${ctxMenu.filter}”`)];
      node.replaceChildren(...head, ...body.filter(Boolean));
    }
    const first = (ctxMenu.form === "radial" ? null : node.querySelector(CTX_FIRST)) || node.querySelector(CTX_ITEMS);
    if (first) {
      first.focus({preventScroll: true});
    }
  }

  /**
   * @param {Object[]} sections what ctxSections gives, or a page's own [{scope, title, items}].
   * @param {Object} at {x, y}, the viewport point the menu opens at; the list moves inside the viewport when it would
   * run past it, the ring centres on it.
   * @param {string} [kind] the object type whose recents lead the menu; the first section's scope when left out.
   * @param {string} [form] "list" (default) or "radial".
   */
  function ctxShow(sections, at, kind, form) {
    const node = ctxNode();
    const type = kind || (sections.length ? sections[0].scope : "page");
    const views = [...Nav.TABS.map(([id]) => id), ...CTX_VIEW_SCOPES];
    const groups = ContextMenu.build(sections, {views, recent: ContextMenu.recentOf(stored(CTX_RECENT, {}), type)});
    Object.assign(ctxMenu, {kind: type, form: form === "radial" ? "radial" : "list", filter: "", at, groups});
    node.hidden = false;
    ctxDraw();
    ctxPlace(node, ctxMenu.form === "radial" ? ctxCentred(node, at) : at);
  }

  function ctxListForm() {
    ctxMenu.form = "list";
    ctxDraw();
    ctxPlace(ctxMenu.node, ctxMenu.at);
  }

  /**
   * @param {string} text the filter the operator typed so far; the ring turns into the list to show it.
   */
  function ctxFilterTo(text) {
    ctxMenu.filter = text;
    if (ctxMenu.form === "radial") {
      ctxListForm();
      return;
    }
    ctxDraw();
  }

  function ctxKeys(event) {
    if (event.currentTarget !== ctxMenu.node) {
      return;
    }
    const items = [...ctxMenu.node.querySelectorAll(CTX_ITEMS)].filter((node) => !node.closest("[hidden]"));
    const at = items.indexOf(document.activeElement);
    const turns = ctxMenu.form === "radial" ? CTX_TURNS : {};
    const moves = {ArrowDown: at + 1, ArrowUp: Math.max(at, 0) - 1, Home: 0, End: items.length - 1, ...Object.fromEntries(Object.entries(turns).map(([key, step]) => [key, Math.max(at, 0) + step]))};
    if (Object.hasOwn(moves, event.key)) {
      if (items.length) {
        items[(moves[event.key] + items.length) % items.length].focus();
      }
    } else if (event.key === "Enter" || event.key === " ") {
      if (items.length) {
        items[Math.max(at, 0)].click();
      }
    } else if (CTX_MODIFIERS.includes(event.key)) {
      return;
    } else if (event.key === "Backspace" || ctxTyped(event)) {
      ctxFilterTo(event.key === "Backspace" ? ctxMenu.filter.slice(0, -1) : `${ctxMenu.filter}${event.key}`);
    } else {
      ctxClose(true);
    }
    event.preventDefault();
    event.stopPropagation();
  }
