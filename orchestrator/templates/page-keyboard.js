  const keyLead = {chord: "", at: 0};
  const KEY_LEAD_MS = 1500;
  const HEADER_KEYS = [["palette-open", "palette"], ["settings-open", "settings"], ["bubbles-toggle", "bubbles"], ["radio-open", "radio"]];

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
      button.title = Shortcuts.hint(key, button.title);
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
    drawInbox();
    const current = inboxDom && inboxDom.querySelector(`.item[data-index="${ui.cursor}"]`);
    if (current) {
      current.scrollIntoView({block: "nearest"});
    }
  }

  const menuOpen = () => [...document.querySelectorAll(MENUS)].some((menu) => menu.open || (menu.classList.contains("ctx-menu") && !menu.hidden));

  /**
   * @param {EventTarget} target where the Esc was pressed: one Esc closes one layer, the list of a field first (skills,
   * agents, tasks or sent messages), so an open menu or context menu
   * closes alone, then the newest notice of the #toasts stack, and Match focus mode quits only on an Esc with nothing else open, never while a text field such as
   * its comment field has the focus.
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
      closeMenus();
    } else if (!noticeShut() && !textTarget(target)) {
      matchFocusQuit();
    }
  }

  const textTarget = (target) => target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
  const inboxCurrent = () => (ui.screen === "inbox" ? listedInbox()[ui.cursor] : null);
  const SHORTCUT_RUNS = {
    palette: () => (document.getElementById("palette").hidden ? openPalette() : closePalette()),
    help: () => helpSheet(),
    close: (event) => closeTop(event.target),
    menu: () => false,
    sky: () => skyLook(!space.look),
    feedback: () => feedbackKey(),
    settings: () => settingsSheet(),
    bubbles: () => toggleBubbles(),
    radio: () => document.getElementById("radio-open").click(),
    "stream-search": () => window.setTimeout(() => stream.dom && stream.dom.search.focus(), 0),
    "inbox-next": () => moveCursor(1),
    "inbox-previous": () => moveCursor(-1),
    "inbox-select": () => toggle(inboxCurrent()),
    "inbox-grant": () => {
      const current = inboxCurrent();
      if (current && !current.held && !dialogLapsed(current)) {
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
   * @returns {boolean} whether a control of the page carries it (keyAttrs) outside a hidden part and enabled: a text
   * field gets the focus, any other control a click; false leaves the key alone.
   */
  function pressKey(id) {
    const node = [...document.querySelectorAll(`#main [data-shortcut="${id}"]`)].find((found) => !found.disabled && !found.closest("[hidden]"));
    if (!node) {
      return false;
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
   * @param {KeyboardEvent} event the keydown.
   * @returns {boolean} whether it acted, so the key's default is prevented: a go entry opens its page, a Match entry
   * goes to matchKey() while the focus is on the page or the Match stack, a Resources step to resourceStepKey(), a press
   * entry to pressKey(), a view entry to the next view of its screen, a tab entry to controlsStep(), a range entry to
   * stepRange(), anything else to its
   * SHORTCUT_RUNS run, which returns false when it left the key alone.
   */
  function runShortcut(entry, event) {
    if (entry.go) {
      go(entry.go[0], entry.go[1]);
      return true;
    }
    if (entry.page === "match") {
      const target = event.target;
      return (target === document.body || (target instanceof Element && Boolean(target.closest(".match-stack")))) && matchKey(event.key, event.shiftKey);
    }
    const kinds = {step: () => resourceStepKey(event.key), press: () => pressKey(entry.id), view: () => nextView(entry.view), tab: () => controlsStep(entry.move), range: () => stepRange(entry.move)};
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
    if (!chord) {
      return;
    }
    const lead = keyLead.chord && Date.now() - keyLead.at < KEY_LEAD_MS ? keyLead.chord : "";
    keyLead.chord = "";
    const entry = Shortcuts.find(ui.screen, lead ? `${lead} ${chord}` : chord);
    if (entry && entry.field) {
      runShortcut(entry, event);
      return;
    }
    if (textTarget(event.target) || (overlayOpen() && !(entry && entry.over))) {
      return;
    }
    if (!lead && Shortcuts.leads(ui.screen, chord)) {
      event.preventDefault();
      Object.assign(keyLead, {chord, at: Date.now()});
      return;
    }
    if (entry && runShortcut(entry, event)) {
      event.preventDefault();
    }
  }
