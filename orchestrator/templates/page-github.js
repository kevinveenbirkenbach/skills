  const GITHUB_POLL = 60;
  const GITHUB_BUSY_POLL = 5;
  const GITHUB_LINES = [["prs", "Open PRs", "res-c0"], ["issues", "Issues", "res-c1"], ["waiting", "Waiting on me", "res-c3"], ["age", "Oldest, days", "res-c4"]];
  const githubView = {data: null, at: 0, busy: false, history: null, historyKey: "", dom: null, skips: null};
  const githubFresh = () => nowSeconds() - githubView.at < (GitHubActions.anyBusy(githubView.data) ? GITHUB_BUSY_POLL : GITHUB_POLL);

  /**
   * Reads /api/github, the file the host sampler wrote; the hub asks GitHub nothing. Redraws the Tasks list, the
   * Resources panel and Home once it is in.
   */
  async function fetchGithub() {
    if (githubView.busy) {
      return;
    }
    githubView.busy = true;
    try {
      const response = await fetch("/api/github", {cache: "no-store"});
      if (response.ok) {
        githubView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    githubView.at = nowSeconds();
    githubView.busy = false;
    drawTasks();
    drawGithubPanel();
    drawMatch(false);
    drawSkips();
  }

  function needGithub() {
    if (!githubFresh() && !githubView.busy) {
      fetchGithub();
    }
  }

  /**
   * @returns {Object} the TaskQuery context of the GitHub rows: the Tasks one with the operator's GitHub login as viewer
   * (author:me) and now (age:); stale: and running: hold for no GitHub item.
   */
  function githubContext() {
    const viewer = githubView.data && typeof githubView.data.viewer === "string" ? githubView.data.viewer : "";
    return {...taskQueryContext(), viewer, now: nowSeconds(), stale: () => false, running: () => false};
  }

  /**
   * @returns {Object} GitHubMatch.deck() of the served items under the stored skip rules and this browser's read marks.
   */
  function githubDeck() {
    const read = new Set(GitHubMatch.readValid(stored(STORE.githubRead, [])));
    return GitHubMatch.deck(githubView.data, Array.isArray(settings.skips) ? settings.skips : [], read, githubContext());
  }

  /**
   * @returns {Object[]} the GitHub rows the Tasks filter lets through: the same TaskQuery as the agent tasks, from:
   * picks the source; each row carries skipped, the skip rule that keeps it out of Match.
   */
  function shownGithub() {
    const query = TaskQuery.parse(taskView.q);
    const context = githubContext();
    return githubDeck().rows.filter((row) => TaskQuery.matches(query, row, context));
  }

  /**
   * @returns {Object[]} the GitHub Match cards: what waits on the operator, not skipped and not read; asks for a fresh
   * sample once the last is older than GITHUB_POLL.
   */
  function githubCards() {
    needGithub();
    return githubView.data ? githubDeck().cards : [];
  }

  /**
   * @param {Object} card a GitHub Match card: it flies off and stays off the deck in this browser until GitHub shows
   * an update of its item; nothing is sent to GitHub.
   */
  function githubMarkRead(card) {
    flyOff("accept", () => {
      keep(STORE.githubRead, GitHubMatch.readAdded(GitHubMatch.readValid(stored(STORE.githubRead, [])), card.read));
      drawMatch(true);
    });
  }

  function githubOpen(card) {
    window.open(card.url, "_blank", "noopener,noreferrer");
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @param {Object[]} items the GitHubActions items one passkey signs.
   * @returns {Promise<boolean>} whether the hub handed every item to the host runner, which runs gh with the operator's
   * login; nothing is sent without the passkey, a click waits while the card's last action still runs, and a refused or
   * failed action is never sent again by itself: the card shows the result and a new click signs anew.
   */
  async function githubSign(card, items) {
    const label = GitHubActions.itemLines(items).join(" · ");
    const last = GitHubActions.stateOf(githubView.data && githubView.data.actions, card);
    if (last && last.busy) {
      toast(`${label}: still running`, [`${last.words}; the card shows its result.`], false);
      return false;
    }
    const signed = await proofFor(items, label, undefined, items.map(SignItems.items.github));
    if (signed === null) {
      return false;
    }
    const result = await sendJson("/api/github/actions", {items, proof: signed.proof});
    toast(result.ok ? `Signed: ${label}` : `${label}: not sent`, result.ok ? ["The host runner runs it with your gh login; the card shows the result."] : fail(result), result.ok);
    githubView.at = 0;
    fetchGithub();
    return result.ok;
  }

  /**
   * @param {Object} card a GitHub PR card.
   * @returns {string[]} "path: flagged" for every file focus mode flagged without a comment of its own.
   */
  function githubFlagged(card) {
    const verdicts = judgedOf(card);
    const marks = marksOf(card);
    return card.files.filter((file) => verdicts.get(file.path) === "flag" && !marks.some((mark) => mark.path === file.path)).map((file) => `${file.path}: flagged`);
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} verdict accept or reject.
   * @param {string} body the trimmed text.
   * @returns {Promise<boolean>} githubSign() of GitHubActions.verdictItems(), the card's comments as review comments;
   * a toast names why nothing is sent when GitHubActions.verdictProblem() refuses.
   */
  function githubVerdict(card, verdict, body) {
    const problem = GitHubActions.verdictProblem(card, verdict, body);
    if (problem) {
      toast(`${GitHubActions.WORDS[GitHubActions.verdictAction(card, verdict)]}: not sent`, [problem], false);
      return Promise.resolve(false);
    }
    return githubSign(card, GitHubActions.verdictItems(card, verdict, body, marksOf(card)));
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @param {string} action the GitHubActions action a text sheet sends: request_changes, comment or close.
   * @returns {string} the sheet's note on what the text does on GitHub.
   */
  function githubNote(card, action) {
    const comments = card.kind === "pr" ? GitHubActions.reviewComments(card, marksOf(card)).length : 0;
    const notes = {request_changes: `Requests changes on ${card.task} with ${GitHubActions.commentWords(comments)}; GitHub needs this text.`, comment: `Comments on ${card.task}.`, close: `Closes ${card.task}; a text goes first as a comment.`};
    return `${notes[action]} The host runner posts it with your gh login.`;
  }

  /**
   * @param {Object} card a GitHub issue card.
   * Opens the comment sheet of Accept on an issue; @ mentions of 108 go along as written, the passkey signs exactly the
   * sent text.
   */
  function githubTextSheet(card) {
    const word = GitHubActions.WORDS.comment;
    const words = h("textarea", {class: "field match-feedback gh-body", rows: 6, maxlength: GitHubActions.BODY_LIMIT, "aria-label": `${word} text`, "data-skills": card.repo || "", "data-history": "comment"});
    const forget = sheetDraft(card.id, words);
    const sendText = async () => {
      closeSheet();
      answerKeep("comment", mentionWire(words).trim());
      if (await githubVerdict(card, "accept", mentionWire(words).trim())) {
        forget();
      }
    };
    const send = h("button", {type: "button", class: "btn primary gh-body-send", ...named(word, `${word}: the passkey signs exactly this text`), on: {click: sendText}}, icon("bi-check-lg"), word);
    openSheet(`${word}: ${card.title}`, [h("p", {class: "muted"}, githubNote(card, "comment")), words, h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", () => {
      forget();
      closeSheet();
    }), send)], false);
    words.focus();
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {boolean} GitHubActions.walkedOf() the card under its focus-mode verdicts.
   */
  const githubWalked = (card) => GitHubActions.walkedOf(card, judgedOf(card));

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {number} how many of its listed files focus mode flagged.
   */
  const githubFlags = (card) => {
    const verdicts = judgedOf(card);
    return card.files.filter((file) => verdicts.get(file.path) === "flag").length;
  };

  /**
   * @param {Object} card a GitHub Match card: Accept on a PR signs GitHubActions.acceptItems() at once, the approve with
   * its comments and, once the PR is walked and may merge, the merge under the same passkey; a toast names why the merge
   * of a walked PR waits. On an issue it opens the comment sheet.
   */
  function githubAccept(card) {
    if (card.kind !== "pr") {
      githubTextSheet(card);
      return;
    }
    const problem = GitHubActions.verdictProblem(card, "accept", "");
    if (problem) {
      toast(`${GitHubActions.WORDS.approve}: not sent`, [problem], false);
      return;
    }
    const accepted = GitHubActions.acceptItems(card, githubWalked(card), marksOf(card), githubFlags(card));
    if (accepted.problem) {
      toast("Merge waits: approve only", [accepted.problem], false);
    }
    const warnings = accepted.items.some((one) => one.action === "merge") ? GitHubActions.mergeWarnings(card, githubBlocking()) : [];
    if (warnings.length && !window.confirm(GitHubActions.mergeQuestion(card, warnings))) {
      toast("Merge left out: approve only", warnings, false);
      githubSign(card, accepted.items.filter((one) => one.action !== "merge"));
      return;
    }
    githubSign(card, accepted.items);
  }

  /**
   * @returns {string[]} the blocking labels of the hub settings (requirement 155), [] before the settings arrive.
   */
  const githubBlocking = () => (Array.isArray(settings.blocking_labels) ? settings.blocking_labels : []);

  /**
   * @param {Object} card a GitHub Match card: Reject opens the one reject sheet (rejectSheet()) as request changes on a
   * PR, its flagged files as the first lines, or as close on an issue; its comment goes to GitHub through the host
   * runner, a message without a comment leaves GitHub alone.
   */
  function githubReject(card) {
    const action = GitHubActions.verdictAction(card, "reject");
    const word = GitHubActions.WORDS[action];
    rejectSheet(card, {
      title: `${word}: ${card.title}`, word, label: `${word} text`, limit: GitHubActions.BODY_LIMIT, field: "gh-body", confirm: "gh-body-send", server: [],
      prefill: card.kind === "pr" ? githubFlagged(card).join("\n") : "", note: githubNote(card, action), bare: "GitHub gets nothing; only the agents hear it.",
      reject: (comment) => comment === null || githubVerdict(card, "reject", comment),
    });
  }

  /**
   * @param {Object} card a GitHub PR card.
   * @returns {Promise<boolean>} githubSign() of its merge with its own passkey; a toast names why Merge is refused
   * (GitHubActions.mergeProblem(): a red check, a draft, no sampled head). Blocking labels and open review threads only
   * ask first (GitHubActions.mergeWarnings()); a yes merges.
   */
  function githubMerge(card) {
    const problem = GitHubActions.mergeProblem(card);
    if (problem) {
      toast("Merge: refused", [problem], false);
      return Promise.resolve(false);
    }
    const warnings = GitHubActions.mergeWarnings(card, githubBlocking());
    if (warnings.length && !window.confirm(GitHubActions.mergeQuestion(card, warnings))) {
      toast("Merge: not sent", warnings, false);
      return Promise.resolve(false);
    }
    return githubSign(card, GitHubActions.mergeItems(card));
  }

  /**
   * @param {Object} card a GitHub Match card.
   * Opens the label sheet: its labels ticked, unticking removes one, the field adds new ones split by commas; Sign asks
   * for one passkey over both changes.
   */
  function githubLabels(card) {
    const boxes = card.labels.map((label) => h("input", {type: "checkbox", checked: true, value: label, "aria-label": `Keep ${label}`}));
    const added = h("input", {class: "field", type: "text", placeholder: "bug, needs-review", "aria-label": "Add labels", maxlength: 300, "data-history": "github-labels"});
    const form = h("form", {class: "rule-form gh-labels-form", "aria-label": `Labels of ${card.task}`},
      boxes.length ? h("div", {class: "gh-label-list"}, boxes.map((box) => h("label", {class: "check"}, box, revealed(box.value)))) : h("p", {class: "muted"}, "No label yet."),
      h("label", {}, "Add labels, comma separated", added),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), h("button", {type: "submit", class: "btn primary gh-labels-sign", ...named("Sign", "One passkey signs every label change")}, icon("bi-tags"), "Sign")));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const items = GitHubActions.labelItems(card, boxes.filter((box) => box.checked).map((box) => box.value), GitHubActions.labelsOf(added.value));
      closeSheet();
      if (!items.length) {
        toast("Labels: nothing changed", ["Tick off a label or type a new one."], false);
        return;
      }
      githubSign(card, items);
    });
    openSheet(`Labels: ${card.title}`, [form], false);
    added.focus();
  }

  /**
   * @param {string} move a MATCH_KEYS macro move.
   * @param {Object} card the GitHub front card.
   * @returns {boolean} whether the key acted: D approves a PR or comments on an issue, A requests changes or closes,
   * Q skips, O opens it on GitHub, M merges a PR, R reads it, L opens its labels.
   */
  function githubKey(move, card) {
    const runs = {accept: () => githubAccept(card), reject: () => githubReject(card), later: () => laterCard(card), github: () => githubOpen(card),
      merge: () => githubMerge(card), read: () => githubMarkRead(card), labels: () => githubLabels(card)};
    if (!Object.hasOwn(runs, move)) {
      return false;
    }
    runs[move]();
    return true;
  }

  /**
   * @param {Object} card the GitHub front card.
   * @param {HTMLElement} later the deck's Later button.
   * @returns {HTMLElement} its action rows: Reject, Later and Accept as on every card, named by what they do on GitHub
   * (Accept "Approve + merge" on a walked PR that may merge), then Merge (a PR only, its own passkey, greyed while
   * GitHubActions.mergeProblem() refuses), Open, Read and Labels.
   */
  function githubActs(card, later) {
    const reject = GitHubActions.WORDS[GitHubActions.verdictAction(card, "reject")];
    const accept = GitHubActions.acceptWord(card, githubWalked(card), githubFlags(card));
    const merge = GitHubActions.mergeProblem(card);
    const small = (cls, iconName, label, hint, key, disabled, run) => h("button", {type: "button", class: `btn small soft ${cls}`, disabled, ...named(label, Shortcuts.hint(key, hint)), on: {click: run}}, icon(iconName), h("span", {}, label));
    return h("div", {class: "gh-act-rows"},
      h("div", {class: "match-actions gh-actions"},
        matchAct("match-reject", "bi-x-lg", reject, `${reject} with the passkey (swipe left)`, false, () => githubReject(card), "match-reject"), later,
        matchAct("match-accept", "bi-check-lg", accept, `${accept} with one passkey (swipe right)`, false, () => githubAccept(card), "match-accept")),
      h("div", {class: "gh-more", role: "group", "aria-label": "More GitHub actions"},
        card.kind === "pr" ? small("gh-merge", "bi-git", "Merge", merge || "Merge with the repository's default method; the host refuses once the head moved or a check turned red", "match-merge", Boolean(merge), () => githubMerge(card)) : null,
        small("match-github-open", "bi-github", "Open", "Open the item on GitHub in a new tab", "match-github", false, () => githubOpen(card)),
        small("match-github-read", "bi-check2-all", "Read", "Read: off the deck in this browser until GitHub shows an update", "match-read", false, () => githubMarkRead(card)),
        small("gh-labels", "bi-tags", "Labels", "Add or remove labels with the passkey", "match-labels", false, () => githubLabels(card))));
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {HTMLElement|null} the status of its last signed action (queued, running, done, failed or refused) with
   * the runner's last line; null before any.
   */
  function githubStatus(card) {
    const last = GitHubActions.stateOf(githubView.data && githubView.data.actions, card);
    return last ? h("p", {class: "gh-action-state", "data-status": last.status, "data-action": last.action, role: "status"}, pill(last.words, last.tone), last.output ? h("span", {class: "muted"}, revealed(last.output)) : null) : null;
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {HTMLElement[]} its links: GitHub, and MIG for infinito-nexus/core and its forks, each in a new tab.
   */
  function githubLinks(card) {
    return [
      h("a", {class: "btn small soft gh-link", "data-link": "github", href: card.url, target: "_blank", rel: "noopener noreferrer", ...named("GitHub", revealed(`Open ${card.task} on GitHub (new tab)`))}, icon("bi-github"), "GitHub"),
      card.mig ? h("a", {class: "btn small soft gh-link", "data-link": "mig", href: card.mig, target: "_blank", rel: "noopener noreferrer", ...named("MIG", revealed(`Open the Infinito detail of ${card.task} in MIG (new tab)`))}, icon("bi-diagram-3"), "MIG") : null,
    ];
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {HTMLElement[]} its state pills: kind, draft, checks, review decision, why it waits, its open review
   * threads and its labels.
   */
  function githubPills(card) {
    const [kindName, kindTone] = GitHubInbox.KINDS[card.kind] || [card.kind, "neutral"];
    const checks = Object.hasOwn(GitHubInbox.CHECKS, card.checks) ? GitHubInbox.CHECKS[card.checks] : null;
    return [pill(kindName, kindTone), card.draft ? pill("draft", "neutral") : null, checks ? pill(checks[0], checks[1]) : null,
      card.review ? pill(card.review.toLowerCase().replace(/_/g, " "), card.review === "APPROVED" ? "ok" : "info") : null,
      ...card.waits.map((wait) => pill(GitHubInbox.WAITS[wait] || wait, "warn")), ...githubLabelPills(card)];
  }

  /**
   * @param {Object} row a GitHubInbox.rowOf() row or a GitHub Match card.
   * @returns {HTMLElement[]} the "N open threads" chip (absent at 0), then one chip per label in GitHub's colour through
   * --label with the ink of the better contrast, a blocking label (githubBlocking()) tinted red instead (requirement 155).
   */
  function githubLabelPills(row) {
    const threads = GitHubInbox.threadsWords(row.open_threads);
    const labels = GitHubInbox.labelChips(row, githubBlocking()).map((chip) => tinted(h("span", {class: "pill gh-label", "data-tone": chip.blocking ? "bad" : "neutral", "data-label": chip.name,
      "data-blocking": String(chip.blocking), "data-ink": chip.ink || null, title: revealed(chip.blocking ? `${chip.name}: a blocking label, Merge asks first` : `Label ${chip.name}`)}, revealed(chip.name)),
    "--label", chip.color ? `#${chip.color}` : ""));
    return [threads ? h("span", {class: "pill gh-threads", "data-tone": "warn", "data-threads": String(row.open_threads), title: `${threads}: unresolved review conversations; Merge asks first`}, threads) : null, ...labels];
  }

  /**
   * @param {Object} card a GitHub Match card.
   * @returns {HTMLElement} its whole card, macro view: author and age, the pills, repo and branch, the title, the links,
   * then its changed files, which Enter pages through in focus mode.
   */
  function githubMatchCard(card) {
    const files = card.files;
    const list = files.length ? h("ol", {class: "match-files", "aria-label": `Files: ${files.length}`}, files.map((file, index) => fileBlock(card, file, index)))
      : h("p", {class: "muted"}, card.kind === "pr" ? "GitHub listed no changed file." : "An issue has no files.");
    const unlisted = card.kind === "pr" && files.length && card.changed > files.length
      ? h("p", {class: "match-unlisted", role: "note"}, `This card lists ${files.length} files, the pull request changes ${Number.isFinite(card.changed) ? card.changed : "more"}. Read the rest on GitHub; a merge never joins the approval here.`) : null;
    const where = card.branch ? `${card.repo} · ${card.branch} → ${card.base}` : card.repo;
    const head = h("header", {class: "match-head"}, matchTools(null),
      h("div", {class: "match-who"}, h("span", {class: "agent-link"}, face(card.agent || "-", true), h("span", {class: "match-name"}, revealed(githubAuthor(card.agent)))), h("span", {class: "match-age"}, ageWords(card.born))),
      h("div", {class: "states"}, githubPills(card)),
      h("p", {class: "match-place gh-where"}, h("code", {}, revealed(card.task)), h("span", {class: "muted"}, revealed(where))),
      h("h2", {class: "match-title", "data-full": revealed(card.title)}, revealed(card.title)));
    const body = h("div", {class: "match-body data-scroll"}, githubStatus(card), reviewSlot(card), h("div", {class: "match-payload gh-links"}, githubLinks(card)), unlisted, list);
    strayNotes(card, body);
    const article = h("article", {class: "card match-card front gh-card", "data-card": card.id, "data-kind": card.kind, "data-github": card.task, "data-merges": String(GitHubActions.acceptItems(card, githubWalked(card), [], githubFlags(card)).items.length > 1), "data-stale": "false", "aria-label": `GitHub ${card.kind} card ${card.task}`}, head, body);
    paint(article, card.id);
    return article;
  }

  /**
   * @param {Object} card the GitHub card in focus mode.
   * @param {Object[]} files its files.
   * @returns {HTMLElement} the summary page: per file its verdict and comments, then one button: Approve with the
   * comments (Approve + merge once every file holds a verdict and the PR may merge), or once a file is flagged Request
   * changes, whose sheet opens with the flagged files; the comments go as review comments of that one passkey-signed
   * review.
   */
  function githubFocusSummary(card, files) {
    const verdicts = judgedOf(card);
    const marks = marksOf(card);
    const rows = files.map((file) => h("li", {class: "match-focus-row", "data-verdict": verdicts.get(file.path) || "open", "data-path": file.path},
      h("div", {class: "row"}, pill(FOCUS_VERDICTS[verdicts.get(file.path) || ""][0], FOCUS_VERDICTS[verdicts.get(file.path) || ""][1]), h("code", {class: "path"}, revealed(file.path))),
      marks.some((mark) => mark.path === file.path) ? h("ul", {class: "match-focus-comments"}, marks.filter((mark) => mark.path === file.path).map((mark) => h("li", {}, revealed(markLine(mark))))) : null));
    const flagged = files.some((file) => verdicts.get(file.path) === "flag");
    const verdict = flagged ? "reject" : "accept";
    const word = flagged ? GitHubActions.WORDS[GitHubActions.verdictAction(card, verdict)] : GitHubActions.acceptWord(card, githubWalked(card), githubFlags(card));
    const comments = card.kind === "pr" ? GitHubActions.reviewComments(card, marks).length : 0;
    const words = comments ? `${word} with ${GitHubActions.commentWords(comments)}` : word;
    const decide = () => {
      matchFocusQuit();
      (flagged ? githubReject : githubAccept)(card);
    };
    return h("section", {class: "match-focus-summary", "aria-label": "Summary"}, h("h3", {}, "Summary"), h("ol", {class: "match-focus-rows"}, rows),
      h("div", {class: "actions"}, githubLinks(card), h("button", {type: "button", class: `btn ${flagged ? "danger" : "primary"} match-focus-decide`, "data-verdict": verdict, ...named(words, `${words}: one passkey signs the review`), on: {click: decide}}, icon(flagged ? "bi-x-lg" : "bi-check-lg"), words),
        btn("Read", "btn soft match-focus-read", () => {
          matchFocusQuit();
          githubMarkRead(card);
        })));
  }

  /**
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @returns {HTMLElement} its list row: kind, board column (127), checks, review, waits, open threads and labels, the title linking to GitHub, the author as githubAuthor() names it (148), and for
   * infinito-nexus/core and its forks a MIG link for the image pins.
   */
  function githubItem(row) {
    const [kindName, kindTone] = GitHubInbox.KINDS[row.kind] || [row.kind, "neutral"];
    const checks = Object.hasOwn(GitHubInbox.CHECKS, row.checks) ? GitHubInbox.CHECKS[row.checks] : null;
    const waits = row.waits.map((wait) => pill(GitHubInbox.WAITS[wait] || wait, "warn"));
    const link = h("a", {class: "btn small soft gh-link", "data-link": "github", href: row.url, target: "_blank", rel: "noopener noreferrer", ...named("GitHub", revealed(`Open ${row.task} on GitHub (new tab)`))}, icon("bi-github"), "GitHub");
    const mig = row.mig ? h("a", {class: "btn small soft gh-link", "data-link": "mig", href: row.mig, target: "_blank", rel: "noopener noreferrer", ...named("MIG", revealed(`Open the Infinito detail of ${row.task} in MIG: image pins (new tab)`))}, icon("bi-diagram-3"), "MIG") : null;
    const age = row.created === null ? null : h("span", {class: "muted gh-age", title: `Opened ${absolute.format(stampOf(row.created))}`}, GitHubInbox.ageText(nowSeconds() - row.created));
    const column = Kanban.flowColumn(row);
    const status = h("span", {class: "pill gh-column", "data-column": column, "data-tone": "neutral", title: `Board column: ${Kanban.FLOW.find(([id]) => id === column)[1]}`}, Kanban.FLOW.find(([id]) => id === column)[1]);
    return h("li", {class: "task-row gh-row", "data-github": row.task, "data-kind": row.kind, "data-column": column},
      h("div", {class: "head-row"}, h("code", {class: "task-id"}, revealed(row.task)), pill(kindName, kindTone), status, row.draft ? pill("draft", "neutral") : null,
        checks ? pill(checks[0], checks[1]) : null, row.review ? pill(row.review.toLowerCase().replace(/_/g, " "), row.review === "APPROVED" ? "ok" : "info") : null, waits, githubLabelPills(row),
        row.skipped ? h("span", {class: "pill gh-skipped", "data-tone": "neutral", "data-skipped": row.skipped, title: revealed(`Skipped by the rule ${row.skipped}: kept out of Match, still listed here`)}, revealed(`skipped by ${row.skipped}`)) : null, h("span", {class: "spacer"}), age),
      h("a", {class: "linkish gh-title", href: row.url, target: "_blank", rel: "noopener noreferrer", title: revealed(`Open ${row.task} on GitHub (new tab)`)}, revealed(row.title)),
      h("div", {class: "task-meta"}, h("span", {class: "who", "data-person": (githubPerson(row.worker) || {}).id || null, "data-tip": revealed(githubAuthor(row.worker))}, revealed(githubAuthor(row.worker))), row.branch ? h("code", {title: revealed(`${row.branch} into ${row.base}`)}, revealed(row.branch)) : null, link, mig));
  }

  const SKIP_DAYS = "days";

  /**
   * @param {string} until a skip rule's until.
   * @returns {string} how the Controls list names it: "3 days" for 3d, else its GitHubMatch.UNTILS label.
   */
  function untilWords(until) {
    const days = GitHubMatch.untilDays(until);
    if (days !== null) {
      return days === 1 ? "1 day" : `${days} days`;
    }
    const found = GitHubMatch.UNTILS.find(([key]) => key === until);
    return found ? found[1] : until;
  }

  /**
   * @param {Object[]} next the skip rules to store.
   * @param {string} words the toast once the hub stored them.
   */
  async function saveSkips(next, words) {
    if (await saveSettings({...settings, skips: next})) {
      toast(words, ["Match applies them at its next draw; Tasks tags what they skip."], true);
      drawSkips();
    }
  }

  /**
   * @param {Object|null} rule the rule to edit, null for a new one.
   * Opens the sheet with the rule's fields: name, a 128 filter (author:, label:, draft:, base:, checks:, age:, repo:
   * globs and the rest), a title regex the guard checks, until and on; Save stores it with the passkey.
   */
  function openSkipSheet(rule) {
    const rules = Array.isArray(settings.skips) ? settings.skips : [];
    const others = rules.filter((one) => !rule || one.name !== rule.name);
    const days = rule ? GitHubMatch.untilDays(rule.until) : null;
    const name = h("input", {class: "field", type: "text", value: rule ? rule.name : "", "aria-label": "Name", maxlength: 120, "data-history": "skip-name"});
    const q = h("input", {class: "field", type: "text", value: rule ? rule.q : "", placeholder: "kind:pr author:dependabot checks:red", "aria-label": "Filter", "data-history": "skip-filter"});
    const title = h("input", {class: "field", type: "text", value: rule ? rule.title : "", placeholder: "^chore\\(deps\\)", "aria-label": "Title regex", maxlength: GitHubMatch.TITLE_LIMIT, "data-history": "skip-title"});
    const until = h("select", {class: "field", "aria-label": "Until"}, GitHubMatch.UNTILS.map(([key, label]) => h("option", {value: key}, label)), h("option", {value: SKIP_DAYS}, "N days"));
    until.value = days !== null ? SKIP_DAYS : rule ? rule.until : "";
    const count = h("input", {class: "field", type: "number", min: 1, max: 365, value: String(days || 7), "aria-label": "Days"});
    const on = h("input", {type: "checkbox", checked: rule ? rule.on : true});
    const problem = h("p", {class: "muted gh-skip-problem", "aria-live": "polite"});
    const read = () => ({name: name.value.trim(), q: q.value.trim(), title: title.value, until: until.value === SKIP_DAYS ? `${Math.round(Number(count.value))}d` : until.value, on: on.checked,
      since: rule && rule.q === q.value.trim() && rule.title === title.value ? rule.since : Math.floor(nowSeconds())});
    const check = () => {
      count.hidden = until.value !== SKIP_DAYS;
      problem.textContent = GitHubMatch.ruleProblem(read(), others);
      return !problem.textContent;
    };
    const form = h("form", {class: "rule-form gh-skip-form", "aria-label": rule ? "Edit skip rule" : "New skip rule"},
      h("label", {}, "Name", name), h("label", {}, "Filter (Tasks query)", q), h("label", {}, "Title regex", title), h("label", {}, "Until", until, count), h("label", {class: "check"}, on, "on"),
      problem, h("button", {type: "submit", class: "btn primary"}, rule ? "Save rule" : "Add rule"));
    form.addEventListener("input", check);
    form.addEventListener("change", check);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!check()) {
        return;
      }
      const fresh = read();
      closeSheet();
      await saveSkips(rule ? rules.map((one) => (one.name === rule.name ? fresh : one)) : [...rules, fresh], `Skip rule saved: ${revealed(fresh.name)}`);
    });
    check();
    openSheet(rule ? `Skip rule: ${rule.name}` : "New skip rule", [h("p", {class: "muted"}, "A skip rule keeps matching GitHub items out of the Match deck; Tasks still lists them, tagged with the rule. Until brings an item back."), form], false);
    name.focus();
  }

  /**
   * @param {Object} rule a stored skip rule.
   * @param {number} skipped how many sampled items it skips now.
   * @returns {HTMLElement} its row: on or off, name, filter, title regex, until and the count, then Edit and Delete.
   */
  function skipRow(rule, skipped) {
    const rules = settings.skips;
    const flip = () => saveSkips(rules.map((one) => (one.name === rule.name ? {...one, on: !one.on} : one)), `Skip rule ${rule.on ? "off" : "on"}: ${revealed(rule.name)}`);
    return h("li", {class: "gh-skip", "data-skip": rule.name, "data-on": String(rule.on)},
      h("div", {class: "row"}, h("button", {type: "button", class: "btn small soft icon-only gh-skip-on", "aria-pressed": String(rule.on), "aria-label": rule.on ? "On" : "Off", "data-tip": `${revealed(rule.name)}: ${rule.on ? "on, a click switches it off" : "off, a click switches it on"}`, on: {click: flip}}, icon(rule.on ? "bi-toggle-on" : "bi-toggle-off")),
        h("strong", {}, revealed(rule.name)), pill(skipped === 1 ? "1 skipped now" : `${skipped} skipped now`, skipped ? "warn" : "neutral"), h("span", {class: "spacer"}),
        h("button", {type: "button", class: "btn small ghost icon-only gh-skip-edit", "aria-label": "Edit", "data-tip": `Edit ${revealed(rule.name)}`, on: {click: () => openSkipSheet(rule)}}, icon("bi-pencil")),
        h("button", {type: "button", class: "btn small ghost icon-only gh-skip-delete", "aria-label": "Delete", "data-tip": `Delete ${revealed(rule.name)}`, on: {click: () => saveSkips(rules.filter((one) => one.name !== rule.name), `Skip rule deleted: ${revealed(rule.name)}`)}}, icon("bi-trash3"))),
      h("p", {class: "muted gh-skip-what"}, rule.q ? h("code", {}, revealed(rule.q)) : null, rule.title ? h("code", {}, revealed(`title ~ /${rule.title}/`)) : null, h("span", {}, `until ${untilWords(rule.until).toLowerCase()}`)));
  }

  /**
   * Fills the skip rules section of Controls › Rules while it shows: one row per rule with its live count,
   * then New skip rule.
   */
  function drawSkips() {
    const host = githubView.skips;
    if (!host || !host.isConnected) {
      return;
    }
    const rules = Array.isArray(settings.skips) ? settings.skips : [];
    const rows = githubView.data ? githubDeck().rows : [];
    host.replaceChildren(
      h("p", {class: "muted"}, "Skip rules keep GitHub items out of the Match deck by a Tasks filter and a title regex; Tasks keeps them with a skipped-by tag. The first matching rule wins."),
      rules.length ? h("ol", {class: "gh-skips"}, rules.map((rule) => skipRow(rule, rows.filter((row) => row.skipped === rule.name).length))) : h("p", {class: "muted"}, "No skip rule: every GitHub item that waits on you is a card."),
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn soft icon-only gh-skip-new", "aria-label": "New skip rule", "data-tip": "New skip rule", on: {click: () => openSkipSheet(null)}}, icon("bi-plus-lg")), rules.length >= GitHubMatch.RULES_LIMIT ? h("span", {class: "muted"}, `At most ${GitHubMatch.RULES_LIMIT} rules.`) : null));
  }

  /**
   * @returns {HTMLElement} the host of the skip rules section, drawn now and after each GitHub sample.
   */
  function githubSkipsSection() {
    githubView.skips = h("div", {class: "stack gh-skips-host"});
    window.setTimeout(() => {
      drawSkips();
      needGithub();
    }, 0);
    return h("div", {class: "stack"}, githubView.skips, githubBlockingForm());
  }

  /**
   * @param {string} text what the operator typed: labels split by commas.
   * @returns {string[]} the trimmed labels, the first spelling of each regardless of case, in typed order.
   */
  function githubBlockingOf(text) {
    const seen = new Set();
    return String(text).split(",").map((label) => label.trim()).filter((label) => label && !seen.has(label.toLowerCase()) && seen.add(label.toLowerCase()));
  }

  /**
   * @returns {HTMLElement} the blocking labels form beside the skip rules (requirement 155): the labels comma separated,
   * matched regardless of case; Save stores them with the passkey, an empty field stores none.
   */
  function githubBlockingForm() {
    const field = h("input", {class: "field", type: "text", value: githubBlocking().join(", "), placeholder: "blocked, do not merge, wip", "aria-label": "Blocking labels", maxlength: 1000, "data-history": "github-blocking"});
    const form = h("form", {class: "rule-form gh-blocking-form", "aria-label": "Blocking labels"},
      h("label", {}, "Blocking labels, comma separated: tinted red on GitHub cards, Merge asks first", field),
      h("button", {type: "submit", class: "btn soft icon-only gh-blocking-save", "aria-label": "Save labels", "data-tip": "Save labels, signed with the passkey"}, icon("bi-floppy")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const next = githubBlockingOf(field.value);
      if (await saveSettings({...settings, blocking_labels: next})) {
        field.value = next.join(", ");
        toast("Blocking labels saved", [next.length ? next.join(", ") : "None: Merge asks only about open threads."], true);
        drawMatch(false);
      }
    });
    return form;
  }

  /**
   * @param {Object[]} rows shownGithub().
   * @returns {HTMLElement|null} the GitHub section of the Tasks list with the last sample time; null without rows.
   */
  function githubSection(rows) {
    if (!rows.length) {
      return null;
    }
    const found = GitHubInbox.stats(githubView.data, nowSeconds());
    return h("section", {class: "gh-rows", "aria-label": "GitHub"},
      h("h3", {class: "group-title"}, "GitHub", counter(rows.length), h("span", {class: "spacer"}), found.sampled === null ? null : h("span", {class: "muted"}, "sampled ", when(found.sampled))),
      h("ol", {class: "task-list"}, rows.map(githubItem)));
  }

  /**
   * @param {string} query the filter the Tasks list opens with.
   */
  function openGithubTasks(query) {
    adoptTaskQuery(query);
    go("tasks", "list");
  }

  /**
   * @returns {HTMLElement} the GitHub summary of the Home tile and the Resources panel: open PRs, issues, waiting on me
   * and the oldest age, each count opening the Tasks list filtered by its source, then the last sample time, why a
   * sample failed or waited, and githubSources().
   */
  function githubSummary() {
    if (githubView.data === null) {
      return emptyState("GitHub", "The tile fills in on the next poll.");
    }
    const found = GitHubInbox.stats(githubView.data, nowSeconds());
    const cell = (key, label, value, query) => h("button", {type: "button", class: "gh-stat", "data-stat": key, ...named(label, `${label}: ${value}; open them on the Tasks list`), on: {click: () => openGithubTasks(query)}},
      h("strong", {}, String(value)), h("span", {}, label));
    const note = found.error ? `Last sample failed: ${found.error}` : found.skipped ? `Last sample waited: ${found.skipped}` : "";
    return h("div", {class: "gh-summary", "data-github-summary": ""},
      h("div", {class: "gh-stats"}, cell("prs", "Open PRs", found.prs, "from:prs"), cell("issues", "Issues", found.issues, "from:issues"), cell("waiting", "Waiting on me", found.waiting, "from:github"),
        h("div", {class: "gh-stat", "data-stat": "oldest", title: "The age of the oldest open PR or issue"}, h("strong", {}, GitHubInbox.ageText(found.oldest)), h("span", {}, "Oldest"))),
      h("p", {class: "muted gh-sampled"}, found.sampled === null ? "Not sampled yet" : h("span", {}, "Sampled ", when(found.sampled))),
      note ? h("p", {class: "muted gh-note", "data-note": ""}, revealed(note)) : null, githubSources());
  }

  /**
   * @returns {HTMLElement|null} the owners and sources of the host file, read-only: the hub cannot change them, and the
   * copy button hands the operator row that rewrites them on the host; null before the first sample.
   */
  function githubSources() {
    const host = githubView.data && githubView.data.host;
    if (!host || !host.command) {
      return null;
    }
    const words = `Owners ${host.owners.join(", ")}; sources ${host.sources.join(", ") || "none"}. Set on the host only: run the operator command after editing it.`;
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(host.command);
        toast("Copied", ["Run it as an operator row on the host; the next sample uses it."], true);
      } catch {
        toast("Not copied", ["The browser refused the clipboard."], false);
      }
    };
    return h("div", {class: "gh-sources", "data-github-sources": ""}, h("p", {class: "muted"}, revealed(words)), commandChip(host.command),
      h("button", {type: "button", class: "btn small ghost gh-sources-copy", ...named("Copy operator command", "Copy: the operator row that changes the sources on the host"), on: {click: copy}}, icon("bi-clipboard"), "Copy operator command"));
  }

  /**
   * @returns {Object} {panel, summary, legend, plot}: the GitHub panel of Resources, the summary above the counts and
   * the age drawn over the chosen window.
   */
  function githubPanel() {
    const summary = h("div", {class: "gh-panel-summary"});
    const legend = h("div", {class: "res-legend"});
    const plot = h("div", {class: "res-plot gh-plot"});
    const panel = h("section", {class: "card res-panel res-github", "data-panel": "resources-github", "aria-label": "GitHub"},
      h("div", {class: "res-head", "data-legend-slot": ""}, h("span", {class: "res-title", title: "GitHub", "aria-label": "GitHub"}, icon("bi-github")), h("span", {class: "acc-title"}, "GitHub"), legend), summary, plot);
    githubView.dom = {panel, summary, legend, plot};
    return githubView.dom;
  }

  async function fetchGithubHistory() {
    githubView.historyKey = resourceKey();
    try {
      const response = await fetch(`/api/github/history?${windowQuery()}`, {cache: "no-store"});
      if (response.ok) {
        githubView.history = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    drawGithubPanel();
  }

  /**
   * Draws the GitHub panel while Resources shows it: the summary, then the open PRs, issues and waits on the left
   * axis and the oldest age in days on the right over the window the history answer covers.
   */
  function drawGithubPanel() {
    const dom = githubView.dom;
    if (!dom || !dom.panel.isConnected || dom.panel.hidden) {
      return;
    }
    needGithub();
    if (githubView.historyKey !== resourceKey()) {
      fetchGithubHistory();
    }
    dom.summary.replaceChildren(githubSummary());
    const data = githubView.history;
    if (!data) {
      dom.plot.replaceChildren(h("p", {class: "muted"}, "Reading the GitHub history …"));
      return;
    }
    const span = {from: data.since, to: Math.max(data.until, data.since + 60)};
    const lines = GitHubInbox.series(data.points, span);
    const box = dom.plot.getBoundingClientRect();
    const size = {width: Math.round(box.width), height: Math.round(box.height)};
    dom.legend.replaceChildren(...GITHUB_LINES.map(([key, label, tone]) => h("span", {class: `legend-chip ${tone}`, "data-series": key}, label)));
    const frame = resourceFrame({kind: "github", label: "GitHub: open PRs, issues, waits and the oldest age"}, span, size, true);
    const top = Math.max(1, ...["prs", "issues", "waiting"].flatMap((key) => lines[key].map(([, value]) => value)));
    const left = resourceScale(frame, [0, top], compactCount, "left");
    const days = Math.max(1, ...lines.age.map(([, value]) => value));
    const right = resourceScale(frame, [0, Math.ceil(days)], (value) => `${value} d`, "right");
    for (const [key, label, tone] of GITHUB_LINES) {
      const y = key === "age" ? right : left;
      if (lines[key].length) {
        frame.svg.append(s("path", {class: `res-sum ${tone}`, "data-series": key, "data-points": lines[key].length, d: resourceSteps(frame, y, lines[key])}, s("title", {}, label)));
      }
    }
    dom.plot.replaceChildren(...(resourceSmall(size) ? [] : [frame.svg]));
  }
