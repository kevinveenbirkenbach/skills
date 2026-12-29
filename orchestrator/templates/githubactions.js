const GitHubActions = (() => {
  "use strict";
  const KIND = "github";
  const inbox = () => (typeof GitHubInbox === "object" ? GitHubInbox : require("./github.js"));
  const HEADED = ["approve", "request_changes", "merge"];
  const RED = ["FAILURE", "ERROR"];
  const OPEN = ["queued", "running"];
  const SHA = /^[0-9a-f]{40}$/;
  const BODY_LIMIT = 20000;
  const LABELS_LIMIT = 10;
  const LABEL = /^(?!\.\.?$)(?=[^\x00-\x1f\x7f,/]*\S)[^\x00-\x1f\x7f,/]{1,50}$/;
  const WORDS = {approve: "Approve", request_changes: "Request changes", comment: "Comment", merge: "Merge", close: "Close", reopen: "Reopen", label_add: "Add labels", label_remove: "Remove labels"};
  const TONES = {queued: "info", running: "info", done: "ok", failed: "bad", refused: "bad"};

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} action one of WORDS.
   * @param {string} body the review, comment or reply text, "" where the action takes none.
   * @param {Object[]} comments review comments {path, line, body}, [] outside approve and request_changes.
   * @param {string[]} labels the labels of label_add and label_remove, else [].
   * @returns {Object} the item the passkey signs, the shape of signing.github_item(): head is the card's sha
   * and base its target branch for approve, request_changes and merge, so the host refuses once either changed.
   */
  function item(card, action, body, comments, labels) {
    return {kind: KIND, action, repo: card.repo, number: card.number, target: card.kind, head: HEADED.includes(action) ? card.sha || "" : "", base: HEADED.includes(action) ? card.base || "" : "", body, comments, labels};
  }

  /**
   * @param {Object} card a GitHub PR card.
   * @param {Object[]} marks its saved Match comments {path, line, comment}.
   * @returns {Object[]} the review comments: every mark on one of the card's files, line 0 for the whole file.
   */
  const reviewComments = (card, marks) => marks.filter((mark) => card.files.some((file) => file.path === mark.path) && mark.comment.trim()).map((mark) => ({path: mark.path, line: mark.line, body: mark.comment}));

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} verdict accept or reject.
   * @returns {string} what the verdict does on GitHub: a PR's Accept approves, its Reject requests changes; an issue's
   * Accept comments, its Reject closes it.
   */
  const verdictAction = (card, verdict) => (card.kind === "pr" ? (verdict === "accept" ? "approve" : "request_changes") : verdict === "accept" ? "comment" : "close");

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} verdict accept or reject.
   * @param {string} body the text the operator wrote, trimmed.
   * @param {Object[]} marks the card's saved comments.
   * @returns {Object[]} the items one passkey signs: one review with the comments on a PR, one comment on an issue, or
   * the comment (when there is text) and then the close of an issue.
   */
  function verdictItems(card, verdict, body, marks) {
    const action = verdictAction(card, verdict);
    if (card.kind === "pr") {
      return [item(card, action, body, reviewComments(card, marks), [])];
    }
    if (action === "comment") {
      return [item(card, action, body, [], [])];
    }
    return [...(body ? [item(card, "comment", body, [], [])] : []), item(card, "close", "", [], [])];
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} verdict accept or reject.
   * @param {string} body the text the operator wrote, trimmed.
   * @returns {string} why the page sends nothing, "" when it may ask for the passkey: a PR without a sampled head, a
   * text over BODY_LIMIT, or an empty text where GitHub needs one (request changes, an issue comment).
   */
  function verdictProblem(card, verdict, body) {
    const action = verdictAction(card, verdict);
    if (card.kind === "pr" && !SHA.test(card.sha || "")) {
      return "The GitHub sample holds no head commit of this PR yet; the next sample brings it.";
    }
    if (body.length > BODY_LIMIT) {
      return `The text holds more than ${BODY_LIMIT} characters.`;
    }
    if ((action === "request_changes" || action === "comment") && !body) {
      return action === "comment" ? "A comment needs text." : "A request for changes needs a comment.";
    }
    return "";
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {string} why Merge is refused, "" when it may ask for the passkey: only an open PR that is no draft, with a
   * sampled head and checks that are not red; the host checks the head and the checks again before it merges.
   */
  function mergeProblem(card) {
    if (card.kind !== "pr") {
      return "Only a PR merges.";
    }
    if (card.draft) {
      return "A draft PR does not merge.";
    }
    if (RED.includes(card.checks)) {
      return "Its checks are red: Merge waits until they pass.";
    }
    return SHA.test(card.sha || "") ? "" : "The GitHub sample holds no head commit of this PR yet; the next sample brings it.";
  }

  const mergeItems = (card) => [item(card, "merge", "", [], [])];

  /**
   * @param {Object} card a GitHub PR card with labels and open_threads.
   * @param {*} blocking the blocking labels of the hub settings.
   * @returns {string[]} why Merge asks first (requirement 155): the blocking labels it carries, then its open review
   * threads; [] when it goes straight to the passkey. A warning never refuses the merge.
   */
  function mergeWarnings(card, blocking) {
    const labels = inbox().blockingOf(card.labels || [], blocking);
    const threads = inbox().threadsWords(card.open_threads);
    return [...(labels.length ? [`Blocking ${labels.length === 1 ? "label" : "labels"}: ${labels.join(", ")}`] : []), ...(threads ? [`${threads} on GitHub`] : [])];
  }

  /**
   * @param {Object} card a GitHub PR card.
   * @param {string[]} warnings mergeWarnings() of it, not empty.
   * @returns {string} the question Merge asks before the passkey.
   */
  const mergeQuestion = (card, warnings) => [`Merge ${card.task} anyway?`, ...warnings].join("\n");

  /**
   * @param {Object} card a GitHub Match card.
   * @param {Map<string, string>} verdicts its focus-mode file verdicts by path (requirement 123).
   * @returns {boolean} whether the card is walked: a PR whose every file is listed and holds a verdict; a PR without
   * listed files or with more than the card lists and an issue never are.
   */
  const walkedOf = (card, verdicts) => card.kind === "pr" && card.files.length > 0 && card.files.length === card.changed && card.files.every((file) => Boolean(verdicts.get(file.path)));

  /**
   * @param {Object} card a GitHub PR card.
   * @param {boolean} walked walkedOf() the card.
   * @param {number} flagged how many of its files focus mode flagged.
   * @returns {string} why the merge of a walked PR waits: a flagged file first, then mergeProblem(); "" when it merges
   * or the PR is not walked.
   */
  const mergeWaits = (card, walked, flagged) => (!walked ? "" : flagged ? `${flagged} flagged ${flagged === 1 ? "file" : "files"}: the merge waits until no file is flagged.` : mergeProblem(card));

  /**
   * @param {Object} card a GitHub PR card.
   * @param {boolean} walked walkedOf() the card.
   * @param {Object[]} marks its saved Match comments.
   * @param {number} flagged how many of its files focus mode flagged.
   * @returns {Object} {items, problem}: the approve with the review comments and then the merge for a walked PR
   * mergeWaits() lets through, else the approve alone; problem names why the merge of a walked PR waits, "" otherwise.
   */
  function acceptItems(card, walked, marks, flagged) {
    const approve = verdictItems(card, "accept", "", marks);
    const problem = mergeWaits(card, walked, flagged);
    return {items: walked && !problem ? [...approve, ...mergeItems(card)] : approve, problem};
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @param {boolean} walked walkedOf() the card.
   * @param {number} flagged how many of its files focus mode flagged.
   * @returns {string} what green does: "Approve + merge" when acceptItems() holds the merge, else WORDS of the accept.
   */
  const acceptWord = (card, walked, flagged) => (card.kind === "pr" && walked && !mergeWaits(card, walked, flagged) ? `${WORDS.approve} + merge` : WORDS[verdictAction(card, "accept")]);

  /**
   * @param {string} text what the operator typed: labels split by commas.
   * @returns {string[]} the distinct trimmed labels LABEL accepts, in typed order.
   */
  const labelsOf = (text) => [...new Set(String(text).split(",").map((label) => label.trim()).filter((label) => LABEL.test(label)))];

  /**
   * @param {Object} card a GitHub Match card with its labels.
   * @param {string[]} kept the labels the operator left ticked.
   * @param {string[]} added labelsOf() the new labels.
   * @returns {Object[]} label_add of the new labels, then label_remove of the unticked ones LABEL accepts (the host
   * refuses a label with a slash), each at most LABELS_LIMIT; none when nothing changed.
   */
  function labelItems(card, kept, added) {
    const fresh = added.filter((label) => !card.labels.includes(label)).slice(0, LABELS_LIMIT);
    const removed = card.labels.filter((label) => !kept.includes(label) && LABEL.test(label)).slice(0, LABELS_LIMIT);
    return [...(fresh.length ? [item(card, "label_add", "", [], fresh)] : []), ...(removed.length ? [item(card, "label_remove", "", [], removed)] : [])];
  }

  /**
   * @param {Object[]} items signed items.
   * @returns {string[]} what the passkey prompt and the toast name, one line per item.
   */
  const itemLines = (items) => items.map((one) => `${WORDS[one.action]} ${one.repo}#${one.number}${one.head ? ` @${one.head.slice(0, 12)} into ${one.base}` : ""}${one.labels.length ? `: ${one.labels.join(", ")}` : ""}${one.comments.length ? ` with ${commentWords(one.comments.length)}` : ""}`);

  /**
   * @param {number} count how many file comments.
   * @returns {string} "1 file comment" or "N file comments".
   */
  const commentWords = (count) => (count === 1 ? "1 file comment" : `${count} file comments`);

  /**
   * @param {Object|null} actions the actions map of /api/github: repo#number to its last GitHub jobs, oldest first.
   * @param {Object} card a GitHub Match card.
   * @returns {Object|null} the status of its last action {action, status, words, tone, output, busy}; null for none.
   */
  function stateOf(actions, card) {
    const rows = actions && Array.isArray(actions[card.task]) ? actions[card.task] : [];
    const last = rows[rows.length - 1];
    if (!last) {
      return null;
    }
    return {action: last.action, status: last.status, words: `${WORDS[last.action] || last.action}: ${last.status}`, tone: TONES[last.status] || "neutral", output: last.output || "", busy: OPEN.includes(last.status)};
  }

  /**
   * @param {Object|null} view the /api/github answer.
   * @returns {boolean} whether any GitHub action still waits for the runner, so the page reads the sample sooner.
   */
  const anyBusy = (view) => Boolean(view && view.actions) && Object.values(view.actions).some((rows) => Array.isArray(rows) && rows.some((row) => OPEN.includes(row.status)));

  return {KIND, WORDS, BODY_LIMIT, LABELS_LIMIT, item, reviewComments, verdictAction, verdictItems, verdictProblem, mergeProblem, mergeItems, mergeWarnings, mergeQuestion, walkedOf, acceptItems, acceptWord, labelsOf, labelItems, itemLines, commentWords, stateOf, anyBusy};
})();
if (typeof module === "object" && module.exports) {
  module.exports = GitHubActions;
}
