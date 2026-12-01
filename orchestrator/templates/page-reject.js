  const rejectSources = [() => state.claims.map((claim) => claim.agent), () => HumanAgents.recipients(humanPeople())];
  const REJECT_SENDS = "One passkey signs the radio message, which goes out now.";

  /**
   * @param {Array<Object>} messages RejectSheet.request() messages to agents, all signed by one passkey assertion.
   * @returns {Promise<boolean>} whether each went out stored and signed: one POST per recipient, a broadcast through the
   * board; nothing is sent without the passkey.
   */
  async function rejectSigned(messages) {
    const label = `${CLASSES[messages[0].class]} to ${messages.map((message) => (message.to === RejectSheet.EVERYONE ? "all" : message.to)).join(", ")}`;
    const signed = await signedProof("/api/messages/sign", {messages}, label);
    if (!signed) {
      return false;
    }
    const results = [];
    for (const message of messages) {
      const all = message.to === RejectSheet.EVERYONE;
      results.push(await sendJson(all ? "/api/board/broadcast" : "/api/messages", all ? {text: message.text, class: message.class, voice: message.voice, proof: signed.proof} : {...message, proof: signed.proof}));
    }
    const failed = results.filter((result) => !result.ok || !result.data);
    toast(failed.length ? `${label}: ${failed.length} of ${messages.length} not sent` : `${label}: sent`, failed.flatMap((result) => fail(result)), !failed.length);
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
   * @param {Object} card the Match or GitHub card the sheet turns down.
   * @param {Object} how {title, word, label, limit, field, confirm, prefill, note, bare, server, reject}: the sheet title,
   * the confirm word, the field's name and length limit, the field's and the confirm button's own class ("" for none),
   * the text the field opens with,
   * the note on what the comment does and on the card without one, the hub's recent reasons the cloud joins in, and
   * reject(comment), which acts on the card with the comment text or null for none and gives false, or a Promise of
   * false, when nothing went out, so the message stays unsent.
   * Opens the one reject sheet of Match and GitHub: Comment, Message or Both; a message shows the channel and the
   * recipients, the card's agent ticked first.
   */
  function rejectSheet(card, how) {
    const words = h("textarea", {class: `field match-feedback ${how.field}`.trim(), rows: 6, maxlength: how.limit, "aria-label": how.label, "data-skills": card.repo || "", "data-history": "comment"});
    words.value = how.prefill;
    const ticked = RejectSheet.preselected(card, HUMAN);
    const roster = RejectSheet.roster(card, rejectSources, HUMAN);
    const boxes = roster.map(([value]) => {
      const box = h("input", {type: "checkbox", value, on: {change: paint}});
      box.checked = ticked.includes(value);
      return box;
    });
    const modes = rejectRadios(`reject-mode-${card.id}`, RejectSheet.MODES, "comment", paint);
    const channels = rejectRadios(`reject-channel-${card.id}`, RejectSheet.CHANNELS.map(([id, hint]) => [id, CLASSES[id], hint]), "call", paint);
    const recipients = h("fieldset", {class: "deny-channels reject-recipients"}, h("legend", {}, "Recipients"),
      boxes.length ? boxes.map((box, index) => h("label", {class: "deny-channel"}, box, h("span", {}, h("strong", {}, revealed(roster[index][1]))))) : h("p", {class: "muted"}, "No agent known yet."));
    const message = h("div", {class: "reject-message"}, h("fieldset", {class: "deny-channels"}, h("legend", {}, "Channel"), channels.labels), recipients);
    const note = h("p", {class: "muted"});
    const why = h("p", {class: "muted reject-why", "aria-live": "polite"});
    const confirm = h("button", {type: "button", class: `btn danger match-feedback-reject ${how.confirm}`.trim(), ...named(how.word, `${how.word}: as the toggle says`), on: {click: send}}, icon("bi-x-lg"), how.word);
    words.addEventListener("input", paint);

    function pick() {
      const checked = (inputs) => inputs.find((input) => input.checked).value;
      return {mode: checked(modes.inputs), channel: checked(channels.inputs), recipients: boxes.filter((box) => box.checked).map((box) => box.value), text: mentionWire(words).trim(), title: card.title};
    }

    function paint() {
      const picked = pick();
      message.hidden = !RejectSheet.messaging(picked.mode);
      recipients.hidden = !RejectSheet.DIRECT.has(picked.channel);
      note.textContent = [RejectSheet.commenting(picked.mode) ? how.note : how.bare, RejectSheet.messaging(picked.mode) ? REJECT_SENDS : ""].filter(Boolean).join(" ");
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
      const done = how.reject(plan.comment);
      if (plan.messages.length) {
        Promise.resolve(done).then((sent) => sent !== false && rejectMessages(plan.messages));
      }
    }

    paint();
    openSheet(how.title, [note, h("fieldset", {class: "deny-channels reject-modes"}, h("legend", {}, "Send as"), modes.labels), message, answerCloud(words, how.server), words, why,
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), confirm)], false);
    words.focus();
  }
