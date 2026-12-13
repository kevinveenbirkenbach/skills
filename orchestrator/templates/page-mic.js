  const MIC_HINT = "Voice input: tap to record, tap again to append the text to the end of the field; Escape cancels";
  const MIC_NODES = `${Voice.FIELDS}, button.mic`;
  const micButtons = new WeakMap();
  const micFields = new WeakMap();
  let micCount = 0;

  function micLive() {
    let live = document.getElementById("mic-live");
    if (!live) {
      live = h("div", {id: "mic-live", class: "mic-live", role: "status", "aria-live": "polite", hidden: true});
      document.body.append(live);
    }
    return live;
  }

  function micState(button) {
    const reason = micGap();
    button.disabled = Boolean(reason);
    button.title = reason || MIC_HINT;
  }

  /**
   * @param {HTMLButtonElement} button a recording control: a field's mic.
   * @param {string} look idle, recording or busy; busy is the spinning hourglass every recording control shows while its sound becomes text.
   * @param {string} idle the icon at rest.
   * @param {Node[]} label what follows the icon; [] for an icon-only control.
   */
  function recLook(button, look, idle, label) {
    button.dataset.rec = look;
    button.setAttribute("aria-pressed", String(look === "recording"));
    button.setAttribute("aria-busy", String(look === "busy"));
    button.replaceChildren(icon(look === "recording" ? "bi-stop-fill" : look === "busy" ? "bi-hourglass-split" : idle), ...label);
  }

  const micKey = (field) => field.getAttribute("aria-label") || "";

  function micLook(button, look) {
    const recording = look === "recording";
    recLook(button, look, "bi-mic", []);
    button.setAttribute("aria-label", recording ? "Stop voice input" : look === "busy" ? "Voice input: transcribing" : "Voice input");
    micLive().hidden = !recording;
    if (look === "busy") {
      button.disabled = true;
    } else {
      micState(button);
    }
  }

  /**
   * @param {HTMLInputElement|HTMLTextAreaElement} field the text field the transcript lands in.
   * @returns {HTMLButtonElement} the microphone button of the field, made once and kept.
   */
  function micButton(field) {
    const kept = micButtons.get(field);
    if (kept) {
      return kept;
    }
    if (!field.id) {
      micCount += 1;
      field.id = `mic-field-${micCount}`;
    }
    const button = h("button", {type: "button", class: "mic", "aria-controls": field.id}, icon("bi-mic"));
    micButtons.set(field, button);
    micFields.set(button, field);
    field.dataset.mic = "on";
    // Trip-wire: polled views (choice dialogs, cards) rebuild a field while it records; its rebuilt twin under the same aria-label takes over the recording, or the new mic stays dead and the text lands in a detached field.
    const twin = mic.field && mic.field !== field && !mic.field.isConnected && micKey(field) && micKey(mic.field) === micKey(field);
    if (twin) {
      Object.assign(mic, {field, button});
    }
    micLook(button, twin ? (mic.busy ? "busy" : "recording") : "idle");
    button.addEventListener("click", () => toggleMic(field, button));
    return button;
  }

  const micFramed = (field) => Boolean(field.parentElement && field.parentElement.classList.contains("mic-frame"));
  const EXPAND_ROWS = [4, 12];
  const EXPAND_LOOKS = {
    line: ["bi-arrows-angle-expand", "Expand", "Expand: write several lines; Enter adds a line, Ctrl+Enter sends"],
    area: ["bi-arrows-angle-contract", "Collapse", "Collapse: back to one line"],
    held: ["bi-arrows-angle-contract", "Collapse", "Collapse: only without line breaks, remove them first"],
  };
  const micExpanded = new Map();

  function expandLook(button, look) {
    const [name, label, hint] = EXPAND_LOOKS[look];
    button.replaceChildren(icon(name));
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-expanded", String(look !== "line"));
    button.setAttribute("aria-disabled", String(look === "held"));
    button.title = hint;
  }

  /**
   * @param {KeyboardEvent} event a keydown in a field where Enter adds a line.
   * @param {HTMLInputElement|HTMLTextAreaElement} field the field Ctrl+Enter sends: it submits the field's form, or
   * sends Enter to the field without one.
   * @param {boolean} [twin] whether the keydown came from the expanded textarea of the one-line field: then Ctrl+Enter
   * first sends the field alone an Enter and submits its form only when no Enter handler of the field took it
   * (preventDefault), so a field with its own send, such as the allow sheet's assistant message, sends that instead of
   * signing its form.
   */
  function lineKeys(event, field, twin) {
    if (event.key !== "Enter") {
      return;
    }
    event.stopPropagation();
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      const taken = (!field.form || twin) && !field.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: !field.form, cancelable: true}));
      if (!taken && field.form) {
        field.form.requestSubmit();
      }
    }
  }

  /**
   * @param {HTMLTextAreaElement} field a growing field (data-grow); data-grow="area" while its ⤢ holds it open.
   * Fits its rows to the lines its text takes as wrapped, within Grow.LINE rows, or EXPAND_ROWS while open.
   */
  function growFit(field) {
    const style = window.getComputedStyle(field);
    const top = field.scrollTop;
    field.style.height = "0";
    const inner = field.scrollHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
    field.style.height = "";
    field.rows = Grow.rows(Grow.lines(inner, parseFloat(style.lineHeight), field.value), field.dataset.grow === "area" ? EXPAND_ROWS : Grow.LINE);
    field.scrollTop = top;
  }

  /**
   * @param {HTMLTextAreaElement} field a growing field in its frame, inside a form.
   * Binds it: it grows with its text, then scrolls inside; Enter adds a line, Ctrl+Enter submits its form.
   */
  function growField(field) {
    ["input", "focus"].forEach((name) => field.addEventListener(name, () => growFit(field)));
    field.addEventListener("keydown", (event) => lineKeys(event, field));
    window.requestAnimationFrame(() => growFit(field));
  }

  /**
   * @param {HTMLTextAreaElement} field a growing field with data-expand.
   * @returns {Object} button, its expand toggle, which lets the field grow within EXPAND_ROWS instead of Grow.LINE and
   * back, line breaks kept either way, and restore(), which opens it again when a redraw rebuilt a field that was open.
   */
  function growToggle(field) {
    const button = h("button", {type: "button", class: "mic-expand"});
    const open = (wide) => {
      field.dataset.grow = wide ? "area" : "";
      if (wide) {
        micExpanded.set(micKey(field), {});
      } else {
        micExpanded.delete(micKey(field));
      }
      expandLook(button, wide ? "area" : "line");
      growFit(field);
    };
    expandLook(button, "line");
    button.addEventListener("click", () => {
      open(field.dataset.grow !== "area");
      field.focus();
    });
    const restore = () => {
      if (micExpanded.has(micKey(field))) {
        open(true);
      }
    };
    return {button, restore};
  }

  /**
   * @param {HTMLInputElement} field a one-line field with data-expand inside its frame.
   * @param {HTMLButtonElement} button its expand toggle.
   * @param {Object} kept the text (string), focused (boolean) and caret start and end (numbers) the textarea starts with.
   * @returns {HTMLTextAreaElement} the textarea after the now hidden field, 4 rows growing to 12; Enter adds a line,
   * Ctrl+Enter submits the field's form or sends Enter to the field.
   */
  function expandField(field, button, kept) {
    const key = micKey(field);
    const area = h("textarea", {class: "field", rows: EXPAND_ROWS[0], maxlength: field.maxLength > 0 ? field.maxLength : null, placeholder: field.placeholder || null, "aria-label": key, "data-no-history": "expanded twin of a one-line field, which keeps its kind and its recall"});
    area.value = kept.text;
    micExpanded.set(key, {...kept});
    const grow = () => {
      area.rows = Grow.rows(area.value.split("\n").length, EXPAND_ROWS);
      micExpanded.set(key, {...micExpanded.get(key), text: area.value});
      expandLook(button, area.value.includes("\n") ? "held" : "area");
    };
    // Exception: callers keep the input and read or set its value, and an input drops line breaks; an own accessor routes both to the textarea until collapseField() deletes it.
    Object.defineProperty(field, "value", {configurable: true, get: () => area.value, set: (text) => {
      area.value = text;
      grow();
    }});
    area.addEventListener("input", () => {
      grow();
      field.dispatchEvent(new Event("input", {bubbles: true}));
    });
    area.addEventListener("focus", () => micExpanded.set(key, {...micExpanded.get(key), focused: true}));
    area.addEventListener("blur", () => area.isConnected && micExpanded.set(key, {...micExpanded.get(key), focused: false}));
    area.addEventListener("keydown", (event) => lineKeys(event, field, true));
    field.hidden = true;
    field.after(area);
    field.parentElement.classList.add("expanded");
    grow();
    window.setTimeout(() => {
      if (area.isConnected && kept.focused) {
        area.focus();
        area.setSelectionRange(kept.start, kept.end);
      }
    }, 0);
    return area;
  }

  function collapseField(field, area) {
    const text = area.value;
    delete field.value;
    field.value = text;
    area.remove();
    field.hidden = false;
    field.parentElement.classList.remove("expanded");
    micExpanded.delete(micKey(field));
    field.focus();
  }

  /**
   * @param {HTMLInputElement} field a one-line field with data-expand.
   * @returns {Object} button, its expand toggle, and restore(), which expands it again
   * with the kept text when a redraw rebuilt a field that was expanded.
   */
  function expandToggle(field) {
    const button = h("button", {type: "button", class: "mic-expand"});
    expandLook(button, "line");
    let area = null;
    button.addEventListener("click", () => {
      if (!area) {
        const end = field.value.length;
        area = expandField(field, button, {text: field.value, focused: true, start: field.selectionStart ?? end, end: field.selectionEnd ?? end});
      } else if (!area.value.includes("\n")) {
        collapseField(field, area);
        area = null;
        expandLook(button, "line");
      }
    });
    const restore = () => {
      const kept = micExpanded.get(micKey(field));
      if (kept && !area) {
        area = expandField(field, button, kept);
      }
    };
    return {button, restore};
  }

  /**
   * @param {HTMLInputElement|HTMLTextAreaElement} field the text field; it moves into the frame.
   * @param {Node[]} extras for a textarea what belongs to it besides its mic, on the footer's left (a count); for a
   * one-line field the segments after the mic (its form's submit button); [] for none.
   * @returns {HTMLElement} one frame around field and mic, which takes pasted and dropped files: for a one-line field,
   * a growing textarea (data-grow) included, its
   * ⤢ (a free-text field, data-expand), its 🕘 (a field with a field kind, data-history), the mic and then the extras
   * as its last segments, for another textarea its
   * chip row of attachments and a footer row below it whose last child is the mic, the 📎 picker before it and, for a
   * field with a field kind, its 🕘 between them.
   */
  function micFrame(field, extras) {
    const button = micButton(field);
    attachWire(field);
    const grows = "grow" in field.dataset;
    if (field.tagName === "TEXTAREA" && !grows) {
      return h("div", {class: "mic-frame mic-area"}, field, attachRow(field), h("div", {class: "mic-foot"}, extras, h("span", {class: "spacer"}), attachPicker(field), answerRecall(field), button));
    }
    const toggle = "expand" in field.dataset ? (grows ? growToggle(field) : expandToggle(field)) : null;
    const frame = h("span", {class: "mic-frame mic-line"}, field, toggle && toggle.button, answerRecall(field), button, extras);
    if (grows) {
      growField(field);
    }
    if (toggle) {
      toggle.restore();
    }
    return frame;
  }

  /**
   * @param {HTMLInputElement|HTMLTextAreaElement} field a text field the sweep frames.
   * @returns {HTMLButtonElement[]} the submit button right after a one-line field, a growing textarea included, which joins its frame behind the mic; [] otherwise.
   */
  function micSend(field) {
    const next = field.nextElementSibling;
    return (field.tagName !== "TEXTAREA" || "grow" in field.dataset) && next && next.matches("button[type=submit]") ? [next] : [];
  }

  function micWrap(field) {
    const focused = document.activeElement === field;
    const [start, end] = [field.selectionStart, field.selectionEnd];
    const send = micSend(field);
    const [parent, next] = [field.parentNode, (send[0] || field).nextSibling];
    parent.insertBefore(micFrame(field, send), next);
    if (focused) {
      field.focus({preventScroll: true});
      field.setSelectionRange(start, end);
    }
  }

  function micSweep() {
    for (const field of document.querySelectorAll(Voice.FIELDS)) {
      if (!field.readOnly && !micFramed(field) && field.parentNode) {
        micWrap(field);
      }
    }
    for (const frame of document.querySelectorAll(".mic-frame")) {
      const button = frame.querySelector(":scope > button.mic, :scope > .mic-foot > button.mic");
      if (!button || micFields.get(button).parentElement !== frame) {
        frame.remove();
      }
    }
  }

  function micTouched(records) {
    return records.some((record) => [...record.addedNodes, ...record.removedNodes].some((node) => node instanceof Element && (node.matches(MIC_NODES) || Boolean(node.querySelector(MIC_NODES)))));
  }

  function micWatch() {
    micSweep();
    new MutationObserver((records) => micTouched(records) && micSweep()).observe(document.body, {childList: true, subtree: true});
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && mic.button && !mic.busy) {
        event.preventDefault();
        event.stopImmediatePropagation();
        stopMic(true);
      }
    }, true);
  }

  function stopMic(cancel) {
    mic.cancel = cancel;
    window.clearInterval(mic.timer);
    if (mic.recorder && mic.recorder.state === "recording") {
      mic.recorder.stop();
    }
  }

  function micTick() {
    const seconds = Math.floor((Date.now() - mic.started) / 1000);
    micLive().textContent = `Recording ${seconds} s of at most ${state.speech.input} s: tap the microphone again to append the text, Escape cancels`;
    if (seconds >= state.speech.input) {
      stopMic(false);
    }
  }

  function micDone() {
    Object.assign(mic, {recorder: null, button: null, field: null, busy: false, cancel: false});
  }

  async function toggleMic(field, button) {
    if (mic.button) {
      if (!mic.button.isConnected) {
        Object.assign(mic, {field, button});
        micLook(button, mic.busy ? "busy" : "recording");
      }
      if (mic.button === button && mic.recorder) {
        stopMic(false);
      }
      return;
    }
    Object.assign(mic, {button, field, cancel: false});
    let media = null;
    try {
      media = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}});
    } catch (error) {
      micDone();
      toast("Microphone not available", [String(error.message || error)], false);
      return;
    }
    if (mic.cancel) {
      media.getTracks().forEach((track) => track.stop());
      micDone();
      return;
    }
    const recorder = new MediaRecorder(media);
    const chunks = [];
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size) {
        chunks.push(event.data);
      }
    });
    recorder.addEventListener("stop", () => {
      media.getTracks().forEach((track) => track.stop());
      window.clearInterval(mic.timer);
      mic.recorder = null;
      if (mic.cancel) {
        micLook(mic.button, "idle");
        micDone();
        return;
      }
      micTranscribe(new Blob(chunks, {type: recorder.mimeType}));
    }, {once: true});
    Object.assign(mic, {recorder, started: Date.now()});
    recorder.start();
    micLook(button, "recording");
    micTick();
    mic.timer = window.setInterval(micTick, 250);
  }

  /**
   * @param {HTMLInputElement|HTMLTextAreaElement} field the field the transcript lands in; a one-line field its ⤢ holds
   * open counts as multi-line, and its visible textarea takes focus and the caret.
   * @param {string} text the transcript, appended to the field's text whatever its cursor or selection; the caret ends
   * after it.
   */
  function micInsert(field, text) {
    const open = Boolean(field.parentElement && field.parentElement.classList.contains("expanded"));
    const twin = open && field.nextElementSibling && field.nextElementSibling.tagName === "TEXTAREA" ? field.nextElementSibling : null;
    field.value = Voice.appended(field.value, text, field.tagName === "TEXTAREA" || open);
    const end = field.value.length;
    const seen = twin || field;
    seen.focus();
    seen.setSelectionRange(end, end);
    field.dispatchEvent(new Event("input", {bubbles: true}));
  }

  /**
   * @param {Blob} blob the recorded sound; its text lands in mic.field, which a rebuilt twin may have replaced meanwhile.
   */
  async function micTranscribe(blob) {
    const sound = context();
    if (!sound || !blob.size) {
      micLook(mic.button, "idle");
      micDone();
      return;
    }
    mic.busy = true;
    micLook(mic.button, "busy");
    try {
      const result = await send("/api/stt", await wavOf(blob, sound, state.speech.input), "audio/wav");
      if (!result.ok || !result.data) {
        throw new Error(`${result.status} ${result.text}`.trim());
      }
      micInsert(mic.field, result.data.text || "");
    } catch (error) {
      toast("Voice input failed", [String(error.message || error)], false);
    } finally {
      const button = mic.button;
      micDone();
      micLook(button, "idle");
    }
  }
