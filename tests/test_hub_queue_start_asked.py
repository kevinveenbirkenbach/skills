from __future__ import annotations

import json
import subprocess
import time
import unittest

from hub_case import HubCase
from hub_support import HUB, signing
from test_hub_queue_overlay import NEW_QUEUE, ROWS, board_council, calls, fake_queue

QUEUE_TAB = HUB / "templates" / "queuetab.js"
PROBE = r"""
const Q = require(process.argv[1]);
const row = (id, position, trace, extra = {}) => ({id, status: "waiting", position, kind: "test", agent: "Stage", task: "work/c", trace, reason: "", ...extra});
const job = row("test-3", 5, ["rank 4, 2 h waited: 2", "agent order 1", "arrival 7", "line /w behind test-1", "all 2 test slots taken"], {reason: "waits in line behind test-1"});
const jobs = [
  {id: "run-1", status: "active", trace: ["granted"]},
  row("fix-1", 1, ["hotfix first", "rank 0", "arrival 9"], {task: "work/fix", title: "Hotfix the hub"}),
  row("test-1", 2, ["rank 4, 2 h waited: 2", "agent order 1", "arrival 2"]),
  row("test-5", 3, ["rank 4, 2 h waited: 2", "agent order 0", "arrival 8"]),
  row("test-6", 4, ["rank 1", "agent order 3", "arrival 9"]),
  job,
  row("test-9", 6, ["unranked", "arrival 10"]),
];
const record = {at: 1000, jobs: ["j1"]};
const runner = (status, output = "") => [{id: "j1", status, output}, {id: "other", status: "failed", output: "not mine"}];
const found = Q.why(job, jobs);
console.log(JSON.stringify({
  steps: found.steps.map((step) => [step.n, step.key, step.text, step.control, step.target]),
  ahead: found.ahead.map((one) => [one.id, one.position, one.key, one.text]),
  now: found.now,
  hotfix: Q.steps(jobs[1]).map((step) => [step.key, step.control, step.target]),
  bare: Q.why({...job, trace: []}, jobs).steps,
  states: [
    Q.askState(record, {id: "test-3", status: "waiting", override: false}, 1000 + Q.ASK_TIMEOUT_MS - 1),
    Q.askState(record, {id: "test-3", status: "waiting", override: false}, 1000 + Q.ASK_TIMEOUT_MS),
    Q.askState(record, {id: "test-3", status: "waiting", override: true}, 1000 + Q.ASK_TIMEOUT_MS),
    Q.askState(record, {id: "test-3", status: "active", override: true}, 1001),
    Q.askState(record, null, 1001),
    Q.askState(null, {id: "test-3", status: "waiting"}, 1001),
  ],
  fresh: Q.ask(42),
  causes: [
    Q.askCause(record, runner("failed", "start\nqueue.py: no waiting job test-3\n"), false),
    Q.askCause(record, runner("queued"), true),
    Q.askCause(record, runner("queued"), false),
    Q.askCause(record, runner("running"), false),
    Q.askCause(record, runner("done"), false),
    Q.askCause(record, [], false),
  ],
  moves: [
    Q.moveArgv({id: "test-3", status: "waiting", band: "main"}, {id: "test-1", status: "waiting", band: "main"}),
    Q.moveArgv({id: "test-3", status: "waiting", band: "main"}, {id: "fix-1", status: "waiting", band: "hotfix"}),
    Q.moveArgv({id: "test-3", status: "waiting", band: "main"}, {id: "test-3", status: "waiting", band: "main"}),
    Q.moveArgv({id: "test-3", status: "waiting", band: "main"}, {id: "run-1", status: "active", band: "main"}),
    Q.moveArgv(null, {id: "test-1", status: "waiting", band: "main"}),
  ],
  bands: Q.cards([{id: "a", status: "waiting", class: "fix"}, {id: "b", status: "waiting"}]).map((card) => card.band),
}));
"""


class TestWhyHereAndStartAsked(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_the_sort_keys_of_the_trace_read_as_numbered_sentences_each_with_the_control_that_changes_it(self):
        self.assertEqual(self.data["steps"], [
            [1, "rank", "Its task ranks 4, less 2 h waited: 2; a lower number goes first.", "prio", "work/c"],
            [2, "agent", "Its agent Stage stands at place 2 of the agent order.", "agent", "Stage"],
            [3, "arrival", "It arrived as queue job 7; among equals the earlier one goes first.", "move", "test-3"],
            [4, "line", "Its worktree line /w runs one job at a time: it waits behind test-1.", "job", "test-1"],
        ])
        self.assertEqual(self.data["now"], {"text": "Waits its turn behind test-1", "raw": "waits in line behind test-1"})

    def test_the_hotfix_step_only_links_the_task(self):
        self.assertEqual(self.data["hotfix"][0], ["hotfix", "task", "work/fix"])

    def test_negative_control_without_a_trace_the_sheet_shows_no_steps(self):
        self.assertEqual(self.data["bare"], [])

    def test_each_job_ahead_names_the_key_that_put_it_first(self):
        self.assertEqual(self.data["ahead"], [
            ["fix-1", 1, "hotfix", "it is a hotfix"],
            ["test-1", 2, "line", "it holds the worktree line this job waits in"],
            ["test-5", 3, "agent", "its agent stands at place 1 of the agent order"],
            ["test-6", 4, "rank", "its task ranks 1 against 2"],
        ])

    def test_start_asked_holds_until_the_override_shows_the_job_starts_or_sixty_seconds_pass(self):
        self.assertEqual(self.data["states"], ["asked", "expired", "signed", "started", "started", None])
        self.assertEqual(self.data["fresh"], {"at": 42, "jobs": []})

    def test_the_timeout_toast_names_the_cause_from_the_runner_job(self):
        self.assertEqual(self.data["causes"], [
            "The runner failed queue.py override: queue.py: no waiting job test-3",
            "The host runner is down: nobody picked up the signed override",
            "The host runner has not picked up the signed override yet",
            "queue.py override still runs on the host",
            "queue.py override ran, but the queue lists no override for the job",
            "The hub holds no runner job for this Start now",
        ])

    def test_a_drop_inside_the_band_signs_one_move_the_hub_accepts(self):
        self.assertEqual(self.data["moves"], [["move", "test-3", "--before", "test-1"], None, None, None, None])
        self.assertEqual(signing.queue_argv(self.data["moves"][0]), self.data["moves"][0])
        self.assertEqual(self.data["bands"], ["fix", ""])


class TestHubQueueRefresh(HubCase):
    def waiting(self, job_id: str) -> dict:
        return next(job for job in self.snapshot()["queue_jobs"] if job["id"] == job_id)

    def test_after_the_runner_applies_an_override_the_next_state_carries_it_without_the_cache(self):
        self.write_council(board_council(time.time()))
        script = fake_queue(self.state.parent / "fake-skills", NEW_QUEUE, ROWS)
        self.httpd.hub.queue_order.script = script
        self.assertFalse(self.waiting("q-3")["override"])
        (script.parent / "rows.json").write_text(json.dumps([{**row, "override": True} if row["id"] == "q-3" else row for row in ROWS]), encoding="utf-8")
        self.assertFalse(self.waiting("q-3")["override"])
        items = [{"kind": "queue", "argv": ["override", "q-3"]}]
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": self.signed(items, self.pin())}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        job_id = json.loads(body)["jobs"][0]
        self.httpd.hub.claim(job_id, b'{"shown": true}')
        self.httpd.hub.report(job_id, json.dumps({"output": "", "code": 0, "refused": False}).encode())
        self.assertTrue(self.waiting("q-3")["override"])
        self.assertEqual(calls(script), ["list --json"] * 2)


if __name__ == "__main__":
    unittest.main()
