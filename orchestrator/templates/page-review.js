  const REVIEW_FILE = ".review-file";

  const BOUND_STATUS = {A: "added", D: "deleted", M: "modified", R: "renamed"};
  const AGENT_PAGE = "Agent page (not signed)";

  /**
   * @param {Array|string|null} found diffOf() of the review's inbox item: the diff its grant signs.
   * @param {string} key the diffKey() of that item, whose hunks this browser signed before fold (seenOf()) unless the
   * file is risky, whose hub verdicts name when and where (verdictsOf()), and under which an opened file counts and
   * reaches the hub's seen memory (recordOpened()).
   * @param {Object|null} item that inbox item, null without one, whose pictures a file shows (imageBlock()).
   * @returns {Array|string|null} that diff as the file list the tree and diff panes draw, "loading" while it loads,
   * null without one; the panes show nothing but the diff the signature binds.
   */
  function boundList(found, key, item) {
    if (!Array.isArray(found)) {
      return found === "loading" ? found : null;
    }
    return found.map((file) => ({item, entry: file, path: file.path, old: file.from || null, status: BOUND_STATUS[file.status] || "", section: "", tags: [file.note, turnsExecutable(file) ? `mode ${file.mode}` : ""].filter(Boolean), added: file.additions, removed: file.deletions, detail: "", seen: DiffModes.risky(file) ? undefined : seenOf(key, file.path), verdicts: verdictsOf(key, file.path), key,
      lines: file.patch ? Diffs.rows(file.patch).map((row) => ({kind: row.kind, old: row.old, new: row.new, text: revealed(row.text)})) : []}));
  }

  function reviewOf(id) {
    const pending = state.reviews.find((review) => review.id === id);
    if (pending) {
      return pending;
    }
    const entry = stream.events.find((row) => row.kind === "review" && row.ref.id === id);
    return entry ? {id, title: entry.title, notes: entry.text, created_ts: entry.ts, worktree: entry.ref.worktree, branch: entry.ref.branch, tree: entry.ref.tree, gate: entry.ref.gate, score: entry.ref.score, status: entry.ref.status} : null;
  }

  function reviewSheet(id) {
    ui.review = id;
    ui.file = 0;
    drawReviewSheet();
  }

  function drawReviewSheet() {
    const review = reviewOf(ui.review);
    if (!review) {
      closeSheet();
      toast("Review no longer in the time range", [], false);
      return;
    }
    const item = state.inbox.find((entry) => entry.kind === "review" && entry.id === review.id);
    const ref = item ? keyOf(item) : null;
    const signed = item || review;
    const list = boundList(item ? diffOf(item) : null, item ? diffKey(item) : "", item || null);
    const treeNav = h("nav", {class: "card tree", "aria-label": "Changed files"}, treePane(list));
    const diff = h("section", {class: "card diff-pane", "aria-label": "Diff"}, diffPane(list, ref, signed.worktree));
    const notes = h("div", {class: "review-notes"}, ref ? feedbackList(ref) : null);
    const id = ui.review;
    const agentPage = h("section", {class: "agent-page", "aria-label": AGENT_PAGE}, h("p", {class: "muted"}, AGENT_PAGE),
      review.gate ? pill(review.gate === "pass" ? "Gate green" : "Gate red", review.gate === "pass" ? "ok" : "bad") : null,
      review.score ? h("span", {class: "muted"}, revealed(review.score)) : null,
      review.notes ? h("pre", {class: "notes"}, revealedLines(review.notes)) : null,
      h("a", {class: "btn ghost small", href: `/reviews/${encodeURIComponent(review.id)}/page`, target: "_blank", rel: "noopener noreferrer", ...named("Open the agent page", `${AGENT_PAGE}: open it in a new tab`)}, icon("bi-box-arrow-up-right"), "Open"));
    const head = h("article", {class: "card"},
      h("div", {class: "card-head"}, h("div", {}, h("p", {class: "muted"}, "submitted ", when(review.created_ts))), h("div", {class: "who"}, status(review.status || "pending"))),
      meta([["Repo", signed.worktree], ["Branch", signed.branch], ["Tree", (signed.tree || "").slice(0, 12), signed.tree]]),
      item ? handedOver(item) : null,
      notes,
      agentPage,
      h("div", {class: "actions"},
        h("span", {class: "spacer"}),
        item ? actionsFor(item).map((node) => {
          node.addEventListener("click", closeSheet);
          return node;
        }) : null));
    const split = h("div", {class: "split", "data-ref": ref, "data-to": item && item.to ? item.to : null}, treeNav, diff);
    if (ref) {
      markable(split, ".review-file tr[data-line]", (row) => {
        const picked = rowPick(row);
        if (picked) {
          markLines(picked);
        }
      });
    }
    openSheet(review.title, [head, split], true);
    ui.review = id;
    reviewDom = {tree: treeNav, diff, notes, ref, root: signed.worktree, item};
  }

  function repaintReview() {
    const stack = reviewDom && reviewDom.ref ? reviewDom.diff.querySelector(".review-stack") : null;
    const list = reviewDom && reviewDom.item ? boundList(diffOf(reviewDom.item), diffKey(reviewDom.item), reviewDom.item) : null;
    if (!Array.isArray(list)) {
      return;
    }
    if (!stack) {
      if (ui.review === reviewDom.item.id) {
        drawReviewSheet();
      }
      return;
    }
    const top = stack.scrollTop;
    const opened = [...stack.querySelectorAll(REVIEW_FILE)].map((file) => file.open);
    keepDrafts(stack, () => stack.replaceChildren(...list.map((file, index) => {
      const node = reviewFile(file, index, reviewDom.ref, reviewDom.root);
      node.open = opened[index];
      return node;
    })), diffView);
    stack.scrollTop = top;
    reviewDom.notes.replaceChildren(...[feedbackList(reviewDom.ref)].filter(Boolean));
  }

  function nest(entries) {
    const root = {dirs: new Map(), files: []};
    for (const [file, index] of entries) {
      const parts = file.path.split("/");
      let node = root;
      for (const part of parts.slice(0, -1)) {
        if (!node.dirs.has(part)) {
          node.dirs.set(part, {dirs: new Map(), files: []});
        }
        node = node.dirs.get(part);
      }
      node.files.push([file, index, parts[parts.length - 1]]);
    }
    return root;
  }

  function stat(file) {
    return h("span", {class: "stat"}, h("span", {class: "add"}, `+${file.added}`), h("span", {class: "del"}, `-${file.removed}`));
  }

  function markFile(index) {
    ui.file = index;
    for (const entry of reviewDom.tree.querySelectorAll(".file-entry")) {
      if (Number(entry.dataset.index) === index) {
        entry.setAttribute("aria-current", "true");
      } else {
        entry.removeAttribute("aria-current");
      }
    }
  }

  function pick(index) {
    const stack = reviewDom.diff.querySelector(".review-stack");
    const file = stack ? stack.querySelector(`${REVIEW_FILE}[data-index="${index}"]`) : null;
    if (file) {
      file.open = true;
      stack.scrollTop = file.offsetTop;
      markFile(index);
    }
  }

  function followScroll(stack) {
    openOnScroll(stack, REVIEW_FILE);
    const top = stack.getBoundingClientRect().top;
    const files = [...stack.querySelectorAll(REVIEW_FILE)];
    const shown = files.filter((file) => file.getBoundingClientRect().top <= top + 24).pop() || files[0];
    if (shown && Number(shown.dataset.index) !== ui.file) {
      markFile(Number(shown.dataset.index));
    }
  }

  function branch(node, list) {
    const items = [];
    for (const [name, child] of [...node.dirs].sort(([a], [b]) => a.localeCompare(b))) {
      let label = name;
      let inner = child;
      while (!inner.files.length && inner.dirs.size === 1) {
        const [[next, deeper]] = inner.dirs;
        label = `${label}/${next}`;
        inner = deeper;
      }
      items.push(h("li", {}, h("details", {open: true}, h("summary", {}, h("span", {class: "dir"}, `${label}/`)), branch(inner, list))));
    }
    for (const [file, index, name] of node.files.sort((a, b) => a[2].localeCompare(b[2]))) {
      const [letter, tone] = FILE_STATUS[file.status] || ["?", "neutral"];
      items.push(h("li", {}, h("button", {
        type: "button", class: "file-entry", "data-index": index, "aria-current": index === ui.file ? "true" : null,
        title: file.old ? `${file.old} → ${file.path}` : file.path, on: {click: () => pick(index)},
      }, h("span", {class: "letter", "data-tone": tone}, letter), h("span", {class: "name"}, name), stat(file))));
    }
    return h("ul", {class: "tree-list"}, items);
  }

  function treePane(list) {
    if (list === "loading") {
      return h("p", {class: "muted pad"}, "Loading file list …");
    }
    if (!Array.isArray(list) || !list.length) {
      return h("p", {class: "muted pad"}, "No file list. The full page shows all changes.");
    }
    const sections = [...new Set(list.map((file) => file.section))];
    return h("div", {}, sections.map((section) => h("div", {class: "tree-section"},
      sections.length > 1 ? h("h3", {class: "tree-title"}, SECTIONS[section] || section || "Files") : null,
      branch(nest(list.map((file, index) => [file, index]).filter(([file]) => file.section === section)), list))));
  }

  function diffRow(line) {
    if (line.kind === "hunk" || line.kind === "more") {
      return h("tr", {class: line.kind}, h("td", {colspan: 3}), h("td", {class: "code"}, line.text));
    }
    return h("tr", {class: line.kind, "data-line": line.new || line.old || null}, h("td", {class: "num"}, line.old), h("td", {class: "num"}, line.new), h("td", {class: "sign"}, SIGNS[line.kind] || " "), h("td", {class: "code"}, line.text));
  }

  function diffPane(list, ref, root) {
    if (!Array.isArray(list) || !list.length) {
      return h("p", {class: "muted pad"}, list === "loading" ? "Loading changes …" : "No diff available.");
    }
    const stack = h("div", {class: "review-stack"}, list.map((file, index) => reviewFile(file, index, ref, root)));
    stack.addEventListener("scroll", () => followScroll(stack), {passive: true});
    return stack;
  }

  /**
   * @param {Object} file a file of the review's file list.
   * @param {number} index its place in that list.
   * @param {string|null} ref the keyOf() of the review's inbox item, whose line comments its rows show; null when it
   * waits on nobody.
   * @param {string} root the review's worktree, whose file heads link to root/path.
   */
  function reviewFile(file, index, ref, root) {
    const [letter, tone] = FILE_STATUS[file.status] || ["?", "neutral"];
    const details = h("details", {class: "review-file", "data-index": index, "data-path": ref ? file.path : null, "data-open-key": file.key || null, "data-open-path": file.key ? file.path : null, open: index === ui.file},
      h("summary", {class: "diff-head"},
        h("span", {class: "letter", "data-tone": tone}, letter),
        pathCode(root, file.path, file.old ? `${file.old} → ${file.path}` : file.path),
        file.tags.map((tag) => pill(tag, "neutral")),
        h("span", {class: "spacer"}),
        stat(file)),
      file.detail ? h("p", {class: "muted pad"}, file.detail) : null,
      file.item ? imageBlock(file.item, file.entry, foldsOf(file.key, file.path).reason) : null,
      file.lines.length ? h("div", {class: "diff-wide"}, h("table", {class: "diff"}, h("tbody", {}, ref ? foldSeen(ref, file.path, withLineMarks(ref, file.path, file.lines.map(diffRow), true), file.seen, file.verdicts, 4) : file.lines.map(diffRow)))) : null);
    if (file.key) {
      details.addEventListener("toggle", () => {
        if (details.open) {
          recordOpened(file.key, file.path);
        }
      });
      if (index === ui.file) {
        recordOpened(file.key, file.path);
      }
    }
    return details;
  }
