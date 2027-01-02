from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import REPO_ROOT
from kvb_orchestrator import tasks
from kvb_orchestrator.placing import NO_RANKING, placed, register_places
from kvb_orchestrator.queuelist.rows import queue_job
from kvb_orchestrator.signed import notes, signing
from test_hub_circles import CORE, STORE, CirclesCase

TEMPLATES = REPO_ROOT / "orchestrator" / "templates"
SKILLS = REPO_ROOT / "skills"
TASKS = {"work/a": {"worker": "Ada", "status": "running"}, "work/b": {"worker": "Bo (session 1234abcd)", "status": "queued"}, "work/old": {"worker": "Bo", "status": "done"}}


def ranks_of(tasks: dict[str, dict], agents: list[str]) -> dict[str, int]:
    """Returns:
        The ranks the hub gives tasks where the operator made no circle.
    """
    with tempfile.TemporaryDirectory() as folder:
        return register_places(SKILLS, Path(folder), tasks, agents)[0]


class TestOrder(CirclesCase):
    def test_the_operator_ranks_the_circles_with_one_signature_and_the_register_follows(self):
        self.signed_and_run(CORE, STORE)
        self.assertEqual(self.view()["ranked"], [])
        ranks, _, unranked = register_places(SKILLS, self.kept, TASKS, ["Ada", "Bo"])
        self.assertEqual((ranks, unranked), ({"work/a": 0, "work/b": 1}, ""))
        jobs = self.signed_and_run(["order", "store", "core"])
        self.assertEqual([job["status"] for job in jobs], ["done"], jobs)
        self.assertEqual(self.view()["ranked"], ["store", "core"])
        ranks, layers, _ = register_places(SKILLS, self.kept, TASKS, ["Ada", "Bo"])
        self.assertEqual(ranks, {"work/b": 0, "work/a": 1})
        self.assertEqual(layers["work/b"], {"layer": "circle", "text": "circle Store rank 1, agent Bo rank 2"})
        self.assertEqual(placed([{"task": "work/b"}, {"task": "queue/gate-1"}], layers), [{"task": "work/b", "place": layers["work/b"]}, {"task": "queue/gate-1"}])

    def test_the_page_lists_the_tasks_of_the_first_circle_first_and_cuts_the_ones_of_the_last(self):
        self.signed_and_run(CORE, STORE, ["order", "store", "core"])
        pinned = {f"work/core-{number}": {"title": "x", "worker": "Ada", "status": "queued", "prio": 1} for number in range(tasks.OPEN_SHOWN)}
        self.write_council({"rasci.json": {**pinned, "work/store": {"title": "x", "worker": "Bo", "status": "queued"}}})
        shown = [row["task"] for row in self.read("/api/state")["tasks"]]
        self.assertEqual((shown[0], len(shown)), ("work/store", tasks.OPEN_SHOWN))

    def test_the_page_lists_a_task_behind_the_one_it_comes_after(self):
        self.write_council({"rasci.json": {"work/a": {"title": "x", "status": "queued", "after": ["work/b"]}, "work/b": {"title": "x", "status": "queued"}}})
        self.assertEqual([row["task"] for row in self.read("/api/state")["tasks"]], ["work/b", "work/a"])

    def test_an_order_of_a_circle_that_is_not_there_is_refused_before_the_signature(self):
        self.change(CORE)
        self.refused(["order", "core", "nowhere"], "there is no circle nowhere to rank")
        for argv in (["order"], ["order", "core", "core"], ["order", "Core"], ["order", "--agent"]):
            with self.subTest(argv=argv), self.assertRaises(signing.Refused):
                notes.notes_argv(argv)

    def test_an_order_without_the_passkey_changes_nothing(self):
        self.signed_and_run(CORE, STORE)
        items = [{"kind": "notes", "argv": ["order", "store", "core"]}]
        other = self.signed([{"kind": "notes", "argv": ["order", "core", "store"]}], self.pin())
        jobs = len(self.httpd.hub.jobs.listed())
        for proof in ({}, other):
            self.assertEqual(self.post_json("/api/notes", {"items": items, "proof": proof}, self.guard(self.host))[0], 400)
        self.assertEqual((self.view()["ranked"], len(self.httpd.hub.jobs.listed())), ([], jobs))

    def test_a_missing_skill_or_a_broken_order_places_no_task_and_the_page_hears_why(self):
        *none, problem = register_places(self.home, self.kept, TASKS, [])
        self.assertEqual((none, NO_RANKING in problem), ([{}, {}], True), problem)
        (self.kept / "memory-circle-order.json").write_text('{"order": "core"}', encoding="utf-8")
        *none, problem = register_places(SKILLS, self.kept, TASKS, [])
        self.assertEqual((none, "memory-circle-order.json" in problem), ([{}, {}], True), problem)
        self.assertEqual(self.read("/api/state")["unranked"], problem)

    def test_a_row_of_the_register_in_another_shape_is_placed_without_what_cannot_be_read(self):
        broken = {"work/a": {"worker": "Ada", "after": None, "prio": "high"}, "work/b": {"worker": ["Bo"], "circle": [], "after": [{}, "work/a"]}, "work/c": {"worker": "Ada", "prio": 2, "estimates": 3}}
        ranks, layers, _ = register_places(SKILLS, self.kept, {task: {**row, "status": "queued"} for task, row in broken.items()}, ["Ada"])
        self.assertEqual(ranks, {"work/c": 0, "work/a": 1, "work/b": 2})
        self.assertEqual(layers["work/b"]["text"], "no circle, no agent")


class TestRows(unittest.TestCase):
    def test_a_queue_row_keeps_its_place_and_its_warning_and_drops_any_other_shape(self):
        place = {"layer": "circle", "text": "circle Core rank 1, agent Ada rank 2"}
        job = queue_job({"id": "gate-1", "place": {**place, "more": 1}, "waits_past_minutes": 60})
        self.assertEqual((job["place"], job["waits_past_minutes"]), (place, 60))
        for raw in ("circle", {"layer": "circle"}, {"layer": "<b>", "text": "x"}, {"layer": 1, "text": "x"}):
            with self.subTest(raw=raw):
                self.assertNotIn("place", queue_job({"id": "gate-1", "place": raw, "waits_past_minutes": "60"}))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestWords(unittest.TestCase):
    def test_the_page_words_the_place_the_warning_and_a_move_in_the_order(self):
        done = subprocess.run(["node", str(REPO_ROOT / "tests" / "fixtures" / "circles" / "placing.js"), str(TEMPLATES / "placing.js")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            "words": ["circle Core rank 1; placed by the order of the circles", ""], "late": ["gate-2", "gate-1"], "title": ["2 jobs wait longer than 60 min", "1 job waits longer than 60 min"],
            "line": "gate-1 has waited 61 min: the CPU", "order": ["c", "a", "b"], "moved": [["b", "a", "c"], ["a", "b", "c"], ["a", "b", "c"], ["a", "b", "c"]], "same": ["a", "b", "c"],
        })

    def warned(self, loads: list) -> dict:
        """Args:
            loads: the queue jobs of each load of the page, "close" where the
                operator closes the warning.
        """
        done = subprocess.run(["node", str(REPO_ROOT / "tests" / "fixtures" / "circles" / "late.js"), str(TEMPLATES), json.dumps(loads)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_closed_warning_comes_back_for_another_job_and_not_when_one_starts(self):
        late = [{"id": name, "status": "waiting", "waited_s": 4000, "waits_past_minutes": 60} for name in ("gate-1", "gate-2")]
        self.assertEqual(self.warned([late, "close", late[:1], late])["after"], [1, 1, 2])
        self.assertEqual(self.warned([late, late[:1]])["raised"][-1], ["1 job waits longer than 60 min", "gate-1"])

    def test_an_open_page_warns_once_when_a_job_becomes_late_and_again_when_another_one_does(self):
        late = [{"id": name, "status": "waiting", "waited_s": 4000, "waits_past_minutes": 60} for name in ("gate-1", "gate-2")]
        self.assertEqual(self.warned([[], late[:1], late[:1], late, []]), {
            "offline": False, "after": [0, 1, 1, 2, 2], "raised": [["1 job waits longer than 60 min", "gate-1"], ["2 jobs wait longer than 60 min", "gate-1 gate-2"]], "closed": ["gate-1", "gate-1 gate-2"], "unranked": [None, " the reason"],
        })


if __name__ == "__main__":
    unittest.main()
