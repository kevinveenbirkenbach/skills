const Diffs = (() => {
  "use strict";
  const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;
  const KINDS = {"+": "add", "-": "del", " ": "ctx"};

  function rows(patch) {
    const found = [];
    let [old, now] = [0, 0];
    String(patch).split("\n").forEach((text, index) => {
      const line = index + 1;
      const hunk = HUNK.exec(text);
      if (hunk) {
        [old, now] = [Number(hunk[1]), Number(hunk[2])];
        found.push({kind: "hunk", line, old: "", new: "", text});
        return;
      }
      const kind = KINDS[text[0]];
      if (!kind) {
        return;
      }
      const row = {kind, line, old: kind === "add" ? "" : old, new: kind === "del" ? "" : now, text: text.slice(1)};
      old += kind === "add" ? 0 : 1;
      now += kind === "del" ? 0 : 1;
      found.push(row);
    });
    return found;
  }

  /**
   * @param {string} patch a file's unified hunks.
   * @returns {string[][]} the lines of each hunk, its @@ line first, in the order rows() opens them.
   */
  function hunks(patch) {
    const found = [];
    String(patch || "").split("\n").forEach((text) => {
      if (HUNK.test(text)) {
        found.push([text]);
      } else if (found.length) {
        found[found.length - 1].push(text);
      }
    });
    return found;
  }

  /**
   * @param {string} patch a file's unified hunks.
   * @param {number[]|undefined} indexes the hunks of the file this browser signed before (179, 239).
   * @returns {boolean} whether the patch has hunks and every one of them is among indexes.
   */
  function allSeen(patch, indexes) {
    const hunks = String(patch || "").split("\n").filter((text) => HUNK.test(text)).length;
    const seen = new Set(indexes || []);
    return hunks > 0 && Array.from({length: hunks}, (_, index) => index).every((index) => seen.has(index));
  }

  function span(numbers) {
    const known = numbers.filter((value) => Number.isInteger(value) && value > 0);
    return known.length ? [Math.min(...known), Math.max(...known)] : null;
  }

  function lineSpan(text, quote) {
    const full = String(text);
    const at = full.indexOf(quote);
    if (!quote || at < 0) {
      return [1, full.split("\n").length];
    }
    const from = full.slice(0, at).split("\n").length;
    return [from, from + quote.split("\n").length - 1];
  }

  const feedbackOf = (messages, ref) => messages.filter((message) => String(message.text).startsWith(`Feedback on ${ref} `));

  return {rows, hunks, allSeen, span, lineSpan, feedbackOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Diffs;
}
