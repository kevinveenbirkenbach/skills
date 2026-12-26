const LineKinds = (() => {
  "use strict";
  const KINDS = {
    blocker: {label: "Blocker", tone: "bad", hint: "Blocker: Grant stays grey while it holds; Deny sends it to the agent as the reason by call"},
    followup: {label: "Follow-up", tone: "warn", hint: "Follow-up: Grant goes through; the agent gets it as a register task and one call, the work of its next iteration"},
    feedback: {label: "Feedback", tone: "neutral", hint: "Feedback: Grant goes through; the agent gets it by post after Grant"},
  };
  const NAMES = Object.keys(KINDS);
  const DEFAULT = "blocker";

  /**
   * @param {Object|null|undefined} mark a saved line comment or a comment draft.
   * @returns {string} its kind, DEFAULT for one without a known kind.
   */
  const kindOf = (mark) => (mark && NAMES.includes(mark.kind) ? mark.kind : DEFAULT);

  /**
   * @param {Object[]} marks the line comments of one card.
   * @param {string} kind one of NAMES.
   * @returns {Object[]} those of that kind, in the order they were set.
   */
  const ofKind = (marks, kind) => marks.filter((mark) => kindOf(mark) === kind);
  const blockers = (marks) => ofKind(marks, "blocker");

  /**
   * @param {Object[]} marks the line comments of one card.
   * @param {Object} draft the draft to save: mark, the id of the mark it edits or null, and kind.
   * @param {string} comment the trimmed text.
   * @param {number} id the id a new comment gets.
   * @param {Object} place where a new comment sits, as its card counts lines: {path, line} or {path, from, until}.
   * @returns {Object[]} the comments after the save: an edit takes the draft's text and kind in place; a new comment,
   * or an edit whose mark is gone, comes last with the draft's kind, DEFAULT without one.
   */
  function saved(marks, draft, comment, id, place) {
    const kind = kindOf(draft);
    if (draft.mark !== null && marks.some((mark) => mark.id === draft.mark)) {
      return marks.map((mark) => (mark.id === draft.mark ? {...mark, comment, kind} : mark));
    }
    return [...marks, {id, ...place, comment, kind}];
  }

  /**
   * @param {string} word the control's word: Grant or Accept.
   * @param {Object[]} marks the line comments of the card or cards it grants.
   * @param {Function} where gives a blocker's "path:line".
   * @returns {Object} {disabled, label, hint}: disabled while a blocker holds, the label then "Grant (N blockers)" and
   * the hint naming each blocker; else enabled, the word as label and an empty hint.
   */
  function gated(word, marks, where) {
    const found = blockers(marks);
    if (!found.length) {
      return {disabled: false, label: word, hint: ""};
    }
    const label = `${word} (${found.length} ${found.length === 1 ? "blocker" : "blockers"})`;
    return {disabled: true, label, hint: `${label}: not possible while a blocker holds; turn it into a follow-up or feedback, delete it or deny. ${found.map((mark) => `${where(mark)}: ${mark.comment}`).join("; ")}`};
  }

  /**
   * @param {Object[]} items the cards a bulk grant offers.
   * @param {Function} marksOf gives a card's line comments.
   * @returns {Object} {kept, skipped}: the cards without a blocker, which the grant takes, and those with one, which it
   * skips; both in the given order.
   */
  function passing(items, marksOf) {
    const skipped = items.filter((item) => blockers(marksOf(item)).length > 0);
    return {kept: items.filter((item) => !skipped.includes(item)), skipped};
  }

  const followTask = (id, index) => `follow/${id}-${index}`;

  /**
   * @param {string} kind the granted request's kind: review or ask.
   * @param {string} id its id.
   * @param {string[]} notes its follow-ups, each "path:line: comment" on one line.
   * @returns {string} the call the agent gets and the passkey signs, as kvb_orchestrator/following.py follow_text()
   * writes it.
   */
  function followText(kind, id, notes) {
    const head = `Follow-ups of the granted ${kind} ${id}: the work of your next iteration, one kvb-org-rasci task each.`;
    return [head, ...notes.map((note, index) => `${followTask(id, index + 1)} ${note}`)].join("\n");
  }

  return {KINDS, NAMES, DEFAULT, kindOf, ofKind, blockers, saved, gated, passing, followTask, followText};
})();
if (typeof module === "object" && module.exports) {
  module.exports = LineKinds;
}
