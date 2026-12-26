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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "tree-graph-pin-shots")))
GATES_SPEC = importlib.util.spec_from_file_location("kvb_gates_for_tree_pin_e2e", REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py")
gates = importlib.util.module_from_spec(GATES_SPEC)
GATES_SPEC.loader.exec_module(gates)
GRAPH_LABELS = ["Pin to Home › Branch graph", "Unpin from Home › Branch graph"]
PIN = """(async () => {@HELPERS@
  await screenShown(8000);
  await ViewStore.update("home.pins", () => []);
  const card = await until(() => all("#main details.repo[data-ancestry]").find((node) => node.dataset.ancestry === @REPO@), 8000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const shownMenu = () => document.querySelector(".ctx-menu:not([hidden])");
  const closeMenu = async () => {
    const menu = shownMenu();
    if (menu) {
      menu.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
      await sleep(100);
    }
  };
  const graphEntries = async () => {
    await closeMenu();
    const summary = card.querySelector("summary");
    summary.scrollIntoView({block: "center"});
    const box = summary.getBoundingClientRect();
    summary.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: Math.round(box.left + 4), clientY: Math.round(box.top + 4)}));
    const menu = await until(shownMenu, 3000);
    return menu ? all('[role="menuitem"][data-scope="element"]', menu).filter((node) => text(node.querySelector(".ctx-label")).endsWith("› Branch graph")) : [];
  };
  const before = await graphEntries();
  const labels = before.map((node) => text(node.querySelector(".ctx-label")));
  if (before.length) {
    before[0].click();
    await sleep(600);
  }
  const pins = (ViewStore.get("home.pins") || []).map((pin) => `${pin.kind}:${pin.id}`);
  const after = (await graphEntries()).map((node) => text(node.querySelector(".ctx-label")));
  await closeMenu();
  return {labels, after, pins, key: `ancestry:${Panels.token(@REPO@)}`, graphs: all("#main svg.ancestry").length, rows: all(".branch-row", card).length};
})()"""
TILE = """(async () => {@HELPERS@
  location.hash = "home";
  await screenShown(8000);
  const key = `ancestry:${Panels.token(@REPO@)}`;
  const pinTile = () => all("#main .home-tile").find((node) => node.dataset.pin === key) || null;
  const svg = await until(() => pinTile() && pinTile().querySelector("svg.chart.ancestry"), 10000);
  if (!svg) {
    return {error: pinTile() ? text(pinTile()).slice(0, 300) : "no tile", tiles: all("#main .home-tile").map((node) => node.dataset.pin)};
  }
  const generationsOf = () => Object.fromEntries(all("g.ancestry-node", pinTile()).map((node) => [node.dataset.branch, Number(node.dataset.generation)]));
  const edgesOf = () => all("path.ancestry-edge", pinTile()).map((edge) => [edge.dataset.parent, edge.dataset.child, edge.classList.contains("derived"), edge.classList.contains("pending"), getComputedStyle(edge).strokeDasharray !== "none"]).sort();
  const applyOf = () => pinTile().querySelector('.home-head button[aria-label="Apply"]');
  const branchNode = (branch) => all("g.ancestry-node", pinTile()).find((node) => node.dataset.branch === branch);
  const middle = (node) => {
    const box = node.getBoundingClientRect();
    return {clientX: box.left + box.width / 2, clientY: box.top + box.height / 2};
  };
  const shown = {title: text(pinTile().querySelector(".home-title")), generations: generationsOf(), edges: edgesOf(), apply: Boolean(applyOf())};
  svg.scrollIntoView({block: "center", inline: "center"});
  await until(() => {
    const goal = branchNode("feature");
    const at = goal ? middle(goal.querySelector("circle")) : null;
    const hit = at ? document.elementFromPoint(at.clientX, at.clientY) : null;
    return Boolean(hit) && hit.closest("[data-branch]") === goal;
  }, 5000);
  const from = branchNode("feature/kept").querySelector("circle");
  const to = middle(branchNode("feature").querySelector("circle"));
  from.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true, cancelable: true, pointerId: 1, button: 0, isPrimary: true, ...middle(from)}));
  document.dispatchEvent(new PointerEvent("pointerup", {bubbles: true, cancelable: true, pointerId: 1, button: 0, isPrimary: true, ...to}));
  await until(() => pinTile() && pinTile().querySelector("path.ancestry-edge.pending"), 4000);
  const apply = applyOf();
  return {shown, staged: {generations: generationsOf(), edges: edgesOf(), apply: Boolean(apply), count: apply ? text(apply.parentElement.querySelector(".count")) : null}};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTreeGraphPin(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        self.repo = f"{root}/repos/github.com/me/demo"
        db = gates.opened(self.kept / "gates.db", True, self.kept)
        db.executemany("INSERT INTO parents VALUES (?, ?, ?, ?)", [(self.repo, "feature", "main", "recorded"), (self.repo, "feature/done", "feature", "derived"), (self.repo, "feature/done", "feature/kept", "operator"), (self.repo, "feature/kept", "main", "derived")])
        db.commit()
        db.close()
        self.claim("s1", "Skills session")
        self.base = f"http://localhost:{self.port}/"

    def steps(self) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"chromium-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#artifacts/tree", "wait": 1200, "probe": PIN.replace("@HELPERS@", base.HELPERS).replace("@REPO@", json.dumps(self.repo)), "shot": f"{shot}-tree-menu.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": TILE.replace("@HELPERS@", base.HELPERS).replace("@REPO@", json.dumps(self.repo)), "shot": f"{shot}-home-graph.png"},
            ]
        return steps

    def test_the_tree_menu_entry_pins_the_branch_graph_whose_home_tile_shows_the_graph_and_stages_a_dragged_gate(self):
        data = self.drive(self.steps(), None)
        (OUT / "chromium-tree-graph-pin.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            pinned, tile = next(results), next(results)
            with self.subTest(width=width, part="Tree rows only, one menu entry pins"):
                self.assertNotIn("error", pinned, pinned)
                self.assertEqual((pinned["graphs"], pinned["labels"], pinned["after"], pinned["pins"]), (0, GRAPH_LABELS[:1], GRAPH_LABELS[1:], [pinned["key"]]))
                self.assertGreater(pinned["rows"], 0, pinned)
            with self.subTest(width=width, part="Home tile shows the graph"):
                self.assertNotIn("error", tile, tile)
                self.assertEqual(tile["shown"]["title"], f"Ancestry {self.repo}")
                self.assertEqual(tile["shown"]["generations"], {"main": 0, "feature": 1, "feature/kept": 1, "feature/done": 2})
                self.assertEqual(tile["shown"]["edges"], [["feature", "feature/done", True, False, True], ["feature/kept", "feature/done", False, False, False], ["main", "feature", False, False, False], ["main", "feature/kept", True, False, True]])
                self.assertFalse(tile["shown"]["apply"])
            with self.subTest(width=width, part="a drag in the tile stages a gate"):
                self.assertIn(["feature", "feature/kept", False, True, True], tile["staged"]["edges"], tile)
                self.assertEqual((tile["staged"]["generations"]["feature/kept"], tile["staged"]["apply"], tile["staged"]["count"]), (2, True, "1"))


if __name__ == "__main__":
    unittest.main()
