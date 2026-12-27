const BulkSheet = (() => {
  "use strict";
  const OVER = 1000;
  const PARENT = "parent";
  const MOVED = "moved";

  /**
   * @param {Object} card a Match card.
   * @returns {boolean} whether Select mode collects it for the bulk accept: a commit card, a merge one included, whose
   * diff the hub shipped, neither stale nor blocked; decision, rule and every other card keep their own pick.
   */
  const selectable = (card) => card.kind === "commit" && !card.github && Array.isArray(card.files) && card.files.length > 0 && !card.stale && !card.blocked;

  /**
   * @param {*} stored the threshold the Match settings hold, undefined when none was set.
   * @returns {number} it as a whole number of files above zero, OVER for anything else.
   */
  const threshold = (stored) => (Number.isInteger(stored) && stored > 0 ? stored : OVER);

  /**
   * @param {Object} card a selectable() card.
   * @param {Function} risky DiffModes.risky.
   * @param {Function} blocks the count of masked blocks a file must reveal before Grant (maskedBlocks()).
   * @returns {Object} what the sheet lists of it: total files, parent (equal to a merge parent), moved (pure renames),
   * rest (every other new or changed file), risky, the path of each risky file, and masked, the path of each file with
   * a masked block the accept signs unrevealed.
   */
  function tally(card, risky, blocks) {
    const files = card.files.filter((file) => !file.pr);
    const parent = files.filter((file) => file.provenance === PARENT).length;
    const moved = files.filter((file) => file.provenance === MOVED).length;
    const paths = (found) => found.map((file) => file.path);
    return {total: files.length, parent, moved, rest: files.length - parent - moved, risky: paths(files.filter(risky)), masked: paths(files.filter((file) => blocks(file) > 0))};
  }

  /**
   * @param {Object[]} cards the Match cards.
   * @param {number} limit threshold() of the Match settings.
   * @returns {string[]} the id of every selectable() card with more than limit files.
   */
  const over = (cards, limit) => cards.filter((card) => selectable(card) && tally(card, () => false, () => 0).total > limit).map((card) => card.id);

  /**
   * @param {Object[]} cards the selected cards.
   * @param {Function} keyOf the key a card's opened files count under (matchOpenKey()).
   * @returns {Set<string>} "key\npath" of every file of them: what the release counts as opened and revealed once the
   * sheet's accept skipped their seen walk.
   */
  const walked = (cards, keyOf) => new Set(cards.flatMap((card) => card.files.map((file) => `${keyOf(card)}\n${file.path}`)));

  return {OVER, selectable, threshold, tally, over, walked};
})();
if (typeof module === "object" && module.exports) {
  module.exports = BulkSheet;
}
