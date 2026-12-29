const GitHubMatch = (() => {
  "use strict";
  const Inbox = typeof GitHubInbox === "object" ? GitHubInbox : require("./github.js");
  const Query = typeof TaskQuery === "object" ? TaskQuery : require("./taskquery.js");
  const UNTILS = [["", "Never: only the rule's own filter ends the skip"], ["green", "Checks green"], ["review", "A new review"], ["news", "A new review, mention or red check"], ["commit", "A new commit"]];
  const DAYS = /^([1-9][0-9]{0,2})d$/;
  const DAYS_LIMIT = 365;
  const NEWS = ["new_review", "red_checks", "mentioned"];
  const TITLE_LIMIT = 120;
  const NAME_LIMIT = 120;
  const QUERY_LIMIT = 500;
  const RULES_LIMIT = 40;
  const READ_LIMIT = 500;
  const PREFIX = "gh:";
  const LINE = /^[^\x00-\x1f\x7f]*$/;
  const QUANTIFIERS = "*+?{";
  const SOURCE_CONTEXT = {me: "", viewer: "", now: 0, stale: () => false, running: () => false};

  /**
   * @param {string} pattern a title regex of a skip rule.
   * @returns {string} why the guard refuses it, "" when it may run: at most TITLE_LIMIT characters, no backreference,
   * no group but (?:, and no quantified group that itself holds a quantifier or an alternation, the shape behind
   * catastrophic backtracking such as (a+)+ or (a|a)*. The hub's github.title_problem() applies the same guard, so a
   * stored rule never runs a pattern the page would refuse; the guard needs no timeout.
   */
  function titleProblem(pattern) {
    if (typeof pattern !== "string" || pattern.length > TITLE_LIMIT || !LINE.test(pattern)) {
      return `the title regex must be one line of at most ${TITLE_LIMIT} characters`;
    }
    const groups = [{inner: false}];
    let klass = false;
    for (let at = 0; at < pattern.length; at += 1) {
      const char = pattern[at];
      if (char === "\\") {
        if (/[1-9k]/.test(pattern[at + 1] || "")) {
          return "the title regex may hold no backreference";
        }
        at += 1;
      } else if (klass) {
        klass = char !== "]";
      } else if (char === "[") {
        klass = true;
      } else if (char === "(") {
        if (pattern[at + 1] === "?" && pattern[at + 2] !== ":") {
          return "the title regex may group with ( ) and (?: ) only";
        }
        at += pattern[at + 1] === "?" ? 2 : 0;
        groups.push({inner: false});
      } else if (char === ")") {
        if (groups.length < 2) {
          return "the title regex closes a group it never opened";
        }
        const group = groups.pop();
        const next = pattern[at + 1] || "";
        const repeated = Boolean(next) && QUANTIFIERS.includes(next);
        if (repeated && next !== "?" && group.inner) {
          return "the title regex may not repeat a group that repeats or alternates, such as (a+)+";
        }
        groups[groups.length - 1].inner = groups[groups.length - 1].inner || group.inner || repeated;
      } else if (QUANTIFIERS.includes(char) || char === "|") {
        groups[groups.length - 1].inner = true;
      }
    }
    if (klass || groups.length > 1) {
      return "the title regex leaves a group or a class open";
    }
    try {
      new RegExp(pattern, "i");
    } catch (error) {
      return `the title regex does not compile: ${error.message}`;
    }
    return "";
  }

  /**
   * @param {string} pattern a title regex titleProblem() passed, "" for none.
   * @returns {RegExp|null} it case-insensitive; null for "" and for a pattern the guard refuses.
   */
  const titleRegex = (pattern) => (pattern && !titleProblem(pattern) ? new RegExp(pattern, "i") : null);

  /**
   * @param {*} until a rule's until.
   * @returns {number|null} the days of an N-days until such as 3d; null for anything else.
   */
  function untilDays(until) {
    const found = DAYS.exec(String(until));
    return found && Number(found[1]) <= DAYS_LIMIT ? Number(found[1]) : null;
  }

  const untilKnown = (until) => UNTILS.some(([key]) => key === until) || untilDays(until) !== null;

  /**
   * @param {Object} rule a skip rule {name, q, title, until, on, since}.
   * @param {Object[]} others the other rules, whose names this one may not take.
   * @returns {string} what is wrong with it, "" for a rule the hub stores: a name of one line, a 128 query without
   * malformed tokens, a guarded title regex, at least one of the two, a known until and since in epoch seconds.
   */
  function ruleProblem(rule, others) {
    if (!rule || typeof rule.name !== "string" || !rule.name.trim() || rule.name.length > NAME_LIMIT || !LINE.test(rule.name)) {
      return `the name must be one line of 1 to ${NAME_LIMIT} characters`;
    }
    if (others.some((other) => other.name === rule.name)) {
      return `another rule is already named ${rule.name}`;
    }
    if (typeof rule.q !== "string" || rule.q.length > QUERY_LIMIT || !LINE.test(rule.q)) {
      return `the filter must be one line of at most ${QUERY_LIMIT} characters`;
    }
    const errors = Query.parse(rule.q).errors;
    if (errors.length) {
      return `the filter has a malformed token: ${errors[0].raw}: ${errors[0].error}`;
    }
    const title = titleProblem(rule.title);
    if (title) {
      return title;
    }
    if (!rule.q.trim() && !rule.title) {
      return "a rule needs a filter, a title regex or both";
    }
    if (!untilKnown(rule.until)) {
      return "until must be one of green, review, news, commit, N days such as 3d, or none";
    }
    return typeof rule.on === "boolean" && Number.isInteger(rule.since) && rule.since >= 0 ? "" : "on must be true or false and since whole epoch seconds";
  }

  /**
   * @param {Object} rule a skip rule.
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @returns {number} the epoch the skip counts from: the later of the rule's since and the item's creation.
   */
  const baseline = (rule, row) => Math.max(rule.since || 0, Number.isFinite(row.created) ? row.created : 0);

  /**
   * @param {Object} rule a skip rule.
   * @param {Object} row the row it hits.
   * @param {number} now epoch seconds.
   * @returns {boolean} whether the rule's until holds, so the item is back in the deck: green once its checks pass,
   * review once a review came after its head commit, news once a review, a mention or red checks wait, commit once a
   * commit landed after baseline(), N days once N days passed since baseline(); never for no until.
   */
  function untilHolds(rule, row, now) {
    const waits = row.waits || [];
    const days = untilDays(rule.until);
    const checks = {
      green: () => row.checks === "SUCCESS",
      review: () => waits.includes("new_review"),
      news: () => waits.some((wait) => NEWS.includes(wait)),
      commit: () => Number.isFinite(row.pushed) && row.pushed > baseline(rule, row),
    };
    if (days !== null) {
      return now >= baseline(rule, row) + days * 86400;
    }
    return Object.hasOwn(checks, rule.until) ? checks[rule.until]() : false;
  }

  /**
   * @param {Object} rule a skip rule.
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @param {Object} context TaskQuery's context with viewer and now.
   * @returns {boolean} whether the rule is on and the row matches both its 128 filter and its title regex, an empty one
   * holding for every row; a rule with neither and one whose regex the guard refuses hit nothing.
   */
  function ruleHits(rule, row, context) {
    if (!rule.on || (!rule.q.trim() && !rule.title) || (rule.title && !titleRegex(rule.title))) {
      return false;
    }
    const query = Query.parse(rule.q);
    return !query.errors.length && (!rule.q.trim() || Query.matches(query, row, context)) && (!rule.title || titleRegex(rule.title).test(row.title || ""));
  }

  /**
   * @param {Object[]} rules the stored skip rules in order.
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @param {Object} context as for ruleHits().
   * @returns {string} the name of the first rule that hits the row while its until does not hold; "" for none.
   */
  function skippedBy(rules, row, context) {
    const found = rules.find((rule) => ruleHits(rule, row, context) && !untilHolds(rule, row, context.now));
    return found ? found.name : "";
  }

  /**
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @returns {boolean} whether it becomes a Match card: it waits on the operator (review requested, assigned,
   * mentioned, a new review or red checks on an own PR), or a 124 source beyond waits found it, which the operator
   * switched on; a row no source found waits on nobody.
   */
  const waitsOnMe = (row) => row.waits.length > 0 || row.sources.some((source) => source !== "waits");

  const readKey = (row) => `${row.task}@${row.updated}`;

  /**
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @returns {Object} its Match card: id gh:repo#number, hash its update time, kind pr or issue, github true, the
   * author as agent, its labels with their colours and its open review threads, its files as patchless diff files for
   * focus mode, never blocked or stale.
   */
  function cardOf(row) {
    const files = row.files.map((file) => ({path: file.path, status: file.status, additions: file.additions, deletions: file.deletions, patch: "", note: ""}));
    return {
      id: `${PREFIX}${row.task}`, ref: row.task, hash: String(row.updated || 0), kind: row.kind, github: true, source: "github", task: row.task, read: readKey(row), title: row.title, agent: row.worker,
      repo: row.repo, branch: row.branch, base: row.base, number: row.number, url: row.url, mig: row.mig, waits: row.waits, checks: row.checks, review: row.review, labels: row.labels,
      label_colors: row.label_colors, open_threads: row.open_threads, draft: row.draft, sha: row.sha, born: row.created, created_ts: row.created, files, changed: row.changed, directory: "", worktree: "", blocked: "", blocked_kind: "", stale: false, metrics: [],
    };
  }

  /**
   * @param {Object|null} view the /api/github answer.
   * @param {Object[]} rules the stored skip rules.
   * @param {Set<string>} read the readKey() values this browser marked read.
   * @param {Object} context as for ruleHits().
   * @returns {Object} {rows, cards}: every row with skipped, the rule that keeps it out of the deck ("" for none), and
   * the cards of the rows that wait on the operator, are not skipped and not read since their last update.
   */
  function deck(view, rules, read, context) {
    const rows = Inbox.rowsOf(view).map((row) => ({...row, skipped: skippedBy(rules, row, context)}));
    return {rows, cards: rows.filter((row) => waitsOnMe(row) && !row.skipped && !read.has(readKey(row))).map(cardOf)};
  }

  /**
   * @param {Object} card a Match card, an agent one or a GitHub one.
   * @param {Set<string>} hidden the Show filter's hidden keys.
   * @returns {boolean} whether its source is shown: the shown sources of Inbox.SOURCES as one 128 from: term run
   * through TaskQuery, every card while none is hidden, none while all are.
   */
  function sourceShown(card, hidden) {
    const shown = Inbox.SOURCES.map(([key]) => key).filter((key) => !hidden.has(key));
    if (shown.length === Inbox.SOURCES.length) {
      return true;
    }
    return shown.length > 0 && Query.matches(Query.parse(`from:${shown.join(",")}`), card, SOURCE_CONTEXT);
  }

  /**
   * @param {*} raw what the browser kept, any shape.
   * @returns {string[]} its distinct strings, the latest first, at most READ_LIMIT.
   */
  const readValid = (raw) => [...new Set((Array.isArray(raw) ? raw : []).filter((key) => typeof key === "string" && key))].slice(0, READ_LIMIT);

  const readAdded = (list, key) => readValid([key, ...list.filter((one) => one !== key)]);

  return {UNTILS, NEWS, TITLE_LIMIT, RULES_LIMIT, READ_LIMIT, PREFIX, titleProblem, titleRegex, untilDays, ruleProblem, untilHolds, ruleHits, skippedBy, waitsOnMe, readKey, cardOf, deck, sourceShown, readValid, readAdded};
})();
if (typeof module === "object" && module.exports) {
  module.exports = GitHubMatch;
}
