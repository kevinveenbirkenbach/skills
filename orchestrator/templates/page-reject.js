  const rejectSources = [() => state.claims.map((claim) => claim.agent), () => HumanAgents.recipients(humanPeople())];
  const REJECT_SENDS = "One passkey signs the radio message, which goes out now.";

  /**
   * @param {Array<Object>} messages RejectSheet.request() messages to agents, all signed by one passkey assertion.
   * @returns {Promise<boolean>} whether each went out stored and signed: one POST per recipient, a broadcast through the
   * board, a message over the radio limit in the numbered parts /api/messages/parts answers; nothing is sent without
   * the passkey.
   */
  async function rejectSigned(messages) {
    const label = `${CLASSES[messages[0].class]} to ${messages.map((message) => (message.to === RejectSheet.EVERYONE ? "all" : message.to)).join(", ")}`;
    const parted = [];
    for (const message of messages) {
      const found = await sendJson("/api/messages/parts", message);
      if (!found.ok || !found.data) {
        toast(`${label}: not sent`, fail(found), false);
        return false;
      }
      parted.push(found.data.texts.map((text) => ({...message, text})));
    }
    const parts = parted.flat();
    const signed = await signedProof("/api/messages/sign", {messages: parts}, label, undefined, await messageItems(parts));
    if (!signed) {
      return false;
    }
    const results = [];
    for (const message of parts) {
      const all = message.to === RejectSheet.EVERYONE;
      results.push(await sendJson(all ? "/api/board/broadcast" : "/api/messages", all ? {text: message.text, class: message.class, voice: message.voice, proof: signed.proof} : {...message, proof: signed.proof}));
    }
    const failed = results.filter((result) => !result.ok || !result.data);
    toast(failed.length ? `${label}: ${failed.length} of ${parts.length} not sent` : `${label}: sent`, failed.flatMap((result) => fail(result)), !failed.length);
    load();
    return !failed.length;
  }

  /**
   * @param {Array<Object>} messages RejectSheet.request() messages.
   * @returns {Promise<boolean>} whether all went out: the agents' under one passkey (rejectSigned()), each person's
   * (HumanAgents.isPerson()) through radioSend(), which routes it over Matrix under its own signature.
   */
  async function rejectMessages(messages) {
    const people = messages.filter((message) => HumanAgents.isPerson(message.to));
    const agents = messages.filter((message) => !HumanAgents.isPerson(message.to));
    const sent = agents.length ? [await rejectSigned(agents)] : [];
    for (const message of people) {
      sent.push(await radioSend({to: message.to, text: message.text, upload: "", cls: message.class, voice: ""}));
    }
    return sent.every(Boolean);
  }

  /**
   * @param {string} group the radio group's name.
   * @param {Array<Array<string>>} entries [id, label, hint] per choice.
   * @param {string} first the id checked first.
   * @param {Function} paint runs on every change.
   * @returns {Object} {labels, inputs}: one deny-look label per entry and its radio.
   */
  function rejectRadios(group, entries, first, paint) {
    const inputs = entries.map(([id]) => {
      const input = h("input", {type: "radio", name: group, value: id, on: {change: paint}});
      input.checked = id === first;
      return input;
    });
    const labels = entries.map(([, label, hint], index) => h("label", {class: "deny-channel"}, inputs[index], h("span", {}, h("strong", {}, label), h("small", {}, hint))));
    return {labels, inputs};
  }

  /**
   * @param {Array<Array<string>>} entries [id, label, hint] per mode, in the order the tabs stand.
   * @param {string} first the id active first.
   * @param {Function} paint runs on every switch.
   * @returns {Object} {list, picked}: the quiet tab row, each tab's tooltip its hint and the active one marked by
   * aria-selected, which the stylesheet underlines; picked() gives the active id.
   */
  function rejectTabs(entries, first, paint) {
    let active = first;
    const tabs = entries.map(([id, label, hint]) => h("button", {type: "button", role: "tab", class: "reject-tab", "data-mode": id, "aria-selected": String(id === first), title: hint, on: {click: () => {
      active = id;
      tabs.forEach((tab, index) => tab.setAttribute("aria-selected", String(entries[index][0] === id)));
      paint();
    }}}, label));
    return {list: h("div", {class: "reject-tabs", role: "tablist", "aria-label": "Send as"}, tabs), picked: () => active};
  }

  /**
   * @param {Object} card the Match or GitHub card the sheet turns down.
   * @param {Object} how {title, subject, word, label, limit, field, confirm, prefill, note, bare, server, reject}: the
   * sheet title, [kind, text] for the grey line under it (absent for none), the confirm word, the field's name and
   * length limit, the field's and the confirm button's own class ("" for none), the text the field opens with,
   * the note on what the comment does and on the card without one, the hub's recent reasons the 🕘 list and the
   * suggestions join in, and reject(comment, mode), which acts on the card with the comment text or null for none and
   * gives false, or a Promise of false, when nothing went out, so the message stays unsent.
   * Opens the one reject sheet of Match and GitHub, its field focused: quiet tabs above the field when the card offers
   * more than one mode (📝 Note and 📨 Send for a command, Comment, Message and Both for a GitHub card, whose message
   * shows the channel and the recipients), one grey line under it on what the active mode does, and a confirm button
   * named after it; every other card only replies to its own agent, without tabs.
   */
  function rejectSheet(card, how) {
    const words = h("textarea", {class: `field match-feedback ${how.field}`.trim(), rows: 6, maxlength: how.limit, "aria-label": how.label, "data-skills": card.repo || "", "data-history": "comment"});
    words.value = how.prefill;
    const forget = sheetDraft(card.id, words);
    const hints = answerHintLine(words, how.server);
    const subject = how.subject ? RejectSheet.subject(revealed(how.subject[0]), revealed(how.subject[1])) : null;
    const ticked = RejectSheet.preselected(card, HUMAN);
    const roster = RejectSheet.roster(card, rejectSources, HUMAN);
    const boxes = roster.map(([value]) => {
      const box = h("input", {type: "checkbox", value, on: {change: paint}});
      box.checked = ticked.includes(value);
      return box;
    });
    const offered = RejectSheet.modes(card, settings.feedback);
    const modes = rejectTabs(RejectSheet.tabs(offered), offered[0][0], paint);
    const channels = rejectRadios(`reject-channel-${card.id}`, RejectSheet.CHANNELS.map(([id, hint]) => [id, CLASSES[id], hint]), "call", paint);
    const recipients = h("fieldset", {class: "deny-channels reject-recipients"}, h("legend", {}, "Recipients"),
      boxes.length ? boxes.map((box, index) => h("label", {class: "deny-channel"}, box, h("span", {}, h("strong", {}, revealed(roster[index][1]))))) : h("p", {class: "muted"}, "No agent known yet."));
    const message = h("div", {class: "reject-message"}, h("fieldset", {class: "deny-channels"}, h("legend", {}, "Channel"), channels.labels), recipients);
    const note = h("p", {class: "muted reject-note"});
    const why = h("p", {class: "muted reject-why", "aria-live": "polite"});
    const wording = h("span", {class: "reject-word"}, how.word);
    const confirm = h("button", {type: "button", class: `btn danger match-feedback-reject ${how.confirm}`.trim(), on: {click: send}}, icon("bi-x-lg"), wording);
    words.addEventListener("input", paint);

    function pick() {
      const checked = (inputs) => inputs.find((input) => input.checked).value;
      return {mode: modes.picked(), channel: checked(channels.inputs), recipients: boxes.filter((box) => box.checked).map((box) => box.value), text: mentionWire(words).trim(), title: card.title};
    }

    function paint() {
      const picked = pick();
      const word = RejectSheet.confirmWord(how.word, picked.mode);
      message.hidden = !RejectSheet.messaging(picked.mode);
      recipients.hidden = !RejectSheet.DIRECT.has(picked.channel);
      note.textContent = [RejectSheet.told(picked.mode, how.note, how.bare), RejectSheet.messaging(picked.mode) ? REJECT_SENDS : ""].filter(Boolean).join(" ");
      wording.textContent = word;
      confirm.setAttribute("aria-label", word);
      confirm.title = `${word}: as the grey line says`;
      why.textContent = RejectSheet.problem(picked);
      why.hidden = !why.textContent;
      confirm.disabled = Boolean(why.textContent);
    }

    function send() {
      const picked = pick();
      if (RejectSheet.problem(picked)) {
        paint();
        return;
      }
      const plan = RejectSheet.request(picked);
      closeSheet();
      answerKeep("comment", answerBeyond(how.prefill, picked.text));
      const done = Promise.resolve(how.reject(plan.comment, picked.mode)).then((sent) => sent !== false && (!plan.messages.length || rejectMessages(plan.messages)));
      done.then((sent) => sent && forget());
    }

    paint();
    const head = subject ? h("p", {class: "muted reject-subject", title: subject.whole}, subject.line) : null;
    openSheet(how.title, [head, offered.length > 1 ? modes.list : null, words, hints, note, message, why,
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", () => {
        forget();
        closeSheet();
      }), confirm)], false);
    words.focus();
  }
