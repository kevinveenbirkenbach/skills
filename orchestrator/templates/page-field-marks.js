  const fieldMarks = {kept: new WeakMap(), sizes: null, waiting: false};
  const FIELD_MARK_END = String.fromCharCode(0x200b);

  /**
   * @returns {Object} what FieldMarks.marks() reads: the skills /api/skills served, null before its first answer; the
   * people, presence and night parts of the state; its tasks and queue jobs.
   */
  function fieldMarkWorld() {
    return {skills: slash.fetched ? slash.skills : null, people: people(), presence: state.presence || {}, parts: state.night_parts || {}, mode: state.night || "day", human: HUMAN, tasks: state.tasks || []};
  }

  function fieldMarkSizes() {
    if (!fieldMarks.sizes) {
      fieldMarks.sizes = new ResizeObserver((entries) => entries.forEach(({target}) => (fieldMarks.kept.has(target) ? [target] : [...target.querySelectorAll(":scope > .field-marked")]).forEach((field) => fieldMarkDraw(field))));
    }
    return fieldMarks.sizes;
  }

  function fieldMarkSkills() {
    if (slash.fetched || fieldMarks.waiting) {
      return;
    }
    slashLoad();
    if (slash.loading) {
      fieldMarks.waiting = true;
      slash.loading.then(() => {
        fieldMarks.waiting = false;
        fieldMarksAll();
      });
    }
  }

  /**
   * @param {HTMLElement} field a field fieldMarkBind() serves.
   * @returns {boolean} whether its mirror moved right before it, into the mic frame the field sits in now.
   */
  function fieldMarkPlace(field) {
    const kept = fieldMarks.kept.get(field);
    if (!kept || !micFramed(field) || kept.mirror.nextSibling === field) {
      return false;
    }
    field.parentElement.classList.add("marks-host");
    field.before(kept.mirror);
    fieldMarkSizes().observe(field.parentElement);
    return true;
  }

  /**
   * @param {HTMLElement} field a field the slash picker serves; a mic frame that took it in since its last draw gets its
   * mirror and a fresh draw.
   */
  function fieldMarkFollow(field) {
    if (fieldMarkPlace(field)) {
      fieldMarkDraw(field);
    }
  }

  /**
   * @param {string} text the field's value.
   * @param {Array} found FieldMarks.marks() of text.
   * @returns {Array<Node|string>} text as the mirror draws it: each token a mark span with its class and tooltip, a
   * closing zero-width space so a final line break keeps its line.
   */
  function fieldMarkParts(text, found) {
    const out = [];
    let at = 0;
    for (const token of found) {
      out.push(text.slice(at, token.start), h("span", {class: `field-mark ${token.cls}`, title: revealed(token.hint), "data-mention": token.kind, "data-id": token.id, "data-state": token.state}, text.slice(token.start, token.end)));
      at = token.end;
    }
    out.push(`${text.slice(at)}${FIELD_MARK_END}`);
    return out.filter((part) => part !== "");
  }

  function fieldMarkScroll(field) {
    const kept = fieldMarks.kept.get(field);
    if (kept) {
      kept.mirror.style.setProperty("--mark-sx", `${field.scrollLeft}px`);
      kept.mirror.style.setProperty("--mark-sy", `${field.scrollTop}px`);
    }
  }

  /**
   * @param {HTMLElement} field a field fieldMarkBind() serves.
   * @param {Object} kept its mirror: the mirror takes the field's padding box, padding, font and scroll offset, so every
   * mark lies under its token; a one-line field centres its line as an input does.
   */
  function fieldMarkFit(field, kept) {
    const look = window.getComputedStyle(field);
    const line = field.tagName !== "TEXTAREA";
    const height = field.clientHeight - parseFloat(look.paddingTop) - parseFloat(look.paddingBottom);
    const geometry = {
      left: `${field.offsetLeft + field.clientLeft}px`, top: `${field.offsetTop + field.clientTop}px`, width: `${field.clientWidth}px`, height: `${field.clientHeight}px`,
      radius: look.borderRadius, pad: `${look.paddingTop} ${look.paddingRight} ${look.paddingBottom} ${look.paddingLeft}`, family: look.fontFamily, size: look.fontSize,
      weight: look.fontWeight, spacing: look.letterSpacing, line: line ? `${Math.max(0, height)}px` : look.lineHeight,
    };
    for (const [name, value] of Object.entries(geometry)) {
      kept.mirror.style.setProperty(`--mark-${name}`, value);
    }
    fieldMarkScroll(field);
  }

  /**
   * @param {HTMLElement} field a field fieldMarkBind() serves; outside a mic frame its own background hides the mirror,
   * which then stays hidden.
   */
  function fieldMarkDraw(field) {
    const kept = fieldMarks.kept.get(field);
    if (!kept) {
      return;
    }
    fieldMarkPlace(field);
    const found = micFramed(field) && field.isConnected ? FieldMarks.marks(field.value, mentionPicksOf(field), fieldMarkWorld()) : [];
    kept.mirror.hidden = !found.length;
    if (found.length) {
      kept.text.replaceChildren(...fieldMarkParts(field.value, found));
      fieldMarkFit(field, kept);
    }
  }

  function fieldMarksAll() {
    document.querySelectorAll(SLASH_FIELDS).forEach((field) => fieldMarkDraw(field));
  }

  /**
   * @param {HTMLElement} field a field fieldMarkBind() serves.
   * @param {PointerEvent} event a pointer over it.
   * @returns {HTMLElement|null} the mark under the pointer: the field lies over its mirror, so the marks' own boxes
   * decide.
   */
  function fieldMarkAt(field, event) {
    const kept = fieldMarks.kept.get(field);
    if (!kept || kept.mirror.hidden) {
      return null;
    }
    const inside = (box) => event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    return [...kept.text.querySelectorAll(".field-mark")].find((mark) => [...mark.getClientRects()].some(inside)) || null;
  }

  function fieldMarkTitle(field, kept, mark) {
    if (mark) {
      field.title = mark.title;
    } else if (kept.title === null) {
      field.removeAttribute("title");
    } else {
      field.title = kept.title;
    }
  }

  /**
   * @param {HTMLElement} field a field fieldMarkBind() serves.
   * @param {PointerEvent} event a pointer moving over it: the field's tooltip becomes the hovered mark's; a pointer
   * resting on the mark of a known agent opens its agent menu as a mention in the stream does.
   */
  function fieldMarkHover(field, event) {
    const kept = fieldMarks.kept.get(field);
    const mark = fieldMarkAt(field, event);
    if (!kept || mark === kept.at) {
      return;
    }
    kept.at = mark;
    window.clearTimeout(mentionHover.timer);
    fieldMarkTitle(field, kept, mark);
    if (mark && mark.dataset.mention === "agent" && mark.dataset.state !== "unknown" && event.pointerType !== "touch") {
      mentionHover.timer = window.setTimeout(() => mentionOpen(mark), MENTION_HOVER_MS);
    }
  }

  function fieldMarkLeave(field) {
    const kept = fieldMarks.kept.get(field);
    if (kept && kept.at) {
      kept.at = null;
      window.clearTimeout(mentionHover.timer);
      fieldMarkTitle(field, kept, null);
    }
  }

  /**
   * @param {HTMLElement} field a field slashBind() serves: a mirror behind it marks its skills, agents and tasks by their
   * state, following typing, scrolling and resizing; the field itself stays, so voice input, attachments and undo work
   * as before.
   */
  function fieldMarkBind(field) {
    if (fieldMarks.kept.has(field)) {
      return;
    }
    const text = h("div", {class: "field-marks-text"});
    const mirror = h("div", {class: field.tagName === "TEXTAREA" ? "field-marks" : "field-marks field-marks-line", "aria-hidden": "true", hidden: true}, text);
    fieldMarks.kept.set(field, {mirror, text, title: field.getAttribute("title"), at: null});
    field.classList.add("field-marked");
    for (const kind of ["input", "focus"]) {
      field.addEventListener(kind, () => fieldMarkDraw(field));
    }
    for (const kind of ["scroll", "keyup", "select"]) {
      field.addEventListener(kind, () => fieldMarkScroll(field));
    }
    field.addEventListener("pointermove", (event) => fieldMarkHover(field, event));
    field.addEventListener("pointerleave", () => fieldMarkLeave(field));
    fieldMarkSizes().observe(field);
    fieldMarkSkills();
    fieldMarkDraw(field);
  }
