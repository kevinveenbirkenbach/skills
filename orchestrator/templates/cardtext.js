const CardText = (() => {
  "use strict";
  const HEAD_MAX = 80;
  const HEAD_LETTERS = 4;
  const ITEM = /^\s*(?:(\d{1,3})[.)]|[-*•])\s+(\S.*)$/u;
  const INDENTED = /^\s{2,}\S/u;
  const MARKED = /^#{1,4}\s+(\S.*)$/u;
  const PATH = String.raw`\/(?:home|tmp|etc|opt|srv|usr|var|root|mnt|run)\/[^\s<>"'\x60|\\^{}⟨⟩«»“”„]+`;
  const WHOLE_PATH = new RegExp(`^${PATH}$`, "u");
  const WORDS = new RegExp(String.raw`\x60([^\x60\n]+)\x60|(?<=^|[\s(\["'„“])\*\*(?=[^\s\/.])([^*\s]+|[^*\s_\-][^*\n]*[^*_\-]|(?![^\s*]*\.\p{L})[^*\s][^*\n]*[^*])(?<=[^\s\/])\*\*(?=$|[\s.,;:!?)\]"'”“…\-])|(?<=^|[\s(\["'„“])(${PATH})|\[([^\[\]\n]+)\]\((https:\/\/[^\s()]+|http:\/\/localhost[:\/][^\s()]*)\)`, "gmu");
  const ENDS = /[.,;:!?)\]*]+$/u;
  const PLACE = /(?::\d+){1,2}$/u;
  const HIDDEN = /[…\p{Cc}\p{Cf}\p{Default_Ignorable_Code_Point}]/u;

  /**
   * @param {string} line a line of a question.
   * @returns {string} the words of a heading: a line marked with # or one all in capitals beside what stands in brackets; "" for any other line.
   */
  function headOf(line) {
    const marked = MARKED.exec(line);
    if (marked) {
      return marked[1];
    }
    const bare = line.replace(/\([^)]*\)/gu, "");
    const capitals = line.length <= HEAD_MAX && !/\p{Ll}/u.test(bare) && (bare.match(/\p{Lu}/gu) || []).length >= HEAD_LETTERS;
    return capitals && !ITEM.test(line) ? line.trim() : "";
  }

  /**
   * @param {string} line a line that is not empty.
   * @param {Object|null} open the block the line before belongs to.
   * @param {Object[]} out the blocks so far, which take a new one.
   * @returns {Object} the block line belongs to.
   */
  function placed(line, open, out) {
    const [item, head] = [ITEM.exec(line), headOf(line)];
    if (open && open.kind === "list" && !item && INDENTED.test(line)) {
      open.items.at(-1).text += `\n${line.trim()}`;
      return open;
    }
    const kind = item ? "list" : head ? "head" : "text";
    const ordered = Boolean(item && item[1]);
    const goesOn = open && open.kind === kind && kind !== "head" && open.ordered === ordered;
    const block = goesOn ? open : {kind, ordered, text: "", items: []};
    if (!goesOn) {
      out.push(block);
    }
    if (item) {
      block.items.push({number: ordered ? Number(item[1]) : null, text: item[2]});
    } else {
      block.text += `${block.text ? "\n" : ""}${head || line}`;
    }
    return block;
  }

  /**
   * @param {string} text the question of a card as its agent wrote it.
   * @returns {Object[]} its blocks in order: {kind: "text"|"head", text} or {kind: "list", ordered, items}, an item being {number, text} with the number its agent gave it, null for a bullet. No word is lost, so the card says what the passkey signs.
   */
  function blocks(text) {
    const out = [];
    let open = null;
    for (const line of String(text).split("\n")) {
      open = line.trim() ? placed(line, open, out) : null;
    }
    return out;
  }

  const pathOf = (shown) => (WHOLE_PATH.test(shown) && !HIDDEN.test(shown) ? shown.replace(PLACE, "") : "");

  /**
   * @param {string} text a paragraph, a list item or the words of an option.
   * @returns {Array<string|Object>} text in order: plain words as they are, {tag: "code"|"strong", shown} for a marked run, two stars beside a slash, or beside an underscore or a hyphen whose first word ends like the name of a file, being a pattern and no mark, and {tag, shown, path} for the absolute path of a file, path being without a line number behind it. A shortened path stays text. "[words](address)" is {tag: "a", shown, address, whole}, whole being the text it stands for; an address is https or http://localhost.
   */
  function words(text) {
    const out = [];
    let at = 0;
    for (const found of text.matchAll(WORDS)) {
      const [whole, code, strong, bare, label, address] = found;
      if (label) {
        out.push(text.slice(at, found.index), {tag: "a", shown: label, address, whole});
        at = found.index + whole.length;
        continue;
      }
      const shown = code || strong || bare.replace(ENDS, "");
      const path = strong ? "" : pathOf(shown);
      if (!bare || path) {
        out.push(text.slice(at, found.index), {tag: strong ? "strong" : "code", shown, ...(path ? {path} : {})});
        at = found.index + (bare ? shown.length : whole.length);
      }
    }
    return [...out, text.slice(at)].filter((part) => part !== "");
  }

  return {blocks, words};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CardText;
}
