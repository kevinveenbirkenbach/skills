  const CHANNELS = [...TO_ONE, ...TO_ALL].filter(([id]) => id !== "mayday");
  const CHANNEL_HINTS = {
    post: "Post arrives at the end of the turn.",
    call: "Call arrives at once, with a read receipt.",
    newsletter: "Newsletter arrives as post to all, at the end of their turn.",
    broadcast: "Broadcast reaches all at once.",
    "pan-pan": "PAN-PAN: urgent, to all, at once.",
    security: "Sécurité: safety notice to all stations, now.",
  };
  const MAYDAY_ASK = "Send a mayday to all? All agents pause writing steps until you cancel it.";
  const VOICE_POLL = 700;
  const PTT_HOLD_MS = 500;
  const PTT_TICK_MS = 100;
  const PTT_FACES = {
    idle: "PTT: a click sends the typed message, your passkey signs it; hold it to talk, releasing sends the voice message, sliding off or Esc drops it",
    held: "Recording: release to send it as a voice message; slide off or press Esc to drop it",
    busy: "PTT: the voice message is converted, transcribed and sent",
  };
  const SENT_LIMIT = 200;
  const composer = {live: null, sent: [], parts: new WeakMap(), walks: new WeakMap()};

  /**
   * @param {Object} a a sent message {text, channel, to, ts}.
   * @param {Object} b another one.
   * @returns {boolean} whether both hold the same text, channel and recipient.
   */
  const sentSame = (a, b) => a.text === b.text && a.channel === b.channel && a.to === b.to;

  /**
   * @param {Array<Object>} rows the sent messages, newest first.
   * @param {Object} entry the message just sent.
   * @returns {Array<Object>} entry first, then rows without the entry's text, channel and recipient, at most SENT_LIMIT.
   */
  function sentRecord(rows, entry) {
    return [entry, ...rows.filter((row) => !sentSame(row, entry))].slice(0, SENT_LIMIT);
  }

  /**
   * @param {*} raw what the browser kept, any shape.
   * @returns {Array<Object>} its well-formed rows {text, channel, to, ts}, newest first, deduplicated and bounded as
   * sentRecord() keeps them.
   */
  function sentValid(raw) {
    const rows = Array.isArray(raw) ? raw.filter((row) => row && typeof row.text === "string" && row.text.trim() && typeof row.channel === "string" && typeof row.to === "string" && row.to && Number.isFinite(row.ts)) : [];
    return rows.reduceRight((kept, row) => sentRecord(kept, {text: row.text, channel: row.channel, to: row.to, ts: row.ts}), []);
  }

  /**
   * @param {Array<Object>} rows the sent messages.
   * @param {string} query what the field holds while the list is open; case is ignored.
   * @param {function(Object): string} shown the text a row shows.
   * @returns {Array<Object>} the rows whose shown text, channel or recipient holds the query; all for a blank one.
   */
  function sentMatch(rows, query, shown) {
    const words = query.trim().toLowerCase();
    return words ? rows.filter((row) => [shown(row), row.text, CLASSES[row.channel] || row.channel, row.to].join("\n").toLowerCase().includes(words)) : rows;
  }

  /**
   * @param {Object} walk {at, shown}: the row the arrows recalled last, -1 for none, and the text it filled in.
   * @param {string} move back (↑, older) or next (↓, newer).
   * @param {string} value the field's text.
   * @param {Object} caret {start, end} of the field's selection.
   * @param {number} count how many sent messages there are.
   * @returns {number|null} the row to recall, -1 to empty the field, null to leave the key to the caret: with typed
   * text, a recalled text changed since, ↑ with the caret below the first line or ↓ above the last one.
   */
  function sentStep(walk, move, value, caret, count) {
    const browsing = walk.at >= 0 && value === walk.shown;
    if ((value !== "" && !browsing) || !count) {
      return null;
    }
    if (move === "back") {
      return value.slice(0, caret.start).includes("\n") ? null : Math.min(browsing ? walk.at + 1 : 0, count - 1);
    }
    return browsing && !value.slice(caret.end).includes("\n") ? walk.at - 1 : null;
  }

  function sentRead() {
    composer.sent = sentValid(stored(STORE.sent, composer.sent));
    return composer.sent;
  }

  /**
   * @param {Object} entry {text, channel, to, ts} of a message that went out; it stays for this page when the browser
   * keeps no storage.
   */
  function sentKeep(entry) {
    composer.sent = sentRecord(sentRead(), entry);
    keep(STORE.sent, composer.sent);
  }

  const sentShown = (row) => Mentions.named(row.text, mentionName);

  /**
   * @param {Object} message a message of the hub's ledger.
   * @returns {Object} it as a sent message {text, channel, to, ts}.
   */
  const sentOf = (message) => ({text: message.text, channel: message.class || "post", to: message.to, ts: message.created_ts});

  function composerText(field, value) {
    field.value = value;
    field.setSelectionRange(value.length, value.length);
    field.dispatchEvent(new Event("input", {bubbles: true}));
    slashClose();
  }

  /**
   * @param {Object} part {channel, recipient, text} of a composer.
   * @param {Object} entry {text, channel, to} of a message: it fills the field with the agents named as the page shows
   * them and restores its channel and recipient; nothing is sent.
   */
  function composerFill(part, entry) {
    if (CHANNELS.some(([id]) => id === entry.channel)) {
      part.channel.value = entry.channel;
      part.channel.dispatchEvent(new Event("change", {bubbles: true}));
    }
    if (entry.to !== "*") {
      if (![...part.recipient.options].some((option) => option.value === entry.to)) {
        part.recipient.append(h("option", {value: entry.to}, entry.to));
      }
      part.recipient.value = entry.to;
    }
    fieldFill(part.text, entry.text);
  }

  /**
   * @param {Object} part {channel, recipient, text} of a composer.
   * @param {Object} entry a sent message, as composerFill() takes it; its field gets the focus.
   */
  function composerRecall(part, entry) {
    composerFill(part, entry);
    composerText(part.text, part.text.value);
    composer.walks.set(part.text, {at: -1, shown: ""});
    part.text.focus();
  }

  /**
   * @param {KeyboardEvent} event a keydown in a field with a history: the radio composer's or a comment field's.
   * @param {HTMLTextAreaElement} field the field.
   * @param {Object} recall {scope, rows, fill}: the Shortcuts.TABLE scope whose history keys step through rows()
   * (sentStep), newest first, or open their list; fill(row) puts a row into the field. A key they leave alone keeps
   * its default.
   */
  function recallKeys(event, field, recall) {
    if (event.isComposing || slashOn(field)) {
      return;
    }
    const moves = Shortcuts.moves(recall.scope, "history");
    const chord = Shortcuts.chordOf(event);
    if (!Object.hasOwn(moves, chord)) {
      return;
    }
    if (moves[chord] === "search") {
      event.preventDefault();
      slashHistory(field);
      return;
    }
    const walk = composer.walks.get(field) || {at: -1, shown: ""};
    const rows = recall.rows();
    const at = sentStep(walk, moves[chord], field.value, {start: field.selectionStart, end: field.selectionEnd}, rows.length);
    if (at === null) {
      return;
    }
    event.preventDefault();
    if (at === walk.at) {
      return;
    }
    if (at < 0) {
      composerText(field, "");
    } else {
      recall.fill(rows[at]);
    }
    composer.walks.set(field, {at, shown: field.value});
  }

  /**
   * @param {HTMLElement} field the field the button opens the list of.
   * @param {string} cls the button's class.
   * @param {string} label its accessible name.
   * @param {string} hint its tooltip.
   * @returns {HTMLButtonElement} the 🕘 of a field's foot, which opens slashHistory() of the field.
   */
  function recallButton(field, cls, label, hint) {
    // Trip-wire: the 🕘 keeps the focus in the field on mousedown, else the field's blur closes the list its click opens.
    return h("button", {type: "button", class: cls, ...named(label, hint), on: {mousedown: (event) => event.preventDefault(), click: () => slashHistory(field)}}, icon("bi-clock-history"));
  }

  /**
   * @param {KeyboardEvent} event a keydown in the message field.
   * @param {Object} part {channel, recipient, text} of its composer: the composer keys recall its sent messages.
   */
  function composerKeys(event, part) {
    recallKeys(event, part.text, {scope: "composer", rows: sentRead, fill: (row) => composerRecall(part, row)});
  }

  /**
   * @param {string} text a footer cell's word.
   * @returns {Element} the word as the cell label a narrow composer hides visually, its button keeping the name.
   */
  function cellLabel(text) {
    return h("span", {class: "cell-label"}, text);
  }

  /**
   * @param {HTMLTextAreaElement} text the message field; without CSS field-sizing it takes its content's height, which
   * the stylesheet caps at six lines.
   */
  function grow(text) {
    if (CSS.supports("field-sizing", "content")) {
      return;
    }
    text.style.removeProperty("--composer-height");
    text.style.setProperty("--composer-height", `${text.scrollHeight}px`);
  }

  /**
   * @param {boolean} silence whether a mayday holds the radio silent.
   * @returns {Object} {pressed, label, hint}: the MAYDAY toggle's face: Cancel mayday while one is active.
   */
  function maydayFace(silence) {
    const [, cancel, , cancelHint] = actionOf("clear-mayday");
    return silence ? {pressed: true, label: cancel, hint: cancelHint} : {pressed: false, label: "MAYDAY", hint: "MAYDAY: send the message as mayday to all; all agents pause writing steps until you cancel it"};
  }

  function drawMayday(button) {
    const shown = maydayFace(Boolean(state.silence));
    button.setAttribute("aria-pressed", String(shown.pressed));
    button.title = shown.hint;
    button.replaceChildren(icon("bi-life-preserver"), cellLabel(shown.label));
  }

  /**
   * @param {Element} form the composer the question shows in, inside its frame above the footer.
   * @param {string} question what the operator confirms.
   * @param {string} yes the confirming button's label.
   * @returns {Promise<boolean>} true on yes, false on Cancel or Escape; nothing leaves the page before.
   */
  function inlineConfirm(form, question, yes) {
    form.querySelectorAll(".mayday-confirm").forEach((node) => vanish(node));
    return new Promise((resolve) => {
      const done = (answer) => {
        vanish(box);
        resolve(answer);
      };
      const accept = h("button", {type: "button", class: "btn small danger", on: {click: () => done(true)}}, yes);
      const box = h("div", {class: "mayday-confirm", role: "alertdialog", "aria-label": question}, h("p", {}, question), h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", on: {click: () => done(false)}}, "Cancel"), accept));
      box.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          done(false);
        }
      });
      form.querySelector(".mic-foot").before(box);
      accept.focus();
    });
  }

  async function radioSend(message) {
    if (HumanAgents.isPerson(message.to)) {
      return matrixSend(message.to, message.text);
    }
    if (ChannelWays.isChannel(message.to)) {
      return channelSend(message);
    }
    const label = `${CLASSES[message.cls] || message.cls} to ${message.to === "*" ? "all" : message.to}`;
    const fields = {to: message.to, text: message.text, upload: message.upload, class: message.cls, voice: message.voice};
    const parted = await sendJson("/api/messages/parts", fields);
    if (!parted.ok || !parted.data) {
      toast(`${label} failed`, fail(parted), false);
      return false;
    }
    const messages = parted.data.texts.map((text) => ({...fields, text}));
    const signed = await signedProof("/api/messages/sign", messages.length === 1 ? fields : {messages}, label, undefined, await messageItems(messages));
    if (!signed) {
      return false;
    }
    const {proof} = signed;
    const results = [];
    for (const part of messages) {
      results.push(message.to === "*"
        ? await sendJson("/api/board/broadcast", {text: part.text, class: part.class, voice: part.voice, proof})
        : await sendJson("/api/messages", {...part, proof}));
    }
    const failed = results.filter((result) => !result.ok || !result.data);
    if (failed.length) {
      toast(messages.length === 1 ? `${label} failed` : `${label}: ${failed.length} of ${messages.length} parts not sent`, failed.flatMap((result) => fail(result)), false);
      return false;
    }
    const ok = results.every((result) => result.data.ok);
    const parts = messages.length === 1 ? "" : ` in ${messages.length} parts`;
    toast(`${label}: ${ok ? "sent" : "stored, sending failed"}${parts}`, results.flatMap((result) => [...(result.data.id ? [`kvb-orchestrator msg ${result.data.id}`] : []), ...runLines(result.data)]), ok);
    await load();
    return true;
  }

  function attachVoice(parts, note) {
    parts.voice = note;
    parts.attach.checked = false;
    parts.replay.hidden = !note;
    const audio = note ? voiceReplay(note) : null;
    parts.replay.replaceChildren(...(note ? [icon("bi-soundwave"), h("span", {class: "muted voice-words"}, "Voice message"), audio, playToggle(audio), h("label", {class: "check"}, parts.attach, h("span", {}, "Attach", h("span", {class: "voice-words"}, " recording"))), iconBtn("bi-trash", "Remove recording", "btn small ghost", () => attachVoice(parts, ""))] : []));
  }

  function playToggle(audio) {
    const button = iconBtn("bi-play-fill", "Play voice message", "btn small ghost voice-play", () => (audio.paused ? audio.play().catch((error) => toast("Playback failed", [String(error)], false)) : audio.pause()));
    const show = () => {
      const label = audio.paused ? "Play voice message" : "Pause voice message";
      button.setAttribute("aria-label", label);
      button.title = label;
      button.querySelector("use").setAttribute("href", audio.paused ? "#bi-play-fill" : "#bi-pause-fill");
    };
    for (const kind of ["play", "pause", "ended"]) {
      audio.addEventListener(kind, show);
    }
    return button;
  }

  async function heardNote(note) {
    const until = Date.now() + (state.speech.seconds + 60) * 1000;
    while (Date.now() < until) {
      const response = await fetch(`/api/voice/${note}`, {cache: "no-store"});
      const data = response.ok ? await response.json() : {status: "failed", error: `${response.status} ${(await response.text()).trim()}`};
      if (data.status !== "pending") {
        return data;
      }
      await new Promise((resolve) => window.setTimeout(resolve, VOICE_POLL));
    }
    return {status: "failed", error: "no transcript in the expected time"};
  }

  /**
   * @param {Blob} blob the sound a PTT hold recorded.
   * @param {Object} parts the composer's controls: parts.ptt released sends the blob as one voice message with its
   * transcript through parts.deliver; any other value (a slide off, Esc) drops it unsent.
   */
  async function keepRecording(blob, parts) {
    const released = parts.ptt === "released";
    parts.ptt = "";
    if (!released) {
      parts.status.textContent = "Recording dropped: nothing was sent.";
      pttLook(parts, "idle");
      return;
    }
    parts.busy = true;
    pttLook(parts, "busy");
    try {
      const sound = context();
      if (!sound || !blob.size) {
        throw new Error("no recording");
      }
      parts.status.textContent = "Converting …";
      const wav = await wavOf(blob, sound, state.speech.seconds);
      const digest = await wavDigest(wav);
      const stored = await send("/api/voice", wav, "audio/wav");
      if (!stored.ok || !stored.data) {
        throw new Error(`${stored.status} ${stored.text}`.trim());
      }
      if (stored.data.sha256 !== digest) {
        throw new Error("the hub stored another recording than this page sent");
      }
      rememberRecording(stored.data.id, digest);
      parts.status.textContent = "Transcribing …";
      const heard = await heardNote(stored.data.id);
      if (heard.status === "failed") {
        toast("Transcript failed", [heard.error], false);
      }
      const words = heard.status === "failed" ? "" : String(heard.text || "").trim();
      if (words && (await parts.deliver(stored.data.id, words))) {
        parts.status.textContent = "";
        return;
      }
      keepNote(parts, stored.data.id, words);
    } catch (error) {
      parts.status.textContent = "";
      toast("Recording failed", [String(error.message || error)], false);
    } finally {
      parts.busy = false;
      pttLook(parts, "idle");
    }
  }

  /**
   * @param {Object} parts the composer's controls.
   * @param {string} note the stored voice message that went out unsent: no transcript, no recipient or no signature.
   * @param {string} words its transcript, "" for none; it joins the typed text so a click on PTT sends both.
   */
  function keepNote(parts, note, words) {
    attachVoice(parts, note);
    parts.attach.checked = true;
    if (words) {
      parts.text.value = [parts.text.value.trim(), words].filter(Boolean).join(" ");
      parts.text.dispatchEvent(new Event("input", {bubbles: true}));
    }
    parts.status.textContent = words ? "Not sent: check the text, a click on PTT sends it with the recording." : "No transcript: write the text, a click on PTT sends it with the recording.";
  }

  /**
   * @param {Object} parts the composer's controls.
   * @param {string} look idle, held (recording while PTT is held: red, with its timer and level meter) or busy
   * (converting, transcribing and sending).
   */
  function pttLook(parts, look) {
    const {submit} = parts;
    submit.dataset.ptt = look;
    submit.setAttribute("aria-busy", String(look === "busy"));
    const face = {title: PTT_FACES[look], children: look === "held" ? [icon("bi-record-circle"), parts.clock, parts.level] : [icon(look === "busy" ? "bi-hourglass-split" : "bi-broadcast-pin"), cellLabel("PTT")]};
    submit.title = face.title;
    submit.replaceChildren(...face.children);
  }

  /**
   * @param {MediaStream} media the microphone a PTT hold records.
   * @returns {Object} {read, stop}: read() gives the loudness 0 to 1 of the latest samples, stop() unhooks the meter;
   * without an audio context read() stays 0.
   */
  function pttMeter(media) {
    const sound = context();
    if (!sound || typeof sound.createMediaStreamSource !== "function") {
      return {read: () => 0, stop: () => null};
    }
    const analyser = sound.createAnalyser();
    analyser.fftSize = 512;
    const source = sound.createMediaStreamSource(media);
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    return {
      read: () => {
        analyser.getFloatTimeDomainData(samples);
        return Math.min(1, 4 * Math.sqrt(samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length));
      },
      stop: () => source.disconnect(),
    };
  }

  function pttTick(parts) {
    const seconds = Math.floor((Date.now() - parts.started) / 1000);
    const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    parts.clock.textContent = clock;
    parts.level.value = parts.meter.read();
    parts.status.textContent = `Recording ${clock} of at most ${state.speech.seconds} s: release sends, sliding off or Esc drops it`;
    if (seconds >= state.speech.seconds) {
      pttUp(parts);
    }
  }

  function stopRecording(parts) {
    if (parts && parts.recorder && parts.recorder.state === "recording") {
      parts.recorder.stop();
    }
  }

  /**
   * @param {Object} parts the composer that takes the microphone.
   * Stops the recording of the composer that held it and ends its press: no Escape listener stays armed for it and
   * its later pointerup and click do nothing; what it recorded so far is kept as before.
   */
  function freeMicrophone(parts) {
    const live = composer.live;
    if (!live || live === parts) {
      return;
    }
    if (live.press && ["pressing", "held"].includes(live.press.stage)) {
      window.clearTimeout(live.press.hold);
      window.removeEventListener("keydown", live.escape, true);
      live.press.stage = "released";
    }
    stopRecording(live);
  }

  async function startRecording(parts) {
    freeMicrophone(parts);
    let media = null;
    try {
      media = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}});
    } catch (error) {
      parts.ptt = "";
      pttLook(parts, "idle");
      toast("Microphone unavailable", [String(error.message || error)], false);
      return;
    }
    const recorder = new MediaRecorder(media);
    const chunks = [];
    const meter = pttMeter(media);
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size) {
        chunks.push(event.data);
      }
    });
    recorder.addEventListener("stop", () => {
      media.getTracks().forEach((track) => track.stop());
      meter.stop();
      window.clearInterval(parts.timer);
      parts.recorder = null;
      if (composer.live === parts) {
        composer.live = null;
      }
      keepRecording(new Blob(chunks, {type: recorder.mimeType}), parts);
    }, {once: true});
    freeMicrophone(parts);
    Object.assign(parts, {recorder, meter, started: Date.now()});
    composer.live = parts;
    recorder.start();
    if (parts.ptt !== "holding") {
      stopRecording(parts);
      return;
    }
    pttTick(parts);
    parts.timer = window.setInterval(() => pttTick(parts), PTT_TICK_MS);
  }

  /**
   * @param {Object} parts the composer's controls; parts.press is the running press of PTT, its stage pressing,
   * clicked (let go before PTT_HOLD_MS: the click that follows sends the text), held (recording), released or
   * cancelled (the click that follows is swallowed).
   */
  function pttDown(parts) {
    if (parts.submit.disabled || parts.recorder || parts.busy) {
      return;
    }
    parts.press = {stage: "pressing", hold: window.setTimeout(() => pttHold(parts), PTT_HOLD_MS)};
    window.addEventListener("keydown", parts.escape, true);
  }

  function pttHold(parts) {
    const {press} = parts;
    if (!press || press.stage !== "pressing") {
      return;
    }
    const gap = micGap();
    if (gap) {
      pttCancel(parts);
      toast("No voice message", [gap], false);
      return;
    }
    press.stage = "held";
    parts.ptt = "holding";
    parts.clock.textContent = "0:00";
    parts.level.value = 0;
    pttLook(parts, "held");
    startRecording(parts);
  }

  function pttUp(parts) {
    const {press} = parts;
    if (!press || !["pressing", "held"].includes(press.stage)) {
      return;
    }
    window.clearTimeout(press.hold);
    window.removeEventListener("keydown", parts.escape, true);
    if (press.stage === "pressing") {
      press.stage = "clicked";
      return;
    }
    press.stage = "released";
    parts.ptt = "released";
    stopRecording(parts);
  }

  function pttCancel(parts) {
    const {press} = parts;
    if (!press || !["pressing", "held"].includes(press.stage)) {
      return;
    }
    window.clearTimeout(press.hold);
    window.removeEventListener("keydown", parts.escape, true);
    const held = press.stage === "held";
    press.stage = "cancelled";
    if (held) {
      parts.ptt = "cancelled";
      stopRecording(parts);
      pttLook(parts, "idle");
    }
  }

  /**
   * @param {Object} parts the composer's controls: a press of parts.submit (PTT) shorter than PTT_HOLD_MS is a click
   * and sends the typed text, a longer one records until release; the pointer leaving PTT, a pointercancel or Esc drops
   * it. Space held on the focused PTT is a held pointer, Enter a click.
   */
  function holdToTalk(parts) {
    const {submit} = parts;
    parts.escape = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopImmediatePropagation();
        pttCancel(parts);
      }
    };
    submit.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) {
        return;
      }
      // Trip-wire: touch gives the button implicit pointer capture, which holds back pointerleave until the finger lifts, so sliding off would not cancel.
      if (submit.hasPointerCapture(event.pointerId)) {
        submit.releasePointerCapture(event.pointerId);
      }
      pttDown(parts);
    });
    submit.addEventListener("pointerup", () => pttUp(parts));
    submit.addEventListener("pointerleave", () => pttCancel(parts));
    submit.addEventListener("pointercancel", () => pttCancel(parts));
    submit.addEventListener("keydown", (event) => {
      if (event.key === " " && !event.repeat) {
        pttDown(parts);
      } else if (event.key === "Enter") {
        parts.press = null;
      }
    });
    submit.addEventListener("keyup", (event) => {
      if (event.key === " ") {
        pttUp(parts);
      }
    });
    submit.addEventListener("click", (event) => {
      const {press} = parts;
      parts.press = null;
      if (press && press.stage !== "clicked") {
        event.preventDefault();
      }
    });
  }

  function composerForm() {
    const channel = h("select", {class: "field", "aria-label": "Channel", "data-tip": "Channel: how the message goes out"}, CHANNELS.map(([id, label]) => h("option", {value: id}, label)));
    const recipient = h("select", {class: "field", "aria-label": "To", "data-tip": "To: the agent that gets the message"});
    const toField = h("label", {}, "To", recipient);
    const text = h("textarea", {"aria-label": "Message", placeholder: "Message to the agents …", maxlength: 20000, "data-skills": "", "data-history": "radio"});
    const replay = h("div", {class: "voice-note", hidden: true});
    const status = h("span", {class: "muted composer-status", "aria-live": "polite"});
    const submit = h("button", {type: "submit", class: "btn primary ptt", title: PTT_FACES.idle});
    const attach = h("input", {type: "checkbox", title: "Attach recording: the agents get the path of the sound file; otherwise only the checked text goes out"});
    const clock = h("span", {class: "ptt-clock"}, "0:00");
    const level = h("meter", {class: "ptt-level", min: 0, max: 1, value: 0, "aria-label": "Microphone level"});
    const parts = {submit, status, text, replay, attach, clock, level, voice: "", recorder: null, meter: null, timer: 0, started: 0, ptt: "", press: null, busy: false, escape: null, deliver: null};
    pttLook(parts, "idle");
    holdToTalk(parts);
    const mayday = h("button", {type: "button", class: "btn small danger mayday-toggle", "aria-pressed": "false"});
    drawMayday(mayday);
    const sync = () => {
      toField.hidden = !TO_ONE.some(([id]) => id === channel.value);
    };
    channel.addEventListener("change", sync);
    recipient.addEventListener("change", () => {
      status.textContent = recipientNote(recipient.value);
    });
    sync();
    const frame = micFrame(text, []);
    frame.prepend(h("div", {class: "composer-grid"}, h("label", {class: "composer-channel"}, "Channel", channel), toField));
    const foot = frame.querySelector(".mic-foot");
    foot.classList.add("composer-foot");
    foot.querySelector(":scope > .spacer").remove();
    foot.querySelector(":scope > button.mic").before(recallButton(text, "composer-recall", "Sent messages", `Sent messages: search what you sent from this browser; a pick fills the text, channel and recipient and sends nothing · ${Shortcuts.shown("composer-search")}`));
    composer.parts.set(text, {channel, recipient, text});
    text.addEventListener("keydown", (event) => composerKeys(event, composer.parts.get(text)));
    foot.append(h("div", {class: "ptt-split", role: "group", "aria-label": "Send"}, submit, testMenu(text, channel)), mayday);
    text.before(status);
    text.addEventListener("input", () => grow(text));
    const form = h("form", {class: "composer"}, frame, replay);
    const empty = () => {
      if (!text.value.trim()) {
        toast("Nothing to send", ["Write a text, or hold PTT to talk: releasing sends the voice message."], false);
      }
      return !text.value.trim();
    };
    const picked = () => {
      const direct = TO_ONE.some(([id]) => id === channel.value);
      return direct && !recipient.value ? null : {to: direct ? recipient.value : "*", cls: channel.value};
    };
    const transmit = async (to, cls, words, voice) => {
      submit.disabled = true;
      mayday.disabled = true;
      const sent = await radioSend({to, text: words, upload: "", cls, voice});
      if (sent && CHANNELS.some(([id]) => id === cls)) {
        sentKeep({text: words, channel: cls, to, ts: Date.now() / 1000});
      }
      submit.disabled = false;
      mayday.disabled = false;
      return sent;
    };
    parts.deliver = async (note, words) => {
      const target = picked();
      return Boolean(target) && transmit(target.to, target.cls, words, note);
    };
    const send = async (to, cls) => {
      const sent = text.value;
      if (await transmit(to, cls, mentionWire(text), attach.checked ? parts.voice : "")) {
        const more = text.value.slice(sent.length);
        const grown = /[\p{L}\p{N}]$/u.test(sent) && /^[\p{L}\p{N}]/u.test(more);
        if (text.value.startsWith(sent) && !grown) {
          text.value = more.trimStart();
          text.dispatchEvent(new Event("input", {bubbles: true}));
        }
        status.textContent = "";
        attachVoice(parts, "");
      }
    };
    mayday.addEventListener("click", async () => {
      if (state.silence) {
        if (await inlineConfirm(form, actionOf("clear-mayday")[2], maydayFace(true).label)) {
          await signedAct("clear-mayday", []);
        }
        return;
      }
      if (!empty() && (await inlineConfirm(form, MAYDAY_ASK, "Send mayday"))) {
        await send("*", "mayday");
      }
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const target = picked();
      if (empty() || !target) {
        return;
      }
      await send(target.to, target.cls);
    });
    attachVoice(parts, "");
    composerDraft({channel, recipient, text});
    return {form, recipient, text, channel, mayday};
  }

  /**
   * @param {Element} text the message field.
   * @param {Element} channel the class select.
   * @returns {Element} the ▾ of PTT: a menu whose item reads the message, or a sample line, aloud here only, so nothing leaves the browser.
   */
  function testMenu(text, channel) {
    const item = h("button", {type: "button", class: "menu-item", ...named("Test message", "Test message: hear it here as the radio reads it aloud; nothing is sent, nothing is signed"), on: {click: (event) => {
      event.currentTarget.closest("details").open = false;
      if (!state.speech.tts) {
        toast("No test message", [`The hub speaks no line: ${state.speech.tts_off}.`], false);
        return;
      }
      say({steps: [{kind: "speech", text: text.value.trim() || state.speech.sample}], voice: state.speech.operator, tone: "direct", cls: channel.value, who: HUMAN, sent: true, line: "test message"});
    }}}, icon("bi-play-fill"), "Test message");
    return h("details", {class: "menu ptt-menu"}, h("summary", {class: "btn primary ptt-more", ...named("More send options", "More: send a test message only you hear")}, caret()), h("div", {class: "menu-box end"}, item));
  }
