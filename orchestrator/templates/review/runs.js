const ReviewRuns = (() => {
  "use strict";
  const LENSES = {
    waiting: {icon: "bi-hourglass", tone: "neutral", glyph: "…"},
    running: {icon: "bi-play-circle-fill", tone: "warn", glyph: "▶"},
    clean: {icon: "bi-check-circle-fill", tone: "ok", glyph: "✓"},
    findings: {icon: "bi-exclamation-octagon-fill", tone: "bad", glyph: "!"},
    skipped: {icon: "bi-skip-forward-fill", tone: "info", glyph: "»"},
  };
  const RUNS = {waiting: {icon: "bi-hourglass", tone: "neutral", word: "waiting"}, running: {icon: "bi-play-circle-fill", tone: "warn", word: "running"},
    ended: {icon: "bi-clipboard-check", tone: "info", word: "ended, no stamp yet"}, stamped: {icon: "bi-patch-check-fill", tone: "neutral", word: "stamped"}};
  const VERDICTS = {clean: "ok", blocked: "bad", waived: "warn"};
  const COLUMNS = [["place", "Place"], ["agent", "Agent"], ["repository", "Repository"], ["files", "Files"], ["tier", "Tier"], ["state", "State"], ["ram", "RAM booked / peak"], ["reason", "Reason"]];
  const SHORT_HEAD = 7;
  const NONE = "–";

  const listed = (runs) => (Array.isArray(runs) ? runs : []);

  /**
   * @param {Object} card a Match card: heads the commits it would send as the hub names them, sha the head of a GitHub
   * pull request's own card.
   * @param {Object[]} runs state.review_runs.
   * @returns {Object|null} the first run whose head is one of them, a head the card pins short held against the start;
   * null for a card that sends nothing or whose commits no run reviews.
   */
  function matched(card, runs) {
    const heads = [...(card.heads || []), card.sha].filter((head) => typeof head === "string" && head.length >= SHORT_HEAD);
    return listed(runs).find((run) => run.head && heads.some((head) => run.head.startsWith(head))) || null;
  }

  /**
   * @param {Object[]} runs state.review_runs.
   * @returns {Object[]} the runs the queue holds, the running ones first, then the waiting ones by their place.
   */
  const line = (runs) => [...listed(runs).filter((run) => run.state === "running"), ...listed(runs).filter((run) => run.state === "waiting").sort((a, b) => a.place - b.place)];

  const minutes = (value) => (value === null ? NONE : value < 1 ? "under 1 min" : `${value} min`);
  const place = (run) => (run.place === null ? NONE : `#${run.place}`);

  /**
   * @param {Object} run a review run.
   * @param {Function} bytes writes a size in bytes.
   * @returns {string} what the queue booked of RAM against the most the run took, NONE for a side nobody knows yet.
   */
  const ram = (run, bytes) => [run.ram.booked, run.ram.peak].map((value) => (value === null ? NONE : bytes(value))).join(" / ");

  /**
   * @param {Object} run a review run.
   * @returns {string} what the wait chip says: the place in the queue and why the run waits there.
   */
  const waits = (run) => `${place(run)} in the queue${run.reason ? ` · ${run.reason}` : ""}`;

  /**
   * @param {Object} run a review run.
   * @param {Function} bytes writes a size in bytes.
   * @returns {Object} per key of COLUMNS its text in the Reviews group, but agent and state, which the page draws.
   */
  const cells = (run, bytes) => ({place: place(run), repository: run.repository || NONE, files: run.files === null ? NONE : String(run.files), tier: run.tier || NONE, ram: ram(run, bytes), reason: run.reason || NONE});

  return {LENSES, RUNS, VERDICTS, COLUMNS, NONE, matched, line, minutes, place, ram, waits, cells};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ReviewRuns;
}
