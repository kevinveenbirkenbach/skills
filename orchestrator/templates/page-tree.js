  const chip = (name, label, tone, count) => h("span", {class: "state", "data-tone": tone, role: "img", ...named(label)}, icon(name), count === undefined ? null : String(count));

  function branchStates(entry) {
    return [
      entry.state === "merged-clean" || entry.merged_by ? chip("bi-sign-merge-left", `merged${entry.merged_by ? ` by ${entry.merged_by}` : ""}${entry.merged_into ? ` into ${entry.merged_into}` : ""}`, "ok") : null,
      entry.state === "unmerged" ? chip("bi-signpost-split", "not merged", "neutral") : null,
      entry.state === "protected" ? chip("bi-shield-lock", "protected", "violet") : null,
      entry.state === "stale" ? chip("bi-hourglass-bottom", "stale", "warn") : null,
      entry.ahead && entry.upstream ? chip("bi-cloud-upload", `${entry.ahead} commits unpushed`, "info", entry.ahead) : null,
      entry.behind ? chip("bi-arrow-down-circle", `${entry.behind} commits behind`, "warn", entry.behind) : null,
      entry.gone ? chip("bi-cloud-slash", "upstream gone", "bad") : null,
      !entry.upstream && !entry.gone ? chip("bi-cloud-slash", "no upstream", "neutral") : null,
      entry.skip ? chip("bi-slash-circle", `gc skips: ${entry.skip}`, "bad") : null,
    ];
  }

  function worktreeStates(wt) {
    const counts = [wt.staged, wt.unstaged, wt.untracked];
    const changed = counts.every((value) => typeof value === "number") ? counts.reduce((sum, value) => sum + value, 0) : undefined;
    return [
      wt.state === "clean" ? chip("bi-check-circle", "clean", "ok") : null,
      wt.state === "changed" ? chip("bi-pencil-square", changed === undefined ? "uncommitted changes" : `not committed: ${wt.staged} staged, ${wt.unstaged} changed, ${wt.untracked} new`, "warn", changed) : null,
      wt.state === "missing" ? chip("bi-question-circle", "worktree missing", "neutral") : null,
      wt.locked ? chip("bi-lock-fill", `locked: ${wt.locked}`, "warn") : null,
    ];
  }

  const FORGE_UNAVAILABLE = "forge unavailable";
  const deletableNow = (entry) => Boolean(entry.cleanup) && (tree.data.delete_ready === true || entry.token_free === true);
  const tokenLocked = (entry) => tree.data.delete_ready !== true && entry.state === "merged-clean" && !entry.held && !entry.kept && (entry.cleanup ? entry.token_free !== true : entry.skip === FORGE_UNAVAILABLE);

  function deleteButton(entry) {
    if (entry.held) {
      return h("span", {class: "hint held", title: entry.held}, chip("bi-folder-symlink", entry.held, "neutral"));
    }
    if (entry.kept) {
      return h("span", {class: "hint kept", title: entry.kept}, chip("bi-sign-merge-left", entry.kept, "neutral"));
    }
    if (!entry.cleanup) {
      return tokenLocked(entry) ? chip("bi-key", "token needed", "warn") : null;
    }
    const ready = deletableNow(entry);
    const hint = ready ? `Delete: remove ${entry.name} locally, after dry run and signature` : `Delete blocked: ${tree.data.delete_reason || "delete_ready is false"}`;
    const button = iconBtn("bi-trash3", "Delete", "btn small danger", () => deleteDialog([entry.cleanup]), hint);
    button.disabled = !ready;
    return h("span", {class: "hint", title: hint}, button, ready ? null : chip("bi-key", "token needed", "warn"));
  }

  async function storeToken() {
    const result = await sendJson("/api/cleanup/token", {});
    toast(result.ok ? "Token: operator row added" : "Token: no operator row", result.ok && result.data ? [result.data.task] : fail(result), result.ok);
  }

  function deleteAll() {
    const branches = (tree.data.repos || []).flatMap((repo) => repo.branches);
    const items = branches.filter(deletableNow).map((entry) => entry.cleanup);
    const waiting = branches.filter(tokenLocked);
    const locked = waiting.filter((entry) => entry.cleanup).map((entry) => entry.cleanup);
    const preview = (key) => (tree.data.repos || []).flatMap((repo) => repo.branches.filter((entry) => entry[key]).map((entry) => ({repository: repo.path, branch: entry.name, tip: entry.head})));
    const held = preview("held");
    const kept = preview("kept");
    const ready = items.length > 0;
    const hint = !ready && tree.data.delete_ready !== true ? `Delete all merged blocked: ${tree.data.delete_reason || "delete_ready is false"}` : items.length ? `Delete all merged: ${items.length} branches after dry run and signature` : "Delete all merged: no merged branch without a skip reason";
    const button = iconBtn("bi-trash3-fill", "Delete all merged", "btn small danger", () => deleteDialog(items, locked, held, kept), hint);
    const gate = whyOff(button);
    gate.set(ready ? "" : hint, hint);
    const blocked = tree.data.delete_ready === true ? "" : `Delete blocked: ${tree.data.delete_reason || "delete_ready is false"}`;
    return h("span", {class: "hint cleanup-row"}, gate.root, items.length ? counter(items.length) : null,
      blocked ? h("span", {class: "pill delete-blocked", "data-tone": "warn", role: "img", ...named("Delete blocked", blocked)}, icon("bi-shield-lock")) : null,
      waiting.length ? chip("bi-key", `${waiting.length} token needed`, "warn", waiting.length) : null,
      held.length ? chip("bi-folder-symlink", `${held.length} held by a worktree: use branch gc`, "neutral", held.length) : null,
      kept.length ? chip("bi-sign-merge-left", `${kept.length} kept by the --local dry run: see each dry run`, "neutral", kept.length) : null,
      tree.data.delete_ready !== true ? iconBtn("bi-key-fill", "Store token", "btn small soft", storeToken, "Store token: add the operator row that stores the GitHub token in the Secret Service") : null);
  }

  function leafRow(holder, found) {
    return h("li", {class: "leaf", "data-item": `artifact:${artifactRef(`artefact:${holder}\u0000${found.task}\u0000${found.ref}`)}`},
      h("span", {class: "state", "data-tone": found.ended ? "warn" : "neutral", role: "img", ...named(found.kind)}, icon(ARTEFACT_ICONS[found.kind] || "bi-paperclip")),
      h("code", {}, found.ref), h("span", {class: "muted"}, found.task), found.ended ? pill("task ended", "warn") : null);
  }

  function openWork(wt) {
    return wt.open_work.length ? chip("bi-lightning-charge", `open work: ${wt.open_work.map((reason) => (WORK_CHIPS[reason] || [null, reason])[1]).join(", ")}`, "warn", wt.open_work.length) : null;
  }

  const ownerOf = (wt) => (wt.workers.length ? h("span", {class: "who"}, wt.workers.map((name) => agentLink(name))) : h("span", {class: "muted"}, "nobody"));
  const reviewMarks = (review) => (review ? [status(review.status), review.gate ? pill(review.gate === "pass" ? "Gate green" : "Gate red", review.gate === "pass" ? "ok" : "bad") : null] : null);
  const leavesOf = (wt) => (wt.artefacts && wt.artefacts.length ? h("ul", {class: "leaves", "aria-label": "Artifacts"}, wt.artefacts.map((found) => leafRow(`wt:${wt.path}`, found))) : null);

  function worktreeRow(wt) {
    return h("div", {class: wt.open_work.length ? "wt open-work" : "wt", "data-open-work": wt.open_work.join(" ") || null, "data-item": `artifact:${artifactRef(`wt:${wt.path}`)}`},
      h("div", {class: "wt-head"},
        h("span", {class: "lights"}, lightCell(BranchLights.worktreeLight(wt))),
        h("span", {class: "states"}, worktreeStates(wt), openWork(wt)),
        h("code", {}, wt.path),
        h("span", {class: "muted", title: wt.head}, wt.head.slice(0, 10)),
        ownerOf(wt), reviewMarks(wt.review), copyButton(wt.path)),
      flowLine(wt.flow, wt.branch), leavesOf(wt));
  }

  function resultOf(repo, entry) {
    const found = (tree.data.cleanups || []).flatMap((result) => result.items.map((item) => ({...item, finished: result.finished}))).filter((item) => item.repository === repo.path && item.branch === entry.name);
    return found.length ? found[found.length - 1] : null;
  }

  const RESULT_CHIPS = {done: ["bi-check2-all", "deleted", "ok"], gone: ["bi-question-octagon", "gone", "warn"], refused: ["bi-x-octagon", "refused", "bad"], failed: ["bi-exclamation-triangle", "failed", "bad"]};

  function resultChip(result) {
    const [name, label, tone] = RESULT_CHIPS[result.status] || RESULT_CHIPS.failed;
    return chip(name, `${label}${result.reason ? `: ${result.reason}` : ""}`, tone);
  }

  function branchRow(repo, entry, glance) {
    const result = resultOf(repo, entry);
    return h("div", {class: "branch-row", "data-item": `artifact:${artifactRef(`branch:${repo.path}\u0000${entry.name}`)}`},
      h("div", {class: "branch-name"}, h("span", {class: "lights"}, BranchLights.lights(entry).map(lightCell)), h("strong", {}, entry.name), h("span", {class: "states"}, branchStates(entry)), entry.upstream ? h("span", {class: "muted"}, `↔ ${entry.upstream}`) : null,
        h("span", {class: "muted", title: entry.head}, entry.head.slice(0, 10)), result ? resultChip(result) : null, h("span", {class: "spacer"}), gateChips(repo.path, entry.name), glance ? null : deleteButton(entry)),
      entry.worktrees.map(worktreeRow));
  }

  const artCell = (column, ...children) => h("span", {class: `art-cell art-${column}`}, ...children);

  function branchLine(repo, entry, glance) {
    const result = resultOf(repo, entry);
    const owners = {workers: [...new Set(entry.worktrees.flatMap((wt) => wt.workers))]};
    return h("div", {class: "flat-row art-line", "data-item": `artifact:${artifactRef(`branch:${repo.path}\u0000${entry.name}`)}`},
      artCell("light", h("span", {class: "lights"}, BranchLights.lights(entry).map(lightCell))), artCell("ref", h("strong", {title: entry.name}, entry.name)),
      artCell("counters", h("span", {class: "states"}, branchStates(entry))), artCell("path", entry.upstream ? h("span", {class: "muted", title: entry.upstream}, `↔ ${entry.upstream}`) : null),
      artCell("commit", h("span", {class: "muted", title: entry.head}, entry.head.slice(0, 10))), artCell("owner", ownerOf(owners)),
      artCell("actions", result ? resultChip(result) : null, gateChips(repo.path, entry.name), glance ? null : deleteButton(entry)));
  }

  function worktreeLine(entry, wt, light) {
    const sub = [flowLine(wt.flow, wt.branch), leavesOf(wt)].filter(Boolean);
    return h("div", {class: wt.open_work.length ? "flat-row art-line open-work" : "flat-row art-line", "data-open-work": wt.open_work.join(" ") || null, "data-item": `artifact:${artifactRef(`wt:${wt.path}`)}`},
      artCell("light", lightCell(light)), artCell("ref", h("strong", {title: entry.name}, entry.name)),
      artCell("counters", h("span", {class: "states"}, worktreeStates(wt), openWork(wt))), artCell("path", commandChip(wt.path, "art-path")),
      artCell("commit", h("span", {class: "muted", title: wt.head}, wt.head.slice(0, 10))), artCell("owner", ownerOf(wt)),
      artCell("actions", reviewMarks(wt.review), copyButton(wt.path)),
      sub.length ? h("div", {class: "art-sub"}, sub) : null);
  }

  /**
   * @param {function(...string): boolean} hit the filter test of treeCards().
   * @param {boolean} glance as treeCards() takes it.
   * @param {string} kind "branches" or "worktrees".
   * @param {Set<string>|null} only as treeCards() takes it.
   * @returns {count, nodes}: one card listing every matching branch or worktree (with its branch) in fixed columns,
   * grouped under one label per repository by ArtLists.grouped: worst traffic light first, then the path.
   */
  function flatCards(hit, glance, kind, only) {
    const kept = (id) => !only || only.has(id);
    const rows = [];
    for (const repo of tree.data.repos) {
      for (const entry of repo.branches) {
        if (kind === "branches" && hit(repo.name, entry.name) && kept(`branch:${repo.path}\u0000${entry.name}`)) {
          rows.push({repo: repo.name, key: entry.name, tone: BranchLights.worst(BranchLights.lights(entry)), draw: () => branchLine(repo, entry, glance)});
        }
        for (const wt of kind === "worktrees" ? entry.worktrees : []) {
          if (hit(repo.name, entry.name, wt.path, ...wt.workers) && kept(`wt:${wt.path}`)) {
            const light = BranchLights.worktreeLight(wt);
            rows.push({repo: repo.name, key: wt.path, tone: light.tone, draw: () => worktreeLine(entry, wt, light)});
          }
        }
      }
    }
    if (!rows.length) {
      return {count: 0, nodes: [emptyState("Nothing found", `No ${kind === "branches" ? "branch" : "worktree"} matches the filter.`)]};
    }
    const [, label, name] = ART_LISTS.find(([id]) => id === kind);
    const groups = ArtLists.grouped(rows, BranchLights.RANK).map((group) => h("section", {class: "art-group", "data-repo": group.repo, "aria-label": group.repo},
      h("div", {class: "art-group-label"}, icon("bi-git"), h("span", {title: group.repo}, group.repo), counter(group.rows.length)), group.rows.map((row) => row.draw())));
    return {count: rows.length, nodes: [h("div", {class: `card repo flat art-list art-${kind}`}, h("div", {class: "flat-head"}, icon(name), h("strong", {}, label), counter(rows.length)), groups)]};
  }

  function drawTree() {
    if (!tree.dom) {
      return;
    }
    if (!tree.data || tree.data.error) {
      treeCount(null, 0);
      tree.dom.removeAll.replaceChildren();
      tree.dom.list.replaceChildren(emptyState(tree.busy || !tree.data ? "Reading repositories …" : "No tree", tree.data ? tree.data.error : "pkgmgr writes the tree every minute while this page is open."));
      return;
    }
    tree.dom.removeAll.replaceChildren(deleteAll());
    tree.dom.apply.replaceChildren(gateApply() || "");
    const shown = treeCards(tree.q.trim().toLowerCase(), false, tree.kind, artFilterOnly());
    treeCount(tree.data, shown.count);
    const counts = kindCounts(tree.data);
    document.querySelectorAll(".art-kinds button[data-kind]").forEach((button) => {
      button.querySelector(".kind-count").textContent = String(counts[button.dataset.kind]);
    });
    tree.dom.list.replaceChildren(...shown.nodes);
  }

  /**
   * @param {object} data the tree file.
   * @returns {HTMLElement} the summary chip's counts, each with what it means: the branches Delete all merged removes
   * now, those waiting for the GitHub token, those a worktree holds and those the --local dry run keeps, and why delete
   * is blocked.
   */
  function treeTally(data) {
    const branches = (data.repos || []).flatMap((repo) => repo.branches);
    const rows = [
      ["Deletable now", branches.filter(deletableNow).length],
      ["Waiting for the GitHub token", branches.filter(tokenLocked).length],
      ["Held by a worktree: use branch gc", branches.filter((entry) => entry.held).length],
      ["Kept by the --local dry run", branches.filter((entry) => entry.kept).length],
    ];
    return h("div", {}, h("dl", {class: "art-tally"}, rows.map(([label, count]) => h("div", {"data-tally": label}, h("dt", {}, label), h("dd", {}, String(count))))),
      data.delete_ready === true ? null : h("p", {class: "muted"}, `Delete blocked: ${data.delete_reason || "delete_ready is false"}`));
  }

  /**
   * @param q - the lower-case filter text, "" for all.
   * @param glance - true for the read-only copy a Home tile shows, without the delete buttons.
   * @param kind - "repos" (default) for the repository cards with forks under their upstream, "branches" or
   * "worktrees" for one flat list of that type, "flows" for the layered flow graphs of flowCards().
   * @param only - the node ids the filter menu keeps (ArtFilter.passing, 217), null for no such filter; with one, the
   * tasks without a worktree and the recently deleted branches stay out.
   * @returns {count, nodes}: how many repositories match and the cards of the tree view for them, the tasks without a
   * worktree and the recently deleted branches, or an empty state when nothing matches or, without a filter, when
   * pkgmgr names nothing.
   */
  function treeCards(q, glance, kind = "repos", only = null) {
    const hit = (...texts) => !q || texts.some((text) => String(text).toLowerCase().includes(q));
    if (kind === "flows") {
      return flowCards(hit, glance, only);
    }
    if (kind !== "repos") {
      return flatCards(hit, glance, kind, only);
    }
    const kept = (id) => !only || only.has(id);
    const links = RepoLinks.ordered(tree.data.repos);
    const placed = new Map(links.map((row) => [row.repo.path, row]));
    const repos = [];
    for (const repo of links.map((row) => row.repo).filter((one) => kept(`repo:${one.path}`))) {
      const branches = repo.branches.filter((entry) => hit(repo.name, entry.name, ...entry.worktrees.flatMap((wt) => [wt.path, ...wt.workers])) && kept(`branch:${repo.path}\u0000${entry.name}`));
      const detached = repo.detached.filter((wt) => hit(repo.name, wt.path, ...wt.workers) && kept(`wt:${wt.path}`));
      if (branches.length || detached.length) {
        repos.push({repo, branches, detached});
      }
    }
    const tasks = only ? [] : (tree.data.tasks || []).filter((task) => hit(task.task, task.title, ...task.artefacts.map((found) => found.ref)));
    const listed = new Set(tree.data.repos.flatMap((repo) => repo.branches.map((entry) => `${repo.path}\u0000${entry.name}`)));
    const gone = only ? [] : (tree.data.cleanups || []).flatMap((result) => result.items).filter((item) => !listed.has(`${item.repository}\u0000${item.branch}`) && hit(item.repository, item.branch));
    if (!repos.length && !tasks.length && !gone.length) {
      return {count: 0, nodes: [q || only ? emptyState("Nothing found", "No repository matches the filter.") : emptyState("No repository", "pkgmgr names no repository.")]};
    }
    const cards = repos.map(({repo, branches, detached}) => {
      const trees = repo.branches.flatMap((entry) => entry.worktrees).concat(repo.detached);
      const dirty = trees.filter((wt) => wt.dirty).length;
      const merged = repo.branches.filter((entry) => entry.cleanup).length;
      const busy = trees.filter((wt) => wt.open_work.length).length;
      const link = placed.get(repo.path) || {depth: 0, fork: null};
      const details = h("details", {class: "card repo", open: Boolean(q) || Boolean(only) || tree.open.has(repo.path), "data-item": `artifact:${artifactRef(`repo:${repo.path}`)}`, "data-ancestry": repo.path, "data-depth": String(link.depth)},
        h("summary", {"data-tip": `${repo.path}: open or fold its branches`}, h("span", {class: "lights"}, BranchLights.combined(repo.branches).map(lightCell)), icon("bi-git"), h("span", {}, repo.name),
          link.fork ? chip("bi-diagram-3", `fork of ${link.fork.upstream}`, link.fork.parent ? "info" : "neutral") : null,
          counter(`${repo.branches.length} branches`), counter(`${trees.length} worktrees`),
          dirty ? chip("bi-pencil-square", `${dirty} worktrees with changes`, "warn", dirty) : null, merged ? chip("bi-sign-merge-left", `${merged} merged, deletable`, "ok", merged) : null,
          busy ? chip("bi-lightning-charge", `${busy} worktrees with open work`, "warn", busy) : null),
        branches.map((entry) => branchRow(repo, entry, glance)),
        detached.length ? h("div", {class: "branch-row"}, h("div", {class: "branch-name"}, h("strong", {}, "detached HEAD")), detached.map(worktreeRow)) : null);
      details.style.setProperty("--depth", String(link.depth));
      details.addEventListener("toggle", () => {
        if (details.open) {
          tree.open.add(repo.path);
        } else {
          tree.open.delete(repo.path);
        }
      });
      return details;
    });
    const loose = tasks.length ? h("details", {class: "card repo", open: true}, h("summary", {}, icon("bi-card-checklist"), h("span", {}, "Tasks without a worktree"), counter(tasks.length)),
      tasks.map((task) => h("div", {class: "branch-row"}, h("div", {class: "branch-name"}, h("strong", {}, task.task), h("span", {class: "muted"}, task.title), status(task.status)),
        h("ul", {class: "leaves", "aria-label": "Artifacts"}, task.artefacts.map((found) => leafRow(`task:${task.task}`, found)))))) : null;
    const past = gone.length ? h("details", {class: "card repo", open: true}, h("summary", {}, icon("bi-trash3"), h("span", {}, "Recently deleted"), counter(gone.length)),
      gone.map((item) => h("div", {class: "branch-row", "data-result": item.status}, h("div", {class: "branch-name"}, h("strong", {}, item.branch), h("code", {}, item.repository), resultChip(item))))) : null;
    return {count: repos.length, nodes: [...cards, loose || "", past || ""]};
  }
