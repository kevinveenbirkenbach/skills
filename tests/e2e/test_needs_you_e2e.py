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
from test_hub_queue_overlay import NEW_QUEUE, fake_queue

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-277-needs-you-shots")))
WIDTHS = ((1366, 768), (390, 844))
DEVICE = {"kind": "device", "prompt": "! First copy your one-time code: ABCD-1234", "code": "ABCD-1234", "url": "https://github.com/login/device", "enter": False}
CONFIRM = {"kind": "confirm", "prompt": "Continue? [y/N]", "code": None, "url": None, "enter": False}
ENTRY = "operator-7"
MATCH = """(async () => {@HELPERS@
  await screenShown(8000);
  const front = () => document.querySelector("#main .match-card.front");
  const stamp = () => front() && front().querySelector(".needs-you-stamp.match-stamp");
  if (!(await until(stamp, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  if (front().dataset.card !== "@DEVICE_CARD@") {
    const dot = await until(() => document.querySelector('#main .match-deck-dot[data-card="@DEVICE_CARD@"]'), 4000);
    if (dot) {
      dot.click();
    }
    await until(() => front() && front().dataset.card === "@DEVICE_CARD@" && stamp(), 4000);
  }
  const first = front().dataset.card;
  await dwell(4500, "an idle deck turns its front card after 3 s, this one must not");
  const stayed = front().dataset.card;
  const moving = getComputedStyle(stamp().querySelector(".needs-you-hand")).animationName;
  stamp().click();
  const sheet = await until(() => document.querySelector("#sheet .needs-you-sheet"), 4000);
  return {
    first, stayed, moving, kind: sheet ? sheet.dataset.needs : null,
    code: text(document.querySelector("#sheet .needs-you-code-value")),
    copy: Boolean(document.querySelector("#sheet .needs-you-code button")),
    open: document.querySelector("#sheet .needs-you-open") ? [document.querySelector("#sheet .needs-you-open").getAttribute("href"), document.querySelector("#sheet .needs-you-open").getAttribute("target")] : null,
    badge: [!document.getElementById("needs-you-badge").hidden, text(document.getElementById("needs-you-badge"))],
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
WAITS = """(async () => {@HELPERS@
  await screenShown(8000);
  const stamp = () => document.querySelector('#main .inbox-list li[data-ref="operator:operator/prune"] .needs-you-stamp');
  if (!(await until(stamp, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const stamps = all("#main .inbox-list .needs-you-stamp").length;
  stamp().click();
  const sheet = await until(() => document.querySelector('#sheet .needs-you-sheet[data-needs="confirm"]'), 4000);
  const answers = sheet ? all("[data-answer]", sheet).map((node) => [node.dataset.answer, text(node)]) : [];
  if (sheet) {
    sheet.querySelector('[data-answer="yes"]').click();
  }
  await until(() => document.getElementById("sheet").hidden, 4000);
  return {stamps, answers, closed: document.getElementById("sheet").hidden, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
STREAM = """(async () => {@HELPERS@
  await screenShown(8000);
  await wholeEntry(await untilPaged(() => document.querySelector("#main .feed li.k-operator"), 15000));
  if (!(await until(() => document.querySelector("#main .feed li.k-operator .needs-you-stamp"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  return {stamps: all("#main .feed li.k-operator .needs-you-stamp").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
QUEUE = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const card = await until(() => document.querySelector('#main .queue-tab .queue-cards [data-job="@ENTRY@"]'), 15000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  card.click();
  const stamp = () => document.querySelector('#sheet .queue-sheet[data-job="@ENTRY@"] .needs-you-stamp');
  if (!(await until(stamp, 4000))) {
    return {error: text(document.getElementById("sheet")).slice(0, 400)};
  }
  return {label: stamp().getAttribute("aria-label"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@ENTRY@", ENTRY).replace("@DEVICE_CARD@", "operator:operator/push")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestNeedsYou(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"workdir": "/r", "description": "needs the operator", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "operator"}
        entry = {"id": ENTRY, "kind": "operator", "task": "operator/push", "workdir": "/r", "session": "sid-1", "name": "Skills", "status": "active", "enqueued": now - 60, "cmd": "runner-row " + "a" * 16}
        self.write_council({"rasci.json": {"operator/push": {**row, "title": "git push"}, "operator/prune": {**row, "title": "docker image prune"}}, "queue.json": {"seq": 7, "entries": [entry]}})
        listed = [{"id": ENTRY, "position": "run", "status": "active", "task": "operator/push", "kind": "operator", "reason": "", "waited_s": 0, "eta_s": None}]
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-queue", NEW_QUEUE, listed)
        self.jobs = {}
        for task, command, needs in (("operator/push", "git push", DEVICE), ("operator/prune", "docker image prune", CONFIRM)):
            fields = {"task": task, "command": command, "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": "", "needs_you": {**needs, "until": now + 600}}
            self.jobs[task] = self.httpd.hub.jobs.add({**fields, "code": None, "output": needs["prompt"], "created_ts": now - 30, "started": now - 30, "finished": None, "dismissed": False})["id"]
        self.page_url = f"http://localhost:{self.port}/"

    def steps(self, name: str, view: str, source: str) -> list[dict]:
        return [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#{view}", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in WIDTHS]

    def run_steps(self, name: str, view: str, source: str, authenticator: dict | None = None) -> list[dict]:
        data = self.drive(self.steps(name, view, source), authenticator)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            self.assertFalse(result["wide"], result)
        return data["results"]

    def test_the_match_card_stamp_opens_the_device_sheet_the_deck_stays_and_the_dock_counts(self):
        for found in self.run_steps("match", "tasks/match", MATCH):
            self.assertEqual(found["first"], found["stayed"])
            self.assertNotEqual(found["moving"], "none")
            self.assertEqual((found["kind"], found["code"], found["copy"]), ("device", "ABCD-1234", True))
            self.assertEqual(found["open"], ["https://github.com/login/device", "_blank"])
            self.assertEqual(found["badge"], [True, "✋2"])

    def test_waits_on_operator_offers_yes_and_no_and_the_signed_yes_reaches_the_hub(self):
        for found in self.run_steps("waits", "tasks/operator", WAITS, self.authenticator()):
            self.assertEqual(found["stamps"], 2)
            self.assertEqual(found["answers"], [["yes", "Yes"], ["no", "No"]])
            self.assertTrue(found["closed"])
        self.assertEqual(self.httpd.hub.prompt_answers.take(self.jobs["operator/prune"]), "y")

    def test_the_stream_row_and_the_controls_queue_card_carry_the_stamp(self):
        for found in self.run_steps("stream", "stream", STREAM):
            self.assertGreaterEqual(found["stamps"], 1)
        for found in self.run_steps("queue", "rules", QUEUE):
            self.assertTrue(found["label"].startswith("Needs you: the command waits for a browser or device login"), found)


if __name__ == "__main__":
    unittest.main()
