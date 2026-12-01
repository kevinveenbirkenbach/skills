const Ansi = (() => {
  "use strict";
  const SGR = /\x1b\[([0-9;]*)m/g;
  const OTHER = /\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])/g;
  const CONTROL = /[\x00-\x08\x0b-\x1f\x7f]/g;
  const COLOURS = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"];
  const FLAGS = {1: "bold", 2: "dim", 3: "italic", 4: "underline"};
  const UNFLAGS = {22: ["bold", "dim"], 23: ["italic"], 24: ["underline"]};

  /**
   * @param {object} style the running style {fg, bg, flags}.
   * @param {number[]} codes the numbers of one SGR sequence; empty means reset.
   * @returns {object} the style after them; codes outside the 16 colours and the four flags change nothing.
   */
  function apply(style, codes) {
    let next = {fg: style.fg, bg: style.bg, flags: new Set(style.flags)};
    for (const code of codes.length ? codes : [0]) {
      if (code === 0) {
        next = {fg: null, bg: null, flags: new Set()};
      } else if (Object.hasOwn(FLAGS, code)) {
        next.flags.add(FLAGS[code]);
      } else if (Object.hasOwn(UNFLAGS, code)) {
        UNFLAGS[code].forEach((flag) => next.flags.delete(flag));
      } else if (code >= 30 && code <= 37) {
        next.fg = COLOURS[code - 30];
      } else if (code >= 90 && code <= 97) {
        next.fg = `bright-${COLOURS[code - 90]}`;
      } else if (code === 39) {
        next.fg = null;
      } else if (code >= 40 && code <= 47) {
        next.bg = COLOURS[code - 40];
      } else if (code >= 100 && code <= 107) {
        next.bg = `bright-${COLOURS[code - 100]}`;
      } else if (code === 49) {
        next.bg = null;
      }
    }
    return next;
  }

  /**
   * @param {object} style a running style.
   * @returns {string} its classes: ansi-fg-<colour>, ansi-bg-<colour>, ansi-<flag>; "" for the plain style.
   */
  function classes(style) {
    return [style.fg && `ansi-fg-${style.fg}`, style.bg && `ansi-bg-${style.bg}`, ...[...style.flags].sort().map((flag) => `ansi-${flag}`)].filter(Boolean).join(" ");
  }

  /**
   * @param {string} text one line of terminal output, without its line break.
   * @param {object} style the style the line starts in.
   * @returns {object} {spans: [{text, cls}], style}: the visible runs of the line with their
   * classes, every other escape sequence and control character but the tab dropped, and the style at its end.
   */
  function line(text, style) {
    const spans = [];
    let current = style;
    let at = 0;
    const push = (part) => {
      const clean = part.replace(OTHER, "").replace(CONTROL, "");
      if (clean) {
        spans.push({text: clean, cls: classes(current)});
      }
    };
    for (const match of text.matchAll(SGR)) {
      push(text.slice(at, match.index));
      current = apply(current, match[1].split(";").filter((part) => part !== "").map(Number));
      at = match.index + match[0].length;
    }
    push(text.slice(at));
    return {spans, style: current};
  }

  /**
   * @param {string} text a chunk of terminal output of whole lines; CR LF and a lone CR count as a line break.
   * @param {object|null} style the style the chunk starts in, null for the plain one.
   * @returns {object} {lines: [[{text, cls}]], style}: the runs of each line and the style at its end.
   */
  function parse(text, style) {
    let current = style || {fg: null, bg: null, flags: new Set()};
    const parts = String(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    if (parts.length && parts[parts.length - 1] === "") {
      parts.pop();
    }
    const lines = parts.map((part) => {
      const found = line(part, current);
      current = found.style;
      return found.spans;
    });
    return {lines, style: current};
  }

  return {parse, classes, COLOURS};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Ansi;
}
