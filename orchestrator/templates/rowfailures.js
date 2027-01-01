const RowFailures = (() => {
  "use strict";

  /**
   * @param {Object} row a week and an agent of the hub's row_failures, words the count per reason.
   * @returns {Object} failed: its failed rows; why: each word that has any, the most frequent first.
   */
  function counted(row) {
    const some = Object.entries(row.words).filter(([, count]) => count > 0).sort((one, other) => other[1] - one[1]);
    return {failed: some.reduce((sum, [, count]) => sum + count, 0), why: some.map(([word, count]) => `${count} ${word}`)};
  }

  /**
   * @param {Object[]} rows the hub's row_failures: week, agent and words.
   * @returns {Object[]} a row of the table per week and agent, in the order of the hub, the newest week first:
   * {week, agent, failed, why}.
   */
  const table = (rows) => rows.map((row) => ({...counted(row), week: row.week, agent: row.agent}));

  /**
   * @param {Object[]} rows as table() takes them, at least one.
   * @returns {string} the newest week and how many agents had a row fail in it.
   */
  function newest(rows) {
    const week = rows[0].week;
    const agents = rows.filter((row) => row.week === week).length;
    return `Failed rows per week (newest ${week}, ${agents} ${agents === 1 ? "agent" : "agents"})`;
  }

  return {table, newest};
})();
if (typeof module === "object" && module.exports) {
  module.exports = RowFailures;
}
