  const HARBOUR_DRAG_PX = 6;
  const HARBOUR_UPGRADE_KEY = "harbour-upgrade";
  const HARBOUR_AGENTS = ["worker", "apprentice", "operator"];
  const harbourSteer = {drag: null, swallow: false, reported: ""};
  const HARBOUR_REFUSED = {
    exists: () => "A repository at that place is already checked out.",
    building: (data) => `Its creation already waits as ${data.task}.`,
    full: (data) => `${data.waiting} new piers already wait for their grant: grant or end one first.`,
  };

  /**
   * @returns {boolean} whether the queue is paused (322): the pause mark of the last `queue.py learned --json`, or a
   * listed job the hub marks paused.
   */
  const harbourPaused = () => QueueControls.pauseMark(queueTab.data, nowSeconds()) !== null || (state.queue_jobs || []).some((job) => job.paused === true);
  const harbourSteerState = () => ({jobs: state.queue_jobs || [], tree: tree.data, stored: harbourView.stored, paused: harbourPaused()});
  const harbourRoute = (name) => harbourView.read.routes[name];

  /**
   * @param {string[]} argv the lever's queue.py argv, HarbourSteer.lever()'s.
   * @param {string} label what the passkey prompt and the toast name.
   * Signs it through signQueue(), the Row-mode pause button's path, then reads the queue anew so the lever redraws.
   */
  async function harbourLever(argv, label) {
    if (await signQueue([argv], label)) {
      await fetchQueue();
      await load();
    }
  }

  /**
   * @param {Object|null} entity the entity the entry acts on; null for the build menu's new pier.
   * @param {Object} item an entry of HarbourSteer.items() or HarbourSteer.build().
   * @param {Element} anchor what a popup the entry opens hangs on.
   * @returns {Promise<void>|undefined} the run of the entry's twin: queueAct(), queueDrop(), the move route, the
   * Artifacts gates' applyGates(), the new pier popup, the lever's signQueue(), the job sheet, or the agent start dialog
   * of Row mode's Start agent (324).
   */
  function harbourRun(entity, item, anchor) {
    if (harbourHeld()) {
      return undefined;
    }
    const runs = {
      act: () => queueAct(item.verb, item.ids, item.lift, item.mode),
      drop: () => queueDrop(item.card, item.target),
      shift: () => harbourShift(item.body),
      upgrade: () => harbourUpgrade(entity.repo, item),
      "new-pier": () => harbourNewPier(anchor),
      queue: () => harbourLever(item.argv, item.label),
      sheet: () => openQueueJob(item.id, state.queue_jobs || []),
      start: () => openAgentStart(null, item.repo),
    };
    return runs[item.run]();
  }

  /**
   * @param {Object} plan HarbourSteer.drop()'s assign plan.
   * Sends its change through changeTasks(), the Row-mode Assign to…'s path (323), or toasts its refusal and sends
   * nothing.
   */
  function harbourAssign(plan) {
    if (plan.refusal) {
      toast(`Assign ${plan.job}: not sent`, [plan.refusal], false);
      return;
    }
    changeTasks([plan.change], `Assign ${plan.task} to ${plan.worker}`, null);
  }

  /**
   * @param {Object} piers the piers of a Harbour view: {order, moved, shift}.
   */
  function harbourAdopt(piers) {
    harbourView.read = {...harbourView.read, piers};
    harbourView.stored = HarbourSteer.stored(harbourView.read);
    drawHarbour();
  }

  /**
   * @param {Object} result a send() answer of a steering route.
   * @returns {Object|null} the piers it carries: the answer itself, or the stored ones of a refused stale write.
   */
  const harbourPiersOf = (result) => (result.ok ? result.data : result.status === 409 && result.data ? result.data.piers || null : null);

  /**
   * @param {Object} body {kind, name, dx, expect} of HarbourSteer.shift().
   */
  async function harbourShift(body) {
    const result = await sendJson(harbourRoute("move"), body);
    const piers = harbourPiersOf(result);
    if (piers) {
      harbourAdopt(piers);
    }
    if (!result.ok) {
      toast(`${body.name}: not moved`, fail(result), false);
    }
  }

  /**
   * @param {Object} scene the scene the overlay just synced.
   */
  async function harbourReport(scene) {
    const kept = harbourView.stored;
    const found = HarbourSteer.quay(scene, kept);
    const sig = JSON.stringify([found.repos, kept.order]);
    if (!found.changed || !harbourView.read || harbourSteer.reported === sig) {
      return;
    }
    harbourSteer.reported = sig;
    const result = await sendJson(harbourRoute("quay"), {});
    if (result.ok && result.data) {
      harbourAdopt(result.data);
    }
  }

  /**
   * @param {string} repo the pier's repository.
   * @param {Object} item an upgrade of HarbourSteer.upgrades().
   */
  async function harbourUpgrade(repo, item) {
    if (gateStage.items.some((staged) => staged.key !== HARBOUR_UPGRADE_KEY)) {
      toast(`Upgrade ${repo}: not sent`, ["Apply or discard the gate changes staged in Artifacts first."], false);
      return;
    }
    stageGate(HARBOUR_UPGRADE_KEY, {argv: item.argv, level: item.to});
    await applyGates();
    if (gateStage.items.length) {
      stageGate(HARBOUR_UPGRADE_KEY, null);
    }
  }

  /**
   * @param {Element} anchor what the popup hangs on.
   * @param {Object|null} given {start, known, added} of a caller that names the account and the repositories there and
   * hears once the row stands; null takes both from the piers of the map.
   */
  function harbourNewPier(anchor, given = null) {
    const piers = given ? given.known : harbourView.scene ? harbourView.scene.entities.filter((one) => one.kind === "pier").map((one) => one.repo) : [];
    const field = h("input", {type: "text", class: "field", name: "repo", required: true, value: given ? given.start : HarbourSteer.prefix(piers), autocomplete: "off", spellcheck: "false", "data-harbour-new-pier": "",
      "data-no-history": "a new repository's name", ...named("Repository", "host/owner/name without a port; the hub checks it before any command sees it")});
    const add = h("button", {type: "submit", class: "btn primary small icon-only", ...named("Add the operator row", "The hub adds one operator row that runs pkgmgr create; your passkey grants it right away or later on its card")}, icon("bi-hammer"));
    const why = h("p", {class: "muted harbour-pier-why", "aria-live": "polite"});
    const check = () => {
      const typed = field.value.trim();
      const problem = HarbourPierName.problem(typed, piers);
      add.disabled = Boolean(problem);
      why.textContent = typed.split("/")[2] ? problem : "";
    };
    field.addEventListener("input", check);
    check();
    const form = h("form", {class: "row harbour-new-pier", novalidate: true}, field, add);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const read = harbourView.read ? {ok: true, data: harbourView.read} : await getJson(HARBOUR_VIEW);
      const result = read.ok && read.data ? await sendJson(read.data.routes.pier, {repo: field.value.trim()}) : read;
      if (!result.ok || !result.data) {
        const refused = result.status === 409 && result.data && HARBOUR_REFUSED[result.data.status];
        toast("New pier: not added", refused ? [refused(result.data)] : fail(result), false);
        return;
      }
      closePopup();
      toast(`New pier ${result.data.repo}: operator row added`, [`${result.data.task}: your passkey grants it now; a cancel leaves its card waiting. The pier is a construction site until the row ends.`], true);
      harbourView.readAt = 0;
      if (given) {
        given.added();
      }
      await load();
      const row = state.inbox.find((item) => HarbourSteer.approvable(item, result.data));
      if (row) {
        await approveOne(row);
      } else {
        toast(`Run: ${result.data.task}: not signed`, ["The row no longer holds the command and directory the hub added; check it on its card."], false);
      }
    });
    openPopup("New pier", [popupHead(icon("bi-signpost-split"), given ? "New planet" : "New pier"), form, why], () => anchor);
    field.focus();
  }

  /**
   * @param {Element} back what gets the focus back when the menu closes.
   * @param {Object} at {x, y}, the viewport point the menu opens at.
   * @param {Object[]} sections [{scope, title, items}] as ctxShow() takes them.
   */
  function harbourMenuShow(back, at, sections) {
    window.setTimeout(() => {
      closeMenus(null);
      ctxMenu.back = back;
      ctxShow(sections.filter((section) => section.items.length), at);
    }, 0);
  }

  /**
   * @param {Object|null} entity the entity the entries act on.
   * @param {Object[]} entries HarbourSteer.items() or HarbourSteer.build() entries.
   * @param {Element} anchor what a popup an entry opens hangs on.
   * @returns {Object[]} the entries as ctxShow() items.
   */
  const harbourEntries = (entity, entries, anchor) => entries.map((item) => ({label: item.label, hint: harbourReplaying() || item.hint, off: Boolean(harbourReplaying()), run: () => harbourRun(entity, item, anchor)}));

  /**
   * @returns {boolean} whether the bay replays the past, where a gesture changes nothing (405 decision 7); it then says so.
   */
  function harbourHeld() {
    const why = harbourReplaying();
    if (why) {
      toast("Nothing changed", [why], true);
    }
    return Boolean(why);
  }

  /**
   * @param {Element} node a spot.
   * @param {Object} at {x, y}, the viewport point the menu opens at.
   */
  async function harbourMenu(node, at) {
    const entity = harbourEntity(node.dataset.entity);
    if (!entity) {
      return;
    }
    if (entity.kind === "pier" && !tree.data) {
      await fetchTree();
    }
    if (entity.kind === "railway") {
      await fetchQueue();
    }
    harbourMenuShow(node, at, [{scope: "harbour", title: entity.label, items: harbourEntries(entity, HarbourSteer.items(entity, harbourSteerState()), node)}, ...ctxSections(node)]);
  }

  /**
   * @returns {HTMLElement} the build tool of the Harbour's tool bar.
   */
  function harbourBuildTool() {
    const button = iconBtn("bi-hammer", "Build", "btn small", () => harbourBuildMenu(button), "Build: a new pier or workbench, and the steering of the focused object · Shift+F10 on an object");
    button.dataset.harbourBuild = "";
    button.setAttribute("aria-haspopup", "menu");
    return button;
  }

  /**
   * @param {HTMLElement} button the build tool.
   */
  async function harbourBuildMenu(button) {
    const focus = harbourView.dom ? harbourEntity(harbourView.dom.screen.dataset.focus) : null;
    if (focus && focus.kind === "pier" && !tree.data) {
      await fetchTree();
    }
    const box = button.getBoundingClientRect();
    const node = focus ? harbourView.spots.get(focus.id) || button : button;
    harbourMenuShow(button, {x: box.left, y: box.bottom}, [{scope: "harbour-build", title: focus ? `Build · ${focus.label}` : "Build", items: harbourEntries(focus, HarbourSteer.build(focus, harbourSteerState()), button)},
      ...(focus ? ctxSections(node) : [])]);
  }

  function harbourSteerTarget(event, source) {
    return document.elementsFromPoint(event.clientX, event.clientY).find((node) => node.classList.contains("harbour-spot") && node !== source) || null;
  }

  /**
   * @param {PointerEvent} event a press on the overlay.
   */
  function harbourSteerDown(event) {
    const node = event.button === 0 && event.isPrimary ? event.target.closest(".harbour-spot") : null;
    const entity = node ? harbourEntity(node.dataset.entity) : null;
    if (!entity || !HarbourSteer.draggable(entity, state.queue_jobs || [])) {
      return;
    }
    event.stopPropagation();
    harbourSteer.drag = {node, entity, x: event.clientX, y: event.clientY, moved: false, over: null, ghost: null};
    window.addEventListener("pointermove", harbourSteerMove);
    window.addEventListener("pointerup", harbourSteerUp);
    window.addEventListener("pointercancel", harbourSteerEnd);
    window.addEventListener("keydown", harbourSteerEscape);
  }

  function harbourSteerMove(event) {
    const drag = harbourSteer.drag;
    if (!drag || (!drag.moved && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) <= HARBOUR_DRAG_PX)) {
      return;
    }
    drag.moved = true;
    drag.node.dataset.dragging = "true";
    const layer = drag.node.parentElement;
    if (!drag.ghost) {
      drag.ghost = h("span", {class: "harbour-ghost", "aria-hidden": "true"}, drag.entity.label);
      layer.append(drag.ghost);
    }
    const frame = layer.getBoundingClientRect();
    drag.ghost.style.transform = `translate(${(event.clientX - frame.left).toFixed(1)}px, ${(event.clientY - frame.top).toFixed(1)}px)`;
    const over = drag.entity.kind === "crate" ? harbourSteerTarget(event, drag.node) : null;
    if (drag.over && drag.over !== over) {
      delete drag.over.dataset.drop;
    }
    drag.over = over;
    if (over) {
      const plan = HarbourSteer.drop(drag.entity, harbourEntity(over.dataset.entity), state.queue_jobs || []);
      over.dataset.drop = plan ? plan.verb : "none";
    }
  }

  function harbourSteerEnd() {
    const drag = harbourSteer.drag;
    harbourSteer.drag = null;
    window.removeEventListener("pointermove", harbourSteerMove);
    window.removeEventListener("pointerup", harbourSteerUp);
    window.removeEventListener("pointercancel", harbourSteerEnd);
    window.removeEventListener("keydown", harbourSteerEscape);
    if (drag) {
      delete drag.node.dataset.dragging;
      if (drag.over) {
        delete drag.over.dataset.drop;
      }
      vanish(drag.ghost);
    }
  }

  function harbourSteerEscape(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      harbourSteerEnd();
    }
  }

  /**
   * @param {PointerEvent} event the release of a steering drag.
   */
  function harbourSteerUp(event) {
    const drag = harbourSteer.drag;
    const target = drag && drag.moved ? harbourSteerTarget(event, drag.node) : null;
    harbourSteerEnd();
    if (!drag || !drag.moved) {
      return;
    }
    harbourSteer.swallow = true;
    window.setTimeout(() => {
      harbourSteer.swallow = false;
    }, 0);
    if (harbourHeld()) {
      return;
    }
    if (HarbourSteer.movable(drag.entity)) {
      if (harbourView.cam) {
        harbourShift(HarbourSteer.shift(drag.entity, harbourView.stored, (event.clientX - drag.x) / harbourView.cam.scale));
      }
      return;
    }
    if (drag.entity.kind === "railway") {
      const pulled = HarbourSteer.lever(harbourPaused());
      harbourLever(pulled.argv, pulled.label);
      return;
    }
    const plan = target ? HarbourSteer.drop(drag.entity, harbourEntity(target.dataset.entity), state.queue_jobs || []) : null;
    if (plan && plan.verb === "move") {
      queueDrop(plan.card, plan.target);
    } else if (plan) {
      harbourAssign(plan);
    }
  }

  function harbourSteerClick(event) {
    if (harbourSteer.swallow) {
      harbourSteer.swallow = false;
      event.stopPropagation();
      event.preventDefault();
    }
  }

  function harbourSteerMenuEvent(event) {
    const node = event.target.closest(".harbour-spot");
    if (!node || event.shiftKey) {
      return;
    }
    event.preventDefault();
    harbourMenu(node, {x: event.clientX, y: event.clientY});
  }

  /**
   * @param {KeyboardEvent} event a key on the overlay; the context menu key or Shift+F10 on a spot opens its menu.
   */
  function harbourSteerKey(event) {
    const node = event.target.closest && event.target.closest(".harbour-spot");
    const pressed = event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey);
    if (!node || !pressed || event.ctrlKey || event.altKey || event.metaKey) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    const box = node.getBoundingClientRect();
    harbourMenu(node, {x: box.left, y: box.bottom});
  }

  function harbourSteerAttach(layer) {
    if (layer.dataset.steer) {
      return;
    }
    layer.dataset.steer = "on";
    layer.addEventListener("pointerdown", harbourSteerDown);
    layer.addEventListener("click", harbourSteerClick, {capture: true});
    layer.addEventListener("contextmenu", harbourSteerMenuEvent);
    layer.addEventListener("keydown", harbourSteerKey);
  }

  /**
   * @param {Object} scene the scene the overlay just synced.
   */
  function harbourSteerMark(scene) {
    const dom = harbourView.dom;
    if (!dom) {
      return;
    }
    harbourSteerAttach(dom.layer);
    const jobs = state.queue_jobs || [];
    for (const entity of scene.entities) {
      const node = harbourView.spots.get(entity.id);
      if (!node) {
        continue;
      }
      const card = HarbourSteer.cardOf(entity, jobs);
      const job = card ? jobs.find((row) => row.id === card.id) : null;
      const marks = {drag: HarbourSteer.draggable(entity, jobs) ? "true" : null, building: entity.building ? "true" : null,
        agent: HARBOUR_AGENTS.includes(entity.kind) ? entity.principals[0] : null, task: job && job.task ? job.task : null};
      Object.entries(marks).forEach(([key, value]) => {
        if (value === null) {
          delete node.dataset[key];
        } else {
          node.dataset[key] = value;
        }
      });
      node.setAttribute("aria-keyshortcuts", "Shift+F10");
    }
    harbourReport(scene);
  }

  HarbourRegistry.register("tween", {id: "lever-pulled", at: (sprite) => (sprite.sprite === "lever" ? HarbourSteer.leverTilt(sprite, harbourPaused()) : null)});
  HarbourRegistry.register("event", {id: "steer", on: "scene", run: ({scene}) => harbourSteerMark(scene)});
  HarbourRegistry.register("event", {id: "steer-tools", on: "tools", run: ({tools}) => tools.push(harbourBuildTool())});
