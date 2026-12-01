const RejectSheet = (() => {
  const MODES = [
    ["comment", "Comment", "the reason goes with the reject as today"],
    ["message", "Message", "a signed radio message now, no comment"],
    ["both", "Both", "the comment and a signed radio message now"],
  ];
  const CHANNELS = [["post", "when its turn ends"], ["call", "at once, wakes it"], ["broadcast", "to all, at once"]];
  const DIRECT = new Set(["post", "call"]);
  const EVERYONE = "*";
  const NO_TEXT = "Write the text the message carries.";
  const NO_RECIPIENT = "Pick at least one recipient for a post or a call.";

  const messaging = (mode) => mode === "message" || mode === "both";
  const commenting = (mode) => mode === "comment" || mode === "both";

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

  return {MODES, CHANNELS, DIRECT, EVERYONE, messaging, commenting, preselected, roster, request, problem};
})();

if (typeof module === "object" && module.exports) {
  module.exports = RejectSheet;
}
