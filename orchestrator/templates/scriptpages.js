const ScriptPages = (() => {
  "use strict";

  const TEXTS = ["read", "mismatch"];
  const UNKNOWN = "unknown";

  /**
   * @param {object} file a payload file of a command card (scriptpins.pages()).
   * @returns {boolean} whether its page draws its content: one read, or a pinned one read that differs from its pin.
   */
  const readable = (file) => TEXTS.includes(file.state);

  /**
   * @param {object} file as readable() takes it.
   * @returns {string} the words of its head, "" for a file read as it should be.
   */
  function note(file) {
    if (file.state === "read") {
      return "";
    }
    return file.state === "refused" ? `refused: ${file.reason}` : file.reason;
  }

  /**
   * @param {object} file as readable() takes it, or a diff file, which has neither hash.
   * @returns {Array<[string, string]>} the hashes its page names: its sha256 and, for a pinned one, the sha256 it is
   * pinned with, so both stand under each other.
   */
  function hashes(file) {
    if (file.pinned) {
      return [["sha256", file.sha256 || UNKNOWN], ["pinned", file.pinned]];
    }
    return file.sha256 ? [["sha256", file.sha256]] : [];
  }

  /**
   * @param {string} why the hub's pin_blocks of a command card: the pinned script that keeps it from being accepted.
   * @returns {Object} the state of its Accept as LineKinds.gated() gives it, with why.
   */
  const gate = (why) => ({disabled: true, label: "Accept", hint: `Accept: not possible now. ${why}`, why});

  return {readable, note, hashes, gate};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ScriptPages;
}
