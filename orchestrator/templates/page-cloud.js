  const ANSWER_LIMIT = 200;
  const ANSWER_CLOUD = 30;
  const ANSWER_HALF_LIFE = 14 * 86400;
  const ANSWER_STEPS = 4;
  const ANSWER_CUT = 60;
  const ANSWER_CARRIED = 5;
  const ANSWER_FORGOTTEN = 200;
  const ANSWER_HINTS = 3;
  const HISTORY_COMMENT = "comment";
  const HISTORY_OWN = "radio";
  const HISTORY_ROOMY = 3;
  const HISTORY_FIELDS = 'textarea[data-history], input[data-history]:is(:not([type]), [type="text"], [type="search"], [type="url"], [type="email"], [type="tel"])';
  const answerBook = {kept: new Map(), bound: new WeakSet(), fields: new WeakMap(), clouded: new WeakSet(), servers: new WeakMap()};

  /**
   * @param {HTMLElement} field a text field.
   * @returns {string} its field kind (data-history): the store its history and cloud share, "" for none.
   */
  const historyKind = (field) => field.getAttribute("data-history") || "";

  /**
   * @param {string} kind a field kind.
   * @returns {string} the browser storage key of its answers: the comment kind keeps the key of req 132.
   */
  const answerKey = (kind) => (kind === HISTORY_COMMENT ? STORE.answers : `${STORE.answers}.${kind}`);

  /**
   * @param {Object} row a stored answer {text, count, last}, last in epoch seconds.
   * @param {number} now the epoch seconds to weigh it at.
   * @returns {number} its use count halved every ANSWER_HALF_LIFE seconds since its last use.
   */
  const answerWeight = (row, now) => row.count * 0.5 ** (Math.max(0, now - row.last) / ANSWER_HALF_LIFE);

  /**
   * @param {number} now the epoch seconds to weigh at.
   * @returns {function(Object, Object): number} a sort order heaviest first, the later use first on a tie.
   */
  const answerHeavier = (now) => (a, b) => answerWeight(b, now) - answerWeight(a, now) || b.last - a.last;

  /**
   * @param {Array<Object>} rows the answers, one per text.
   * @param {number} now the epoch seconds to weigh at.
   * @param {Object|null} fresh the answer just used, which stays whatever it weighs; null for none.
   * @returns {Array<Object>} at most ANSWER_LIMIT of them, the lightest dropped first, the latest use first.
   */
  function answerTrim(rows, now, fresh) {
    const rest = rows.filter((row) => row !== fresh).sort(answerHeavier(now)).slice(0, fresh ? ANSWER_LIMIT - 1 : ANSWER_LIMIT);
    return [...(fresh ? [fresh] : []), ...rest].sort((a, b) => b.last - a.last);
  }

  /**
   * @param {Array<Object>} rows the stored answers.
   * @param {string} text the answer just sent or saved.
   * @param {number} now its epoch seconds.
   * @returns {Array<Object>} the answers with its count raised by one, or it added with a count of one, bounded by answerTrim().
   */
  function answerRecord(rows, text, now) {
    const old = rows.find((row) => row.text === text);
    const fresh = {text, count: old ? old.count + 1 : 1, last: now};
    return answerTrim([fresh, ...rows.filter((row) => row.text !== text)], now, fresh);
  }

  /**
   * @param {*} raw what the browser kept, any shape.
   * @param {number} now the epoch seconds to weigh at.
   * @returns {Array<Object>} its well-formed answers {text, count, last}, one per text with the counts added, bounded by answerTrim().
   */
  function answerValid(raw, now) {
    const merged = new Map();
    (Array.isArray(raw) ? raw : []).filter((row) => row && typeof row.text === "string" && row.text.trim() && Number.isFinite(row.count) && row.count >= 1 && Number.isFinite(row.last)).forEach((row) => {
      const seen = merged.get(row.text);
      merged.set(row.text, {text: row.text, count: Math.floor(row.count) + (seen ? seen.count : 0), last: Math.max(row.last, seen ? seen.last : row.last)});
    });
    return answerTrim([...merged.values()], now, null);
  }

  /**
   * @param {*} legacy the last comments the browser kept before the answer store, newest first, any shape.
   * @param {number} now the epoch seconds of the carry-over.
   * @returns {Array<Object>} its first ANSWER_CARRIED distinct texts as answers with a count of one, in their order.
   */
  function answerCarry(legacy, now) {
    const texts = [...new Set((Array.isArray(legacy) ? legacy : []).filter((text) => typeof text === "string" && text.trim()))].slice(0, ANSWER_CARRIED);
    return texts.map((text, index) => ({text, count: 1, last: now - index}));
  }

  /**
   * @param {string} kind the field kind whose answers to read.
   * @returns {Array<Object>} this browser's answers of that kind, the latest use first; before the first comment is
   * kept, the comments of STORE.comments carried over into the comment kind; without storage the answers of this page.
   */
  function answerRead(kind) {
    const now = Date.now() / 1000;
    const raw = stored(answerKey(kind), null);
    const rows = answerBook.kept.get(kind) || [];
    if (raw !== null) {
      answerBook.kept.set(kind, answerValid(raw, now));
    } else if (!rows.length) {
      answerBook.kept.set(kind, kind === HISTORY_COMMENT ? answerCarry(stored(STORE.comments, []), now) : []);
    }
    return answerBook.kept.get(kind);
  }

  /**
   * @param {string} kind the field kind the answer belongs to.
   * @param {string} text an answer that went out or was saved, mentions in their wire form; a blank one is not kept.
   */
  function answerKeep(kind, text) {
    if (!text.trim()) {
      return;
    }
    answerBook.kept.set(kind, answerRecord(answerRead(kind), text, Date.now() / 1000));
    keep(answerKey(kind), answerBook.kept.get(kind));
  }

  /**
   * @returns {Array<string>} the texts this browser forgot, the latest first, at most ANSWER_FORGOTTEN; [] for any other shape.
   */
  function answerForgotten() {
    const raw = stored(STORE.forgotten, []);
    return [...new Set((Array.isArray(raw) ? raw : []).filter((text) => typeof text === "string" && text.trim()))].slice(0, ANSWER_FORGOTTEN);
  }

  /**
   * @param {string} kind the field kind of the cloud the answer was forgotten in.
   * @param {string} text a stored answer or a server reason: it leaves the store of its kind and joins the forgotten
   * texts, so every open cloud and history list loses it and the next poll's server reasons do not bring it back.
   */
  function answerForget(kind, text) {
    answerBook.kept.set(kind, answerRead(kind).filter((row) => row.text !== text));
    keep(answerKey(kind), answerBook.kept.get(kind));
    keep(STORE.forgotten, [text, ...answerForgotten().filter((seen) => seen !== text)].slice(0, ANSWER_FORGOTTEN));
    document.querySelectorAll(".answer-cloud").forEach((box) => answerBook.fields.has(box) && answerPaint(box, answerBook.fields.get(box).field, answerBook.fields.get(box).server));
  }

  /**
   * @param {Array<Object>} rows this browser's answers {text, count, last}.
   * @param {*} server the hub's recent reasons {text, t}, t in epoch seconds, any shape; they come from every browser.
   * @param {Array<string>} forgotten the texts this browser forgot, which no server reason brings back.
   * @returns {Array<Object>} rows, then each well-formed server reason whose text none of them holds and this browser did
   * not forget as {text, count: 1, last: t}; the store is not written, a server reason enters it once it is used.
   */
  function answerJoined(rows, server, forgotten) {
    const known = new Set([...rows.map((row) => row.text), ...forgotten]);
    const joined = new Map();
    (Array.isArray(server) ? server : []).filter((reason) => reason && typeof reason.text === "string" && reason.text.trim() && Number.isFinite(reason.t) && !known.has(reason.text)).forEach((reason) => {
      joined.set(reason.text, {text: reason.text, count: 1, last: Math.max(reason.t, joined.has(reason.text) ? joined.get(reason.text).last : reason.t)});
    });
    return [...rows, ...joined.values()];
  }

  /**
   * @param {string} prefill what the field opened with, the card's line comments; "" for none.
   * @param {string} sent what went out.
   * @returns {string} the lines of sent the prefill does not hold, each prefill line matched once; "" when the
   * operator added nothing.
   */
  function answerBeyond(prefill, sent) {
    const left = prefill.split("\n").map((line) => line.trim()).filter(Boolean);
    return sent.split("\n").filter((line) => {
      const at = left.indexOf(line.trim());
      if (at >= 0) {
        left.splice(at, 1);
      }
      return at < 0;
    }).join("\n").trim();
  }

  /**
   * @param {Array<Object>} rows the answers.
   * @param {number} now the epoch seconds to weigh at.
   * @returns {Array<Object>} {row, step} of the ANSWER_CLOUD heaviest, heaviest first; step 1 to ANSWER_STEPS grows
   * linearly with the weight from the lightest shown to the heaviest, 1 for all when they weigh the same.
   */
  function answerHeaviest(rows, now) {
    const top = [...rows].sort(answerHeavier(now)).slice(0, ANSWER_CLOUD);
    const weights = top.map((row) => answerWeight(row, now));
    const [high, low] = [Math.max(...weights), Math.min(...weights)];
    return top.map((row, index) => ({row, step: high > low ? 1 + Math.round(((ANSWER_STEPS - 1) * (weights[index] - low)) / (high - low)) : 1}));
  }

  /**
   * @param {string} text an answer as shown.
   * @returns {string} it cut to ANSWER_CUT characters, the last one an ellipsis, when it is longer.
   */
  const answerShort = (text) => (text.length > ANSWER_CUT ? `${text.slice(0, ANSWER_CUT - 1)}…` : text);

  /**
   * @param {Array<Object>} rows the answers.
   * @param {string} query what the field holds while the list is open; case is ignored.
   * @returns {Array<Object>} the rows whose text holds the query; all for a blank one.
   */
  function answerMatch(rows, query) {
    const words = query.trim().toLowerCase();
    return words ? rows.filter((row) => `${sentShown(row)}\n${row.text}`.toLowerCase().includes(words)) : rows;
  }

  /**
   * @param {HTMLTextAreaElement} field a comment field.
   * @param {string} text an answer, mentions in their wire form; it shows with the agents named and stays editable.
   * @param {boolean} append true adds it on a new line after the field's text, false or an empty field takes it alone.
   */
  function answerPut(field, text, append) {
    Mentions.picksOf(text, mentionName).forEach((pick) => mentionKeep(field, pick.shown, pick.wire));
    const shown = sentShown({text});
    composerText(field, append && field.value.trim() ? `${field.value.replace(/\s+$/, "")}\n${shown}` : shown);
    field.focus();
  }

  function answerFill(field, row) {
    answerPut(field, row.text, false);
    composer.walks.set(field, {at: -1, shown: ""});
  }

  /**
   * @param {KeyboardEvent} event a keydown in a field with a history.
   * @param {HTMLElement} field the field: the comment keys of Shortcuts.TABLE step through the answers of its kind or
   * open their list.
   */
  function answerKeys(event, field) {
    recallKeys(event, field, {scope: "comment", rows: () => answerRows(field), fill: (row) => answerFill(field, row)});
  }

  /**
   * @param {HTMLElement} field a field with a field kind.
   * @returns {Array<Object>} the answers of its kind in this browser, then the server reasons answerHintLine() lent the
   * field as answerJoined() joins them; the 🕘 list, the history keys and the suggestions read these.
   */
  function answerRows(field) {
    return answerJoined(answerRead(historyKind(field)), answerBook.servers.get(field) || [], answerForgotten());
  }

  /**
   * @param {Array<Object>} rows the answers.
   * @param {string} typed the field's text.
   * @param {number} now the epoch seconds to weigh at.
   * @returns {Array<Object>} at most ANSWER_HINTS of them, heaviest first, whose text holds the field's last line and is
   * not that line already; none while the last line is blank.
   */
  function answerHints(rows, typed, now) {
    const line = typed.split("\n").pop().trim();
    return line ? answerMatch(rows, line).filter((row) => sentShown(row).trim() !== line).sort(answerHeavier(now)).slice(0, ANSWER_HINTS) : [];
  }

  /**
   * @param {HTMLTextAreaElement} field a comment field.
   * @param {string} text an answer, mentions in their wire form: it takes the place of the field's last line, the lines
   * above stay; nothing is sent.
   */
  function answerSwap(field, text) {
    const cut = field.value.lastIndexOf("\n");
    field.value = cut < 0 ? "" : field.value.slice(0, cut);
    answerPut(field, text, true);
  }

  /**
   * @param {HTMLTextAreaElement} field the field the line serves; its field kind picks the store, and it gets no cloud.
   * @param {Array<Object>} server the hub's recent reasons, joined in by answerRows() for this field.
   * @returns {HTMLElement} one quiet line under the field: while typing, answerHints() as small buttons whose click puts
   * that answer in place of the last line; hidden while none matches. The field's 🕘 lists them all.
   */
  function answerHintLine(field, server) {
    answerBook.servers.set(field, server);
    answerBook.clouded.add(field);
    const line = h("p", {class: "muted answer-hints", role: "group", "aria-label": "Matching earlier answers", hidden: true});
    field.addEventListener("input", () => {
      const rows = answerHints(answerRows(field), field.value, Date.now() / 1000);
      line.hidden = !rows.length;
      line.replaceChildren(...rows.map((row) => h("button", {type: "button", class: "answer-hint", "data-answer": row.text, title: sentShown(row),
        on: {mousedown: (event) => event.preventDefault(), click: () => answerSwap(field, row.text)}}, answerShort(sentShown(row)))));
    });
    return line;
  }

  /**
   * @param {HTMLElement} field a text field.
   * @returns {boolean} whether it is at least HISTORY_ROOMY lines high (its rows), room for the cloud.
   */
  const historyRoomy = (field) => field.tagName === "TEXTAREA" && Number(field.getAttribute("rows")) >= HISTORY_ROOMY;

  /**
   * @param {HTMLElement} field a field with a field kind (data-history); the radio composer's kind keeps its own sent
   * messages (req 131) and is left alone.
   * Binds once: the history keys; for a kind other than the comment kind, whose sheets keep what they send, the text
   * a change leaves; for a roomy field without a cloud or a suggestion line (answerHintLine()) yet, the cloud of its
   * kind right before its frame.
   */
  function historyBind(field) {
    const kind = historyKind(field);
    if (!kind || kind === HISTORY_OWN || answerBook.bound.has(field)) {
      return;
    }
    answerBook.bound.add(field);
    field.addEventListener("keydown", (event) => answerKeys(event, field));
    slashListBind(field);
    if (kind !== HISTORY_COMMENT) {
      field.addEventListener("change", () => answerKeep(kind, mentionWire(field).trim()));
    }
    if (historyRoomy(field) && !answerBook.clouded.has(field) && field.parentNode) {
      (field.closest(".mic-frame") || field).before(answerCloud(field, []));
    }
  }

  function historyWatch() {
    const sweep = () => document.querySelectorAll(HISTORY_FIELDS).forEach(historyBind);
    sweep();
    new MutationObserver(sweep).observe(document.body, {childList: true, subtree: true});
  }

  /**
   * @param {HTMLElement} field a text field micFrame() frames.
   * @returns {HTMLButtonElement|null} the 🕘 of a field with a field kind (data-history), whose keys historyBind() binds;
   * null for a field without one or of the radio composer, which brings its own.
   */
  function answerRecall(field) {
    const kind = historyKind(field);
    if (!kind || kind === HISTORY_OWN) {
      return null;
    }
    historyBind(field);
    return recallButton(field, "answer-recall", "Earlier answers", `Earlier answers: search what you sent or saved in a field of this kind in this browser; a pick fills the field and sends nothing · ${Shortcuts.shown("comment-search")}`);
  }

  function answerPaint(box, field, server) {
    const kind = historyKind(field);
    const shown = answerHeaviest(answerJoined(answerRead(kind), server, answerForgotten()), Date.now() / 1000);
    box.hidden = !shown.length;
    box.replaceChildren(...shown.map(({row, step}) => {
      const text = sentShown(row);
      return h("button", {type: "button", class: "chip answer-chip", "data-step": step, "data-answer": row.text, "data-answer-kind": kind, title: text, on: {click: () => answerPut(field, row.text, true)}}, answerShort(text));
    }));
  }

  /**
   * @param {HTMLTextAreaElement} field the field the chips fill; its field kind picks the store.
   * @param {Array<Object>} server the hub's recent reasons joined in by answerJoined(); [] for this browser's alone.
   * @returns {HTMLElement} the cloud of the ANSWER_CLOUD heaviest answers in ANSWER_STEPS font sizes: a click fills an
   * empty field or adds a new line, nothing is sent; right-click offers Forget; hidden while there is none.
   */
  function answerCloud(field, server) {
    const box = h("div", {class: "chips answer-cloud", role: "group", "aria-label": "Earlier answers"});
    answerBook.fields.set(box, {field, server});
    answerBook.clouded.add(field);
    answerPaint(box, field, server);
    return box;
  }
