  const CLEANUP_POLL = 2000;
  const CLEANUP_PATIENCE = 900000;
  const FLAG_CLASSES = {waits: "locked", holds: "held", keeps: "kept"};
  const RESULT_LABELS ={done: ["deleted", "ok"], gone: ["gone", "warn"], refused: ["refused", "bad"], failed: ["failed", "bad"]};

  function planOf(item) {
    const repo = (tree.data.repos || []).find((entry) => entry.path === item.repository);
    const entry = repo ? repo.branches.find((candidate) => candidate.name === item.branch) : null;
    return {repo, entry};
  }

  function lightCell(light) {
    return h("span", {class: "light", "data-light": light.key, "data-tone": light.tone, role: "img", ...named(`${light.symbol} ${light.label}`, `${light.hint}\nThis branch: ${light.label}`)});
  }

  function dryRow(item, flag) {
    const {repo, entry} = planOf(item);
    const lights = entry ? BranchLights.lights(entry) : [];
    const tone = lights.length ? BranchLights.worst(lights) : "neutral";
    const plan = (entry ? entry.plan : [`${item.branch} @ ${item.tip.slice(0, 12)}`]).map(revealed).join("\n");
    const reason = lights.filter((light) => light.tone === "bad").map((light) => `${light.symbol} ${light.label}`).join(" · ");
    const [waits, holds, keeps] = ["waits", "holds", "keeps"].map((name) => flag === name);
    const state = waits ? chip("bi-key", "token needed", "warn") : holds ? chip("bi-folder-symlink", "held by a worktree: not deleted here", "neutral") : keeps ? chip("bi-sign-merge-left", "kept by the --local dry run: not deleted here", "neutral")
      : tone === "bad" ? chip("bi-sign-stop", `not deleted: ${reason}`, "bad") : null;
    const node = h("tr", {class: flag ? `dry-run ${FLAG_CLASSES[flag]}` : "dry-run", "data-tone": tone, "data-token": flag === "waits" ? "needed" : null,
      "data-held": flag === "holds" && entry ? entry.held : null, "data-kept": flag === "keeps" && entry ? entry.kept : null},
    lights.length ? lights.map((light) => h("td", {}, lightCell(light))) : BranchLights.COLUMNS.map(() => h("td", {})),
    h("td", {class: "dry-branch", title: `${revealed(item.branch)}\n${plan}`}, h("code", {}, revealed(item.branch))), h("td", {}, state));
    return {repo: repo ? repo.name : item.repository, tone, node, deletable: !flag && tone !== "bad", item};
  }

  function dryTable(rows) {
    const head = h("tr", {}, BranchLights.COLUMNS.map(([key, symbol, hint]) => h("th", {scope: "col", "data-light": key, ...named(symbol, hint)}, symbol)), h("th", {scope: "col"}, "Branch"), h("th", {scope: "col"}));
    const byRepo = new Map();
    for (const row of [...rows].sort((a, b) => BranchLights.RANK[a.tone] - BranchLights.RANK[b.tone])) {
      byRepo.set(row.repo, [...(byRepo.get(row.repo) || []), row]);
    }
    return h("table", {class: "dry-runs", "aria-label": "Dry run"}, h("thead", {}, head),
      [...byRepo].map(([name, group]) => h("tbody", {}, h("tr", {class: "dry-repo"}, h("th", {colspan: BranchLights.COLUMNS.length + 2, scope: "rowgroup"}, revealed(name))), group.map((row) => row.node))));
  }

  function deleteDialog(items, locked = [], held = [], kept = []) {
    if (!items.length) {
      return;
    }
    const flagOf = (item) => (locked.includes(item) ? "waits" : held.includes(item) ? "holds" : kept.includes(item) ? "keeps" : "");
    const rows = [...items, ...locked, ...held, ...kept].map((item) => dryRow(item, flagOf(item)));
    const doomed = rows.filter((row) => row.deletable).map((row) => row.item);
    const count = (tone) => rows.filter((row) => (tone === "ok" ? BranchLights.RANK[row.tone] === BranchLights.RANK.ok : row.tone === tone)).length;
    const summary = h("div", {class: "dry-summary row"}, pill(`🟢 ${count("ok")}`, "ok"), pill(`🟡 ${count("warn")}`, "warn"), pill(`🔴 ${count("bad")}`, "bad"));
    const outcome = h("div", {class: "mini", "aria-live": "polite"});
    const confirm = h("button", {type: "button", class: "btn danger", ...named("Delete", "Delete: hand over to the host with your passkey signature; a row with a red light stays")}, icon("bi-trash3"), `Delete ${doomed.length}`);
    confirm.disabled = !doomed.length;
    confirm.addEventListener("click", async () => {
      confirm.disabled = true;
      if (!await removeSigned(doomed, outcome)) {
        confirm.disabled = false;
      }
    });
    openSheet(items.length > 1 ? `Delete ${items.length} merged branches` : `Delete ${items[0].branch}`, [
      h("p", {class: "muted"}, "Dry run of pkgmgr branch cleanup for exactly these entries: it deletes the local branch and never touches a worktree, Compose stack or volume. No remote branch: the host refuses an entry whose plan deletes one. A branch held by a worktree is not deleted here: branch gc (kvb-pkgmgr-gc, pkgmgr gc) removes it, and its docker compose down -v deletes the stack's volumes. Neither is a branch the pkgmgr branch cleanup --local dry run keeps, such as one merged by pull request, squash or patch whose local tip is no ancestor of the default branch: branch gc removes it. The host checks your signature and refuses every entry whose state has changed since."),
      summary,
      dryTable(rows),
      outcome,
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), confirm),
    ], false);
  }

  async function removeSigned(items, outcome) {
    const signed = await proofFor(items, "Delete", undefined, items.map(SignItems.items.cleanup));
    if (signed === null) {
      outcome.replaceChildren(h("p", {class: "muted"}, "Not signed: nothing was handed over."));
      return false;
    }
    const result = await sendJson("/api/cleanup", {items, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast("Delete: not possible", fail(result), false);
      outcome.replaceChildren(h("p", {class: "muted"}, `${result.status} ${result.text}`.trim()));
      return false;
    }
    outcome.replaceChildren(h("p", {class: "muted", "data-cleanup": result.data.id}, `Signed and handed to the host (job ${result.data.id}); the path unit deletes now.`));
    followJob(`/api/cleanup/${encodeURIComponent(result.data.id)}`, outcome, Date.now(), (data) => {
      const {good, lines} = showJob(data, outcome, "branch", RESULT_LABELS);
      toast(`Delete: ${good ? "done" : "not everything deleted"}`, lines, good);
      fetchTree();
    });
    return true;
  }

  async function followJob(url, outcome, began, finish) {
    let data = null;
    try {
      const response = await fetch(url, {cache: "no-store"});
      data = response.ok ? await response.json() : null;
    } catch {
      data = null;
    }
    if (!data || data.status !== "done") {
      if (Date.now() - began < CLEANUP_PATIENCE && outcome.isConnected) {
        window.setTimeout(() => followJob(url, outcome, began, finish), CLEANUP_POLL);
      }
      return;
    }
    finish(data);
  }

  function showJob(data, outcome, key, labels) {
    const lines = data.error ? [data.error] : data.items.map((item) => `${item[key]}: ${(labels[item.status] || [item.status])[0]}${item.reason ? ` (${item.reason})` : ""}`);
    outcome.replaceChildren(h("ul", {class: "mini", "aria-label": "Result"}, data.error ? h("li", {}, data.error) : data.items.map((item) => {
      const [label, tone] = labels[item.status] || [item.status, "neutral"];
      return h("li", {"data-result": item.status}, h("div", {class: "row"}, h("code", {}, item[key]), pill(label, tone)), item.reason ? h("span", {class: "muted"}, item.reason) : null);
    })));
    return {good: !data.error && data.items.every((item) => item.status === "done"), lines};
  }
