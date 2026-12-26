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
from hub_case import HubCase
from hub_support import PAGE
from test_hub_queue_overlay import NEW_QUEUE, fake_queue

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-246-needs-you-hold-shots")))
CARD = "operator:operator/push"
HINT = "✋ Needs you: S and W leave this card in front; Later puts it aside · Q or P"
HOLD = """(async () => {@HELPERS@
  await screenShown(8000);
  const front = () => document.querySelector("#main .match-card.front");
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const hints = () => all("#toasts .toast .notice-title").map(text);
  if (!(await until(() => front() && front().dataset.card === "@CARD@" && front().querySelector(".needs-you-stamp"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await sleep(600);
  key("s");
  await sleep(600);
  const s = {front: front().dataset.card, hints: hints()};
  key("w");
  await sleep(600);
  const w = {front: front().dataset.card, hints: hints()};
  key("q");
  await until(() => front() && front().dataset.card !== "@CARD@", 4000);
  await sleep(600);
  return {s, w, later: front() ? front().dataset.card : null, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestNeedsYouHold(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"workdir": "/r", "description": "needs the operator", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "operator", "title": "git push"}
        entry = {"id": "operator-7", "kind": "operator", "task": "operator/push", "workdir": "/r", "session": "sid-1", "name": "Skills", "status": "active", "enqueued": now - 60, "cmd": "runner-row " + "a" * 16}
        self.write_council({"rasci.json": {"operator/push": row}, "queue.json": {"seq": 7, "entries": [entry]}})
        listed = [{"id": "operator-7", "position": "run", "status": "active", "task": "operator/push", "kind": "operator", "reason": "", "waited_s": 0, "eta_s": None}]
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-queue", NEW_QUEUE, listed)
        needs = {"kind": "confirm", "prompt": "Continue? [y/N]", "code": None, "url": None, "enter": False, "until": now + 600}
        fields = {"task": "operator/push", "command": "git push", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": "", "needs_you": needs}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": needs["prompt"], "created_ts": now - 30, "started": now - 30, "finished": None, "dismissed": False})

    def held(self, name: str) -> dict:
        """Args:
            name: the screenshot and result name.

        Returns:
            Where S, W and then Later left the front card, and the notice titles shown after S and after W.
        """
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#tasks/match", "wait": 1500, "probe": HOLD.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD), "shot": str(OUT / f"chromium-1366-{name}.png")}
        data = self.drive([step], None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertFalse(found["wide"], found)
        return found

    def test_chromium_s_and_w_leave_a_lone_needs_you_card_in_front_and_show_why(self):
        found = self.held("lone")
        self.assertEqual((found["s"]["front"], found["w"]["front"]), (CARD, CARD), found)
        self.assertEqual((found["s"]["hints"], found["w"]["hints"]), ([HINT], [HINT]), found)

    def test_chromium_s_and_w_leave_a_needs_you_card_in_front_of_a_card_behind_it_and_later_puts_it_aside(self):
        review = self.tool("review_request", {**self.arguments("feat: behind", "", self.page("behind.html", PAGE)), **self.branched("feature/behind"), "agent": "Skills", "diff": base.SHIPPED})
        self.assertFalse(review["isError"], review)
        found = self.held("behind")
        self.assertEqual((found["s"]["front"], found["w"]["front"]), (CARD, CARD), found)
        self.assertEqual((found["s"]["hints"], found["w"]["hints"]), ([HINT], [HINT]), found)
        self.assertEqual(found["later"], f"review:{review['structuredContent']['id']}", found)


if __name__ == "__main__":
    unittest.main()
