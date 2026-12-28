from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_board_flow_e2e as flow
from hub_case import HubCase
from kvb_orchestrator import github

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-148-board-shots")))
SAMPLE = {**flow.SAMPLE, "prs": [flow.item("pr", 1, {"author": "Alice"}), flow.item("pr", 2, {"author": "dev"})], "issues": []}
PROBE = """(async () => {@HELPERS@
  await unfiltered();
  await rest();
  const author = (id) => document.querySelector(`#main @ITEM@[data-github="${id}"] @WHO@`);
  const look = (node) => ({text: text(node), person: node.dataset.person || null, title: node.getAttribute("data-tip")});
  await until(() => author("o/r#1") || author("o/r#2"), 8000);
  const looks = Object.fromEntries((await pagedAll(() => ["o/r#1", "o/r#2"].filter(author).map((id) => [id, look(author(id))]))).map(([id, seen]) => [id, seen]));
  if (!looks["o/r#1"] || !looks["o/r#2"]) {
    return {error: text(document.getElementById("main"))};
  }
  return {mapped: looks["o/r#1"], raw: looks["o/r#2"], wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBoardPerson(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        (folder / github.GITHUB_FILE).write_text(json.dumps(SAMPLE), encoding="utf-8")
        self.alice = self.httpd.hub.humans.add({"name": "Alice Example", "github": "alice", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": "external", "roles": ["guest"]})["id"]

    def test_chromium_a_board_card_and_a_list_row_name_the_confirmed_person_and_else_the_login(self):
        local = f"http://localhost:{self.port}/"
        views = (("board", ".gh-board-card", ".gh-author"), ("list", ".gh-row", ".task-meta .who"))
        shown = [(view, width, height, PROBE.replace("@HELPERS@", base.HELPERS).replace("@ITEM@", item).replace("@WHO@", who)) for view, item, who in views for width, height in base.WIDTHS]
        steps = [{"width": width, "height": height, "url": f"{local}?{width}-{view}#tasks/{view}", "probe": probe, "shot": str(OUT / f"chromium-{width}-{view}-person.png")} for view, width, height, probe in shown]
        data = self.drive(steps, None)
        (OUT / "chromium-board-person.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (view, width, _, _), found in zip(shown, data["results"], strict=True):
            with self.subTest(view=view, width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["mapped"], {"text": "Alice Example (Alice)", "person": f"person:{self.alice}", "title": "Alice Example (Alice)"}, found)
                self.assertEqual(found["raw"], {"text": "dev", "person": None, "title": "dev"}, found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
