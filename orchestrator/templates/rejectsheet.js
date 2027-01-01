const RejectSheet = (() => {
  const MODES = [
    ["comment", "Comment", "the reason goes with the reject as today"],
    ["message", "Message", "a signed radio message now, no comment"],
    ["both", "Both", "the comment and a signed radio message now"],
  ];
  const REPLY = [["reply", "Reply", "the reason goes to the agent that asked, at the release"]];
  const COMMAND = [
    ["send", "📨 Send", "📨 Send: the agent gets the reason at the release and can fix it; but it costs the agent a turn and tokens, and it interrupts it."],
    ["note", "📝 Note", "📝 Note: the agent is not interrupted and the reason stays readable on the row (operator.py show); but the agent does not learn why and may repeat it."],
  ];
  const TAB_ORDER = ["note", "send", "comment", "message", "both", "reply"];
  const SUBJECT_CUT = 60;
  const CHANNELS = [["post", "when its turn ends"], ["call", "at once, wakes it"], ["broadcast", "to all, at once"]];
  const DIRECT = new Set(["post", "call"]);
  const EVERYONE = "*";
  const NO_TEXT = "Write the text the message carries.";
  const NO_RECIPIENT = "Pick at least one recipient for a post or a call.";

  const messaging = (mode) => mode === "message" || mode === "both";
  const commenting = (mode) => mode === "comment" || mode === "both" || mode === "reply" || mode === "send" || mode === "note";

  /**
   * @param {Object} card a Match card; card.github marks a card whose artefact takes a comment.
   * @param {Object} feedback the hub's feedback settings (205); its cancel content "code" presets 📝 Note.
   * @returns {Array<Array<string>>} [id, label, hint] of the modes the sheet offers, the preset first: Comment, Message
   * and Both for a GitHub card, 📨 Send and 📝 Note for a command card, only Reply for every other card.
   */
  function modes(card, feedback) {
    if (card.github) {
      return MODES;
    }
    if (card.kind !== "command") {
      return REPLY;
    }
    return feedback && feedback.cancel && feedback.cancel.content === "code" ? [COMMAND[1], COMMAND[0]] : COMMAND;
  }

  /**
   * @param {Object} card a Match card; card.github marks a GitHub card.
   * @param {string} human the operator's own name, never a recipient.
   * @returns {string[]} the recipients the sheet ticks first: the card's agent (card.to, else card.agent) of an agent
   * card, nobody for a GitHub card, whose agent field names its GitHub author.
   */
  function preselected(card, human) {
    const own = card.github ? "" : card.to || card.agent || "";
    return own && own !== human ? [own] : [];
  }

  /**
   * @param {Object} card a Match card.
   * @param {Array<function(Object): Array<string|Array<string>>>} sources each gives the card's recipients: an agent name,
   * or [value, label] such as ["person:<id>", "Alma (Matrix)"] of HumanAgents.recipients(); a lane adds a source by
   * pushing a function.
   * @param {string} human the operator's own name, left out.
   * @returns {Array<Array<string>>} [value, label] of preselected() first, then of every other value the sources give,
   * once each, sorted by label.
   */
  function roster(card, sources, human) {
    const first = preselected(card, human);
    const seen = new Map();
    sources.flatMap((source) => source(card)).map((entry) => (typeof entry === "string" ? [entry, entry] : entry))
      .filter((entry) => Array.isArray(entry) && typeof entry[0] === "string" && entry[0] && entry[0] !== human && !first.includes(entry[0]))
      .forEach(([value, label]) => seen.has(value) || seen.set(value, String(label || value)));
    return [...first.map((value) => [value, value]), ...[...seen].sort((a, b) => a[1].localeCompare(b[1]))];
  }

  /**
   * @param {Object} pick {mode, channel, recipients, text, title}: the sheet's toggle, channel, ticked recipients, the
   * trimmed text in its wire form and the card title.
   * @returns {Object} {comment, messages}: comment is the text the reject carries, null without a comment; messages
   * the radio messages {to, text, upload, class, voice} one passkey signs, the text prefixed with the card title: one
   * to all for a broadcast, one per recipient for a post or a call, [] without a message.
   */
  function request(pick) {
    const comment = commenting(pick.mode) ? pick.text : null;
    if (!messaging(pick.mode)) {
      return {comment, messages: []};
    }
    const text = `${pick.title}: ${pick.text}`;
    const targets = DIRECT.has(pick.channel) ? pick.recipients : [EVERYONE];
    return {comment, messages: targets.map((to) => ({to, text, upload: "", class: pick.channel, voice: ""}))};
  }

  /**
   * @param {Object} pick as request() takes it.
   * @returns {string} why the sheet does not send: a message without a text, a post or call without a recipient; "".
   */
  function problem(pick) {
    if (!messaging(pick.mode)) {
      return "";
    }
    if (!pick.text) {
      return NO_TEXT;
    }
    return DIRECT.has(pick.channel) && !pick.recipients.length ? NO_RECIPIENT : "";
  }

  /**
   * @param {Array<Array<string>>} offered modes() of a card.
   * @returns {Array<Array<string>>} the same modes in the order their tabs stand: 📝 Note before 📨 Send whichever is
   * the preset, the others as offered.
   */
  const tabs = (offered) => [...offered].sort((a, b) => TAB_ORDER.indexOf(a[0]) - TAB_ORDER.indexOf(b[0]));

  /**
   * @param {string} mode the active mode.
   * @param {string} note what a comment does on the card.
   * @param {string} bare what the reject does without a comment.
   * @returns {string} the grey line under the field: the pros and cons of 📝 Note or 📨 Send, else note while the mode
   * carries a comment, bare when it does not.
   */
  function told(mode, note, bare) {
    const tab = COMMAND.find(([id]) => id === mode);
    return tab ? tab[2] : commenting(mode) ? note : bare;
  }

  /**
   * @param {string} word the confirm word of the sheet, such as "Reject".
   * @param {string} mode the active mode.
   * @returns {string} the confirm button's label: "Reject and send" under 📨 Send, the word alone otherwise.
   */
  const confirmWord = (word, mode) => (mode === "send" ? `${word} and send` : word);

  /**
   * @param {string} kind the card's kind as the deck names it, such as "Command".
   * @param {string} text the card's title as the deck shows it, for a command the reason its agent gave.
   * @returns {Object} {line, whole}: line the kind and at most the first SUBJECT_CUT characters of the title, an
   * ellipsis after a cut; whole the kind and the whole title, for the tooltip.
   */
  function subject(kind, text) {
    const cut = text.length > SUBJECT_CUT ? `${text.slice(0, SUBJECT_CUT)}…` : text;
    return {line: `${kind} · ${cut}`, whole: `${kind} · ${text}`};
  }

  return {MODES, REPLY, COMMAND, CHANNELS, DIRECT, EVERYONE, messaging, commenting, modes, tabs, told, confirmWord, subject, preselected, roster, request, problem};
})();

if (typeof module === "object" && module.exports) {
  module.exports = RejectSheet;
}
