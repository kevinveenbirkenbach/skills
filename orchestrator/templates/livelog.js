const LiveLog = (() => {
  "use strict";
  const LINES = 40;

  /**
   * @param {string|null} output a job's output as the hub serves it, already masked (assisting.shown_output()).
   * @param {Function} parse Ansi.parse.
   * @returns {string[]} its last LINES lines as plain text (280): every ANSI escape and control character but the tab
   * dropped, CR LF and a lone CR taken as a line break.
   */
  function lines(output, parse) {
    return parse(output || "", null).lines.map((spans) => spans.map((span) => span.text).join("")).slice(-LINES);
  }

  return {LINES, lines};
})();
if (typeof module === "object" && module.exports) {
  module.exports = LiveLog;
}
