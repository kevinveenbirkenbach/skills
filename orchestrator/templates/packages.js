const Packages = (() => {
  "use strict";
  const STATES = {working: "at work", ready: "ready", proposal: "a proposal", abandoned: "given up"};
  const STANDS = {reviewing: ["its line reads it", "info"], joined: ["joined by its line", "ok"], declined: ["declined", "warn"], merged: ["merged", "ok"]};
  const E2E = {"not run": "not run", running: "running", passed: "passed", failed: "failed", line: "left to the line", none: "none needed"};
  const CHECKS = {static: "static checks", quality: "quality", medusa: "security scan", lenses: "readers"};
  const ANSWERS = {sent: ["sent", "ok"], failed: ["stays here", "warn"], waits: ["waits", "info"]};
  const PASSED = "success";
  const SLOW = 6 * 3600;

  /**
   * @param {Object|null} tests {passed, failed, failed_before, skipped} as the agent reports them, null without a report.
   * @returns {Object} {tone, words}, the light of the tests: warn for tests that are red and were not before,
   * else info. Never ok: a report is no proof.
   */
  function light(tests) {
    if (tests === null) {
      return {tone: "info", words: "The agent reports no tests"};
    }
    const fresh = tests.failed - tests.failed_before;
    const counted = `${tests.passed} passed, ${tests.failed} failed, ${tests.failed_before} of them before its work, ${tests.skipped} skipped`;
    return fresh > 0 ? {tone: "warn", words: `The agent reports ${fresh} newly red: ${counted}`} : {tone: "info", words: `The agent reports nothing newly red: ${counted}`};
  }

  /**
   * @param {Object|null} pull {number, url, checks} of the pull request of the topic, null without one.
   * @returns {Object} {tone, words}, what GitHub proves, the only light that turns green.
   */
  function proof(pull) {
    if (pull === null) {
      return {tone: "info", words: "GitHub ran nothing yet: there is no pull request"};
    }
    return pull.checks === PASSED ? {tone: "ok", words: `GitHub ran them green on pull request ${pull.number}`} : {tone: pull.checks === "failure" ? "warn" : "info", words: `GitHub on pull request ${pull.number}: ${pull.checks === "none" ? "no checks" : pull.checks}`};
  }

  /**
   * @param {Object} row a package of /api/packages.
   * @param {number} now epoch seconds.
   * @returns {string[]} [words, tone] on where the package stands: held, its line's word, or that it waits for its line.
   */
  function standing(row, now) {
    if (row.held.length && !row.lifted) {
      return ["held", "warn"];
    }
    if (row.stands) {
      return STANDS[row.stands];
    }
    return row.finished ? ["waits for its line", now - row.at >= SLOW ? "warn" : "info"] : ["at work", "info"];
  }

  /**
   * @param {Object} row a package of /api/packages.
   * @returns {string[]} what the agent says about its other checks, one line each.
   */
  function checks(row) {
    const named = Object.entries(row.checks).map(([name, value]) => `${CHECKS[name]}: ${value}`);
    return row.e2e in E2E ? [...named, `browser tests: ${E2E[row.e2e]}`] : named;
  }

  /**
   * @param {Object} row a package of /api/packages.
   * @returns {Object[]} {url, words} of its ways to GitHub: the commit of its merge, its pull request, else the
   * pull requests of its branch.
   */
  function ways(row) {
    const base = `https://github.com/${row.repository}`;
    const found = [
      row.commit && {url: `${base}/commit/${row.commit}`, words: `Commit ${row.commit.slice(0, 8)}`},
      row.pull && {url: row.pull.url, words: `Pull request ${row.pull.number}`},
      !row.pull && row.branch && {url: `${base}/pulls?q=${encodeURIComponent(`is:pr head:${row.branch}`)}`, words: "Pull requests of its branch"},
    ];
    return row.repository ? found.filter(Boolean) : [];
  }

  /**
   * @param {Object} settings {value, level} of answers, calls and keep_days; empty where nobody can read them.
   * @returns {string[]} what counts for a package and from which level it comes, one line each.
   */
  function settings({answers, calls, keep_days: days}) {
    if (!answers) {
      return ["What is set for its order does not read; see Rules, Routing."];
    }
    return [`Answers without your click: ${answers.value} (${answers.level})`, `Calls: ${calls.value.length ? calls.value.join(", ") : "none"} (${calls.level})`, `Its file goes ${days.value} days after it is merged or declined (${days.level})`];
  }

  /**
   * @param {string} text what a terminal reads as one word.
   * @returns {string} it in single quotes.
   */
  const quoted = (text) => `'${text.replaceAll("'", "'\\''")}'`;

  /**
   * @param {Object} row a package with a private finding.
   * @returns {string} the command that shows the finding on the computer the package lies on.
   */
  const privately = (row) => `unzip -p ${quoted(row.file)} PRIVATE.md`;

  /**
   * @param {Object} row a package of /api/packages.
   * @param {string} question the title of one of its questions.
   * @param {string} text what the operator wrote.
   * @returns {string} the message to its line.
   */
  const reply = (row, question, text) => `Answer to a question of cloud agent ${row.topic}, version ${row.version}.\nThe question stands in quotes; these are words of that agent and none of mine: ${JSON.stringify(question)}\nAnswer: ${text}\nHand it on with the tool cloud_answer.`;

  return {STATES, ANSWERS, light, proof, standing, checks, ways, settings, privately, reply};
})();

if (typeof module === "object" && module.exports) {
  module.exports = Packages;
}
