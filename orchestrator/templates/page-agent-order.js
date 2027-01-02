  const orderDom = {box: null, home: null, slot: null, dragged: null, focus: null, seen: null, picked: null};
  const ORDER_KEYS = {ArrowUp: -1, ArrowDown: 1};
  const ORDER_UNASSIGNED = "Unassigned";
  const ORDER_VIEW = {screen: "agents", view: "hierarchy"};
  const ORDER_INFO = "Orders the chair's grants and decides only between equal task priorities; the tasks' --prio pins stay unchanged. A click on an avatar cycles its queue priority: Absolute (solid gold ring), Flexible (dashed blue ring), Normal (no ring); the passkey signs 1.5 s after the last click. Drag a row or press Alt+↑/↓ to reorder: the moved rows stay dashed and unsaved until ✓ signs the order with the passkey; ↺, leaving this view or reloading the page drops an unsaved order.";

  function openAgentOrder() {
    orderDom.focus = "order:title";
    go("agents", "hierarchy");
    drawAgentOrder();
  }

  const orderWithin = (list, names) => list.filter((name) => names.includes(name));
  const orderSame = (one, two) => JSON.stringify(one) === JSON.stringify(two);
  const orderPresent = () => orderWithin(ui.order, state.agent_order);
  const orderUnsaved = () => ui.order !== null && !orderSame(orderPresent(), state.agent_order);

  function dropOrder() {
    ui.order = null;
    orderDom.seen = null;
  }

  window.addEventListener("hashchange", () => window.setTimeout(() => {
    if (ui.screen !== ORDER_VIEW.screen || ui.views[ORDER_VIEW.screen] !== ORDER_VIEW.view) {
      dropOrder();
    }
  }, 0));

  function syncOrder() {
    const stored = state.agent_order;
    const seen = orderDom.seen || stored;
    if (ui.order === null) {
      ui.order = [...stored];
    } else if (orderSame(orderWithin(ui.order, seen), seen) && !orderSame(orderWithin(stored, seen), orderWithin(seen, stored))) {
      ui.order = [...stored, ...ui.order.filter((name) => !stored.includes(name))];
    } else {
      ui.order = [...ui.order, ...stored.filter((name) => !ui.order.includes(name))];
    }
    orderDom.seen = [...stored];
  }

  /**
   * @param {string[]} next the new local order, the agents now absent kept at their ranks; it stays unsaved until ✓
   * (saveAgentOrder()) signs it.
   * @param {string|null} focus the data-focus key that keeps the focus after the redraw.
   */
  function placeAgent(next, focus) {
    ui.order = next;
    orderDom.focus = focus;
    drawAgentOrder();
  }

  /**
   * @param {string} name the agent to move.
   * @param {string} other the agent it lands next to.
   * @param {boolean} after whether it lands after other, else before it.
   * @returns {string[]} ui.order with name moved there, every other agent at its rank.
   */
  function orderPlaced(name, other, after) {
    const next = ui.order.filter((entry) => entry !== name);
    next.splice(next.indexOf(other) + (after ? 1 : 0), 0, name);
    return next;
  }

  /**
   * @param {string} name an agent of ui.order.
   * @param {number} step -1 one row up, 1 one row down among the shown agents; past either end nothing moves.
   * @param {string|null} focus the data-focus key that keeps the focus after the redraw.
   */
  function moveAgent(name, step, focus) {
    const shown = orderPresent();
    const other = shown.includes(name) ? shown[shown.indexOf(name) + step] : undefined;
    if (other !== undefined) {
      placeAgent(orderPlaced(name, other, step > 0), focus);
    }
  }

  function dropAgent(name) {
    const dragged = orderDom.dragged;
    orderDom.dragged = null;
    if (dragged === null || dragged === name) {
      return;
    }
    placeAgent(orderPlaced(dragged, name, ui.order.indexOf(dragged) < ui.order.indexOf(name)), null);
  }

  /**
   * @param {string} name a present agent of ui.order.
   * @param {number} index its rank among the present agents, from 0.
   * @param {number} count how many agents are present.
   * @param {boolean} moved whether its rank differs from the signed order's, which marks the row data-moved until ✓
   * signs the order or it is dropped.
   * @returns {HTMLElement} its row on one line (305, decision 1; 312, decision 4): the avatar with its rank badge in the
   * next column, whose click cycles the priority (prioritySwitch()), then the name, which opens the agent and names its
   * place in the order in its tooltip; drag or Alt+↑/↓ moves
   * the row; a drag that ends outside every row moves nothing and draws the lists anew. The row of ORDER_UNASSIGNED, the workers no agent claims, is a faint name alone.
   */
  function orderItem(name, index, count, moved) {
    const mark = moved ? {"data-moved": true} : {};
    if (name === ORDER_UNASSIGNED) {
      const tip = `Workers no agent claims · rank ${index + 1} of ${count}`;
      return h("li", {class: "order-unassigned", "data-name": name, ...mark}, h("span", {class: "agent-name", role: "img", "aria-label": tip, "data-tip": tip}, name));
    }
    const shown = people()[name] ? nameOf(name) : name;
    const tip = `Open ${shown} · rank ${index + 1} of ${count}${moved ? " · unsaved" : ""} · drag or Alt+↑/↓ to move`;
    const item = h("li", {draggable: "true", "data-name": name, ...mark, on: {keydown: (event) => {
      const step = event.altKey ? ORDER_KEYS[event.key] : undefined;
      if (step) {
        event.preventDefault();
        moveAgent(name, step, event.target.dataset ? event.target.dataset.focus || null : null);
      }
    }}},
    prioritySwitch(name),
    h("button", {type: "button", class: "linkish agent-link order-name", "data-focus": `name:${name}`, "aria-label": revealed(tip), "data-tip": revealed(tip), on: {click: openFrom(name)}},
      h("span", {class: "agent-name", "data-full": revealed(shown)}, revealed(shown))));
    item.addEventListener("dragstart", (event) => {
      orderDom.dragged = name;
      item.classList.add("dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", name);
    });
    item.addEventListener("dragend", () => {
      item.classList.remove("dragging");
      if (orderDom.dragged !== null) {
        orderDom.dragged = null;
        drawAgentOrder();
      }
    });
    item.addEventListener("dragover", (event) => event.preventDefault());
    item.addEventListener("drop", (event) => {
      event.preventDefault();
      dropAgent(name);
    });
    return item;
  }

  /**
   * @param {string} label what the passkey prompt and the toast name.
   * @param {string[]} agents every agent in its new rank.
   * @returns {Promise<boolean>} whether the hub took over the order, which it does only with this one signature over it.
   */
  async function signAgentOrder(label, agents) {
    const signed = await signedProof("/api/board/sign", {action: "order", agents}, label, undefined, [SignItems.items.agentOrder(agents)]);
    return signed !== null && Boolean(await act("order", label, {agents, proof: signed.proof}));
  }

  async function saveAgentOrder() {
    if (await signAgentOrder("Priority of the agents", [...ui.order])) {
      orderDom.focus = "order:title";
      drawAgentOrder();
    }
  }

  function resetAgentOrder() {
    dropOrder();
    orderDom.focus = "order:title";
    drawAgentOrder();
  }

  /**
   * @returns {HTMLElement[]} ✓, which signs the local order with one passkey signature, and ↺, which drops it for the
   * signed one, while the order is unsaved (orderUnsaved()); none while it equals the signed order.
   */
  function orderActions() {
    if (!orderUnsaved()) {
      return [];
    }
    return [
      h("button", {type: "button", class: "btn small primary icon-only", "data-focus": "order:save", "aria-label": "Save the order", "data-tip": "Save: sign this order with one passkey signature", on: {click: saveAgentOrder}}, icon("bi-check-lg")),
      h("button", {type: "button", class: "btn small ghost icon-only", "data-focus": "order:reset", "aria-label": "Reset the order", "data-tip": "Reset: drop the unsaved order, back to the signed one", on: {click: resetAgentOrder}}, icon("bi-arrow-counterclockwise")),
    ];
  }

  /**
   * @param {HTMLElement} box the Agent priority page's section, or the Home widget's box (360), whose tile names it.
   * @param {string|null} wanted the data-focus key a move or a save asked to keep, else the one focused in box.
   * @param {boolean} widget whether box is the Home widget: ✓ and ↺ above the list instead of the page's head.
   */
  function fillOrder(box, wanted, widget) {
    const key = wanted || focusKey(box);
    const present = orderPresent();
    const signed = state.agent_order;
    const drawnItems = present.map((name, index) => (agentShown(name) || name === ORDER_UNASSIGNED ? orderItem(name, index, present.length, signed.indexOf(name) !== index) : null)).filter(Boolean);
    const head = widget ? h("div", {class: "order-widget-actions"}, orderActions()) : h("div", {class: "inbox-head"},
      h("h2", {class: "group-title", id: "agent-order-title", tabindex: "-1", "data-focus": "order:title"}, "Agent priority", counter(drawnItems.length),
        h("span", {class: "order-info", role: "img", tabindex: "0", "aria-label": ORDER_INFO, "data-tip": ORDER_INFO}, icon("bi-info-circle"))),
      h("span", {class: "spacer"}),
      orderActions());
    box.replaceChildren(head,
      drawnItems.length ? h("ol", {class: "order-list", "aria-label": orderUnsaved() ? "Agent order, unsaved" : "Agent order", "data-unsaved": orderUnsaved()}, drawnItems) : h("p", {class: "muted"}, "No agent with an office or an open task."));
    const kept = key !== null && [...box.querySelectorAll("[data-focus]")].some((element) => element.dataset.focus === key);
    refocus(box, kept || key === null || widget ? key : "order:title");
  }

  /**
   * @returns {HTMLElement} the Home widget Agents: priority (360): the page's list with its drag, Alt+↑/↓, ✓ and ↺ in one
   * box kept between draws, refilled unless a row is being dragged.
   */
  function homeOrderBox() {
    orderDom.home = orderDom.home || h("div", {class: "home-order"});
    if (orderDom.dragged === null) {
      syncOrder();
      fillOrder(orderDom.home, null, true);
    }
    return orderDom.home;
  }

  function drawAgentOrder() {
    if (orderDom.box && !orderDom.box.isConnected) {
      orderDom.box = null;
    }
    const boxes = [orderDom.box, orderDom.home].filter((box) => box && box.isConnected);
    if (!boxes.length) {
      return;
    }
    syncOrder();
    priorityRules();
    const wanted = orderDom.focus;
    orderDom.focus = null;
    boxes.forEach((box) => fillOrder(box, wanted, box === orderDom.home));
    const box = orderDom.box;
    if (!box) {
      return;
    }
    const picked = orderDom.picked ? box.querySelector(`.order-list [data-name="${CSS.escape(orderDom.picked)}"]`) : null;
    orderDom.picked = null;
    if (picked) {
      picked.setAttribute("data-picked", "");
      picked.scrollIntoView({block: "center"});
    }
  }
