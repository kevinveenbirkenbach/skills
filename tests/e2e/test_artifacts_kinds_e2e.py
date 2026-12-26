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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-195-shots")))
PROBE = """(async () => {@HELPERS@
  const list = await until(() => document.querySelectorAll("#main details.card.repo[data-depth]").length >= 2 ? document.getElementById("main") : null, 10000);
  if (!list) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const cards = [...list.querySelectorAll("details.card.repo[data-depth]")].map((card) => ({depth: card.dataset.depth, badges: [...card.querySelectorAll("summary .state")].map((node) => node.getAttribute("aria-label"))}));
  const search = document.querySelector("#page-tools .art-head input[type=search]");
  search.value = "main";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(300);
  document.querySelector('.art-kinds button[data-kind="branches"]').click();
  await sleep(300);
  const rows = [...list.querySelectorAll(".flat-row")].map(text);
  return {cards, kept: search.value, rows, pressed: document.querySelector('.art-kinds [aria-pressed="true"]').dataset.kind, stored: JSON.parse(localStorage.getItem("artifacts-kind"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestArtifactsKinds(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_fixture("branch-tree-tokenless.json")
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        upstream, fork = data["repos"]
        upstream["remotes"] = {"origin": upstream["remote"]}
        fork["remotes"] = {"origin": fork["remote"], "upstream": "https://github.com/anon/web.git"}
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")

    def test_chromium_lists_the_fork_under_its_upstream_and_switching_types_keeps_the_filter(self):
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/#artifacts/tree", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-artifacts-kinds.png")}
        data = self.drive([step], None)
        (OUT / "chromium-artifacts-kinds.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual([card["depth"] for card in found["cards"]], ["0", "1"], found)
        self.assertIn("fork of github.com/anon/web", found["cards"][1]["badges"], found)
        self.assertNotIn("fork of github.com/anon/web", found["cards"][0]["badges"], found)
        self.assertEqual((found["kept"], found["pressed"], found["stored"]), ("main", "branches", "branches"), found)
        self.assertTrue(found["rows"] and all("main" in row for row in found["rows"]), found)


if __name__ == "__main__":
    unittest.main()
