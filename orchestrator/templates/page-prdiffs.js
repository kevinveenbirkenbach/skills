  const GITHUB_SYNC_S = 300;
  const GITHUB_SYNC_AT = 30;
  const GITHUB_SYNC_RUNS_S = 90;
  const PR_SHA_SHOWN = 7;

  /**
   * @returns {number} the seconds since the host last asked GitHub: its timer runs by the clock, GITHUB_SYNC_AT seconds
   * past each full GITHUB_SYNC_S (systemd/kvb-orchestrator-github.timer).
   */
  const syncAge = () => (Math.floor(nowSeconds()) - GITHUB_SYNC_AT) % GITHUB_SYNC_S;

  /**
   * @returns {string} when a missing pull request diff is here, counted down to the next GitHub sync, which itself takes
   * up to GITHUB_SYNC_RUNS_S.
   */
  const syncWords = () => (syncAge() < GITHUB_SYNC_RUNS_S ? "Diff loads now" : `Diff loads in ${Dial.countdown(GITHUB_SYNC_S - syncAge())} min`);

  function syncTick() {
    document.querySelectorAll("[data-sync]").forEach((line) => {
      line.textContent = syncWords();
    });
  }

  /**
   * @returns {Node[]} the slowly turning hourglass, its sand run as far as the wait for the next GitHub sync, and the
   * countdown beside it.
   */
  function syncWait() {
    const glass = h("span", {class: "sync-glass", "aria-hidden": "true"}, glassFace());
    glass.style.setProperty("--match-refresh", `${GITHUB_SYNC_S}s`);
    glass.style.setProperty("--sync-age", `-${syncAge()}s`);
    return [glass, h("span", {"data-sync": ""}, syncWords())];
  }

  /**
   * @param {Object} card a card as /api/match serves it; pr_diffs, when present, holds one diff per pull request it
   * names.
   * @returns {Object} the card with the files of each ready pull request diff after its own files, each path its key
   * (prdiffs.py pr_diff()), name its path in the PR and pr its slug, its hashes in pr_hunks (MatchSeen.hashesOf());
   * the card itself while no diff holds a file.
   */
  function prJoined(card) {
    const diffs = Array.isArray(card.pr_diffs) ? card.pr_diffs : [];
    const joined = diffs.flatMap((diff) => diff.files.map((file) => ({...file, path: file.key, name: file.path, pr: diff.slug})));
    return joined.length ? {...card, files: [...(card.files || []), ...joined]} : card;
  }

  /**
   * @param {Object} card a card as /api/match serves it.
   * @returns {Object[]} one blocker per pull request it names whose diff is loading or failed: path its slug, waiting
   * why its diff is not here, in plain words.
   */
  const prWaiting = (card) => (Array.isArray(card.pr_diffs) ? card.pr_diffs : []).filter((diff) => diff.state !== "ready").map((diff) => ({path: diff.slug, waiting: diff.state === "error" ? `GitHub gave no diff of pull request ${diff.slug} (${diff.error}), the host asks again after 10 minutes` : `the diff of pull request ${diff.slug} is not here yet, it comes with the next GitHub sync`}));

  const prUnshown = (file) => Boolean(file.pr) && !file.patch;
  const prMute = (file) => prUnshown(file) && !file.capped && !(file.additions + file.deletions);

  /**
   * @param {Object} card the front card whose Accept was asked for.
   * @param {Object[]} unseen unseenOf() of it, at least one.
   * Leads the operator to the first of them, in the one view that counts it: its page in the Diff view, or for a file too
   * large for the card a toast with the way to GitHub on top, so no Accept sends them back to a page that counts nothing.
   */
  function leadToUnseen(card, unseen) {
    const [next] = unseen;
    const source = filesSource(card);
    if (source && !next.waiting) {
      FileMode.changed(fileModeView.views, fileModeKey(source, next.path), next, {mode: "diff"});
    }
    if (next.waiting || !openFocus(card, card.files.indexOf(next))) {
      toast(next.waiting ? "Accept: not possible yet" : "Accept: open its files first", [unseenWords(unseen)], false);
    } else if (prUnshown(next)) {
      toast("Accept: open this file on GitHub first", [`${next.name} is too large for the card. Its link on this page opens it on GitHub, and that counts as seen.`], false);
    }
  }

  /**
   * @param {Object} card the card of the file.
   * @param {Object} file a pull request file of prJoined().
   * @param {Node|string} words what the link shows.
   * @returns {HTMLElement} its link to the file on the pull request's Files tab on GitHub, in a new tab; opening it, by a
   * click or a middle click, counts a file the card cannot show (prUnshown()) seen (seenSync()), the one place the
   * operator can read it; the right button opens nothing and counts nothing.
   */
  const prFileLink = (card, file, words) => {
    const opened = () => (prUnshown(file) && fileHunks(card, file) ? seenSync(card, fileHunks(card, file)) : null);
    return h("a", {class: "path-link match-pr-file-link", href: file.url, target: "_blank", rel: "noopener noreferrer", ...named(`${revealed(file.name)} on GitHub`, `Open ${revealed(file.name)} of ${file.pr} on GitHub (new tab)`), on: {click: opened, auxclick: (event) => event.button === 1 && opened()}}, words);
  };

  /**
   * @param {Object} card the card of the file.
   * @param {Object} file a pull request file of prJoined().
   * @param {HTMLElement|null} marks the count of its comments, null for none.
   * @returns {HTMLElement} its summary: the status letter, its path in the pull request linking it on GitHub, the
   * too large note of a capped file, the comment count and its +/- counts.
   */
  function prFileHead(card, file, marks) {
    const tone = DIFF_TONES[file.status] || "neutral";
    const capped = file.capped ? h("span", {class: "note", title: "Too long to show in the card: open it on GitHub"}, icon("bi-arrows-collapse"), "too large") : null;
    return h("summary", {class: "diff-head"}, h("span", {class: "letter", "data-tone": tone}, file.status), prFileLink(card, file, h("code", {class: "path"}, revealed(file.name))), h("span", {class: "spacer"}), capped, marks,
      h("span", {class: "stat"}, h("span", {class: "add"}, `+${file.additions}`), h("span", {class: "del"}, `-${file.deletions}`)));
  }

  /**
   * @param {Object} card the card of the file.
   * @param {Object} file a pull request file of prJoined() without a patch.
   * @returns {HTMLElement} the line that sends it to GitHub: capped past the lines a card shows or left out by GitHub
   * for its size, and Accept waits until the operator opened it there, else it has no lines, as a picture (prMute()).
   */
  const prFileBody = (card, file) => h("p", {class: "muted match-pr-capped"}, file.capped ? "Too large to show here: " : "GitHub sent no patch for this file: ", prFileLink(card, file, "open it on GitHub"));

  /**
   * @param {Object} card a prJoined() card.
   * @returns {HTMLElement[]} one section per pull request diff in the card's order: its slug as the title linking the
   * pull request with base...sha, the red line "head moved to <sha>" once the PR's head is no longer the pinned one, and
   * its files in the card's diff viewer; the gh error or syncWait() in their place while it has none.
   */
  function prDiffSections(card) {
    const files = card.files || [];
    return (Array.isArray(card.pr_diffs) ? card.pr_diffs : []).map((diff) => {
      const own = files.filter((file) => file.pr === diff.slug);
      const target = diff.pinned || diff.head;
      const range = diff.base && target ? h("code", {class: "match-pr-range"}, `${diff.base}...${target.slice(0, PR_SHA_SHOWN)}`) : null;
      const link = h("a", {class: "match-pr-diff-link", href: diff.url, target: "_blank", rel: "noopener noreferrer", ...named(`Pull request ${diff.slug}`, `Open pull request ${diff.slug} on GitHub (new tab)`)}, icon("bi-github"), h("span", {}, diff.slug));
      const moved = diff.moved ? h("p", {class: "match-pr-moved", title: `The pull request's head is ${diff.head}, not the pinned ${diff.pinned}: the diff shows the pinned head, gh refuses the merge`}, icon("bi-exclamation-triangle"), `head moved to ${diff.head.slice(0, PR_SHA_SHOWN)}`) : null;
      const failed = diff.state === "error";
      const hint = failed ? "The operator's gh could not read this pull request; the host retries it after 10 minutes" : "The host asks GitHub every 5 minutes and fetches it on its next run";
      const body = diff.state !== "ready" ? h("p", {class: "match-pr-state", "data-state": diff.state, title: hint}, failed ? [icon("bi-exclamation-triangle"), diff.error] : syncWait())
        : own.length ? h("ol", {class: "match-files", "aria-label": `Files of ${diff.slug}: ${own.length}`}, own.map((file) => fileBlock(card, file, files.indexOf(file)))) : h("p", {class: "muted"}, "The pull request changes no file.");
      return h("section", {class: "match-pr-diff", "data-pr": diff.slug, "data-state": diff.state, "data-moved": String(Boolean(diff.moved))}, h("h3", {class: "match-pr-title"}, link, range), moved, body);
    });
  }

  /**
   * @param {Object} merge the runner preview of a card: kind merge or commit-tree, head, base, target, and error, the git
   * error line that kept the diff, "" for none.
   * @returns {HTMLElement} the line naming what the diff below shows, or its error in place of the diff.
   */
  function matchPreviewLine(merge) {
    const short = (oid) => oid.slice(0, 12);
    const tree = merge.kind === "commit-tree";
    const words = merge.error ? `${tree ? "No commit-tree diff" : "No merge preview"}: ${merge.error}`
      : tree ? `Commits tree ${short(merge.target)} onto parent ${short(merge.base)}` : `Brings in ${short(merge.base)} → ${short(merge.target)}, onto HEAD ${short(merge.head)}`;
    return h("p", {class: "match-merge", "data-kind": merge.kind, "data-error": String(Boolean(merge.error))}, icon(merge.error ? "bi-exclamation-triangle" : tree ? "bi-git" : "bi-sign-merge-left"), words);
  }
