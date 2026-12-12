  const KEYS_PATH = "keys.bindings";
  const PAD_STORE = "kvb-orchestrator.pad-bindings";
  const keysView = {recording: null, dom: null, pads: Keymap.padStore(stored(PAD_STORE, {})), down: new Map(), polling: false, notice: "", refusal: null};

  /**
   * @returns {Array<object>} every action the operator can bind (requirement 254): the shortcut table, then one per tab
   * and sub-view of Nav's registry (requirement 253) that the table does not already open.
   */
  function keyActions() {
    return [...Shortcuts.TABLE, ...Keymap.views(Nav.TABS, Nav.subViews, Shortcuts.TABLE)];
  }

  const keyBase = () => Object.fromEntries(keyActions().map((item) => [item.id, item.keys]));
  const keyLabel = (id) => (Shortcuts.entry(id) || {label: id}).label;

  function keysApply() {
    Shortcuts.use(Keymap.effective(keyActions(), ViewStore.get(KEYS_PATH), keysView.pads));
    keyHeader();
    for (const button of document.querySelectorAll("#tabs button[id^=\"tab-\"]")) {
      const id = button.id.slice(4);
      const label = button.getAttribute("aria-label") || id;
      FullText.tip(button, Shortcuts.hint(Shortcuts.goOf(id), label));
    }
    if (keysView.dom && keysView.dom.isConnected) {
      drawKeysPanel();
    }
  }

  /**
   * @param {boolean} pad whether the change concerns this browser's pad bindings, else the synced key bindings.
   * @param {Function} change from the current bindings of that kind to the new ones; the view store reruns it on the
   * stored value when another browser changed the keys meanwhile.
   * @param {string} message what the Keys tab says once it is done.
   * @returns {Promise<boolean>} whether the change was kept.
   */
  async function keyChange(pad, change, message) {
    keysView.refusal = null;
    keysView.notice = message;
    if (pad) {
      keysView.pads = change(keysView.pads);
      keep(PAD_STORE, keysView.pads);
      keysApply();
      return true;
    }
    const kept = await ViewStore.update(KEYS_PATH, change);
    if (!kept) {
      keysView.notice = `Not saved: ${ViewStore.error()}`;
      keysApply();
    }
    return kept;
  }

  /**
   * @param {string} id the action the operator records a binding for.
   * @param {string} key the chord or pad button recorded.
   * A binding another action answers in the same scope is refused with that action's name; the Keys tab then offers to
   * move it.
   */
  function keyBind(id, key) {
    const pad = Keymap.isPad(key);
    const base = pad ? {} : keyBase();
    const done = Keymap.add(Shortcuts.all(), Shortcuts.SCOPES, pad ? keysView.pads : ViewStore.get(KEYS_PATH), base, id, key);
    if (done.holder) {
      keysView.refusal = {id, key, pad, holder: done.holder};
      keysView.notice = `${Shortcuts.shownKey(key)} is taken: it already runs “${done.holder.label}” here`;
      drawKeysPanel();
      return;
    }
    keyChange(pad, (current) => Keymap.bind(current, base, id, key), `${Shortcuts.shownKey(key)} now runs “${keyLabel(id)}”`);
  }

  function keyMove() {
    const {id, key, pad, holder} = keysView.refusal;
    const base = pad ? {} : keyBase();
    keyChange(pad, (current) => Keymap.move(current, base, holder.id, id, key), `${Shortcuts.shownKey(key)} moved from “${holder.label}” to “${keyLabel(id)}”`);
  }

  function keyRemove(id, key) {
    const pad = Keymap.isPad(key);
    const base = pad ? {} : keyBase();
    keyChange(pad, (current) => Keymap.unbind(current, base, id, key), `${Shortcuts.shownKey(key)} no longer runs “${keyLabel(id)}”`);
  }

  async function keyReset(id) {
    if (Object.hasOwn(keysView.pads, id)) {
      await keyChange(true, (current) => Keymap.reset(current, id), "");
    }
    await keyChange(false, (current) => Keymap.reset(current, id), `“${keyLabel(id)}” has its default keys again`);
  }

  async function keyResetAll() {
    await keyChange(true, () => ({}), "");
    await keyChange(false, () => ({}), "Every action has its default keys again");
  }

  function keyRecord(id) {
    keysView.recording = keysView.recording === id ? null : id;
    keysView.refusal = null;
    keysView.notice = keysView.recording ? `Press a key chord or a pad button for “${keyLabel(id)}” · Esc cancels` : "";
    drawKeysPanel();
  }

  /**
   * @param {KeyboardEvent} event a keydown, seen before every other handler: while the Keys tab records, the chord is
   * the new binding and runs nothing; Esc cancels, a bare modifier keeps waiting.
   */
  function keyCatch(event) {
    if (!keysView.recording) {
      return;
    }
    const chord = Shortcuts.chordOf(event);
    if (!chord) {
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    const id = keysView.recording;
    keysView.recording = null;
    if (chord === "Escape") {
      keysView.notice = "";
      drawKeysPanel();
      return;
    }
    keyBind(id, chord);
  }

  function keyRow(item, store) {
    const changed = Object.hasOwn(store, item.id) || Object.hasOwn(keysView.pads, item.id);
    const recording = keysView.recording === item.id;
    const chips = item.keys.map((key) => h("span", {class: "keymap-chip", "data-key": key},
      h("kbd", {}, Shortcuts.shownKey(key)),
      h("button", {type: "button", class: "btn small ghost keymap-remove", "aria-label": `Remove ${Shortcuts.shownKey(key)} from ${item.label}`, "data-tip": `Remove ${Shortcuts.shownKey(key)}`, on: {click: () => keyRemove(item.id, key)}}, icon("bi-x"))));
    return h("li", {class: "keymap-action", "data-action": item.id, "data-changed": String(changed)},
      h("span", {class: "keymap-label"}, item.label),
      h("span", {class: "keymap-chips"}, chips.length ? chips : h("span", {class: "muted"}, "No binding")),
      h("button", {type: "button", class: "btn small soft keymap-add", "aria-pressed": String(recording), "aria-label": `Add a binding to ${item.label}`, "data-tip": "Add: the next key chord or pad button", on: {click: () => keyRecord(item.id)}}, icon("bi-plus-lg")),
      h("button", {type: "button", class: "btn small ghost keymap-reset", disabled: !changed, "aria-label": `Reset ${item.label}`, "data-tip": "Reset: the default keys again", on: {click: () => keyReset(item.id)}}, icon("bi-arrow-counterclockwise")));
  }

  function drawKeysPanel() {
    const store = ViewStore.get(KEYS_PATH);
    const table = Shortcuts.all();
    const refusal = keysView.refusal;
    const movable = refusal && refusal.holder.keys.includes(refusal.key);
    const bar = h("div", {class: "keymap-bar"},
      h("span", {class: "keymap-note", role: "status", "aria-live": "polite", "data-refused": String(Boolean(refusal))}, keysView.notice),
      movable ? h("button", {type: "button", class: "btn small soft keymap-move", on: {click: keyMove}}, `Move it to “${keyLabel(refusal.id)}”`) : null,
      h("span", {class: "spacer"}),
      h("button", {type: "button", class: "btn small soft keymap-reset-all", disabled: !Object.keys(store).length && !Object.keys(keysView.pads).length, "data-tip": "Every action gets its default keys again; pad bindings of this browser go", on: {click: keyResetAll}}, icon("bi-arrow-counterclockwise"), h("span", {}, "Reset all")));
    const {shown, pager} = pagedRows("keys", Shortcuts.SCOPES.flatMap(([scope]) => table.filter((item) => item.page === scope)), drawKeysPanel);
    const groups = Shortcuts.SCOPES.map(([scope, title]) => [scope, title, shown.filter((item) => item.page === scope)]).filter(([, , rows]) => rows.length)
      .map(([scope, title, rows]) => h("section", {class: "keymap-scope", "data-scope": scope}, h("h3", {class: "keys-title"}, title), h("ul", {class: "keymap-actions"}, rows.map((item) => keyRow(item, store)))));
    keysView.dom.replaceChildren(bar, h("p", {class: "muted keymap-hint"}, "Key bindings are the same in every browser; gamepad buttons stay in this browser."), ...groups, ...(pager ? [pager] : []));
  }

  /**
   * @returns {HTMLElement} Controls › Keys (requirement 254): every action with its bindings, + records one more, ×
   * removes one, Reset restores an action, Reset all every action.
   */
  function keysPanel() {
    keysView.dom = h("div", {class: "stack keymap"});
    drawKeysPanel();
    return keysView.dom;
  }

  /**
   * @param {string} key a pad button pressed this frame: while the Keys tab records it is the new binding, else it
   * acts like a fresh key press on the focused element.
   */
  function padPress(key) {
    if (keysView.recording) {
      const id = keysView.recording;
      keysView.recording = null;
      keyBind(id, key);
      return;
    }
    pressChord(key, {key, target: document.activeElement || document.body, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, defaultPrevented: false, preventDefault: () => null});
  }

  function padFrame() {
    const pads = [...navigator.getGamepads()].filter(Boolean);
    if (!pads.length) {
      keysView.polling = false;
      keysView.down = new Map();
      return;
    }
    for (const pad of pads) {
      const held = Keymap.padDown(pad);
      const pressed = Keymap.padEdges(keysView.down.get(pad.index) || [], held);
      keysView.down.set(pad.index, held);
      pressed.forEach(padPress);
    }
    window.requestAnimationFrame(padFrame);
  }

  function padPoll() {
    if (!keysView.polling) {
      keysView.polling = true;
      window.requestAnimationFrame(padFrame);
    }
  }

  function keysBoot() {
    window.addEventListener("keydown", keyCatch, true);
    ViewStore.on(KEYS_PATH, keysApply);
    keysApply();
    if (typeof navigator.getGamepads === "function") {
      window.addEventListener("gamepadconnected", padPoll);
      padPoll();
    }
  }
