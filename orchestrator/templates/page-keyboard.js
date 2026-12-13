  const keyLead = {chord: "", at: 0};
  const KEY_LEAD_MS = 1500;
  const HEADER_KEYS = [["palette-open", "palette"], ["settings-open", "settings"], ["bubbles-toggle", "bubbles"], ["tab-radio", "radio"]];

  /**
   * @param {HTMLElement} list the sheet's list.
   * @param {string} query the filter text.
   */
  function drawKeys(list, query) {
    const groups = Shortcuts.sheet(query);
    list.replaceChildren(...(groups.length ? groups.map((group) => h("section", {class: "keys-group", "data-scope": group.scope}, h("h3", {class: "keys-title"}, group.title),
      h("dl", {class: "keys"}, group.rows.map(([keys, text]) => [h("dt", {}, h("kbd", {}, keys)), h("dd", {}, text)])))) : [h("p", {class: "muted"}, "No shortcut matches.")]));
  }

  /**
   * @param {HTMLElement} box the legend of the marks in text fields (requirement 109).
   * @param {string} query the filter text.
   */
  function drawMarkLegend(box, query) {
    const rows = FieldMarks.legend(query);
    box.hidden = !rows.length;
    box.replaceChildren(h("h3", {class: "keys-title"}, "Marks in text fields"), h("dl", {class: "keys"}, rows.map((row) => [h("dt", {}, h("span", {class: `field-mark ${row.cls}`, "data-state": row.state}, row.sample)), h("dd", {}, `${row.label}: ${row.look}`)])));
  }

  function helpSheet() {
    const list = h("div", {class: "keys-groups"});
    const legend = h("section", {class: "keys-group keys-marks", "data-scope": "marks"});
    const field = h("input", {type: "search", class: "keys-search", placeholder: "Filter: a key, a word or a page", "aria-label": "Filter the shortcuts", "data-history": "keys-filter", on: {input: () => {
      drawKeys(list, field.value);
      drawMarkLegend(legend, field.value);
    }}});
    drawKeys(list, "");
    drawMarkLegend(legend, "");
    openSheet("Keyboard shortcuts", [field, list, legend, h("p", {class: "muted"}, "Control room: full screen with large type for a second screen, under ⚙ Ambience. No shortcut fires while a text field has the focus, except Esc.")], false);
    window.setTimeout(() => field.focus(), 0);
  }

  function keyHeader() {
    for (const [id, key] of HEADER_KEYS) {
      const button = document.getElementById(id);
      button.dataset.hint = button.dataset.hint || button.title;
      button.title = Shortcuts.hint(key, button.dataset.hint);
    }
  }

  function overlayOpen() {
    return !document.getElementById("palette").hidden || !document.getElementById("sheet").hidden;
  }

  function moveCursor(delta) {
    const items = listedInbox();
    if (!items.length) {
      return;
    }
    ui.cursor = Math.min(Math.max(ui.cursor + delta, 0), items.length - 1);
    markCursor(items[ui.cursor]);
    drawInbox();
    const current = inboxDom && inboxDom.querySelector(`.item[data-index="${ui.cursor}"]`);
    if (current) {
      current.scrollIntoView({block: "nearest"});
    }
  }

  const menuOpen = () => [...document.querySelectorAll(MENUS)].some((menu) => menu.open || (menu.classList.contains("ctx-menu") && !menu.hidden));

  /**
   * @returns {Element|null} the open menu that holds the innermost open menu, such as the Device menu around an open
   * station popover, so one Esc closes only the inner layer; null while no open menu sits inside another.
   */
  function innerMenuHost() {
    const open = [...document.querySelectorAll(MENUS)].filter((menu) => menu.open);
    const inner = open.find((menu) => !open.some((other) => other !== menu && menu.contains(other)));
    const host = inner && inner.parentElement ? inner.parentElement.closest(MENUS) : null;
    return host && host.open ? host : null;
  }

  /**
   * @param {EventTarget} target where the Esc was pressed: one Esc closes one layer, the list of a field first (skills,
   * agents, tasks or sent messages), so an open menu or context menu
   * closes alone, then the open Data row drawer (302), then Match focus mode quits before any notice (321: Esc returns to card mode), then the newest
   * notice of the #toasts stack, then a Match card turns from its live log to its front (280); focus mode never quits
   * while a text field such as its comment field has the focus.
   */
  function closeTop(target) {
    if (slashOpen()) {
      slashClose();
    } else if (!document.getElementById("palette").hidden) {
      closePalette();
    } else if (!document.getElementById("sheet").hidden) {
      closeSheet();
    } else if (space.look) {
      skyLook(false);
    } else if (popupDialog().open) {
      closePopup();
    } else if (menuOpen()) {
      closeMenus(innerMenuHost());
    } else if (dataDrawerOpen()) {
      closeDataDrawer();
    } else if ((textTarget(target) || !matchFocusQuit()) && !noticeShut() && !textTarget(target)) {
      flipBack();
    }
  }

  const textTarget = (target) => target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
  const matchFocusKey = (event) => focusHere() && (event.target === document.body || (event.target instanceof Element && Boolean(event.target.closest(".match-stack"))));
  const inboxCurrent = () => (ui.screen === "inbox" ? inboxDrawn[ui.cursor] : null);
  const SHORTCUT_RUNS = {
    palette: () => (document.getElementById("palette").hidden ? openPalette() : closePalette()),
    help: () => helpSheet(),
    close: (event) => closeTop(event.target),
    menu: () => false,
    sky: () => skyLook(!space.look),
    feedback: () => feedbackKey(),
    settings: (event) => (matchFocusKey(event) ? matchKey(",", false, Boolean(event.repeat)) : settingsSheet()),
    bubbles: () => toggleBubbles(),
    radio: () => openRadio(),
    "radio-mute": () => toggleMute(),
    "stream-search": () => window.setTimeout(() => stream.dom && stream.dom.search.focus(), 0),
    "inbox-next": () => moveCursor(1),
    "inbox-previous": () => moveCursor(-1),
    "inbox-select": () => toggle(inboxCurrent()),
    "inbox-grant": () => {
      const current = inboxCurrent();
      if (current && !cursorHeld(current)) {
        toast("Not granted: the row under the cursor changed", ["Move the cursor onto it again, then grant."], false);
      } else if (current && !current.held && !dialogLapsed(current)) {
        approveOne(current);
      }
    },
    "inbox-open": (event) => {
      const current = inboxCurrent();
      return Boolean(current) && event.target === document.body && openItem(current) !== false;
    },
    "resources-overview": () => resourceOverviewKey(),
    "resources-reload": () => resourceReloadKey(),
    "inbox-chip": () => nextRequestChip(),
  };
  const KEY_FIELDS = 'input:not([type="checkbox"]):not([type="radio"]), textarea, select';

  /**
   * @param {string} id a Shortcuts.TABLE entry of kind "press".
   * @returns {boolean} whether a control of the page, of its toolbar in the bottom bar (219) or of its hidden eye in
   * the header (221) carries it (keyAttrs) outside a hidden part and enabled: a text field gets the focus, any other
   * control a click; false leaves the key alone.
   */
  function pressKey(id) {
    const node = [...document.querySelectorAll(`#main [data-shortcut="${id}"], #page-tools [data-shortcut="${id}"], #page-hidden [data-shortcut="${id}"], #dock-filter [data-shortcut="${id}"]`)].find((found) => !found.disabled && !found.closest("[hidden]"));
    if (!node) {
      return false;
    }
    const folded = node.closest("details.tool-more:not([open])");
    if (folded && node.matches(`${KEY_FIELDS}, summary`)) {
      folded.open = true;
    }
    if (node.matches(KEY_FIELDS)) {
      window.setTimeout(() => node.focus(), 0);
    } else {
      node.click();
    }
    return true;
  }

  function nextView(screen) {
    const views = Nav.viewsOf(screen);
    const at = views.findIndex(([id]) => id === ui.views[screen]);
    go(screen, views[(at + 1) % views.length][0]);
    return true;
  }

  /**
   * @param {object} entry a Shortcuts.TABLE entry the key found on this page.
   * @param {KeyboardEvent} event the keydown, or the stand-in of a gamepad press (requirement 254).
   * @param {string} chord the binding that found the entry: a chord, a sequence or a pad button.
   * @returns {boolean} whether it acted, so the key's default is prevented: a go entry opens its page, a route entry
   * (a sub-view of requirement 253) its hash, a Match entry goes to matchKey() while the focus is on the page or the
   * Match stack, a Resources step to resourceStepKey(), a press entry to pressKey(), a view entry to the next view of
   * its screen, a tab entry to controlsStep(), a range entry to stepRange(), a Harbour stage entry pressed by a pad
   * (requirement 344) to padStage(), anything else to its SHORTCUT_RUNS run,
   * which returns false when it left the key alone.
   */
  function runShortcut(entry, event, chord) {
    if (entry.go) {
      go(entry.go[0], entry.go[1]);
      return true;
    }
    if (entry.route) {
      window.location.hash = entry.route;
      return true;
    }
    if (entry.page === "match") {
      const target = event.target;
      return (target === document.body || (target instanceof Element && Boolean(target.closest(".match-stack")))) && matchKey(chord, false, Boolean(event.repeat));
    }
    const kinds = {step: () => resourceStepKey(chord), press: () => pressKey(entry.id), view: () => nextView(entry.view), tab: () => controlsStep(entry.move), range: () => stepRange(entry.move), stage: () => Keymap.isPad(chord) && padStage(entry)};
    if (Object.hasOwn(kinds, entry.kind)) {
      return kinds[entry.kind]();
    }
    return Object.hasOwn(SHORTCUT_RUNS, entry.id) && SHORTCUT_RUNS[entry.id](event) !== false;
  }

  /**
   * @param {KeyboardEvent} event a keydown on the document that no focused control took (defaultPrevented).
   * Every key comes from Shortcuts.TABLE: the page's entry, else the general one; a sequence lead such as g waits
   * KEY_LEAD_MS for its letter. In a text field only Esc acts; with the palette or a sheet open only Esc and the
   * palette keys.
   */
  function keyboard(event) {
    if (event.defaultPrevented || event.isComposing) {
      return;
    }
    const chord = Shortcuts.chordOf(event);
    if (chord) {
      pressChord(chord, event);
    }
  }

  /**
   * @returns {string} the scope of the shown page and view (Shortcuts.scopeOf()), such as queue on Tasks › Queue, so a
   * view's keys never reach a sibling view of the same screen.
   */
  const keyScope = () => Shortcuts.scopeOf(ui.screen, ui.views[ui.screen]);

  /**
   * @param {string} key a chord or a sequence.
   * @returns {object|null} the entry it runs here: the view's or page's own, then the general one, then on a page other
   * than Match that shows a Match deck (the Home Match tile) the Match entry.
   */
  function shortcutHere(key) {
    return Shortcuts.find(keyScope(), key) || (ui.screen !== "match" && matchShown() ? Shortcuts.find("match", key) : null);
  }

  /**
   * @param {string} chord a chord of chordOf() or a pad button a gamepad press brings (requirement 254), which acts
   * like a fresh key press.
   * @param {object} event the keydown, or its stand-in for the pad: key, target and preventDefault.
   */
  function pressChord(chord, event) {
    const lead = keyLead.chord && Date.now() - keyLead.at < KEY_LEAD_MS ? keyLead.chord : "";
    keyLead.chord = "";
    const key = lead ? `${lead} ${chord}` : chord;
    const entry = shortcutHere(key);
    if (entry && entry.field) {
      runShortcut(entry, event, key);
      return;
    }
    if (textTarget(event.target) || (overlayOpen() && !(entry && entry.over))) {
      return;
    }
    if (!lead && Shortcuts.leads(keyScope(), chord)) {
      event.preventDefault();
      Object.assign(keyLead, {chord, at: Date.now()});
      return;
    }
    if (entry && runShortcut(entry, event, key)) {
      event.preventDefault();
    }
  }

  const FOCUS_SETTLE_MS = 120;
  const HELD_SETTLE_MS = 1000;

  /**
   * @param {object} card the focused card.
   * @param {number} page the page to turn to.
   * Like focusGo(), but the stream redraws only once no turn followed for FOCUS_SETTLE_MS, and while the key repeats
   * only at its release (keysWatched()) or after HELD_SETTLE_MS; meanwhile the seen dots fill (seenSync()).
   */
  function focusGoSoon(card, page) {
    keysWatched();
    matchView.focus.page = page;
    window.clearTimeout(matchView.focusDraw);
    matchView.focusDraw = window.setTimeout(focusDrawNow, matchView.keyRepeats ? HELD_SETTLE_MS : FOCUS_SETTLE_MS);
  }

  function focusDrawNow() {
    window.clearTimeout(matchView.focusDraw);
    matchView.focusDraw = 0;
    drawMatch(true);
  }

  function keysWatched() {
    if (matchView.keysWatched) {
      return;
    }
    matchView.keysWatched = true;
    window.addEventListener("keydown", (event) => {
      matchView.keyRepeats = event.repeat;
    }, true);
    window.addEventListener("keyup", () => {
      matchView.keyRepeats = false;
      if (matchView.focusDraw) {
        focusDrawNow();
      }
    }, true);
  }
