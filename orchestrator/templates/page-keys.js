  const KEYS_PATH = "keys.bindings";
  const PAD_STORE = "kvb-orchestrator.pad-bindings";
  const PROFILE_STORE = "kvb-orchestrator.key-profiles";
  const TEMPLATES_PATH = "keys.templates";
  const keysView = {recording: null, doms: [], steer: null, pads: Keymap.padStore(stored(PAD_STORE, {})), profiles: KeyProfiles.stateOf(stored(PROFILE_STORE, null)), down: new Map(), polling: false, notice: "", refusal: null};

  /**
   * @returns {Array<object>} every action the operator can bind (requirement 254): the shortcut table, then one per tab
   * and sub-view of Nav's registry (requirement 253) that the table does not already open.
   */
  function keyActions() {
    return [...Shortcuts.TABLE, ...Keymap.views(Nav.TABS, Nav.subViews, Shortcuts.TABLE)];
  }

  const keyProfiles = () => keysView.profiles;
  const keyTemplates = () => ViewStore.get(TEMPLATES_PATH) || {};

  /**
   * @param {object} state the new KeyProfiles state of this browser.
   * @param {string} message what the Keys tab says once it is done.
   */
  function keyProfilesChange(state, message) {
    keysView.profiles = state;
    keep(PROFILE_STORE, state);
    keysView.refusal = null;
    keysView.notice = message;
    keysApply();
  }

  /**
   * @param {object} profile a listed profile; its JSON file downloads.
   */
  function keyProfileExport(profile) {
    const url = URL.createObjectURL(new Blob([KeyProfiles.serialize(profile)], {type: "application/json"}));
    const link = h("a", {href: url, download: `${profile.id}.keys.json`});
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  /**
   * @param {Event} event the change of the import field; its file becomes a profile of this browser, switched on.
   */
  async function keyProfileImport(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) {
      return;
    }
    try {
      const profile = KeyProfiles.parse(await file.text());
      keyProfilesChange(KeyProfiles.adopt(keysView.profiles, profile), `Profile “${profile.label}” imported and switched on`);
    } catch (error) {
      keysView.notice = `Not imported: ${error.message}`;
      drawKeysPanel();
    }
  }

  /**
   * @param {object} profile an imported profile; it is saved on the server, so every browser lists it.
   */
  async function keyProfileSave(profile) {
    keysView.notice = (await ViewStore.update(TEMPLATES_PATH, (current) => KeyProfiles.template(current, profile))) ? `“${profile.label}” saved as a server template` : `Not saved: ${ViewStore.error()}`;
    keysApply();
  }

  function drawSteer() {
    const state = keysView.profiles;
    const clashes = KeyProfiles.clashes(Shortcuts.all(), Shortcuts.SCOPES, Shortcuts.overlaps);
    const shipped = (profile) => KeyProfiles.SHIPPED.some((one) => one.id === profile.id);
    const rows = KeyProfiles.listed(state, keyTemplates()).map((profile) => h("li", {class: "keyprofile", "data-profile": profile.id, "data-server": String(Boolean(profile.server))},
      h("label", {}, h("input", {type: "checkbox", class: "keyprofile-on", checked: state.active.includes(profile.id), on: {change: () => keyProfilesChange(KeyProfiles.toggle(keysView.profiles, profile.id), `${profile.label} ${keysView.profiles.active.includes(profile.id) ? "off" : "on"}`)}}), h("span", {}, profile.label)),
      profile.server ? h("span", {class: "muted", "data-tip": "Saved on the server: every browser lists it"}, icon("bi-cloud")) : null,
      shipped(profile) || profile.server ? null : h("button", {type: "button", class: "btn small ghost keyprofile-save", "aria-label": `Save ${profile.label} as a server template`, "data-tip": "Save as a server template, listed in every browser", on: {click: () => keyProfileSave(profile)}}, icon("bi-cloud-upload")),
      h("button", {type: "button", class: "btn small ghost keyprofile-export", "aria-label": `Export ${profile.label}`, "data-tip": "Export as a JSON file", on: {click: () => keyProfileExport(profile)}}, icon("bi-download"))));
    keysView.steer.replaceChildren(...[
      h("span", {class: "keymap-note", role: "status", "aria-live": "polite"}, keysView.notice),
      h("ul", {class: "keyprofile-list"}, rows),
      h("label", {class: "btn small soft keyprofile-import"}, icon("bi-upload"), h("span", {}, "Import a profile"), h("input", {type: "file", accept: "application/json", hidden: true, on: {change: keyProfileImport}})),
      clashes.length ? h("p", {class: "keymap-note keyprofile-clashes", role: "alert", "data-refused": "true"}, `Clash: ${clashes.join("; ")}`) : null].filter(Boolean));
  }

  /**
   * @returns {HTMLElement} Settings › Controls (requirement 344): every profile with its switch, export and server
   * save, the import, the clashes of the active profiles, then the editor of every action's keys.
   */
  function steerPane() {
    keysView.steer = h("section", {class: "stack keyprofiles", "aria-label": "Profiles"});
    drawSteer();
    return h("div", {class: "stack controls-tab"}, h("h3", {class: "keys-title"}, "Profiles"), keysView.steer, h("h3", {class: "keys-title"}, "Keys and buttons"), keysPanel(false));
  }

  const keyBase = () => Object.fromEntries(keyActions().map((item) => [item.id, item.keys]));
  const keyLabel = (id) => (Shortcuts.entry(id) || {label: id}).label;

  function keysApply() {
    Shortcuts.use(KeyProfiles.merge(Keymap.effective(keyActions(), ViewStore.get(KEYS_PATH), keysView.pads), KeyProfiles.active(keysView.profiles, keyTemplates())));
    keyHeader();
    for (const button of document.querySelectorAll("#tabs button[id^=\"tab-\"]")) {
      const id = button.id.slice(4);
      const label = button.getAttribute("aria-label") || id;
      FullText.tip(button, Shortcuts.hint(Shortcuts.goOf(id), label));
    }
    drawKeysPanel();
    if (keysView.steer && keysView.steer.isConnected) {
      drawSteer();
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

  /**
   * @param {object} item an action as Shortcuts.all() has it, the keys of the active profiles merged in.
   * @param {object} store keys.bindings of the view store.
   * @param {Array<string>} own the action's keys without the profiles: only those carry a remove button; a key an
   * active profile adds shows without one, it goes with its profile under Settings › Controls.
   * @returns {HTMLElement} the action's row.
   */
  function keyRow(item, store, own) {
    const changed = Object.hasOwn(store, item.id) || Object.hasOwn(keysView.pads, item.id);
    const recording = keysView.recording === item.id;
    const chips = item.keys.map((key) => (own.includes(key) ? h("span", {class: "keymap-chip", "data-key": key},
      h("kbd", {}, Shortcuts.shownKey(key)),
      h("button", {type: "button", class: "btn small ghost keymap-remove", "aria-label": `Remove ${Shortcuts.shownKey(key)} from ${item.label}`, "data-tip": `Remove ${Shortcuts.shownKey(key)}`, on: {click: () => keyRemove(item.id, key)}}, icon("bi-x")))
      : h("span", {class: "keymap-chip", "data-key": key, "data-profile": "true", "data-tip": "From an active profile: switch the profile off under Settings › Controls"}, h("kbd", {}, Shortcuts.shownKey(key)))));
    return h("li", {class: "keymap-action", "data-action": item.id, "data-changed": String(changed)},
      h("span", {class: "keymap-label"}, item.label),
      h("span", {class: "keymap-chips"}, chips.length ? chips : h("span", {class: "muted"}, "No binding")),
      h("button", {type: "button", class: "btn small soft keymap-add", "aria-pressed": String(recording), "aria-label": `Add a binding to ${item.label}`, "data-tip": "Add: the next key chord or pad button", on: {click: () => keyRecord(item.id)}}, icon("bi-plus-lg")),
      h("button", {type: "button", class: "btn small ghost keymap-reset", disabled: !changed, "aria-label": `Reset ${item.label}`, "data-tip": "Reset: the default keys again", on: {click: () => keyReset(item.id)}}, icon("bi-arrow-counterclockwise")));
  }

  /**
   * @param {boolean} linked whether the panel links to Settings › Controls, as Controls › Keys does.
   * @returns {Array<HTMLElement>} the panel's content: the bar, the hint, the scopes with their rows, the pager.
   */
  function keysParts(linked) {
    const store = ViewStore.get(KEYS_PATH);
    const table = Shortcuts.all();
    const refusal = keysView.refusal;
    const movable = refusal && refusal.holder.keys.includes(refusal.key);
    const bar = h("div", {class: "keymap-bar"},
      h("span", {class: "keymap-note", role: "status", "aria-live": "polite", "data-refused": String(Boolean(refusal))}, keysView.notice),
      movable ? h("button", {type: "button", class: "btn small soft keymap-move", on: {click: keyMove}}, `Move it to “${keyLabel(refusal.id)}”`) : null,
      h("span", {class: "spacer"}),
      h("button", {type: "button", class: "btn small soft keymap-reset-all", disabled: !Object.keys(store).length && !Object.keys(keysView.pads).length, "data-tip": "Every action gets its default keys again; pad bindings of this browser go", on: {click: keyResetAll}}, icon("bi-arrow-counterclockwise"), h("span", {}, "Reset all")));
    const own = new Map(Keymap.effective(keyActions(), store, keysView.pads).map((item) => [item.id, item.keys]));
    const {shown, pager} = pagedRows("keys", Shortcuts.SCOPES.flatMap(([scope]) => table.filter((item) => item.page === scope)), drawKeysPanel);
    const groups = Shortcuts.SCOPES.map(([scope, title]) => [scope, title, shown.filter((item) => item.page === scope)]).filter(([, , rows]) => rows.length)
      .map(([scope, title, rows]) => h("section", {class: "keymap-scope", "data-scope": scope}, h("h3", {class: "keys-title"}, title), h("ul", {class: "keymap-actions"}, rows.map((item) => keyRow(item, store, own.get(item.id) || [])))));
    const hint = h("p", {class: "muted keymap-hint"}, "Key bindings are the same in every browser; gamepad buttons and profiles stay in this browser. ",
      linked ? h("button", {type: "button", class: "btn small ghost keymap-profiles", "data-tip": "Open Settings › Controls to switch shortcut profiles on or off", on: {click: () => settingsSheet("controls")}}, "Profiles: Settings › Controls") : null);
    return [bar, hint, ...groups, ...(pager ? [pager] : [])];
  }

  function drawKeysPanel() {
    keysView.doms = keysView.doms.filter((dom) => dom.isConnected);
    keysView.doms.forEach((dom) => dom.replaceChildren(...keysParts(dom.dataset.linked === "true")));
  }

  /**
   * @param {boolean} [linked] whether the panel links to Settings › Controls: true in Controls › Keys, false inside it.
   * @returns {HTMLElement} the editor of requirement 254: every action with its bindings, + records one more, ×
   * removes one, Reset restores an action, Reset all every action.
   */
  function keysPanel(linked = true) {
    const dom = h("div", {class: "stack keymap", "data-linked": String(linked)});
    dom.replaceChildren(...keysParts(linked));
    keysView.doms.push(dom);
    return dom;
  }

  /**
   * @param {string} key a pad button pressed this frame: while the Keys tab records it is the new binding, else it
   * acts like a fresh key press on the focused element; one no shortcut takes goes to padFallback(), one within the
   * pause after another card came to the front nowhere (settleDeck()). It closes the gamepad map.
   */
  function padPress(key) {
    padMapClose();
    if (keysView.recording) {
      const id = keysView.recording;
      keysView.recording = null;
      keyBind(id, key);
      return;
    }
    const event = {key, target: document.activeElement || document.body, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, defaultPrevented: false};
    event.preventDefault = () => {
      event.defaultPrevented = true;
    };
    if (matchFeed.hushes(event, key)) {
      return;
    }
    pressChord(key, event);
    if (!event.defaultPrevented) {
      padFallback(key);
    }
  }

  function padFrame() {
    const pads = [...navigator.getGamepads()].filter(Boolean);
    if (!pads.length) {
      keysView.polling = false;
      keysView.down = new Map();
      return;
    }
    padGreet();
    for (const pad of pads) {
      const menu = ctxShown();
      ctxPad(pad);
      const held = Keymap.padDown(pad);
      const pressed = Keymap.padEdges(keysView.down.get(pad.index) || [], held);
      keysView.down.set(pad.index, held);
      if (!menu && !ctxShown()) {
        pressed.forEach(padPress);
        padSticks(pad);
      }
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
    ViewStore.on(TEMPLATES_PATH, keysApply);
    keysApply();
    if (typeof navigator.getGamepads === "function") {
      window.addEventListener("gamepadconnected", padPoll);
      padPoll();
    }
  }
