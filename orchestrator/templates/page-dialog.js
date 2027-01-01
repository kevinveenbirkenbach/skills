  const OTHER_PROMPT = "Other: type your own answer …";
  const drafts = new Map();
  const forgetDraft = (id) => drafts.delete(id);

  /**
   * @param {HTMLElement} root the element draw() rebuilds.
   * @param {Function} draw replaces root's children; the one-line field the operator types in, an input or a growing textarea (data-grow), keeps focus and caret when draw() rebuilds it under the same aria-label.
   */
  function keepTyping(root, draw) {
    const field = document.activeElement;
    const typed = field && (field.tagName === "INPUT" || (field.tagName === "TEXTAREA" && "grow" in field.dataset));
    const held = typed && typeof field.selectionStart === "number" && root.contains(field) && field.getAttribute("aria-label") ? [field.getAttribute("aria-label"), field.selectionStart, field.selectionEnd] : null;
    draw();
    const again = held && [...root.querySelectorAll("input, textarea[data-grow]")].find((node) => node.getAttribute("aria-label") === held[0]);
    if (again && document.activeElement !== again) {
      again.focus({preventScroll: true});
      again.setSelectionRange(held[1], held[2]);
    }
  }

  /**
   * @param {Object} draft an open comment draft: key, text, start and end, its caret, and picks, the mentions picked
   * into it as [{shown, wire}].
   * @param {HTMLTextAreaElement} words the draft's field.
   */
  const holdDraft = (draft, words) => Object.assign(draft, {text: words.value, start: words.selectionStart, end: words.selectionEnd, picks: mentionPicksOf(words)});

  /**
   * @param {Object} draft an open comment draft as holdDraft() keeps it.
   * @param {Object} attrs the attributes of the field besides data-draft.
   * @returns {HTMLTextAreaElement} the draft's field with its text and mentions; typing, a caret move and a preset chip
   * flow back into the draft, so a redraw builds the same field again.
   */
  function draftWords(draft, attrs) {
    const words = h("textarea", {...attrs, "data-draft": draft.key, "data-history": "comment"});
    words.value = draft.text;
    draft.picks.forEach((pick) => mentionKeep(words, pick.shown, pick.wire));
    ["input", "keyup", "pointerup", "select", "focus"].forEach((name) => words.addEventListener(name, () => holdDraft(draft, words)));
    return words;
  }

  /**
   * @param {HTMLElement} root the element swap() rebuilds.
   * @param {Function} swap replaces root's children.
   * @param {Object} view the owner of the drafts: drafts, a Map of draft key to draft, and typing, the key of a draft
   * whose new field asks for the focus, or null.
   * The draft field focused before swap(), else the one view.typing names, gets the focus and its caret back in the
   * rebuilt field; view.typing is spent either way.
   */
  function keepDrafts(root, swap, view) {
    const active = document.activeElement;
    const typed = active && active.tagName === "TEXTAREA" && active.dataset.draft && root.contains(active) ? view.drafts.get(active.dataset.draft) : undefined;
    if (typed) {
      holdDraft(typed, active);
    }
    const held = typed ? typed.key : view.typing;
    view.typing = null;
    swap();
    const draft = held ? view.drafts.get(held) : undefined;
    const again = draft ? [...root.querySelectorAll("textarea[data-draft]")].find((node) => node.dataset.draft === held) : undefined;
    if (again) {
      const [start, end] = [draft.start, draft.end];
      again.focus({preventScroll: true});
      again.setSelectionRange(start, end);
      holdDraft(draft, again);
    }
  }

  /**
   * @param {HTMLElement} root the element draw() rebuilds.
   * @param {Function} draw replaces root's children; an element scrolled inside a row with data-item gets its offsets back when draw() rebuilds it in the same row as the same nth element of its tag and class, so stars that Panels.decorate adds later do not shift it.
   */
  function keepScroll(root, draw) {
    const twins = (row, tag, name) => [...row.getElementsByTagName(tag)].filter((node) => node.className === name);
    const held = [...root.querySelectorAll("[data-item] *")].filter((node) => node.scrollTop || node.scrollLeft).map((node) => {
      const row = node.closest("[data-item]");
      return [row.dataset.item, node.tagName, node.className, twins(row, node.tagName, node.className).indexOf(node), node.scrollTop, node.scrollLeft];
    });
    draw();
    held.forEach(([item, tag, name, index, top, left]) => {
      const row = root.querySelector(`[data-item="${CSS.escape(item)}"]`);
      const node = row ? twins(row, tag, name)[index] : null;
      if (node) {
        node.scrollTop = top;
        node.scrollLeft = left;
      }
    });
  }

  /**
   * @param {Object} item a decision, a decision row, a decision card or a permission ask: id, options [{label, description, preview, handover}] (handover: the {task, command, directory} the pick runs, 383, shown under the option), recommended (labels joined by PICKED), multi.
   * @param {Object} how pick: called with the answer, one label, the toggled labels in option order joined by PICKED, or the trimmed Other text, and true for the Other text only; other: the Other field's placeholder; toggled: the Set of toggled labels of a multi decision, kept by the caller across redraws; toggle: null for a multi decision that sends its toggled options with its own Send, else the caller's Accept sends them, the dialog shows no Send and calls toggle after each toggle; chosen: the answer given so far, "" for none; locked: whether the dialog takes no answer; hint: what an answer does, shown in the titles; group: an extra class of the option list; otherSelect: optional {picked(), set(picked), typed(text)}, which replaces the Other row's Send: clicking or typing in the Other field picks the row (a focus alone, such as a redraw restoring it, does not) (aria-pressed on it, painted like a picked option), so the text goes out only through the caller's Accept; picking it clears the toggles of a multi decision, toggling an option unpicks it.
   * @returns {HTMLElement} the dialog an AskUserQuestion shows: a head with a chip ("Multiple choice" or "Single choice") and one hint line, for a multi decision the counter "N of M selected" (updated on every toggle), options each with a glyph and their description (an empty and a checked square for a multi decision, a radio circle and a filled one for a single choice; the number that is the keyboard shortcut sits small beside it; role checkbox or radio with aria-checked next to aria-pressed), the recommended ones tagged, a free-text Other row with its green Send or, with otherSelect, no button, whose field starts one line high and grows with its text (data-grow), Send for a multi decision without toggle (labelled "Send N options" once N are toggled), and, once an option has a preview, a preview pane beside them that stays collapsed (data-empty="true") until a focused or hovered option has a preview, then fades in, and collapses again for an option without one. The keys 1 to n pick or toggle an option, n + 1 focuses Other.
   */
  function choiceDialog(item, how) {
    const recommended = item.recommended ? item.recommended.split(PICKED) : [];
    const chosen = how.chosen ? how.chosen.split(PICKED) : [];
    const pane = item.options.some((option) => option.preview) ? h("pre", {class: "choice-preview", "aria-label": "Preview", "data-empty": "true"}) : null;
    const show = (option) => {
      if (pane) {
        showText(pane, revealedLines(option.preview || ""));
        pane.dataset.empty = String(!option.preview);
      }
    };
    const sendLabel = h("span", {}, "Send");
    const send = item.multi && !how.toggle ? h("button", {type: "button", class: "btn small primary choice-send", disabled: how.locked || !how.toggled.size, ...named("Send", revealed(`Send the toggled options: ${how.hint}`))}, icon("bi-check2-square"), sendLabel) : null;
    const total = item.options.length;
    const counter = item.multi ? h("div", {class: "choice-count", "aria-live": "polite"}, `${how.toggled.size} of ${total} selected`) : null;
    const recount = () => {
      const count = how.toggled.size;
      if (counter) {
        counter.textContent = `${count} of ${total} selected`;
      }
      sendLabel.textContent = count ? `Send ${count} option${count === 1 ? "" : "s"}` : "Send";
    };
    const press = (button, on) => {
      button.setAttribute("aria-pressed", String(on));
      button.setAttribute("aria-checked", String(on));
    };
    const mark = (index) => h("b", {class: "option-mark", "aria-hidden": "true"}, icon(item.multi ? "bi-square" : "bi-circle", "mark-off"), icon(item.multi ? "bi-check-square-fill" : "bi-record-circle-fill", "mark-on"), h("kbd", {}, String(index + 1)));
    const buttons = item.options.map((option, index) => {
      const marked = recommended.includes(option.label);
      const on = item.multi ? how.toggled.has(option.label) : chosen.includes(option.label);
      const button = h("button", {
        type: "button", class: `option${marked ? " recommended" : ""}`, disabled: how.locked, role: item.multi ? "checkbox" : "radio", "aria-pressed": String(on), "aria-checked": String(on),
        title: revealed(`${option.label}: ${how.hint}`),
        on: {click: () => {
          if (!item.multi) {
            how.pick(option.label, false);
            return;
          }
          how.toggled.has(option.label) ? how.toggled.delete(option.label) : how.toggled.add(option.label);
          press(button, how.toggled.has(option.label));
          recount();
          if (send) {
            send.disabled = !how.toggled.size;
          } else {
            how.toggle(how.toggled);
          }
        }, focus: () => show(option), mouseenter: () => show(option)},
      }, h("strong", {}, revealed(option.label)), marked && !option.label.includes("(Recommended)") ? h("em", {class: "option-tag"}, "Recommended") : null,
      option.description ? h("span", {class: "option-words"}, cardWords(option.description, item.agent)) : null,
      option.handover ? h("span", {class: "option-bound", "data-tip": "Picking it runs this command, signed with your pick under one passkey signature"}, icon("bi-terminal"), h("code", {"data-field": ""}, revealed(option.handover.task)), ": ", commandChip(option.handover.command, CHIP_APPROVE), " in ", h("code", {"data-field": ""}, revealed(option.handover.directory))) : null, mark(index));
      return button;
    });
    const rows = buttons.map((button, index) => {
      const option = item.options[index];
      const row = option.scores ? h("div", {class: "option-row"}, button, scoreRing(option.overall ?? null, ScoreRing.subsOf(option.scores), option.label)) : button;
      return item.pictures ? pictured(item, option, row) : row;
    });
    if (send) {
      send.addEventListener("click", () => how.pick(item.options.filter((option) => how.toggled.has(option.label)).map((option) => option.label).join(PICKED), false));
    }
    const typed = chosen.length === 1 && !item.options.some((option) => option.label === chosen[0]) ? chosen[0] : null;
    const input = h("textarea", {class: "field", rows: 1, maxlength: OTHER_LIMIT, placeholder: how.other, "aria-label": `Other answer to ${item.id}`, disabled: how.locked, "data-skills": item.repo || "", "data-history": "other-answer", "data-expand": "", "data-grow": ""});
    input.value = typed || drafts.get(item.id) || "";
    const select = how.otherSelect;
    const other = h("form", {class: "option other", "aria-pressed": select ? String(select.picked()) : null}, input,
      select ? null : h("button", {type: "submit", class: "btn small primary", disabled: how.locked, ...named("Send", revealed(`Send this text: ${how.hint}`))}, icon("bi-send"), "Send"));
    const pickOther = () => {
      if (select.picked()) {
        return;
      }
      if (item.multi) {
        how.toggled.clear();
        buttons.forEach((button) => press(button, false));
        recount();
      }
      other.setAttribute("aria-pressed", "true");
      select.set(true);
    };
    input.addEventListener("input", () => {
      drafts.set(item.id, input.value);
      if (select) {
        select.typed(mentionWire(input).trim());
        pickOther();
      }
    });
    if (select) {
      input.addEventListener("click", pickOther);
      buttons.forEach((button) => button.addEventListener("click", () => {
        if (item.multi && select.picked()) {
          other.setAttribute("aria-pressed", "false");
          select.set(false);
        }
      }));
    }
    other.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!select && input.value.trim()) {
        how.pick(mentionWire(input).trim(), true);
      }
    });
    const head = h("div", {class: "choice-head"}, h("span", {class: "pill choice-chip"}, item.multi ? "Multiple choice" : "Single choice"), h("span", {class: "choice-hint"}, item.multi ? "Tick every option that applies" : "Pick one option"));
    const list = h("div", {class: `options dialog${how.group ? ` ${how.group}` : ""}`, role: item.multi ? "group" : "radiogroup", "aria-label": "Options", "data-multi": item.multi ? "" : null}, head, item.pictures ? pictureStrip(item, "") : null, counter, rows, other, send);
    list.addEventListener("keydown", (event) => {
      const index = Number(event.key) - 1;
      if (event.target === input || event.target.tagName === "TEXTAREA" || event.altKey || event.ctrlKey || event.metaKey || !Number.isInteger(index) || index < 0 || index > buttons.length) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      index < buttons.length ? buttons[index].click() : input.focus();
    });
    show(item.options.find((option) => recommended.includes(option.label)) || item.options[0] || {});
    return pane ? h("div", {class: "choice"}, list, pane) : list;
  }
