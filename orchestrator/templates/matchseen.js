const MatchSeen = (() => {
  "use strict";
  const SEEN_STATE = "seen";
  const UNSEEN_STATE = "unseen";
  const PARTIAL_STATE = "partial";
  const BEFORE_STATE = "before";
  const MARKS = {
    [SEEN_STATE]: ["✓", "Seen: you opened it in this window"],
    [UNSEEN_STATE]: ["●", "Unseen: not opened in the detail view yet"],
    [BEFORE_STATE]: ["○", "Opened before, not in this window: open it again"],
    [PARTIAL_STATE]: ["◐", "Partly new: some hunks changed since you opened it"],
  };

  /**
   * @param {string[]} hashes the hunk hashes of one file (hashesOf()).
   * @param {Set<string>} seen the hashes the operator has opened.
   * @returns {string} SEEN_STATE when every hunk was opened, UNSEEN_STATE when none, PARTIAL_STATE for a mix.
   */
  function stateOf(hashes, seen) {
    const opened = hashes.filter((hash) => seen.has(hash)).length;
    return opened === hashes.length ? SEEN_STATE : opened === 0 ? UNSEEN_STATE : PARTIAL_STATE;
  }

  /**
   * @param {Set<string>} seen the hashes the operator opened in this window.
   * @param {Set<string>} before the hashes the hub says were opened earlier; they are a hint and open no gate.
   * @returns {Object} both as one lookup, whose has() tells the marks a file shows.
   */
  const openedEver = (seen, before) => ({has: (hash) => seen.has(hash) || before.has(hash)});

  /**
   * @param {string[]} hashes the hunk hashes of one file.
   * @param {Set<string>} seen as openedEver() takes it.
   * @param {Set<string>} before as openedEver() takes it.
   * @returns {string} the state the file shows: SEEN_STATE only when every hunk was opened in this window,
   * BEFORE_STATE when it takes the hub's hint to know them all, else stateOf() of both.
   */
  const shownOf = (hashes, seen, before) => {
    const shown = stateOf(hashes, openedEver(seen, before));
    return shown === SEEN_STATE && stateOf(hashes, seen) !== SEEN_STATE ? BEFORE_STATE : shown;
  };

  /**
   * @param {object} card a Match card: hunks maps its own paths to their hunk hashes, pr_hunks the keys of its joined
   * pull request files (prdiffs.py pr_hunks()), two maps that never share a lookup.
   * @param {object} file one of its files; a joined pull request file carries pr.
   * @returns {string[]|null} the file's hashes from the map of its own kind, null while that map holds none for it.
   */
  const hashesOf = (card, file) => {
    const found = (file.pr ? card.pr_hunks : card.hunks) || {};
    return Array.isArray(found[file.path]) ? found[file.path] : null;
  };

  /**
   * @param {object} card a Match card.
   * @returns {object[]} its files that carry hunk hashes (hashesOf()), in card order.
   */
  const hashed = (card) => (card.files || []).filter((file) => hashesOf(card, file));

  /**
   * @param {object} card a Match card.
   * @param {Set<string>} seen the hashes the operator has opened.
   * @returns {object[]} its files the operator has not seen whole, unseen or partly new, in card order.
   */
  const blocking = (card, seen) => hashed(card).filter((file) => stateOf(hashesOf(card, file), seen) !== SEEN_STATE);

  /**
   * @param {string[]} hashes the hunk hashes of one file.
   * @param {Set<string>} seen the hashes the operator has opened.
   * @returns {number[]} the indexes of its hunks the operator has not opened, the new ones of a partly new file.
   */
  const fresh = (hashes, seen) => hashes.flatMap((hash, index) => (seen.has(hash) ? [] : [index]));

  /**
   * @param {object} card a Match card.
   * @returns {string[]} every hunk hash of its files, own and joined, once each.
   */
  const allOf = (card) => [...new Set(hashed(card).flatMap((file) => hashesOf(card, file)))];

  /**
   * @param {object} card a Match card.
   * @param {Object<string, string>} verdicts file verdicts the hub keeps for the card by hunk hash (seen.HunkMarks).
   * @returns {Array<Array<string>>} [path, verdict] for each of its files whose every hunk holds the same verdict, in
   * card order; a file with a changed hunk or hunks of mixed verdicts holds none.
   */
  const fileVerdicts = (card, verdicts) => hashed(card).flatMap((file) => {
    const held = [...new Set(hashesOf(card, file).map((hash) => (Object.hasOwn(verdicts, hash) ? verdicts[hash] : "")))];
    return held.length === 1 && held[0] ? [[file.path, held[0]]] : [];
  });

  return {SEEN: SEEN_STATE, UNSEEN: UNSEEN_STATE, PARTIAL: PARTIAL_STATE, BEFORE: BEFORE_STATE, MARKS, stateOf, known: openedEver, shownOf, hashesOf, blocking, fresh, allOf, fileVerdicts};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MatchSeen;
}
