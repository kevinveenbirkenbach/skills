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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-196-branch-rows-shots")))
GATES_SPEC = importlib.util.spec_from_file_location("kvb_gates_for_branch_rows_e2e", REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py")
gates = importlib.util.module_from_spec(GATES_SPEC)
GATES_SPEC.loader.exec_module(gates)
NAME = "computer-inventory"
BRANCHES = ["master", "upgrade/v16", "feature/xwiki-auth-oidc"]
CARD = """
  const card = await until(() => all("#main details.repo").find((node) => text(node.querySelector("summary")).includes("@NAME@")), 8000);
  const shown = (node) => node.getClientRects().length > 0;
  const rowOf = (branch) => all(".branch-row", card).find((row) => text(row.querySelector(".branch-name strong")) === branch);
  const chips = (branch) => all(".gate-mark", rowOf(branch)).filter(shown).map((chip) => [chip.dataset.action, chip.dataset.level]);
  const visible = () => Object.fromEntries(@BRANCHES@.map((branch) => [branch, chips(branch)]));
"""
OPEN = """(async () => {@HELPERS@@CARD@
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  if (!card.open) {
    card.querySelector("summary").click();
    await until(() => card.open && card.querySelector(".branch-row"), 4000);
  }
  await sleep(400);
  const rows = @BRANCHES@.map((branch) => ({branch, lights: all(".branch-name > .lights .light", rowOf(branch)).length, first: rowOf(branch).querySelector(".branch-name").firstElementChild.classList.contains("lights")}));
  const rest = visible();
  const copy = rowOf("feature/xwiki-auth-oidc").querySelector('.wt button[aria-label="Copy"]');
  if (copy) {
    copy.focus();
  }
  await sleep(100);
  const focused = copy && document.activeElement === copy ? chips("feature/xwiki-auth-oidc") : null;
  if (copy) {
    copy.blur();
  }
  card.scrollIntoView({block: "start"});
  await sleep(200);
  const box = card.getBoundingClientRect();
  const label = rowOf("upgrade/v16").querySelector(".branch-name strong").getBoundingClientRect();
  return {
    height: Math.ceil(box.height), viewport: innerHeight, rows, rest, focused, graph: Boolean(card.querySelector("svg.ancestry, .ancestry-frame")),
    hover: [Math.round(label.left + label.width / 2), Math.round(label.top + label.height / 2)], wide: document.documentElement.scrollWidth > document.documentElement.clientWidth,
  };
})()"""
HOVERED = """(async () => {@HELPERS@@CARD@
  await sleep(200);
  return {hovered: visible(), under: rowOf("upgrade/v16").matches(":hover")};
})()"""


def probe(template: str) -> str:
    return template.replace("@CARD@", CARD).replace("@HELPERS@", base.HELPERS).replace("@NAME@", NAME).replace("@BRANCHES@", json.dumps(BRANCHES))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBranchRows(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        template = data["repos"][0]
        items = {item["branch"]: item for item in template["items"] if item["branch"]}
        self.repo = f"{root}/repos/git.veen.world/kevinveenbirkenbach/{NAME}"
        none = {"merged_by": None, "merged_into": None, "skip": None, "remotes": {}, "compose_projects": [], "images": [], "flow": None, "result": None}
        data["repos"] = [{**template, "path": self.repo, "remote": f"https://git.veen.world/kevinveenbirkenbach/{NAME}.git", "default": "master", "items": [
            {**items["main"], "branch": "master", "worktree": self.repo, "upstream": "origin/master", "ahead": 0, "upstream_merged": True},
            {**items["feature/kept"], **none, "branch": "upgrade/v16", "state": "unmerged", "upstream": "origin/upgrade/v16", "ahead": 2, "behind": 0, "reason": "not merged", "actions": []},
            {**items["feature"], **none, "branch": "feature/xwiki-auth-oidc", "worktree": f"{root}/worktrees/git.veen.world/kevinveenbirkenbach/{NAME}/xwiki", "state": "unmerged",
             "worktree_state": "changed", "staged": 1, "unstaged": 2, "untracked": 0, "upstream": "origin/feature/xwiki-auth-oidc", "ahead": 1, "behind": 0, "reason": "not merged", "actions": []},
        ]}]
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")
        self.write_local_plan(data, {})
        db = gates.opened(self.kept / "gates.db", True, self.kept)
        db.execute("INSERT INTO rules VALUES (?, ?, ?, ?, ?)", (self.repo, "master", "commit", "test", 0.0))
        db.execute("INSERT INTO parents VALUES (?, ?, ?, ?)", (self.repo, "feature/xwiki-auth-oidc", "master", "derived"))
        db.commit()
        db.close()
        self.base = f"http://localhost:{self.port}/"

    def open_step(self, width: int, height: int, tag: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.base}?{tag}{width}#artifacts/tree", "wait": 1500, "probe": probe(OPEN), "shot": str(OUT / f"chromium-{width}-{tag}.png")}

    def test_chromium_the_card_fits_one_screen_with_four_lights_per_row_and_only_the_set_gates_at_rest(self):
        data = self.drive([self.open_step(width, height, "fit") for width, height in base.WIDTHS], None)
        (OUT / "chromium-fit.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertLessEqual(found["height"], found["viewport"], found)
                self.assertEqual([(row["lights"], row["first"]) for row in found["rows"]], [(4, True)] * len(BRANCHES), found)
                self.assertEqual(found["rest"], {"master": [["commit", "test"]], "upgrade/v16": [], "feature/xwiki-auth-oidc": [["commit", "test"]]}, found)
                self.assertEqual(found["focused"], [["commit", "test"], ["merge", "none"], ["push", "none"], ["pr", "none"]], found)
                self.assertFalse(found["graph"], found)
                self.assertFalse(found["wide"], found)

    def test_chromium_hovering_a_branch_without_rules_shows_its_none_chips_and_leaves_the_other_rows_alone(self):
        width, height = base.WIDTHS[1]
        measured = self.drive([self.open_step(width, height, "measure")], None)["results"][0]
        self.assertNotIn("error", measured, measured)
        steps = [self.open_step(width, height, "hover"), {"width": width, "height": height, "url": None, "wait": 0, "hover": measured["hover"], "probe": probe(HOVERED), "shot": str(OUT / f"chromium-{width}-hovered.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-hover.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        opened, found = data["results"]
        self.assertEqual(opened["hover"], measured["hover"], opened)
        self.assertTrue(found["under"], found)
        self.assertEqual(found["hovered"], {
            "master": [["commit", "test"]],
            "upgrade/v16": [["commit", "none"], ["merge", "none"], ["push", "none"], ["pr", "none"]],
            "feature/xwiki-auth-oidc": [["commit", "test"]],
        }, found)


if __name__ == "__main__":
    unittest.main()
