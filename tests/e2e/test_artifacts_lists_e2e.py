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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-216-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
COLUMNS = ("light", "ref", "counters", "path", "commit", "owner", "actions")
PROBE = """(async () => {@HELPERS@
  const RANK = {bad: 0, warn: 1, neutral: 2, ok: 2};
  const ready = await until(() => document.querySelector('#page-tools .art-kinds button[data-kind="worktrees"]') && document.querySelector("#main .card.repo"), 10000);
  if (!ready) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const spread = (values) => (values.length ? Math.max(...values) - Math.min(...values) : 0);
  const shown = (node) => node.getClientRects().length && node.getBoundingClientRect().width > 0;
  const measure = async (kind) => {
    document.querySelector(`#page-tools .art-kinds button[data-kind="${kind}"]`).click();
    const list = () => document.querySelector(`#main .card.art-list.art-${kind}`);
    if (!(await e2eWaits.until(list, 5000))) {
      return {error: `no ${kind} list`};
    }
    await rest();
    const card = list();
    const box = card.getBoundingClientRect();
    const look = getComputedStyle(card);
    const inner = {left: box.left + parseFloat(look.borderLeftWidth), right: box.right - parseFloat(look.borderRightWidth)};
    const content = all(".art-group-label *, .art-line *", card).filter(shown).map((node) => node.getBoundingClientRect());
    const lines = all(".art-line", card);
    const columns = Object.fromEntries(@COLUMNS@.map((column) => [column, spread(lines.map((line) => line.querySelector(`:scope > .art-${column}`).getBoundingClientRect().left))]));
    const leaves = all(".art-sub .leaf", card);
    const leafColumns = [0, 1, 2].map((index) => spread(leaves.map((leaf) => leaf.children[index].getBoundingClientRect().left)));
    const indents = leaves.map((leaf) => leaf.getBoundingClientRect().left - leaf.closest(".art-line").querySelector(":scope > .art-light").getBoundingClientRect().left);
    const groups = all(".art-group", card).map((group) => ({
      repo: group.dataset.repo,
      labels: all(".art-group-label", group).length,
      repeats: all(".art-line > .art-ref", group).filter((cell) => cell.textContent.includes(group.dataset.repo)).length,
      order: all(".art-line", group).map((line) => {
        const tones = all(".art-light .light", line).map((light) => RANK[light.dataset.tone]);
        const chip = line.querySelector(".art-path .cmd-chip");
        return [Math.min(...tones), kind === "worktrees" ? chip.textContent : text(line.querySelector(".art-ref"))];
      }),
    }));
    return {
      left: Math.round(Math.min(...content.map((rect) => rect.left - inner.left))), right: Math.round(Math.min(...content.map((rect) => inner.right - rect.right))),
      lines: lines.length, columns, leaves: leaves.length, leafColumns, indents: indents.map(Math.round), groups,
    };
  };
  const worktrees = await measure("worktrees");
  const branches = await measure("branches");
  return {worktrees, branches, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestArtifactsLists(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        done = f"{root}/worktrees/github.com/me/demo/feature-done"
        self.write_council({"rasci.json": {"work/done": {"title": "Done", "status": "running", "worker": "Skills session", "workdir": done, "artifacts": [
            {"ref": "image:demo:feature-done", "added": "2026-11-06T10:00:00+00:00"}, {"ref": "volume:demo_data", "added": "2026-11-06T10:05:00+00:00"}]}}})

    def test_chromium_keeps_room_to_the_card_aligns_the_columns_and_groups_per_repository(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@COLUMNS@", json.dumps(COLUMNS))
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#artifacts/tree", "probe": probe, "shot": str(OUT / f"chromium-{width}-artifacts-lists.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-artifacts-lists.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            self.assertNotIn("error", found, found)
            for kind in ("worktrees", "branches"):
                with self.subTest(width=width, kind=kind):
                    shown = found[kind]
                    self.assertNotIn("error", shown, shown)
                    self.assertFalse(found["wide"], found)
                    self.assertGreaterEqual(min(shown["left"], shown["right"]), 12, shown)
                    self.assertGreater(shown["lines"], 1, shown)
                    self.assertTrue(all(value <= 1 for value in shown["columns"].values()), shown)
                    repos = [group["repo"] for group in shown["groups"]]
                    self.assertEqual(repos, sorted(set(repos)), shown)
                    self.assertGreaterEqual(len(repos), 2, shown)
                    for group in shown["groups"]:
                        self.assertEqual((group["labels"], group["repeats"]), (1, 0), group)
                        self.assertEqual(group["order"], sorted(group["order"]), group)
            worktrees = found["worktrees"]
            with self.subTest(width=width, part="artefacts"):
                self.assertGreaterEqual(worktrees["leaves"], 2, worktrees)
                self.assertTrue(all(value <= 1 for value in worktrees["leafColumns"]), worktrees)
                self.assertTrue(all(indent >= 12 for indent in worktrees["indents"]), worktrees)


if __name__ == "__main__":
    unittest.main()
