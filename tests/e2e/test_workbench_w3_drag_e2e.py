from __future__ import annotations

import importlib.util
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
from hub_support import REPO_ROOT

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "workbench-w3-drag-shots")))
GATES_SPEC = importlib.util.spec_from_file_location("kvb_gates_for_drag_e2e", REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py")
gates = importlib.util.module_from_spec(GATES_SPEC)
GATES_SPEC.loader.exec_module(gates)
WIDTH, HEIGHT = base.WIDTHS[1]
DRAGGED, TARGET = "feature/kept", "feature"
SEED = """(async () => {@HELPERS@
  await screenShown(8000);
  sessionStorage.clear();
  return ViewStore.update("home.pins", () => [{kind: "ancestry", id: Panels.token(@REPO@), w: 12, h: 6}]);
})()"""
MEASURE = """(async () => {@HELPERS@
  const nodeOf = (branch) => document.querySelector(`#main .home-tile svg.ancestry g.ancestry-node[data-branch="${branch}"]`);
  const svg = await until(() => nodeOf("@DRAGGED@") && nodeOf("@TARGET@") && document.querySelector("#main .home-tile svg.ancestry"), 10000);
  if (!svg) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await sleep(300);
  const center = (node) => {
    const box = node.getBoundingClientRect();
    return [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)];
  };
  const points = {dragged: center(nodeOf("@DRAGGED@").querySelector("circle")), target: center(nodeOf("@TARGET@").querySelector("circle")), selfDrop: center(nodeOf("@DRAGGED@").querySelector("text.label"))};
  const hit = ([x, y]) => {
    const found = document.elementFromPoint(x, y);
    const owner = found && found.closest("[data-branch]");
    return owner ? owner.dataset.branch : null;
  };
  return {
    points, hits: [hit(points.dragged), hit(points.target), hit(points.selfDrop)], selfDistance: Math.hypot(points.selfDrop[0] - points.dragged[0], points.selfDrop[1] - points.dragged[1]),
    edges: all("path.ancestry-edge", svg).map((path) => [path.dataset.child, path.dataset.parent, path.classList.contains("pending")]),
  };
})()"""
TILE = """
  const tile = () => document.querySelector('#main .home-tile[data-kind="ancestry"]');
  const applyButton = () => (tile() ? tile().querySelector('.home-head .gate-apply button[aria-label="Apply"]') : null);
  const shown = () => ({
    tile: Boolean(tile()), hash: location.hash, pending: all("path.ancestry-edge.pending", tile() || document.createElement("div")).map((path) => [path.dataset.child, path.dataset.parent]),
    apply: applyButton() ? text(applyButton().parentElement.querySelector(".count")) : null,
  });
"""
NOTHING = """(async () => {@HELPERS@@TILE@
  return shown();
})()"""
STAGED = """(async () => {@HELPERS@@TILE@
  const staged = shown();
  if (!applyButton()) {
    return {staged, error: "the Home tile offers no Apply right after the drag"};
  }
  applyButton().click();
  const toast = await until(() => all("#toasts .toast").map(text).find((line) => line.startsWith("Gates") || line.startsWith("Not signed")), 15000);
  await until(() => !applyButton(), 4000);
  return {staged, toast, after: shown()};
})()"""


def probe(template: str, repo: str) -> str:
    return template.replace("@TILE@", TILE).replace("@HELPERS@", base.HELPERS).replace("@REPO@", json.dumps(repo)).replace("@DRAGGED@", DRAGGED).replace("@TARGET@", TARGET)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAncestryDrag(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        self.repo = f"{root}/repos/github.com/me/demo"
        db = gates.opened(self.kept / "gates.db", True, self.kept)
        db.executemany("INSERT INTO parents VALUES (?, ?, ?, ?)", [(self.repo, "feature", "main", "recorded"), (self.repo, "feature/done", "feature", "derived"), (self.repo, DRAGGED, "main", "derived")])
        db.commit()
        db.close()
        self.base = f"http://localhost:{self.port}/"

    def step(self, tag: str, template: str, **extra: object) -> dict:
        return {"width": WIDTH, "height": HEIGHT, "url": f"{self.base}?{tag}#home", "wait": 600, "probe": probe(template, self.repo), "shot": str(OUT / f"chromium-{WIDTH}-{tag}.png"), **extra}

    def dragged(self, template: str, start: list[int], end: list[int], tag: str) -> dict:
        return {**self.step(tag, template), "url": None, "wait": 0, "drag": [start, end]}

    def test_chromium_dragging_a_branch_onto_another_stages_a_parent_edge_that_apply_signs(self):
        seed = {**self.step("seed", SEED), "url": f"{self.base}?seed#stream", "shot": None}
        seeded, measured = self.drive([seed, self.step("measure", MEASURE)], None)["results"]
        self.assertTrue(seeded, "the Ancestry tile was not pinned")
        self.assertNotIn("error", measured, measured)
        self.assertEqual(measured["hits"], [DRAGGED, TARGET, DRAGGED], "a drag point misses its node, so the drag would not start or end where the test means")
        self.assertGreater(measured["selfDistance"], 6, "the self drop lies inside the drag slop, so no drag would happen")
        self.assertIn([DRAGGED, "main", False], measured["edges"])
        self.assertNotIn([DRAGGED, TARGET, False], measured["edges"])
        points = measured["points"]
        data = self.drive([
            self.step("ready-self", MEASURE), self.dragged(NOTHING, points["dragged"], points["selfDrop"], "self-drop"),
            self.step("ready-drag", MEASURE), self.dragged(STAGED, points["dragged"], points["target"], "drag"),
        ], self.authenticator())
        (OUT / "chromium-drag.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        ready_self, nothing, ready_drag, staged = data["results"]
        self.assertEqual((ready_self["points"], ready_drag["points"]), (points, points), "the tile moved between the drives")
        self.assertEqual((nothing["tile"], nothing["pending"], nothing["apply"]), (True, [], None), "a drag that ends on the dragged branch itself staged a change")
        self.assertNotIn("error", staged, staged)
        self.assertEqual(staged["staged"], {"tile": True, "hash": "#home", "pending": [[DRAGGED, TARGET]], "apply": "1"}, staged)
        self.assertEqual(staged["after"], {"tile": True, "hash": "#home", "pending": [], "apply": None}, staged)
        gate_jobs = [job["argv"] for job in self.runner_jobs() if job.get("kind") == "gate"]
        self.assertEqual(gate_jobs, [["parents", "add", "--repo", self.repo, "--branch", DRAGGED, "--parent", TARGET]])


if __name__ == "__main__":
    unittest.main()
