const Notes = (() => {
  "use strict";
  const PATH = /^\.claude\/projects\/([^/]+)\/memory\/([\s\S]+)$/;
  const NUMBERS = ["hours", "daily", "weekly", "monthly"];

  /**
   * @param {string} note a note's path below the home.
   * @returns {Object} {project, name}: the folder of its project and its name in the memory folder.
   */
  function parts(note) {
    const [, project, name] = PATH.exec(note);
    return {project, name};
  }

  /**
   * @param {Object[]} notes the {note, gone} rows of /api/notes.
   * @param {string} text what the operator typed to find one.
   * @returns {Object[]} the rows whose path holds every word of it, in any case.
   */
  function found(notes, text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return notes.filter((row) => words.every((word) => row.note.toLowerCase().includes(word)));
  }

  const targets = (text) => text.split("\n").map((line) => line.trim()).filter(Boolean);
  const back = (commit, note) => (note ? ["back", commit, note] : ["back", commit]);

  /**
   * @param {Object} copies {hours, daily, weekly, monthly, paused, targets}, the numbers as typed, targets as paths.
   * @returns {string[]} the backup.py arguments that set exactly that.
   */
  function set(copies) {
    return ["set", ...NUMBERS.flatMap((name) => [`--${name}`, String(copies[name]).trim()]), ...(copies.paused ? ["--paused"] : []), ...copies.targets.flatMap((target) => ["--target", target])];
  }

  const KINDS = {"@": "hunk", "+": "add", "-": "del", " ": "same"};
  const kind = (line) => KINDS[line[0]];

  /**
   * @param {Object} row a target of the copies.
   * @returns {Object} {tone, text}: what its last run says, worst first; a target that is away is no fault until its
   * newest copy is too old.
   */
  function standing(row) {
    if (row.problem) {
      return {tone: "bad", text: "damaged"};
    }
    if (row.complaint) {
      return {tone: "bad", text: "too old"};
    }
    if (row.away) {
      return {tone: "warn", text: "away"};
    }
    return row.copied === null ? {tone: "warn", text: "no copy yet"} : {tone: "ok", text: "copied"};
  }

  return {NUMBERS, parts, found, targets, back, set, kind, standing};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Notes;
}
