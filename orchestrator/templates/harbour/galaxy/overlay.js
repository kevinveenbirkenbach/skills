  const GALAXY_ANCHOR_LIFT = 2;
  const GALAXY_ORDER_GAP = 18;

  /**
   * @param {string} object a galaxy object's id: a body of the world, or the planet stood on.
   * @returns {number[]|null} [x, y, z] the order of that object hangs at: on a surface the requirement library, where
   * construction sites start; null for an object the shown level does not draw.
   */
  function galaxyObjectAt(object) {
    const view = galaxyView;
    if (view.surface) {
      const library = object === view.surface.id && view.surface.town ? view.surface.town.buildings.find((one) => one.id === "requirement-library") : null;
      return library ? [library.pos[0], GALAXY_ANCHOR_LIFT, library.pos[1]] : null;
    }
    const body = view.world.bodies.get(object);
    return body ? [body.pos[0], body.pos[1] + body.radius, body.pos[2]] : null;
  }

  /**
   * @param {Object} planet the planet's body the order is for.
   * @param {string} object the galaxy object the order hangs at: the planet, the moon it was asked at, or the planet
   * stood on.
   * Opens the build order of 401 over the world, joined to its object (399): a one-line title field, an intent field
   * (both with the microphone of 013 and their field history) and accept, off until both hold text.
   */
  function galaxyOrderOpen(planet, object) {
    const view = galaxyView;
    if (!galaxyOn()) {
      return;
    }
    galaxyOrderClose();
    const {label} = planet;
    const title = h("input", {type: "text", class: "galaxy-order-title", "data-history": "build-order-title", "aria-label": "Build order title", maxlength: HarbourGalaxyOrder.MAX.title,
      placeholder: "What to build"});
    const intent = h("textarea", {rows: 4, class: "galaxy-order-intent", "data-history": "build-order-intent", "aria-label": "Build order intent", maxlength: HarbourGalaxyOrder.MAX.intent,
      placeholder: "A few sentences of intent"});
    const why = h("p", {class: "galaxy-order-why muted", role: "status"}, HarbourGalaxyOrder.blocked("", ""));
    const accept = h("button", {type: "button", class: "btn small primary galaxy-order-accept", disabled: true,
      ...named("Sign and order", "Sign the build order with your passkey; the hub then registers it as a requirement task")}, icon("bi-check-lg"), " Sign and order");
    const check = () => {
      const reason = HarbourGalaxyOrder.blocked(title.value, intent.value);
      accept.disabled = Boolean(reason);
      why.textContent = reason;
    };
    title.addEventListener("input", check);
    intent.addEventListener("input", check);
    accept.addEventListener("click", () => galaxyOrderSend(planet, HarbourGalaxyOrder.request(planet.id, title.value, intent.value), accept, why));
    const box = h("div", {class: "galaxy-order", role: "dialog", "aria-label": `Build order for ${label}`, "data-object": object, "data-planet": planet.id},
      h("div", {class: "galaxy-order-head"}, h("strong", {}, `Build order · ${label}`), iconBtn("bi-x-lg", "Close", "btn small ghost", galaxyOrderClose, "Close (Escape)")),
      title, intent, why, h("div", {class: "galaxy-order-foot"}, accept));
    box.addEventListener("keydown", galaxyOrderKey);
    const anchor = h("span", {class: "galaxy-order-anchor", "aria-hidden": "true"});
    view.order = {box, anchor, object};
    view.dom.stage.dataset.order = "open";
    view.dom.stage.append(anchor, box);
    galaxyOrderPlace();
    window.setTimeout(() => title.focus({preventScroll: true}), 0);
  }

  /**
   * @param {Object} planet the planet's body.
   * @param {Object} order HarbourGalaxyOrder.request()'s order.
   * @param {HTMLButtonElement} accept the form's accept, off while the passkey and the hub answer.
   * @param {HTMLElement} why the form's status line, which shows the hub's text of a refusal.
   * Signs the order with the passkey and sends it; a registered order closes the form with a notice naming its task, a
   * refusal stays in the form with the hub's text, a signature not given leaves the form as it was.
   */
  async function galaxyOrderSend(planet, order, accept, why) {
    accept.disabled = true;
    const answer = await HarbourGalaxyOrder.submit(order, {signedProof, items: SignItems.items, sendJson});
    if (answer.ok) {
      galaxyOrderClose();
      toast(`Build order on ${planet.label}`, [answer.task ? `Task ${answer.task}: its building site rises with the next surface read.` : "Registered."], true);
      return;
    }
    accept.disabled = false;
    why.textContent = answer.error === null ? "" : answer.error;
  }

  /**
   * @param {KeyboardEvent} event a key inside the order: Escape closes it.
   */
  function galaxyOrderKey(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      galaxyOrderClose();
    }
  }

  function galaxyOrderClose() {
    const view = galaxyView;
    if (!view.order) {
      return;
    }
    [view.order.box, view.order.anchor].forEach((node) => vanish(node));
    view.order = null;
    if (view.dom) {
      delete view.dom.stage.dataset.order;
      view.dom.stage.focus({preventScroll: true});
      view.changed = true;
      galaxyPaint();
    }
  }

  function galaxyOrderPlace() {
    const view = galaxyView;
    const pos = view.order && view.cam ? galaxyObjectAt(view.order.object) : null;
    if (!pos) {
      return;
    }
    const size = galaxySize();
    const at = HarbourGalaxyCamera.project(view.cam, pos, size);
    const {box, anchor} = view.order;
    anchor.style.transform = `translate(${at.x.toFixed(1)}px, ${at.y.toFixed(1)}px)`;
    anchor.dataset.x = at.x.toFixed(1);
    anchor.dataset.y = at.y.toFixed(1);
    const left = Math.max(0, Math.min(size.w - box.offsetWidth, at.x + GALAXY_ORDER_GAP));
    const top = Math.max(0, Math.min(size.h - box.offsetHeight, at.y - box.offsetHeight - GALAXY_ORDER_GAP));
    box.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`;
  }
