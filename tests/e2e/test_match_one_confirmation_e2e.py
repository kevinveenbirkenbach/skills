from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import match_deck_kit as deck_kit
import test_match_release_card_e2e as deck
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.skill_scripts import Scripts

OUT = base.OUT
CHROMIUM = "chromium"
COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"
SHIPPED = [{"path": "x.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+y = 2\n", "note": ""}]
HOLD = 5.0
SHA = "ab" * 20
SEEN = {status: hashlib.sha256(f"one confirmation {status}".encode()).hexdigest() for status in ("queued", "running")}
FAILURE = "verify\nrefused: the staged tree moved"
STAMP = """
  const stamp = () => document.querySelector('#main .match-card[data-card="review:@REVIEW@"] .match-stamp[data-progress]');
  const at = (state) => () => stamp() && stamp().dataset.progress === state;
  const operatorCards = async () => (await served()).map((card) => card.id).filter((id) => id.startsWith("operator:"));
  const seen = () => (stamp() ? {progress: stamp().dataset.progress, words: text(stamp()), wide: stamp().getBoundingClientRect().width > stamp().closest(".match-card").getBoundingClientRect().width} : null);
  const mine = () => document.querySelector('#main .match-card[data-card="review:@REVIEW@"]');
""" + deck_kit.ASK_OPENED
RELEASED = """(async () => {@HELPERS@@CARD@@STEPS@@STAMP@
  await screenShown(8000);
  if (!(await until(card, 8000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  key("d");
  return {reached: Boolean(await until(at("@STATE@"), 20000)), stamp: seen(), operator: await operatorCards()};
})()"""
WAITED = """(async () => {@HELPERS@@CARD@@STEPS@@STAMP@
  new MutationObserver(() => {
    window.e2eFading = window.e2eFading || Boolean(mine() && mine().dataset.fading === "true");
  }).observe(document.getElementById("main"), {subtree: true, childList: true, attributeFilter: ["data-fading"]});
  await askOpened("@SEEN@");
  return {reached: Boolean(await until(at("@STATE@"), 20000)), stamp: seen(), operator: await operatorCards()};
})()"""
FADED = """(async () => {@HELPERS@@CARD@@STEPS@@STAMP@
  const fading = Boolean(await e2eWaits.until(() => window.e2eFading, 8000));
  return {fading, gone: Boolean(await until(() => !mine(), 8000))};
})()"""
FAILED = """(async () => {@HELPERS@@CARD@@STEPS@@STAMP@
  await screenShown(8000);
  if (!(await until(card, 8000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  key("d");
  const reached = Boolean(await until(at("failed"), 30000));
  const tail = stamp() && stamp().querySelector(".match-stamp-tail");
  const retry = stamp() && stamp().querySelector(".match-retry");
  return {reached, stamp: seen(), tail: text(tail), retry: Boolean(retry)};
})()"""
RETRIED = """(async () => {@HELPERS@@CARD@@STEPS@@STAMP@
  stamp().querySelector(".match-retry").click();
  return {reached: Boolean(await until(at("handed"), 20000)), stamp: seen(), operator: await operatorCards()};
})()"""


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestOneConfirmation(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.base = f"http://localhost:{self.port}/"
        self.since: dict[str, float] = {}
        self.failed: set[str] = set()
        self.shown: set[str] = set()
        self.beside(self.runner)

    def due(self, job: dict) -> bool:
        """Returns:
            Whether the stand-in for the runner takes the job on: its state stood for HOLD and the page has shown it.
        """
        if not job.get("source") or job["status"] not in ("queued", "running") or job["task"] in self.failed:
            return False
        now = time.monotonic()
        held = now - self.since.setdefault(f"{job['id']}:{job['status']}", now) >= HOLD
        return held and (job["task"].startswith("operator/bad-") or job["status"] in self.shown)

    def runner(self) -> None:
        for job in filter(self.due, self.httpd.hub.jobs.listed()):
            bad = job["task"].startswith("operator/bad-")
            if job["status"] == "queued":
                self.httpd.hub.claim(job["id"], b'{"shown": true}')
                continue
            if bad:
                self.failed.add(job["task"])
            output = {"output": FAILURE if bad else f"committed {SHA}: tree x on main", "code": 1 if bad else 0, "refused": False, "checked": True}
            self.httpd.hub.report(job["id"], json.dumps(output).encode())

    def requested(self, slug: str) -> str:
        row = {"slug": slug, "command": COMMAND, "dir": str(self.pages), "reason": f"commit {slug}"}
        arguments = {**self.arguments(f"feat: {slug}", "", self.page(f"{slug}.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row, "diff": SHIPPED}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def step(self, template: str, shot: str, url: str = "", **names: str) -> dict:
        step = {"width": 1280, "height": 900, "probe": deck.probe(template, stamp=STAMP, **names), "shot": str(OUT / f"chromium-{shot}.png")}
        return {**step, "url": url} if url else step

    def jobs_of(self, task: str) -> list[dict]:
        return sorted((job for job in self.httpd.hub.jobs.listed() if job["task"] == task), key=lambda job: job["created_ts"])

    def test_chromium_one_confirmation_walks_approved_running_done_then_fades(self):
        review = self.requested("ok-commit")
        steps = [self.step(RELEASED, "approved", f"{self.base}?ok#tasks/match", review=review, state="handed"),
                 self.step(WAITED, "running", review=review, state="running", seen=SEEN["queued"]),
                 self.step(WAITED, "done", review=review, state="done", seen=SEEN["running"]),
                 self.step(FADED, "faded", review=review)]
        shown = lambda status: deck_kit.on_opened_ask(self.httpd.hub, SEEN[status], lambda: self.shown.add(status))
        with mock.patch.object(batches, "UNDO", 0.3), shown("queued"), shown("running"):
            found = self.drive(steps, self.authenticator(), init=deck.INIT)["results"]
        approved, running, done, faded = found
        self.assertNotIn("error", approved, approved)
        for state, seen in (("handed", approved), ("running", running), ("done", done)):
            with self.subTest(state=state):
                self.assertTrue(seen["reached"], seen)
                self.assertEqual(seen["operator"], [], seen)
                self.assertFalse(seen["stamp"]["wide"], seen)
        self.assertTrue(approved["stamp"]["words"].startswith("APPROVED"), approved)
        self.assertIn(f"committed {SHA[:12]}", done["stamp"]["words"])
        self.assertTrue(faded["fading"] and faded["gone"], faded)
        self.assertEqual([job["status"] for job in self.jobs_of("operator/ok-commit")], ["done"])

    def test_chromium_a_failed_run_turns_red_and_retry_signs_again_and_queues_a_new_run(self):
        review = self.requested("bad-commit")
        steps = [self.step(FAILED, "failed", f"{self.base}?bad#tasks/match", review=review), {**self.step(RETRIED, "retried", review=review), "gesture": True}]
        with mock.patch.object(batches, "UNDO", 0.3):
            failed, retried = self.drive(steps, self.authenticator(), init=deck.INIT)["results"]
        self.assertNotIn("error", failed, failed)
        self.assertTrue(failed["reached"] and failed["retry"], failed)
        self.assertIn("refused: the staged tree moved", failed["tail"])
        self.assertTrue(retried["reached"], retried)
        self.assertEqual(retried["operator"], [], retried)
        first, again = self.jobs_of("operator/bad-commit")
        self.assertEqual((first["status"], again["status"], again["source"]), ("failed", "queued", f"review:{review}"))
        self.assertNotEqual(first["proof"]["payload"], again["proof"]["payload"])


if __name__ == "__main__":
    unittest.main()
