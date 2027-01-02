const SignItems = (() => {
  "use strict";
  const PY_SPACE = "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
  const EDGES = new RegExp(`^[${PY_SPACE}]+|[${PY_SPACE}]+$`, "g");
  const RUNS = new RegExp(`[${PY_SPACE}]+`);
  const NOTE = new RegExp(`^([^${PY_SPACE}][^\\n]*?)[${PY_SPACE}]+\\([^()]*\\)$`);
  const SESSION = " session";
  const EVERYONE = "*";
  const QUESTION_SHOWN = 200;
  const CHOICE_CLASS = "call";
  const PICKED = "\n";
  const CHOICE_REQUEST = "send me your open decisions as choices";
  const RULE_ID = /^[0-9a-f]{16}$/;
  const RAW_WORDS = "Unverified: runs exactly as typed, the same as Yes in Claude Code's dialog";

  const pyStrip = (text) => text.replace(EDGES, "");
  const codePoints = (text) => Array.from(text);
  const byCodePoint = (one, two) => {
    const [a, b] = [codePoints(one), codePoints(two)];
    for (let index = 0; index < Math.min(a.length, b.length); index += 1) {
      if (a[index] !== b[index]) {
        return a[index].codePointAt(0) - b[index].codePointAt(0);
      }
    }
    return a.length - b.length;
  };

  /**
   * @param {string[]} texts texts in any order.
   * @returns {string[]} them as Python sorted() orders texts: by code point.
   */
  const pySorted = (texts) => [...texts].sort(byCodePoint);

  /**
   * @param {string} name an agent name as a record or claim holds it.
   * @returns {string} council.agent(): trimmed, a trailing "(note)" dropped unless it names a subagent, and a trailing
   * " session" dropped.
   */
  function agent(name) {
    if (typeof name !== "string") {
      return "";
    }
    let text = pyStrip(name);
    const noted = NOTE.exec(text);
    if (noted && !text.toLowerCase().startsWith("subagent")) {
      text = noted[1];
    }
    return text.toLowerCase().endsWith(SESSION) ? pyStrip(text.slice(0, -SESSION.length)) : text;
  }

  const message = (to, cls, text, upload, voice, voiceSha256) => ({kind: "message", to, class: cls, text, upload, voice, voice_sha256: voiceSha256});
  const words = (text) => text.split(RUNS).filter(Boolean).join(" ");
  const choiceText = (decisionId, question, label) => `Choice for decision ${decisionId} (${codePoints(words(question)).slice(0, QUESTION_SHOWN).join("")}): ${label}`;
  const DIRECT = ["post", "call", "note"];

  /**
   * @param {Object} fields a rule draft as the page sends it: kind, tool, pattern, scope, expires, and agents, env and
   * syntax when it names them.
   * @param {string} id the rule id the hub offered.
   * @returns {Object} signing.rule_payload() through targeted(), env_rule() and regex_rule(), as Rules.rule_offer()
   * writes it: env only when it names a variable.
   */
  function rule(fields, id) {
    const agents = Array.isArray(fields.agents) ? fields.agents : [EVERYONE];
    const base = {v: 1, kind: "rule", id, kinds: [fields.kind], tool: pyStrip(fields.tool), pattern: fields.pattern, scope: fields.scope, expires: Math.trunc(fields.expires), agents};
    const payload = fields.env && Object.keys(fields.env).length ? {...base, env: fields.env} : base;
    return fields.syntax === "regex" ? {...payload, syntax: "regex"} : payload;
  }

  /**
   * @param {Object} row a stored rule as the snapshot lists it (view.rule_rows()).
   * @returns {Object} the rule payload its proof signed: rule() of its fields, without agents for a rule signed before
   * targeting (targeted false).
   */
  function storedRule(row) {
    const {agents, ...untargeted} = rule(row, row.id);
    return row.targeted ? {...untargeted, agents} : untargeted;
  }

  /**
   * @param {Object} payload the rule payload the hub asks the passkey to sign.
   * @param {Object} fields the draft the page showed and sent.
   * @param {Function} canonical the page's canonical JSON writer.
   * @returns {boolean} whether the payload is exactly rule() of the draft under a fresh 16-hex id.
   */
  function ruleAsked(payload, fields, canonical) {
    if (!payload || typeof payload !== "object" || typeof payload.id !== "string" || !RULE_ID.test(payload.id)) {
      return false;
    }
    try {
      return canonical(payload) === canonical(rule(fields, payload.id));
    } catch {
      return false;
    }
  }

  const items = {
    cleanup: (entry) => ({kind: "cleanup", repository: entry.repository, branch: entry.branch, worktree: entry.worktree, tip: entry.tip}),
    master: (id, fingerprint) => ({kind: "master", id, fingerprint}),
    office: (order) => ({kind: "office", action: order.action, office: order.office, holder: order.holder, session: order.session, work: order.work}),
    task: (id, argv) => ({kind: "task", id, argv}),
    gate: (argv) => ({kind: "gate", argv}),
    queue: (argv) => ({kind: "queue", argv}),
    schedule: (argv) => ({kind: "schedule", argv}),
    notes: (argv) => ({kind: "notes", argv}),
    agentLine: (argv) => ({kind: "agent-settings", argv}),
    prune: (argv, notBefore) => (notBefore === null || notBefore === undefined ? {kind: "prune", argv} : {kind: "prune", argv, not_before: notBefore}),
    github: (entry) => ({kind: "github", action: entry.action, repo: entry.repo, number: entry.number, target: entry.target, head: entry.head, base: entry.base, body: entry.body, comments: entry.comments, labels: entry.labels}),
    cloud: (action, targets, text, id) => ({kind: "cloud", action, targets: targets.map(({repo, number, topic}) => ({repo, number, topic})), text, id}),
    source: (entry) => ({...entry}),
    settings: (file, base, changes) => ({kind: "settings", file, base, changes}),
    limits: (limits) => ({kind: "limits", limits}),
    joblog: (job) => ({kind: "joblog", job}),
    flow: (action, repo, from, to) => ({kind: "flow", action, repo, from, to}),
    accountPin: (id) => ({kind: "account-pin", id}),
    accountNote: (id) => ({kind: "account-note", id}),
    needsAnswer: (job, answer) => ({kind: "needs-you", job, answer}),
    jobCancel: (job) => ({kind: "job-cancel", job}),
    leakClose: (leak, kind, ref) => ({kind: "leak-close", leak, job: kind === "job" ? ref : "", decision: kind === "decision" ? ref : ""}),
    boardLimit: (change) => ({kind: "board-limit", column: change.column, old: change.old, new: change.new}),
    boardBack: (change) => ({kind: "board-back", id: change.id, what: change.what, old: change.old, new: change.new}),
    agentOrder: (agents) => ({kind: "board", action: "order", agents}),
    board: (action, agents) => (agents.length ? {kind: "board", action, agents: pySorted(agents)} : {kind: "board", action}),
    order: (planet, title, intent) => ({kind: "build-order", planet, title, intent}),
    message,
    choiceRequest: (to, cls) => message(pyStrip(to), cls, CHOICE_REQUEST, "", "", ""),
    streams: (origins, urls) => ({kind: "streams", origins, urls}),
    threshold: (threshold) => ({kind: "speech-threshold", threshold}),
    popups: (popups) => ({kind: "popups", popups}),
    sso: (sso) => ({kind: "sso", sso}),
    routing: (routing) => ({kind: "routing", routing}),
    wip: (wip) => ({kind: "wip", wip}),
    boards: (boards) => ({kind: "task-boards", boards}),
    answers: (stopped) => ({kind: "line-answers", stopped}),
    never: (never) => ({kind: "never-diff", never}),
    pages: (pages) => ({kind: "card-pages", pages}),
    reveal: (target, id, paths) => ({kind: "reveal", target, id, paths: pySorted(paths)}),
    matrix: (person, user, text) => ({kind: "matrix", person, user, text: pyStrip(text)}),
    channel: (action, channel, name, circles, transports) => ({kind: "channel", action, channel, name, circles, transports}),
    circleSource: (circle, source, target) => ({kind: "circle-source", circle, source, target}),
    mail: (person, address, subject, text, thread, place) => ({kind: "mail", person, address, subject, text, thread, place}),
    person: (action, id, fields) => ({kind: "person", action, id, name: fields.name, github: fields.github, openproject: fields.openproject, matrix: fields.matrix}),
    identity: (action, identity, value, person) => ({kind: "identity", action, identity, value, person}),
    principal: (id, scope, roles) => ({kind: "principal", id, scope, roles: roles.join(",")}),
    enable: (payload) => ({kind: "enable", rule: payload}),
    review: (record) => ({kind: "review", id: record.id, repo: record.repo, worktree: record.worktree, branch: record.branch, tree: record.tree, diff: record.diff_sha256}),
    ask: (record) => ({kind: "ask", id: record.id, tool: record.tool, command: record.command, cwd: record.cwd, session: record.session, ...(record.diff_sha256 ? {diff: record.diff_sha256} : {})}),
    operator: (task, command, directory) => ({kind: "operator", id: task, command, directory}),
    match: (cardId, hash) => ({kind: "match", id: cardId, hash}),
    ruleRequest: (id, request) => ({kind: "rule-request", id, rule: request.kind, tool: request.tool, pattern: request.pattern, scope: request.scope, expires: Math.trunc(request.expires)}),
    choice: (to, decisionId, question, label, documents) => ({...message(to, CHOICE_CLASS, choiceText(decisionId, question, label), "", "", ""), ...(documents ? {documents} : {})}),
    rowAnswer: (task, to, label) => message(agent(to), CHOICE_CLASS, `Decision ${task}\nAnswer: ${label}`, "", "", ""),
    denial: (subjectHash, channel, reason, to) => ({kind: "deny", subject: subjectHash, channel, reason: words(reason), to: DIRECT.includes(channel) ? to : EVERYONE}),
    dismiss: (target, id, request, mark) => ({kind: "dismiss", target, id, request, mark}),
  };

  /**
   * @param {string} command the command a request shows, "" for none.
   * @param {Object|null} job the hub job console it shows, null for none.
   * @param {Function} canonical the page's canonical JSON writer, which writes a text as json.dumps() does.
   * @param {Function} digest the page's sha256 hex of a text.
   * @returns {Promise<string>} triage.request_mark(): the digest of json.dumps([command, job id or ""]).
   */
  const requestMark = (command, job, canonical, digest) => digest(`[${canonical(command)}, ${canonical(job ? job.id : "")}]`);

  /**
   * @param {Object} row an operator row's inbox item or Match card.
   * @returns {string} the disk it states it needs as its approval signs it (rowneed.bound(), 476), "" for none.
   */
  const needText = (row) => (Number.isInteger(row.need_gb) ? `${row.need_gb} GB` : "");

  /**
   * @param {Object} row as needText() takes it.
   * @returns {Object} what its approval sends back of the need the page showed, {} for none.
   */
  const needEntry = (row) => (needText(row) ? {need_gb: row.need_gb} : {});

  /**
   * @param {Object} row as needText() takes it.
   * @returns {string} what the need means for its start, "" for none.
   */
  const needNote = (row) => (needText(row) ? row.need_gb === 0 ? "of disk stated: a full disk does not hold it back" : "of disk stated" : "");

  /**
   * @param {Object} shown the request the page lists for the entry (an inbox or lapsed item).
   * @param {Object} entry its /api/sign entry.
   * @returns {Object} the subject approving.item_of() signs for it: the review, ask, rule request, the decision's
   * choice post, the decision row's answer or the operator row.
   */
  function subject(shown, entry) {
    const approve = entry.verb === "approve";
    if (shown.kind === "review") {
      return items.review(shown);
    }
    if (shown.kind === "ask") {
      return items.ask(shown);
    }
    if (shown.kind === "rule") {
      return items.ruleRequest(shown.id, shown.rule);
    }
    if (shown.kind === "decision") {
      return items.choice(agent(shown.agent), shown.id, shown.title, approve ? entry.label : "", shown.documents_sha256 || "");
    }
    return shown.check === "decision" && approve ? items.rowAnswer(shown.id, shown.agent, entry.label) : {...items.operator(shown.id, shown.command, shown.directory), ...(needText(shown) ? {need: needText(shown)} : {})};
  }

  /**
   * @param {Object} decision a decision, its inbox item or Match card: options and multi.
   * @param {string} label the answer: one label, the PICKED-joined labels of a multi decision, or Other text.
   * @returns {Object[]} the options the answer picks, in option order, as multichoice.picked_labels() reads it; none
   * for Other text.
   */
  function pickedOptions(decision, label) {
    const options = decision.options || [];
    const parts = decision.multi ? label.split(PICKED) : [label];
    const ordered = options.filter((option) => parts.includes(option.label));
    return ordered.length === parts.length && ordered.every((option, index) => option.label === parts[index]) ? ordered : [];
  }

  /**
   * @param {Object} shown the request the page lists for an approved entry.
   * @param {Object} entry that entry.
   * @returns {Object[]} what the approval signs beside the subject: the Match payload binding of an operator row and
   * the row a review or every picked option of a decision hands over, in option order (handover.handover_item(), 383).
   * A command whose card showed no payload signs "" as its hash (handover.signed_parts()).
   */
  function bound(shown, entry) {
    if (shown.kind === "operator") {
      return shown.check === "decision" ? [] : [items.match(`operator:${shown.id}`, typeof entry.payload === "string" ? entry.payload : "")];
    }
    const picked = shown.kind === "decision" && entry.verb === "approve" ? pickedOptions(shown, entry.label) : [];
    const handed = shown.kind === "review" ? [shown.handover] : picked.map((option) => option.handover);
    return handed.filter(Boolean).flatMap((handover) => [items.operator(handover.task, handover.command, handover.directory), items.match(`operator:${handover.task}`, "")]);
  }

  /**
   * @param {Object} card the Match card the operator judged (matching.py commit_card(), waiting_card(), command_card()).
   * @param {Object} shown the request the page lists for its entry, from which the signed items are built.
   * @param {string} commandSha256 the page's sha256 hex of shown.command (records.digest()).
   * @param {string} filesSha256 the page's sha256 hex of the canonical boundReview() of the card, "" for no files.
   * @returns {boolean} whether the card showed exactly that request: for an operator row what its signature binds, the
   * command, its digest, the directory and the stated disk need, plus the agent of a decision row whose answer names it, whatever face the
   * card wears (a handed row shows its approved review or decision, 383); else title, command, directory, agent, an
   * ask's tool and whether it is raw, the commit message and the documents digest, and a commit card's tree, repository
   * (matching.py repository_of()), worktree, branch and diff, the digest of the files it showed being the one the
   * review binds. A release signs nothing else.
   */
  const judged = (card, shown, commandSha256, filesSha256) => differs(card, shown, commandSha256, filesSha256) === "";

  /**
   * @param {Object} card the Match card the operator judged.
   * @param {Object} shown the request the page lists for its entry.
   * @param {string} commandSha256 as judged() takes it.
   * @param {string} filesSha256 as judged() takes it.
   * @returns {string} the NAME of the first field in which the card differs from what would be signed (never a value, which
   * can hold a secret), "" when judged() holds: agent, title, command, directory, need_gb, sha256, documents_sha256, tool, message,
   * raw, handover (the commands its approval or an answer hands over) and, for a commit card, hash/tree, repo, worktree, branch, diff_sha256, files.
   */
  function differs(card, shown, commandSha256, filesSha256) {
    const first = (checks) => checks.filter(([, holds]) => !holds).slice(0, 1).map(([name]) => name).join("");
    if (shown.kind === "operator") {
      return first([["command", card.command === shown.command], ["directory", card.directory === shown.directory], ["need_gb", needText(card) === needText(shown)], ["sha256", card.sha256 === commandSha256], ["agent", shown.check !== "decision" || (card.agent || "") === (shown.agent || "")]]);
    }
    const same = [["title", (card.title_full || card.title) === shown.title], ["command", card.command === shown.command], ["directory", card.directory === shown.directory], ["agent", (card.agent || "") === (shown.agent || "")],
      ["documents_sha256", (card.documents_sha256 || "") === (shown.documents_sha256 || "")], ["tool", (card.tool || "") === (shown.tool || "")], ["message", (card.message || "") === (shown.message || "")], ["raw", Boolean(card.raw) === Boolean(shown.raw)], ["handover", handedText(card) === handedText(shown)]];
    if (card.kind !== "commit") {
      return first(same);
    }
    const repo = shown.repo.endsWith("/.git") ? shown.repo.slice(0, -"/.git".length) : shown.repo;
    return first([...same, ["hash/tree", card.hash === shown.tree], ["repo", card.repo === repo], ["worktree", card.worktree === shown.worktree], ["branch", card.branch === shown.branch], ["diff_sha256", card.diff_sha256 === shown.diff_sha256], ["files", filesSha256 === shown.diff_sha256]]);
  }

  /**
   * @param {Object} item a Match card or the request the page lists.
   * @returns {string} the task, command and directory of every row its approval or one of its options hands over.
   */
  const handedText = (item) => JSON.stringify([item, ...(item.options || [])].map(({handover}) => (handover ? [handover.task, handover.command, handover.directory] : [])));

  /**
   * @param {Object[]} diff the review diff a commit card shows.
   * @param {string} sealedSha256 the card's signing.part_digest() of the review's sealed patches.
   * @param {string} filesSha256 the card's signing.part_digest() of the review's whole files.
   * @param {string} rulesSha256 the card's staged_diff.rules_digest() of the MEDUSA rules its diff was masked with.
   * @param {string} message the commit message the card shows, which approval.py commit records; "" for an ask.
   * @param {string} parent the parent commit the card shows, which the diff is drawn against; "" for none.
   * @param {string} view what the diff is drawn against: "" for the first parent, "resolution" for the automatic
   * re-merge of a merge's two approved parents (signing.RESOLUTION).
   * @param {string} upstream "<url> <head>" of the upstream default branch, or "<url> <branch> <head>" of a branch of
   * it, whose ancestors that view counted as reviewed (signing.UPSTREAM), "" for none.
   * @returns {Object} what signing.bound_digest() hashes: its canonical JSON's sha256 is the review's or commit ask's
   * diff_sha256; the view and the upstream only when they are not "".
   */
  const boundReview = (diff, sealedSha256, filesSha256, rulesSha256, message, parent, view, upstream) => ({diff, files: filesSha256, message, parent, rules: rulesSha256, sealed: sealedSha256, ...(view ? {view} : {}), ...(upstream ? {upstream} : {})});

  /**
   * @param {string} parent a review's parent: the first parent, then for a merge each merged commit, space-joined.
   * @param {string} view the view its digest binds, "", "resolution" or "upstream".
   * @param {string} upstream the upstream its digest binds, "<url> <head>", "<url> <branch> <head>" or "".
   * @returns {string} what a commit card says of the view: for "resolution" that the diff shows only how the merge
   * resolved its two approved parents, naming them shortened to 12 digits, or, with an upstream, that its second side
   * only counted as reviewed for being in that place (trustWords(), head shortened to 12 digits); for "upstream" that
   * the diff is drawn against the merged commit verified in that place, so all it hides is that commit; the card leads
   * with either in the warning tone; "" for the first-parent view.
   */
  function viewWords(parent, view, upstream) {
    if (view === "upstream") {
      const merged = parent.split(" ")[1] || "";
      return `diff against ${merged.slice(0, 12)}, verified in ${trustWords(upstream, 12)}: everything not shown is that commit`;
    }
    if (view !== "resolution") {
      return "";
    }
    if (upstream) {
      return `merge resolution only · second side counted as reviewed: in ${trustWords(upstream, 12)}`;
    }
    return `merge resolution only: both parents approved (${parent.split(" ").filter(Boolean).map((sha) => sha.slice(0, 12)).join(", ")})`;
  }

  /**
   * @param {string} upstream the upstream a review digest binds, "<url> <head>" or "<url> <branch> <head>".
   * @param {number} digits how many digits of the head to name.
   * @returns {string} where the merged-in side counted as reviewed: the URL, then "default branch" or the branch's
   * full ref "refs/heads/<branch>", which no branch name can spell as "default branch", then the head cut to digits.
   */
  function trustWords(upstream, digits) {
    const [url, ...rest] = upstream.split(" ");
    const head = rest.pop().slice(0, digits);
    return rest.length ? `${url} refs/heads/${rest.join(" ")} ${head}` : `${url} default branch ${head}`;
  }

  /**
   * @param {Object[]} diff the diff a commit ask shows.
   * @param {string} sealedSha256 the ask's signing.part_digest() of its sealed patches.
   * @param {string} filesSha256 the ask's signing.part_digest() of its whole files.
   * @param {string} rulesSha256 the ask's staged_diff.rules_digest() of the MEDUSA rules its diff was masked with.
   * @param {string} parent the parent commit the card shows, which the diff is drawn against; "" for none.
   * @param {string} branch the branch the card shows, which the granted commit lands on; "" for none.
   * @param {string} [message] the commit message the card shows of a commit whose command names a -F file, which
   * approval.py tree-commit records; "" or left out for one whose command holds its message.
   * @param {boolean} [raw] whether the ask is a raw one, which runs exactly as typed; false or left out for any other.
   * @returns {Object} for a raw ask {raw: true}, which signing.raw_digest() hashes, else what signing.ask_digest() hashes:
   * boundReview() with that message, with the branch when there is one.
   */
  const boundAsk = (diff, sealedSha256, filesSha256, rulesSha256, parent, branch, message = "", raw = false) => (raw ? {raw: true} : {...boundReview(diff, sealedSha256, filesSha256, rulesSha256, message, parent, "", ""), ...(branch ? {branch} : {})});

  /**
   * @param {Object} item an inbox request or a Match card.
   * @returns {boolean} whether its grant signs the diff the page draws, so that every file of it has to be opened and
   * masked code revealed first: a review, its commit card, and an ask the hook built a diff for, a raw one excepted.
   */
  const bindsDiff = (item) => ["review", "commit"].includes(item.kind) || (item.kind === "ask" && Boolean(item.diff_sha256) && !item.raw);

  /**
   * @param {string[]} paths a decision's document paths.
   * @param {string[]} texts the text the page rendered of each, in that order.
   * @returns {Object} what signing.documents_digest() hashes: path to {old: null, new: text}.
   */
  const documentsOf = (paths, texts) => Object.fromEntries(paths.map((path, index) => [path, {old: null, new: texts[index]}]));

  const RENDERED = {review: ["repo", "worktree", "branch", "tree"], operator: ["command", "directory", "need"], ask: ["command", "cwd", "tool"]};

  /**
   * @param {Object[]} signed the items the passkey is about to sign.
   * @param {string[]} fields the whole text of each field node the page rendered for them ([data-field]).
   * @returns {string[]} the signed fields of reviews, operator rows and asks that no rendered field node shows whole: the
   * sign refuses unless this is empty.
   */
  const unrendered = (signed, fields) => signed.flatMap((item) => (RENDERED[item.kind] || []).map((key) => item[key]))
    .filter((value) => typeof value === "string" && value !== "" && !(Array.isArray(fields) && fields.includes(value)));

  return {EVERYONE, CHOICE_REQUEST, RAW_WORDS, items, rule, storedRule, ruleAsked, agent, choiceText, pyStrip, pySorted, requestMark, needText, needEntry, needNote, subject, bound, pickedOptions, judged, differs, boundReview, boundAsk, bindsDiff, viewWords, trustWords, documentsOf, unrendered};
})();
if (typeof module === "object" && module.exports) {
  module.exports = SignItems;
}
