  const GRANT_SELECT = "select";
  const GRANT_MODES = {
    direct: ["Direct", "bi-lightning-charge", "Direct mode", "Direct: every grant button grants at once"],
    [GRANT_SELECT]: ["Select", "bi-check2-square", "Select mode", "Select: every grant button and option adds its item to the selection; Grant grants the selection under one passkey signature, each rule and red-gate review under its own"],
  };
  const PICKED_HINT = "In the selection: take it out with ✕ in the Grant menu";
  const UNPICK_HINT = "Selected: press again to take it out of the selection";
  const SOLO_HINT = "Select: press to add it to the selection; Grant asks its own passkey signature for it";
  const grantView = {tray: null, sig: "", open: false};
  const choices = new Map();

  const grantMode = () => (typeof ViewStore === "object" && ViewStore ? ViewStore.get("approval.mode") : "direct");
  const chosenLabel = (item) => (ui.selected.has(keyOf(item)) ? choices.get(keyOf(item)) : undefined);
  const solo = (item) => !item.held && (item.kind === "rule" || (item.kind === "review" && item.gate !== "pass"));
  const batchable = (item) => !item.waiver && (selectable(item) || (!item.held && chosenLabel(item) !== undefined));
  const collectable = (item) => batchable(item) || solo(item);
  const collecting = (item) => grantMode() === GRANT_SELECT && collectable(item);
  const picking = (item) => grantMode() === GRANT_SELECT && !item.held && !item.waiver;

  /**
   * @param {Object} item a batchable inbox item.
   * @returns {string} the label its grant carries: the picked option, else a decision's recommendation, else "".
   */
  function grantLabel(item) {
    const label = chosenLabel(item);
    if (label !== undefined) {
      return label;
    }
    return item.kind === "decision" ? item.recommended : "";
  }

  function regrant() {
    render(false);
    drawStream();
  }

  function flip(key) {
    choices.delete(key);
    if (ui.selected.has(key)) {
      ui.selected.delete(key);
    } else {
      ui.selected.add(key);
    }
  }

  function collect(item) {
    flip(keyOf(item));
    regrant();
  }

  /**
   * @param {Object} item a decision or a decision row.
   * @param {string} label the picked answer; picking the same answer again takes the item out of the selection.
   */
  function collectPick(item, label) {
    const key = keyOf(item);
    if (chosenLabel(item) === label) {
      collect(item);
      return;
    }
    choices.set(key, label);
    ui.selected.add(key);
    regrant();
  }

  /**
   * @param button - the grant button of item.
   * @param item - a waiting inbox item.
   * @returns button; a picked item's button turns pale green and disabled, and in Select a rule or red-gate review says it gets its own signature.
   */
  function grantPress(button, item) {
    if (!collectable(item)) {
      return button;
    }
    const picked = ui.selected.has(keyOf(item));
    if (picked) {
      button.setAttribute("class", `${button.getAttribute("class")} picked`);
    }
    if (grantMode() !== GRANT_SELECT) {
      button.disabled = picked;
      if (picked) {
        button.setAttribute("title", PICKED_HINT);
      }
      return button;
    }
    button.setAttribute("aria-pressed", String(picked));
    button.setAttribute("title", picked ? UNPICK_HINT : solo(item) ? SOLO_HINT : "Select: press to add it to the selection; Grant grants it");
    return button;
  }

  function modeItem(mode) {
    const [, name, text, hint] = GRANT_MODES[mode];
    return h("button", {type: "button", id: `grant-${mode}`, class: "menu-item", "data-mode": mode, ...named(GRANT_MODES[mode][0], hint), on: {click: () => {
      grantView.open = false;
      ViewStore.set("approval.mode", mode);
    }}}, icon(name), text);
  }

  function pickedItem(item) {
    return h("li", {}, h("button", {type: "button", class: "menu-item", ...named(`Remove ${item.title}`, "Remove: take it out of the selection"), on: {click: () => collect(item)}},
      icon("bi-x-lg"), (strange(item.agent) ? asWritten : h)("span", {class: "grant-picked-title"}, titleOfItem(item))));
  }

  /**
   * @returns {Node} the one selection control: Select, or Grant N once something is picked or Select mode is on, with a menu of the rest.
   */
  function grantSplit(mode, actions) {
    const selecting = mode === GRANT_SELECT || actions.chosen.length > 0;
    const [label, name, , hint] = GRANT_MODES[GRANT_SELECT];
    const main = selecting ? actions.grant : h("button", {type: "button", id: "grant-select", class: "btn small", "data-mode": GRANT_SELECT, ...named(label, hint), on: {click: () => ViewStore.set("approval.mode", GRANT_SELECT)}},
      icon(name), h("span", {class: "grant-label"}, label));
    const clear = h("button", {type: "button", class: "menu-item", ...named("Clear", "Clear: empty the selection"), disabled: !actions.chosen.length, on: {click: () => {
      ui.selected.clear();
      regrant();
    }}}, icon("bi-x-lg"), "Clear selection");
    const menu = h("details", {class: "menu grant-menu", open: grantView.open, on: {toggle: (event) => {
      grantView.open = event.currentTarget.open;
    }}}, h("summary", {class: "grant-count", ...named(`${actions.chosen.length} selected`, "More: deny, grant all green, the picked items, clear, mode")}, caret()),
      h("div", {class: "menu-box end grant-menu-box"}, actions.deny, actions.green,
        actions.chosen.length ? h("ul", {class: "grant-picked", "aria-label": "Picked"}, actions.chosen.map(pickedItem)) : null,
        clear, selecting ? modeItem(mode === GRANT_SELECT ? "direct" : GRANT_SELECT) : null));
    return h("div", {class: "grant-split", role: "group", "aria-label": "Selection"}, main, menu);
  }

  const denyNote = () => `Every entry and every full command that gets declined; each requester learns by post that it was declined, and the reason. After the click ${undoWords()}, and one passkey signature covers the whole selection.`;

  function grantNote(alone, batched) {
    const solos = alone ? ` Each rule and each red-gate review first asks its own signature, one after the other (${alone}).` : "";
    const rest = batched ? ` ${alone ? "Then the" : "The"} passkey signs the rest: reviews with the commit rows that verify them once (valid 2 h), every other entry once more (valid 15 min).` : "";
    return `Every entry and every full command that gets granted.${solos}${rest} After each signature ${undoWords()}.`;
  }

  /**
   * @param {Object[]} items the requests to list, as drawn.
   * @param {string} label the sheet title and toast label.
   * @param {boolean} deny whether the sheet denies instead of grants.
   * @param {Map<string, string>} [picked] per request key the option a choice signs, in place of grantLabel().
   */
  function bulk(items, label, deny, picked) {
    const blocking = deny ? {kept: items, skipped: []} : LineKinds.passing(items, (item) => lineMarksOf(keyOf(item)));
    const skippedWords = blocking.skipped.map((item) => `${LineKinds.gated("Grant", lineMarksOf(keyOf(item)), lineSpanOf).label}: ${item.title}`);
    const usable = blocking.kept.filter((item) => (deny ? deniable(item) : batchable(item) || (Boolean(picked) && picked.has(keyOf(item)) && !item.held && !item.waiver)));
    const alone = deny ? [] : blocking.kept.filter(solo);
    const carded = deny ? [] : blocking.kept.filter((item) => item.on_card);
    if (!usable.length && !alone.length && carded.length) {
      approveOne(carded[0]);
      return;
    }
    if (!usable.length && !alone.length) {
      toast(`${label}: nothing to ${deny ? "deny" : "grant"}`, skippedWords, false);
      return;
    }
    const labels = new Map([...usable, ...alone].map((item) => [keyOf(item), deny ? "" : picked && picked.has(keyOf(item)) ? picked.get(keyOf(item)) : grantLabel(item)]));
    const rows = [...usable, ...alone].map((item) => h("li", {},
      h("div", {class: "row"}, pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]), labels.get(keyOf(item)) ? h("span", {class: "muted"}, "→ ", pickChips(labels.get(keyOf(item)))) : null),
      (strange(item.agent) ? asWritten : h)("strong", {}, titleOfItem(item)),
      item.kind === "review" ? reviewFacts(item) : null,
      SignItems.bindsDiff(item) && !deny ? diffBlocks(item) : null,
      item.kind === "operator" ? h("div", {class: "command"}, commandChip(item.command, "approve", SIGNED_FIELD)) : null,
      item.kind === "operator" ? h("span", {class: "muted"}, "in ", signedField(item.directory), needLine(item)) : null,
      item.kind === "ask" ? h("div", {class: "command"}, signedField(item.tool), " ", commandChip(item.command, "approve", SIGNED_FIELD)) : null,
      item.kind === "ask" ? h("span", {class: "muted"}, "in ", signedField(item.cwd)) : null,
      askFacts(item)));
    const confirm = h("button", {type: "button", class: deny ? "btn danger" : "btn primary"}, `${deny ? "Deny" : "Grant"} ${usable.length + alone.length}`);
    const list = h("ul", {class: "mini"}, rows);
    const diffs = new Map(usable.filter((item) => ["review", "ask"].includes(item.kind)).map((item) => [keyOf(item), renderedDiff(item)]));
    const reason = deny ? h("textarea", {class: "field", maxlength: DENY_REASON, rows: 3, placeholder: "e.g. make the gate green first", "data-skills": "", "data-history": "deny"}) : null;
    confirm.addEventListener("click", async () => {
      const view = {opened: new Set(diffView.opened), revealed: revealedKeys(), rendered: new Map(usable.map((item) => [keyOf(item), item])), fields: [...list.querySelectorAll("[data-field]")].map((node) => node.textContent), diffs};
      closeSheet();
      for (const item of alone) {
        if (!(await grantSolo(item))) {
          return;
        }
      }
      const entries = usable.map((item) => (deny ? denialOf(item, mentionWire(reason)) : entryOf(item, "approve", labels.get(keyOf(item)))));
      const signed = (entries.length && (await submit(entries, `${label}: ${entries.length} entries`, undefined, view))) || [];
      for (const item of usable.filter((_item, index) => signed.includes(entries[index]))) {
        if (deny && lineNotes(keyOf(item))) {
          setLineMarks(keyOf(item), []);
        } else if (!deny) {
          await withGrantNotes(item, signed);
        }
      }
    });
    const skipped = skippedWords.length ? h("div", {class: "muted bulk-skipped", role: "note", "aria-label": `Skipped: ${skippedWords.length} with blockers`}, h("p", {}, `Skipped, a blocker holds their Grant: ${skippedWords.length}`), h("ul", {class: "mini"}, skippedWords.map((words) => h("li", {}, revealed(words))))) : null;
    const onCards = carded.length ? h("div", {class: "muted bulk-carded", role: "note", "aria-label": `On their Match cards: ${carded.length}`}, h("p", {}, `Not in this signature, only their Match cards can approve them: ${carded.length}`), h("ul", {class: "mini"}, carded.map((item) => {
      const open = bringButton(item, ON_CARD);
      open.addEventListener("click", closeSheet);
      return h("li", {}, (strange(item.agent) ? asWritten : h)("span", {}, titleOfItem(item)), open);
    }))) : null;
    openSheet(label, [h("p", {class: "muted"}, deny ? denyNote() : grantNote(alone.length, usable.length)), list, ...(deny ? [reasonChips(reason), h("label", {class: "deny-reason"}, "Reason (optional, every requester reads it)", reason)] : []),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), deny ? null : openGate(usable, confirm, openItem), confirm), skipped, onCards], false);
    (reason || confirm).focus();
  }

  /**
   * @returns {object} the picked items as chosen, and the grant, deny and grant-all-green controls of the Grant menu.
   */
  function selectionActions(items) {
    const green = items.filter(isGreen);
    const chosen = items.filter((item) => ui.selected.has(keyOf(item)));
    const denials = chosen.filter(deniable);
    const grantable = chosen.filter((item) => collectable(item) || item.on_card);
    const first = grantable.length ? null : listedInbox().find((item) => pickable(item) && !ui.selected.has(keyOf(item)));
    const grant = grantable.length
      ? h("button", {type: "button", class: "btn small primary", ...named(`Grant selection (${grantable.length})`), disabled: ui.busy, on: {click: () => bulk(withReviews(chosen), "Grant selection", false)}}, icon("bi-check2-square"), `Grant ${grantable.length}`)
      : h("button", {type: "button", class: "btn small primary", ...named("Select", "Select: nothing is picked yet, this picks the first request listed"), disabled: !first || ui.busy, on: {click: () => toggle(first)}}, icon("bi-check2-square"), "Select");
    return {
      chosen,
      grant,
      deny: h("button", {type: "button", class: "menu-item danger", ...named(`Deny selection (${denials.length})`, `Deny selection (${denials.length}): each requester learns by post that it was declined, and an optional reason; one passkey signature, then ${undoWords()}`), disabled: !denials.length || ui.busy, on: {click: () => bulk(chosen, "Deny selection", true)}}, icon("bi-x-square"), `Deny ${denials.length}`),
      green: h("button", {type: "button", class: "menu-item", ...named(`Grant all green (${green.length})`), disabled: !green.length || ui.busy, on: {click: () => bulk(green, "Grant all green", false)}}, icon("bi-check2-all"), `Grant all green ${green.length}`),
    };
  }

  function drawGrant() {
    if (!grantView.tray) {
      return;
    }
    const mode = grantMode();
    const actions = selectionActions(state.inbox);
    const sig = JSON.stringify([mode, actions.chosen.map(keyOf), state.inbox.map((item) => [keyOf(item), isGreen(item), item.held]), ui.busy]);
    if (sig === grantView.sig) {
      return;
    }
    grantView.sig = sig;
    grantView.tray.replaceChildren(grantSplit(mode, actions));
  }

  function grantBoot() {
    const bar = document.getElementById("grant-bar");
    grantView.tray = h("div", {class: "grant-tray"});
    bar.replaceChildren(grantView.tray);
    ViewStore.on("approval", regrant);
    drawGrant();
  }
