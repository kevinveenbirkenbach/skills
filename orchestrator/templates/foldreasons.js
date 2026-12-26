const FoldReasons = (() => {
  "use strict";

  const LIST = typeof FOLD_REASONS === "object" ? FOLD_REASONS : require("./fold-reasons.json");

  /**
   * @param {string} reason a reason the hub names for a closed file, or one of DiffModes.fold(), "" for none.
   * @returns {Object|null} {reason, audited, mark, text}: the reason of fold-reasons.json it stands for (an alias
   * resolved), whether it is a seen or signed fold whose 🧾 opens the file's audit rows, its one marker and its fixed
   * text; null for "". Throws for a reason the list does not hold, so no file closes without its text.
   */
  function of(reason) {
    if (!reason) {
      return null;
    }
    const key = Object.hasOwn(LIST.reasons, reason) ? reason : LIST.aliases[reason];
    if (!key || !Object.hasOwn(LIST.reasons, key)) {
      throw new Error(`fold reason ${reason} is missing from fold-reasons.json`);
    }
    const audited = LIST.audited.includes(key);
    return {reason: key, audited, mark: audited ? LIST.marks.audit : LIST.marks.info, text: LIST.reasons[key]};
  }

  return {LIST, of};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FoldReasons;
}
