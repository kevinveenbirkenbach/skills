from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-217-shots")))
WIDTHS = ((1366, 768), (390, 844))
PROBE = """(async () => {@HELPERS@
  const panelOf = () => document.querySelector("#dock-filter details#task-filter");
  const ready = await until(() => panelOf() && document.querySelector('span.funnel-anchor[data-funnel-anchor="artifacts"][hidden]') && document.querySelector('#page-tools .art-kinds button[data-kind="worktrees"]') && document.querySelector("#main .repos .card"), 10000);
  if (!ready) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(500);
  const restored = {badge: text(panelOf().querySelector(".funnel-count")), stored: JSON.parse(localStorage.getItem("artifacts-filter"))};
  const showType = async (kind) => {
    document.querySelector(`#page-tools .art-kinds button[data-kind="${kind}"]`).click();
    return until(() => document.querySelector(`#main .card.art-list.art-${kind}`) || document.querySelector("#main .repos [data-title]"), 5000);
  };
  const openPanel = async () => {
    const panel = panelOf();
    if (!panel.open) {
      panel.querySelector("summary").click();
    }
    await until(() => panel.querySelector(".funnel-cat"), 4000);
    return panel;
  };
  const category = async (panel, id) => {
    panel.querySelector(`.funnel-cat[data-cat="here:${id}"]`).click();
    return until(() => panel.querySelector(`.funnel-pane[data-cat="here:${id}"]:not([data-idle])`), 4000);
  };
  const tick = async (panel, cat, selector) => {
    await category(panel, cat);
    const box = panel.querySelector(`.funnel-pane[data-cat="here:${cat}"] ${selector}`);
    if (box && !box.checked) {
      box.click();
      await sleep(400);
    }
    return box ? box.dataset.pick : "";
  };
  const countOf = async (panel, cat, pick) => {
    await category(panel, cat);
    const box = panel.querySelector(`.funnel-pane input[data-pick="${pick}"]`);
    const row = box ? box.closest("label") : null;
    return row ? {checked: box.checked, count: text(row.querySelector(".count")), off: row.hasAttribute("data-off"), title: row.title} : null;
  };
  const rows = (cell) => all(`#main .art-list .art-line > .art-${cell}`).map((node) => (node.querySelector(".cmd-chip") ? node.querySelector(".cmd-chip").dataset.full : text(node))).sort();
  await showType("worktrees");
  let panel = await openPanel();
  const dirty = await tick(panel, "state", 'input[data-pick="state:dirty"]');
  const worker = await tick(panel, "agent", 'input[data-pick^="worker:"]:not(:disabled)');
  const workerName = worker.slice("worker:".length);
  const tree = await (await fetch("/api/tree", {cache: "no-store"})).json();
  const branches = tree.repos.flatMap((repo) => repo.branches.map((entry) => ({repo, entry})));
  const trees = branches.flatMap(({entry}) => entry.worktrees);
  const worktrees = {rows: rows("path"), dirty: await countOf(panel, "state", "state:dirty"), worker: await countOf(panel, "agent", worker),
    flowRed: await countOf(panel, "state", "state:flow-red"), size: await countOf(panel, "age", "size:size"),
    expect: {rows: trees.filter((wt) => wt.state === "changed" && wt.workers.includes(workerName)).map((wt) => wt.path).sort(), dirty: trees.filter((wt) => wt.state === "changed").length, worker: trees.filter((wt) => wt.workers.includes(workerName)).length}};
  await showType("branches");
  panel = await openPanel();
  const box = panel.querySelector(".funnel-panes").getBoundingClientRect();
  const hasDirty = ({entry}) => entry.worktrees.some((wt) => wt.state === "changed");
  const hasWorker = ({entry}) => entry.worktrees.some((wt) => wt.workers.includes(workerName));
  const branchesFound = {rows: rows("ref"), dirty: await countOf(panel, "state", "state:dirty"), worker: await countOf(panel, "agent", worker),
    badge: text(panel.querySelector(".funnel-count")), cats: all('.funnel-cat-group[data-group="page"] .funnel-cat[data-cat^="here:"]', panel).map((tab) => [tab.dataset.cat, tab.dataset.off === "true"]),
    expect: {rows: branches.filter((one) => hasDirty(one) && hasWorker(one)).map(({entry}) => entry.name).sort(), dirty: branches.filter(hasDirty).length, worker: branches.filter(hasWorker).length}};
  const search = document.querySelector("#page-tools .art-head input[type=search]");
  search.value = "no-such-branch-anywhere";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(300);
  const searched = rows("ref").length;
  search.value = "";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(300);
  const stored = JSON.parse(localStorage.getItem("artifacts-filter"));
  let cleared = null;
  if (Object.keys(restored.stored || {}).length) {
    panel = await openPanel();
    panel.querySelector(".funnel-reset").click();
    await sleep(400);
    cleared = {badge: text(panel.querySelector(".funnel-count")), stored: JSON.parse(localStorage.getItem("artifacts-filter")), rows: rows("ref").length, all: branches.length};
  }
  return {restored, cleared, dirty, worker, worktrees, branches: branchesFound, searched, stored,
    sheet: box.width >= innerWidth - 1 && box.height >= innerHeight - 1, inside: box.left >= 0 && box.right <= innerWidth + 1, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestArtifactsFilter(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        self.write_council({"rasci.json": {
            "work/feature": {"title": "Feature", "status": "running", "worker": "Skills session", "workdir": f"{root}/worktrees/github.com/me/demo/feature"},
            "work/done": {"title": "Done", "status": "running", "worker": "Store session", "workdir": f"{root}/worktrees/github.com/me/demo/feature-done"},
        }})

    def test_chromium_holds_the_filter_across_types_with_matching_counts_at_1366_and_390(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#artifacts/tree", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-artifacts-filter.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-artifacts-filter.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertFalse(data["results"][0]["restored"]["stored"], data["results"][0])
        silent = int(data["results"][0]["restored"]["badge"] or 0)
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["dirty"], "state:dirty", found)
                self.assertTrue(found["worker"].startswith("worker:"), found)
                trees, branches = found["worktrees"], found["branches"]
                self.assertTrue(trees["expect"]["rows"], found)
                self.assertEqual(trees["rows"], trees["expect"]["rows"], found)
                self.assertEqual((trees["dirty"]["count"], trees["worker"]["count"]), (str(trees["expect"]["dirty"]), str(trees["expect"]["worker"])), found)
                self.assertTrue(trees["flowRed"]["off"] and "Flow type only" in trees["flowRed"]["title"], found)
                self.assertTrue(trees["size"]["off"] and "pkgmgr reports no size" in trees["size"]["title"], found)
                self.assertEqual(branches["rows"], branches["expect"]["rows"], found)
                self.assertTrue(branches["dirty"]["checked"] and branches["worker"]["checked"], found)
                self.assertEqual((branches["dirty"]["count"], branches["worker"]["count"]), (str(branches["expect"]["dirty"]), str(branches["expect"]["worker"])), found)
                self.assertEqual(branches["badge"], str(silent + 2), found)
                self.assertEqual([cat for cat, off in branches["cats"]], ["here:forge", "here:state", "here:agent", "here:age"], found)
                self.assertFalse(any(off for _, off in branches["cats"]), found)
                self.assertEqual(found["searched"], 0, found)
                self.assertEqual(sorted(found["stored"]), ["state", "worker"], found)
                self.assertFalse(found["wide"], found)
                self.assertTrue(found["inside"], found)
        self.assertTrue(data["results"][1]["sheet"], data["results"][1])
        self.assertEqual(data["results"][1]["restored"]["badge"], str(silent + 2), data["results"][1])
        self.assertEqual(data["results"][1]["restored"]["stored"], data["results"][0]["stored"], data["results"])
        self.assertIsNone(data["results"][0]["cleared"], data["results"][0])
        cleared = data["results"][1]["cleared"]
        self.assertEqual((cleared["badge"], cleared["stored"], cleared["rows"]), (str(silent) if silent else "", {}, cleared["all"]), cleared)


if __name__ == "__main__":
    unittest.main()
