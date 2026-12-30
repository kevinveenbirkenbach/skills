  const CTX_SLOP = 10;
  const CTX_PAD = {l3: 10, pick: 0, back: 1};
  const ctxRadial = {timer: 0, start: null, swallow: false, held: []};

  /**
   * @param {Object} item the last segment of ContextMenu.radial(), {label, hint, icon}.
   * @returns {HTMLElement} the segment that turns the ring into the list form and keeps the menu open.
   */
  function ctxMoreRow(item) {
    return h("button", {type: "button", role: "menuitem", tabindex: -1, class: "ctx-item ctx-more", "data-group": "navigate", on: {click: ctxListForm}},
      h("span", {class: "ctx-icon", "aria-hidden": "true"}, icon(item.icon)), h("span", {class: "ctx-label"}, item.label), h("span", {class: "muted"}, item.hint));
  }

  /**
   * @param {HTMLElement} node the open menu, filled with the segments of ContextMenu.radial() around a hub; each
   * segment carries its index as data-segment and its angle as --ctx-turn, the ring its size as --ctx-count.
   */
  function ctxRadialDraw(node) {
    const segments = ContextMenu.radial(ctxMenu.groups);
    node.classList.add("ctx-radial");
    tinted(node, "--ctx-count", String(segments.length));
    node.replaceChildren(...segments.map((segment, index) => {
      const row = segment.more ? ctxMoreRow(segment.item) : ctxItem(ctxRemembered(segment.item));
      row.setAttribute("data-segment", String(index));
      tinted(row, "--ctx-turn", `${index / segments.length}turn`);
      return row;
    }), h("div", {class: "ctx-hub", "aria-hidden": "true"}, icon("bi-joystick")));
  }

  /**
   * @param {HTMLElement} node the filled ring.
   * @param {Object} at {x, y}, the point the ring centres on.
   * @returns {Object} {x, y}, the ring's top left corner for ctxPlace().
   */
  function ctxCentred(node, at) {
    const box = node.getBoundingClientRect();
    return {x: at.x - box.width / 2, y: at.y - box.height / 2};
  }

  /**
   * @param {Element} target the element whose menu opens, as a right-click on it would.
   * @param {Object} at {x, y}, the viewport point the ring centres on.
   */
  function ctxRadialOpen(target, at) {
    ctxOpen(target, at, "radial");
  }

  /**
   * @param {number} x the stick's horizontal axis, -1 to 1.
   * @param {number} y the stick's vertical axis, -1 to 1.
   * @returns {number} the index of the segment that took the focus, -1 inside the dead zone or without an open ring.
   */
  function ctxRadialStick(x, y) {
    if (!ctxMenu.node || ctxMenu.form !== "radial") {
      return -1;
    }
    const rows = [...ctxMenu.node.querySelectorAll(CTX_ITEMS)];
    const index = ContextMenu.segmentAt(rows.length, x, y);
    if (index >= 0) {
      rows[index].focus({preventScroll: true});
    }
    return index;
  }

  /**
   * @param {Object} pad a Gamepad of navigator.getGamepads() in the standard mapping: buttons[10] is L3, buttons[0]
   * A, buttons[1] B, axes[0] and axes[1] the left stick. The pad loop of requirement 344 calls it once per frame: a
   * fresh L3 press opens the ring of the focused element, the viewport's centre for none; while the ring is open the
   * stick points at a segment, A or L3 runs it and B closes the menu.
   */
  function ctxPad(pad) {
    const before = ctxRadial.held;
    const held = [...pad.buttons].map((button, index) => (button && button.pressed ? index : -1)).filter((index) => index >= 0);
    const fresh = (index) => held.includes(index) && !before.includes(index);
    ctxRadial.held = held;
    if (ctxMenu.node && ctxMenu.form === "radial") {
      ctxRadialStick(pad.axes[0] || 0, pad.axes[1] || 0);
      if ((fresh(CTX_PAD.pick) || fresh(CTX_PAD.l3)) && ctxInside(document.activeElement)) {
        document.activeElement.click();
      } else if (fresh(CTX_PAD.back)) {
        ctxClose(true);
      }
      return;
    }
    if (!fresh(CTX_PAD.l3)) {
      return;
    }
    const focused = document.activeElement;
    if (focused instanceof Element && focused !== document.body) {
      const box = focused.getBoundingClientRect();
      ctxRadialOpen(focused, {x: box.left + box.width / 2, y: box.top + box.height / 2});
    } else {
      ctxRadialOpen(document.body, {x: window.innerWidth / 2, y: window.innerHeight / 2});
    }
  }

  function ctxTouchCancel() {
    if (ctxRadial.timer) {
      window.clearTimeout(ctxRadial.timer);
      ctxRadial.timer = 0;
    }
  }

  /**
   * @param {PointerEvent} event a press anywhere; a touch held ContextMenu.LONG_PRESS ms without moving opens the ring
   * of the element under it, except in a text field, inside the menu or on a Match code row, whose long press opens
   * its line comment, or a tab with sub-views, whose long press opens its flyout (253).
   */
  function ctxTouchDown(event) {
    ctxTouchCancel();
    ctxRadial.swallow = false;
    const target = event.target;
    if (event.pointerType !== "touch" || !(target instanceof Element) || ctxField(target) || ctxInside(target) || matchView.press || target.closest(".tab-group[data-flyout] > .tab-button")) {
      return;
    }
    const at = {x: event.clientX, y: event.clientY};
    ctxRadial.start = at;
    ctxRadial.timer = window.setTimeout(() => {
      ctxRadial.timer = 0;
      ctxRadial.swallow = true;
      ctxRadialOpen(target, at);
    }, ContextMenu.LONG_PRESS);
  }

  /**
   * @param {PointerEvent} event a move; one past CTX_SLOP px from the press is a scroll, not a long press.
   */
  function ctxTouchMove(event) {
    if (ctxRadial.timer && Math.hypot(event.clientX - ctxRadial.start.x, event.clientY - ctxRadial.start.y) > CTX_SLOP) {
      ctxTouchCancel();
    }
  }

  /**
   * @param {MouseEvent} event a click; the one the lifted finger of a long press makes outside the ring is dropped.
   */
  function ctxTouchClick(event) {
    if (ctxRadial.swallow && !ctxInside(event.target)) {
      ctxRadial.swallow = false;
      event.preventDefault();
      event.stopPropagation();
    }
  }

  function ctxTouchBoot() {
    document.addEventListener("pointerdown", ctxTouchDown);
    document.addEventListener("pointermove", ctxTouchMove, {passive: true});
    document.addEventListener("pointerup", ctxTouchCancel);
    document.addEventListener("pointercancel", ctxTouchCancel);
    document.addEventListener("click", ctxTouchClick, true);
  }
