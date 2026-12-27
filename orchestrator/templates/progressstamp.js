const ProgressStamp = (() => {
  "use strict";
  const FADE_MS = 3000;
  const DONE = "done";

  /**
   * @param {Object} card a Match card; an approved card whose handed row runs carries progress (matching.py
   * progress_card(), done_card()).
   * @returns {string} the key its DONE fade is remembered under: card id and job, "" for any card that is not DONE.
   */
  const doneKey = (card) => (card && card.progress && card.blocked_kind === DONE ? `${card.id}|${card.progress.job}` : "");

  /**
   * @param {?number} since epoch seconds.
   * @param {number} now epoch seconds.
   * @returns {string} the time since then as m:ss, h:mm:ss past an hour; "" without a start.
   */
  function elapsed(since, now) {
    if (!Number.isFinite(since)) {
      return "";
    }
    const seconds = Math.max(0, Math.floor(now - since));
    const [hours, minutes, rest] = [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60];
    const pad = (value) => String(value).padStart(2, "0");
    return hours ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
  }

  /**
   * @param {Object} card an approved card with progress and its greyStamp() stamp.
   * @param {string} stamp that stamp.
   * @param {number} now epoch seconds.
   * @returns {string} the note under the stamp: RUNNING's elapsed time, DONE's result (the commit or the exit code),
   * FAILED's exit code; "" for any other stamp.
   */
  function note(card, stamp, now) {
    const run = card.progress;
    if (stamp === "running") {
      return elapsed(run.started, now);
    }
    if (stamp === DONE) {
      return run.result;
    }
    return stamp === "failed" && run.code !== null && run.code !== undefined ? `exit ${run.code}` : "";
  }

  /**
   * @param {Object[]} cards the cards /api/match serves.
   * @param {Map<string, number>} seen when the page first showed each DONE card, by doneKey(); new ones are added now.
   * @param {number} now epoch milliseconds.
   * @returns {Object[]} the cards without each DONE card shown FADE_MS ago or longer.
   */
  function kept(cards, seen, now) {
    cards.map(doneKey).filter((key) => key && !seen.has(key)).forEach((key) => seen.set(key, now));
    return cards.filter((card) => !doneKey(card) || now - seen.get(doneKey(card)) < FADE_MS);
  }

  /**
   * @param {Object[]} cards the cards kept() kept.
   * @param {Map<string, number>} seen as kept() fills it.
   * @param {number} now epoch milliseconds.
   * @returns {?number} the milliseconds until the next DONE card fades, null for none.
   */
  function next(cards, seen, now) {
    const left = cards.map(doneKey).filter(Boolean).map((key) => seen.get(key) + FADE_MS - now);
    return left.length ? Math.max(0, Math.min(...left)) : null;
  }

  /**
   * @param {Object} card an approved card whose handed row failed.
   * @param {Object} items SignItems.items.
   * @returns {Object[]} what its Retry signs (approving.retried()): for a commit card its review again, as
   * approval.py commit consumed the first approval, and the handed row with "" as the payload its card showed.
   */
  function retryItems(card, items) {
    const row = [items.operator(card.ref, card.command, card.directory), items.match(`operator:${card.ref}`, "")];
    if (card.kind !== "commit") {
      return row;
    }
    const review = items.review({id: card.id.slice("review:".length), repo: card.review_repo || "", worktree: card.worktree, branch: card.branch, tree: card.hash, diff_sha256: card.diff_sha256 || ""});
    return [review, ...row];
  }

  return {FADE_MS, DONE, doneKey, elapsed, note, kept, next, retryItems};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ProgressStamp;
}
