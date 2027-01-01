const CardText = (() => {
  "use strict";
  const HEAD_MAX = 80;
  const HEAD_LETTERS = 4;
  const ITEM = /^\s*(?:(\d{1,3})[.)]|[-*•])\s+(\S.*)$/u;
  const INDENTED = /^\s{2,}\S/u;
  const TAB = 4;
  const DEEPER = 2;
  const MARKED = /^#{1,6}\s+(\S.*?)(?:\s+#+)?\s*$/u;
  const WHOLE = /^(?:\*\*([^*]+)\*\*|\x60([^\x60]+)\x60)$/u;
  const PATH = String.raw`\/(?:home|tmp|etc|opt|srv|usr|var|root|mnt|run)\/[^\s<>"'\x60|\\^{}⟨⟩«»“”„]+`;
  const WHOLE_PATH = new RegExp(`^${PATH}$`, "u");
  const WORDS = new RegExp(String.raw`\x60([^\x60\n]+)\x60|(?<=^|[\s(\["'„“])\*\*(?=[^\s\/.])([^*\s]+|[^*\s_\-][^*\n]*[^*_\-]|(?![^\s*]*\.\p{L})[^*\s][^*\n]*[^*])(?<=[^\s\/])\*\*(?=$|[\s.,;:!?)\]"'”“…\-])|(?<=^|[\s(\["'„“])(${PATH})|\[([^\[\]\n]+)\]\((https:\/\/(?:[^\s()]|\([^\s()]*\))+|http:\/\/localhost[:\/][^\s()]*)\)`, "gmu");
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

  const indentOf = (line) => /^\s*/u.exec(line)[0].replaceAll("\t", " ".repeat(TAB)).length;
  const lastItem = (list) => {
    const item = list.items.at(-1);
    return item.inner.length ? lastItem(item.inner.at(-1)) : item;
  };

  /**
   * @param {Array} item a match of ITEM.
   * @param {number} indent how far its line stands in.
   * @param {Object|null} list the list the line before belongs to.
   * @param {boolean} apart whether an empty line stands between them.
   * @returns {boolean} whether it is the next point of list: of the same kind and, behind an empty line, with a higher number.
   */
  function follows(item, list, apart) {
    const last = list.items.at(-1).number;
    return list.ordered === Boolean(item[1]) && (!apart || last === null || Number(item[1]) > last);
  }

  /**
   * @param {string} line a line that starts a point.
   * @param {Object|null} open the block the line before belongs to.
   * @param {Object[]} out the blocks so far, which take a new list.
   * @param {boolean} apart whether an empty line stands before it.
   * @returns {Object} the list that stands in out and holds the point, itself or in a point of its last one.
   */
  function pointed(line, open, out, apart) {
    const [item, indent] = [ITEM.exec(line), indentOf(line)];
    const list = open && open.kind === "list" ? open : null;
    if (list && indent >= list.indent + DEEPER) {
      const {inner} = list.items.at(-1);
      pointed(line, inner.at(-1), inner, apart);
      return list;
    }
    const taking = list && follows(item, list, apart) ? list : {kind: "list", ordered: Boolean(item[1]), indent, text: "", items: []};
    if (taking !== list) {
      out.push(taking);
    }
    taking.items.push({number: item[1] ? Number(item[1]) : null, text: item[2], inner: []});
    return taking;
  }

  /**
   * @param {string} line a line that is not empty.
   * @param {Object|null} open the block the line before belongs to.
   * @param {Object[]} out the blocks so far, which take a new one.
   * @param {boolean} apart whether an empty line stands before it.
   * @returns {Object} the block line belongs to.
   */
  function placed(line, open, out, apart) {
    if (ITEM.test(line)) {
      return pointed(line, open, out, apart);
    }
    if (open && open.kind === "list" && INDENTED.test(line)) {
      lastItem(open).text += `\n${line.trim()}`;
      return open;
    }
    const head = headOf(line);
    if (open && open.kind === "text" && !head && !apart) {
      open.text += `\n${line}`;
      return open;
    }
    out.push({kind: head ? "head" : "text", ordered: false, text: head || line, items: []});
    return out.at(-1);
  }

  /**
   * @param {string} text the question of a card as its agent wrote it.
   * @returns {Object[]} its blocks in order: {kind: "text"|"head", text} or {kind: "list", ordered, items}, an item being {number, text, inner} with the number its agent gave it, null for a bullet, and the lists that stand further in below it. No word is lost, so the card says what the passkey signs.
   */
  function blocks(text) {
    const out = [];
    let [open, apart] = [null, false];
    for (const line of String(text).split(/\r?\n/u)) {
      if (line.trim()) {
        open = placed(line, open, out, apart);
      }
      apart = !line.trim();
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
        const marked = WHOLE.exec(label);
        out.push(text.slice(at, found.index), {tag: "a", shown: marked ? marked[1] || marked[2] : label, address, whole, ...(marked ? {mark: marked[1] ? "strong" : "code"} : {})});
        at = found.index + whole.length;
        continue;
      }
      const shown = code || strong || bare.replace(ENDS, "");
      const path = strong ? "" : pathOf(shown);
      if (!bare || path) {
        const inner = strong ? words(strong).map((part) => (part.path ? part.shown : part)) : [];
        out.push(text.slice(at, found.index), {tag: strong ? "strong" : "code", shown, ...(path ? {path} : {}), ...(inner.some((part) => part.tag) ? {parts: inner} : {})});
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
