from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_release_card_e2e as deck
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.skill_scripts import Scripts

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-173-handover-shots")))
COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"
SHIPPED = [{"path": "x.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+y = 2\n", "note": ""}]
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  const shown = (await until(card, 8000)) ? [...card().querySelectorAll(".match-payload .command, .match-payload .option-bound")].map(text) : [];
  if (@LOOK@ === "only") {
    return {shown, wide: document.documentElement.scrollWidth > innerWidth + 1};
  }
  if (!(await until(card, 8000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  key("d");
  const stamp = () => document.querySelector('#main .match-card[data-card="review:@REVIEW@"] .match-stamp');
  await e2eWaits.until(stamp, 20000);
  await rest();
  const handed = stamp();
  const fits = Boolean(handed) && handed.getBoundingClientRect().width <= handed.closest(".match-card").getBoundingClientRect().width;
  return {shown, stamp: handed ? [handed.dataset.stamp, text(handed)] : null, fits, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRowHandover(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.base = f"http://localhost:{self.port}/"

    def test_chromium_an_approved_commit_card_hands_its_row_and_stays_greyed_approved(self):
        for width, height in ((1920, 1080), (390, 844)):
            with self.subTest(width=width):
                slug = f"commit-{width}"
                row = {"slug": slug, "command": COMMAND, "dir": str(self.pages), "reason": "commit x after the approval"}
                arguments = {**self.arguments(f"feat: handed {width}", "", self.page(f"handed-{width}.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row, "diff": SHIPPED}
                result = self.tool("review_request", arguments)
                self.assertFalse(result["isError"], result)
                step = {"width": width, "height": height, "url": f"{self.base}?{width}-handover#tasks/match",
                        "probe": deck.probe(PROBE.replace("@LOOK@", '"all"'), review=result["structuredContent"]["id"]), "shot": str(OUT / f"chromium-{width}-handover.png")}
                with mock.patch.object(batches, "UNDO", 0.3):
                    found = self.drive([step], self.authenticator(), init=deck.INIT)["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["stamp"], ["handed", "APPROVED"], found)
                self.assertEqual([COMMAND.replace("{review}", result["structuredContent"]["id"]) in words for words in found["shown"]], [True], found)
                self.assertTrue(found["fits"], found)
                self.assertFalse(found["wide"], found)


    def test_chromium_a_yes_no_question_names_the_command_each_answer_runs(self):
        row = {"slug": "bound", "command": "make bound-by-no", "dir": str(self.pages), "reason": "runs after the answer"}
        options = [{"label": "Yes", "description": "go on"}, {"label": "No", "description": "stop", "row": row}]
        result = self.tool("decision_request", {"question": "Go on?", "options": options, "agent": "Skills", "recommended": "No"})
        self.assertFalse(result["isError"], result)
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"{self.base}?{width}-bound#tasks/match",
                        "probe": deck.probe(PROBE.replace("@LOOK@", '"only"'), review=""), "shot": str(OUT / f"chromium-{width}-bound.png")}
                found = self.drive([step], self.authenticator(), init=deck.INIT)["results"][0]
                self.assertEqual(["make bound-by-no" in words for words in found["shown"]], [True], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
