const Leaks = (() => {
  "use strict";
  const TAB = "leaks";
  const STATUS = {open: "Open", rotated: "Rotated", "not-needed": "Not needed"};
  const COLUMNS = ["Name", "Class", "Owner", "Where", "When", "Rotated", "Proof"];

  /**
   * @param {Object} state the hub state.
   * @returns {Object[]} its leak rows (276): {id, name, class, owner, where, when, script, status, job, decision, closed}.
   */
  const rows = (state) => ((state && state.leaks) || {}).rows || [];

  /**
   * @param {Object} state the hub state.
   * @returns {number} how many leaks are open.
   */
  const open = (state) => rows(state).filter((row) => row.status === "open").length;

  /**
   * @param {Object} state the hub state.
   * @returns {Object} {pulse, badge}: the tab's alarm (276, decision 7): while a leak is open the key pulses
   * red with the count as its badge; with none open the key stays neutral and the badge empty.
   */
  function alert(state) {
    const count = open(state);
    return {pulse: count > 0, badge: count ? String(count) : ""};
  }

  /**
   * @param {Object} row a rows() row.
   * @returns {Object|null} {kind, id, label}: what closed it: the rotation job of a rotated row, the
   * decision card of a not-needed one; null while it is open.
   */
  function proof(row) {
    if (row.status === "rotated" && row.job) {
      return {kind: "job", id: row.job, label: `job ${row.job}`};
    }
    if (row.status === "not-needed" && row.decision) {
      return {kind: "decision", id: row.decision, label: `card ${row.decision}`};
    }
    return null;
  }

  /**
   * @param {Object} row a rows() row.
   * @returns {string[]} its texts in COLUMNS order but Proof: name, class, owner, where, when and the rotated state.
   */
  const cells = (row) => [row.name, row.class, row.owner, row.where, row.when, STATUS[row.status] || row.status];

  /**
   * @param {Object[]} listed rows() of the state.
   * @returns {Object[]} the open rows first, each group in its listed order.
   */
  const ordered = (listed) => [...listed.filter((row) => row.status === "open"), ...listed.filter((row) => row.status !== "open")];

  return {TAB, STATUS, COLUMNS, rows, open, alert, proof, cells, ordered};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Leaks;
}
