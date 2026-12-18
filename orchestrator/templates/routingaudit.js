  const ROUTING_NONE = "-";

  const RoutingAudit = (() => {
    const RANGES = {"1h": 3600, "24h": 86400, "7d": 604800, all: Infinity};
    const FIXED = {"no-files": "no file was named, so the secret line could not be checked", "no-scan": "leaks.py was not found, so no scan ran", default: "no secret rule matched and the leak scan found nothing",
      branch: "no cloud/<topic> branch was named for the result", unpushed: "no GitHub remote-tracking ref holds HEAD", "usage:no-data": "no usage data was captured from the status line",
      "usage:five_hour": "the 5-hour usage window is at its limit", "usage:seven_day": "the weekly usage pace runs out before its reset", "ci:no-jobs": "the lane named no CI job count",
      "ci:no-data": "the CI ledger holds no runner count", "ci:lane-cap": "the lane asks for more CI jobs than one lane may", "ci:total-cap": "the CI runners left do not hold the lane's jobs"};
    const FILED = {untracked: "is not tracked by git", dirty: "has uncommitted changes"};

    /**
     * @param {Object} line a routing.jsonl decision line.
     * @returns {string} what decided it: "scan " and the finding's name, else the rule route.py named.
     */
    function ruleOf(line) {
      return line.scan ? `scan ${line.scan}` : line.rule || ROUTING_NONE;
    }

    /**
     * @param {Object[]} lines decision lines.
     * @param {string} range a RANGES key.
     * @param {number} now the time in seconds.
     * @returns {Object[]} the lines decided within range up to now, a line without a readable time only in "all".
     */
    function within(lines, range, now) {
      const since = now - RANGES[range];
      return lines.filter((line) => range === "all" || Date.parse(line.time) / 1000 >= since);
    }

    /**
     * @param {Object[]} lines decision lines.
     * @returns {Object} {where, rules}: per where and per ruleOf() the number of lines.
     */
    function counts(lines) {
      const tally = (key) => lines.reduce((found, line) => ({...found, [key(line)]: (found[key(line)] || 0) + 1}), {});
      return {where: tally((line) => line.where || ROUTING_NONE), rules: tally(ruleOf)};
    }

    /**
     * @param {Object} line a decision line.
     * @param {string[]} secrets the secret rules of the routing setting.
     * @returns {number} the place in secrets of the rule that kept line local, -1 for a scan or another rule.
     */
    function ruleIndex(line, secrets) {
      return line.scan ? -1 : secrets.indexOf(line.rule);
    }

    /**
     * @param {Object} line a decision line that decided by a file.
     * @returns {string} the file; throws when route.py logged the decision without it.
     */
    function fileOf(line) {
      if (!line.file) {
        throw new Error(`routing.jsonl: the decision for ${line.task} names no file; route.py logs it with the rule or the scan.`);
      }
      return line.file;
    }

    /**
     * @param {Object} line a decision line.
     * @returns {string} why it went where it went, naming the rule or the finding and never a value.
     */
    function explain(line) {
      const where = line.where === "cloud" ? "Cloud" : "Local";
      const rule = line.rule || "";
      if (line.scan) {
        return `${where}: the leak scan found ${line.scan} in ${fileOf(line)}.`;
      }
      if (FIXED[rule]) {
        return `${where}: ${FIXED[rule]}${line.retry ? `, retry after ${line.retry}` : ""}.`;
      }
      if (FILED[rule]) {
        return `${where}: ${fileOf(line)} ${FILED[rule]}.`;
      }
      if (rule.startsWith("smoke:")) {
        return `${where}: ${rule.slice(6)} has no passing cloud smoke test.`;
      }
      if (rule.startsWith("start:")) {
        return `${where}: the harness has no ${rule.slice(6)} start.`;
      }
      if (rule.startsWith("confirm:")) {
        const [, key, repo] = rule.split(":");
        return `${where}: ${repo} lacks the operator confirmation ${key}.`;
      }
      if (rule.startsWith("opt-in:")) {
        return `${where}: ${rule.slice(7)} is not opted in to the cloud.`;
      }
      if (rule.startsWith("class:")) {
        return `${where}: the class ${rule.slice(6)} stays local.`;
      }
      return `${where}: ${fileOf(line)} matches the secret rule ${rule}.`;
    }

    return {RANGES, ruleOf, within, counts, ruleIndex, explain};
  })();
