from __future__ import annotations

import json
import threading
import time
import unittest
import unittest.mock

from hub_support import runner
from stubs import stub
from test_hub_agent_start import PATIENCE, TASK, RunnerCase
from test_hub_principals import probe

agentbounds = runner.agentrun.agentbounds
LIMITS = {"wall_seconds": 7200, "memory_bytes": 1, "tokens": 100}


def said(name: str, fresh: int, wrote: int) -> str:
    usage = {"input_tokens": fresh, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 90_000, "output_tokens": wrote}
    return json.dumps({"type": "assistant", "message": {"id": name, "usage": usage}})


class TestBounds(unittest.TestCase):
    def setUp(self):
        self.seen: list[dict] = []
        self.bounds = agentbounds.Bounds(LIMITS, self.told)

    def told(self, result: dict) -> dict:
        self.seen.append(result)
        return {"ok": True}

    def beat(self, *lines: str) -> object:
        self.bounds.heard("".join(f"{line}\n" for line in lines).encode())
        return self.bounds({"output": "", "code": None, "refused": False})

    def ended(self, output: str, code: int) -> str:
        self.assertEqual(self.bounds({"output": output, "code": code, "refused": False}), {"ok": True})
        return self.seen[-1]["output"]

    def test_a_run_past_its_tokens_is_cancelled_with_the_reason_although_no_beat_holds_all_its_lines(self):
        self.assertEqual(self.beat(said("a", 40, 20)), {"ok": True})
        self.assertEqual(self.beat(said("b", 30, 10)), {"ok": True})
        reply = self.beat(said("c", 0, 1))
        self.assertTrue(reply["cancel"])
        self.assertIn("used 101 new tokens, its signed budget is 100.", reply["why"])
        self.assertIn("it may go on until the signed 2 h are over", reply["why"])
        self.assertEqual(len(self.seen), 3)

    def test_a_message_counts_once_and_what_the_cache_gave_back_does_not_count(self):
        for _ in range(5):
            self.assertEqual(self.beat(said("a", 60, 40), "no json", "[1]", '{"type": "assistant", "message": {"id": 3}}'), {"ok": True})

    def test_a_message_that_comes_in_pieces_counts_and_one_without_a_field_still_counts_the_others(self):
        whole = said("a", 90, 20).encode() + b"\n"
        for cut in (whole[:7], whole[7:50], whole[50:]):
            self.bounds.heard(cut)
        self.bounds.heard(b'{"type": "assistant", "message": {"id": "b", "usage": {"output_tokens": 5}}}\n')
        self.assertEqual(self.bounds.spent, 115)

    def test_the_last_report_says_the_time_is_over_only_when_the_box_ended_the_run_for_it(self):
        over = "work\nstopped: the signed 2 h are over\n"
        self.assertEqual([self.ended("work\n", code) for code in (124, 1, 0, 137)], [over, "work\n", "work\n", "work\n"])
        with unittest.mock.patch.object(agentbounds.time, "monotonic", return_value=time.monotonic() + LIMITS["wall_seconds"]):
            self.assertEqual(self.ended("work\n", 137), over)

    def test_an_ended_run_is_not_cancelled_again(self):
        self.bounds.heard(f"{said('a', 999, 0)}\n".encode())
        self.assertEqual(self.ended("", 0), "")


class TestStopInTheStream(RunnerCase):
    def stream(self, job_id: str) -> list[dict]:
        return [row for row in self.httpd.hub.log.listed() if row["kind"] == "run" and row["ref"]["job"] == job_id]

    def spending(self, *lines: str) -> str:
        """Returns:
            The job of a run that wrote lines and was stopped for them.
        """
        stub("hub/runner/agentbox-spending.sh", self.box)
        (self.box.parent / "events.jsonl").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        job_id = self.started()
        with unittest.mock.patch.object(runner, "BEAT", 0.1):
            turn = threading.Thread(target=self.cycle, args=(self.host_runner,))
            begun = time.monotonic()
            turn.start()
            turn.join(PATIENCE)
        self.assertLess(time.monotonic() - begun, PATIENCE)
        self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "failed")
        return job_id

    def test_a_run_past_its_signed_tokens_is_let_go_and_the_stream_says_that_its_box_may_go_on(self):
        job_id = self.spending(said("a", 400_000, 100_001))
        self.assertIn(agentbounds.SPENT.format(500_001, 500_000, 2), self.stream(job_id)[-1]["text"])

    def test_a_line_that_looks_like_a_password_prompt_hides_no_tokens(self):
        self.spending("Password: ", said("a", 400_000, 100_001))

    def test_a_run_the_box_ended_after_two_hours_says_so_in_the_stream(self):
        stub("hub/runner/agentbox-late.sh", self.box)
        job_id = self.started()
        self.cycle(self.host_runner)
        row = self.stream(job_id)[-1]
        self.assertIn("stopped: the signed 2 h are over", row["text"])
        self.assertTrue(row["title"].startswith("failed: agent start Hub "), row["title"])


class TestOrigin(RunnerCase):
    def marked(self) -> dict[str, bool]:
        self.httpd.hub.live_state.invalidate()
        return {entry["now"]: entry.get("from_hub", False) for entry in self.snapshot()["people"].values()}

    def test_the_agent_of_a_signed_start_carries_the_mark_and_no_other_agent_does(self):
        name = f"Hub {TASK}"
        self.write_council({"rasci.json": {**self.tasks, TASK: {**self.tasks[TASK], "worker": name}, "skills/other": {"title": "Other", "status": "running", "worker": "Hub skills/other", "roles": {}}}})
        job_id = self.started()
        self.assertFalse(self.marked()[name], "a start the runner has not taken marks nobody")
        self.claim(job_id)
        found = self.marked()
        self.assertTrue(found[name])
        self.assertFalse(found["Hub skills/other"], "a name alone is no proof of a start")
        self.httpd.hub.jobs.transition(job_id, "running", {"status": "done", "code": 0, "finished": time.time()})
        self.assertFalse(self.marked()[name], "whoever takes the name after the run wears no mark")

    def test_the_words_of_a_face_name_where_the_agent_came_from(self):
        self.assertEqual(probe("(A) => [A.originNote({from_hub: true}), A.originNote({scope: 'external'}), A.originNote({}), A.originNote(undefined)]"), [" · started from the hub", " · External", "", ""])


if __name__ == "__main__":
    unittest.main()
