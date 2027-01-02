from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_e2e_browser import needs_chromium, shots
from test_circles_channels_e2e import HANDS, SIZES, HandsCase, done, turned

OUT = shots("hub-380-shots")
LOOK = (HERE / "rank_hands.js").read_text(encoding="utf-8")
LATE = "1 job waits longer than 60 min"


def looked(what: str, name: str = "") -> str:
    return LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("@WHAT@", what).replace("@NAME@", name)


@needs_chromium
class TestCircleRank(HandsCase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def circles_kept(self) -> None:
        rows = {circle: {"name": name, "agents": [], "people": [], "circles": []} for circle, name in (("inner", "Inner"), ("team", "Team"))}
        (self.kept / "memory-circles.json").write_text(json.dumps(rows), encoding="utf-8")

    def late_rows(self) -> None:
        rows = [{**row, **({"waits_past_minutes": 60, "waited_s": 4000, "place": {"layer": "circle", "text": "circle Team rank 1, agent Ada rank 2"}} if row["id"] == queue_kit.WAITING else {})} for row in queue_kit.waiting_rows()]
        script = queue_kit.install(self, time.time())
        script.with_name("rows.json").write_text(json.dumps(rows), encoding="utf-8")

    def commands(self, kind: str) -> list[str]:
        return [job["command"] for job in self.httpd.hub.jobs.listed() if job["kind"] == kind]

    def test_the_operator_ranks_the_circles_and_signs_the_order(self):
        self.circles_kept()
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    before = len(self.commands("notes"))
                    down = {**done(hand, '[data-rank-step="inner:1"]'), "probe": looked("ranks"), "shot": str(OUT / f"chromium-{size[0]}-order-{hand}.png")}
                    first, moved, signed = self.walked(size, "rules/circles", [{**turned(hand, "Order of the circles"), "probe": looked("ranks")}, down, {**done(hand, "[data-rank-sign]"), "probe": looked("toast", "Rank the circles")}])
                    self.assertEqual(first["ranks"], ["1. Inner", "2. Team"])
                    self.assertEqual((moved["ranks"], moved["focus"], moved["locked"]), (["1. Team", "2. Inner"], "inner:-1", False))
                    self.assertIn("Rank the circles: Team, Inner", signed["toast"])
                    self.assertEqual(self.commands("notes")[before:], ["circles.py order team inner"])

    def test_a_late_job_raises_one_warning_whose_jump_puts_it_first(self):
        self.late_rows()
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    before = len(queue_kit.queue_jobs(self))
                    jump = f'#toasts [data-late="{queue_kit.WAITING}"] button'
                    warned, jumped = self.walked(size, "home", [{"probe": looked("warned"), "shot": str(OUT / f"chromium-{size[0]}-warning-{hand}.png")}, {**done(hand, jump), "probe": looked("toast", "Jump")}])
                    self.assertEqual((warned["title"], warned["count"], warned["fits"]), (LATE, 1, True), warned)
                    self.assertEqual(len(warned["lines"]), 1)
                    self.assertRegex(warned["lines"][0], rf"^{queue_kit.WAITING} has waited 6[67] min: \S")
                    self.assertIn(queue_kit.WAITING, jumped["toast"])
                    self.assertEqual([job["command"] for job in queue_kit.queue_jobs(self)[before:]], [f"queue.py jump {queue_kit.WAITING}"])

    def test_the_sheet_of_a_queue_job_and_of_a_task_names_the_layer_that_placed_it(self):
        self.late_rows()
        job, task = f'.queue-tab .queue-card[data-job="{queue_kit.WAITING}"]', '[title="Open work/alpha"]'
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    (sheet,) = self.walked(size, "tasks/queue", [done(hand, '.queue-modes button[data-mode="row"]'), {**done(hand, job), "probe": looked("place"), "shot": str(OUT / f"chromium-{size[0]}-job-{hand}.png")}])
                    self.assertEqual(sheet["place"], "circle Team rank 1, agent Ada rank 2; placed by the order of the circles", sheet)
                    (sheet,) = self.walked(size, "tasks/list", [{"click": task, "probe": looked("place"), "shot": str(OUT / f"chromium-{size[0]}-task.png")}])
                    self.assertRegex(sheet["place"] or "", r"^no circle, .*; placed by ", sheet)


if __name__ == "__main__":
    unittest.main()
