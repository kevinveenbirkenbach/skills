"""Exercise requirement 362: every status and kind in the filter, grouped, counted and shared with the queue clock."""

from __future__ import annotations

import functools
import json
import shutil
import subprocess
import unittest

import hub_support

TEMPLATES = hub_support.HUB / "templates"
PROBE = r"""
const Q = require(process.argv[1]);
const row = (task, fields) => ({task, title: task, worker: "Main", branch: "-", workdir: "-", objective: "-", kind: "task", status: "queued", ended: false, open_work: [], roles: {}, queue: null, ...fields});
const queued = (id, kind, status, ended = false) => row(`queue/${id}`, {kind: "queue", status, ended, queue: {kind, title: id, cmd: "make test"}});
const rows = [
  row("t-open", {open_work: ["A1"]}),
  row("t-waits"),
  row("t-done", {status: "done", ended: true}),
  row("c-1", {kind: "command"}),
  row("h-1", {kind: "hotfix"}),
  queued("q-run", "test", "running"),
  queued("q-wait", "test/review", "awaiting"),
  queued("q-held", "deploy", "awaiting"),
  queued("q-ok", "build", "done", true),
  queued("q-bad", "swarm", "stopped", true),
];
const job = (id, kind, status, reason = "") => ({id, kind, status, reason, agent: "Main"});
const jobs = [job("q-run", "test", "active"), job("q-wait", "test/review", "waiting"), job("q-held", "deploy", "waiting", "held by barrier q-run"), job("q-new", "test/review", "waiting")];
const heldJob = (one) => one.reason.startsWith("held");
const context = {me: "Operator", waits: (one) => one.task === "t-waits", held: (one) => one.task === "queue/q-held"};
const shown = (text) => rows.filter((one) => Q.matches(Q.parse(text), one, context)).map((one) => one.task);
const shownJobs = (text) => jobs.filter((one) => Q.matches(Q.parse(Q.appliedQuery(text, ["status", "kind"])), Q.jobRow(one), {held: () => heldJob(one)})).map((one) => one.id);
const chip = (text, key) => Q.withValues(text, "status", Q.statusWith(Q.statusTicks(text), key, !Q.statusShows(Q.statusTicks(text), key)));
const hidden = chip("agent:Main", "running");
const both = chip(hidden, "waiting");
const back = chip(chip(both, "waiting"), "running");
console.log(JSON.stringify({
  groups: Q.STATUS_GROUPS,
  words: Object.fromEntries(Q.STATUS_IDS.map((id) => [id, shown(`status:${id}`)])),
  none: [shown(""), shown("status:nothing-known")],
  union: [shown("status:running,held"), shown("status:open status:ended"), shown("status:open,ended")],
  counts: Q.statusCounts(rows, jobs, context, heldJob),
  kinds: Q.kindCounts(rows, jobs),
  kindRows: [shown("kind:test/review"), shown("kind:queue"), shown("kind:command,deploy")],
  jobs: {all: shownJobs(""), running: shownJobs("status:running"), waiting: shownJobs("status:waiting"), held: shownJobs("status:held"), open: shownJobs("status:open"), kind: shownJobs("kind:test/review"),
    both: shownJobs("status:waiting kind:test/review"), other: shownJobs("agent:Main title:x")},
  ticks: [Q.statusTicks("status:held,running,Bogus"), Q.statusTicks("status:open -status:ended"), Q.statusTicks("")],
  with: {tickFromNone: Q.statusWith([], "running", true), hideFromNone: Q.statusWith([], "running", false), showLast: Q.statusWith(Q.STATUS_IDS.filter((id) => id !== "held"), "held", true),
    untick: Q.statusWith(["running", "waiting"], "running", false), lastOff: Q.statusWith(["running"], "running", false)},
  shows: [Q.statusShows([], "running"), Q.statusShows(["waiting"], "running"), Q.statusShows(["running"], "running")],
  chips: {hidden, both, back, hiddenTicks: Q.statusTicks(hidden), hiddenJobs: shownJobs(hidden), bothJobs: shownJobs(both), hiddenRows: shown(hidden)},
}));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "taskquery.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStatusAndKindFilter(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_status_has_two_groups_tasks_and_queue_jobs(self):
        self.assertEqual(self.data["groups"], [["tasks", ["open", "work", "waits", "ended"]], ["queue", ["running", "waiting", "held", "failed"]]])

    def test_each_status_reads_its_own_items_tasks_for_tasks_queue_jobs_for_queue_jobs_ended_for_both(self):
        self.assertEqual(self.data["words"], {
            "open": ["t-open", "t-waits", "c-1", "h-1"],
            "work": ["t-open"],
            "waits": ["t-waits"],
            "ended": ["t-done", "queue/q-ok", "queue/q-bad"],
            "running": ["queue/q-run"],
            "waiting": ["queue/q-wait"],
            "held": ["queue/q-held"],
            "failed": ["queue/q-bad"],
        })

    def test_nothing_ticked_shows_everything_and_several_ticked_show_their_union(self):
        everything, unknown = self.data["none"]
        self.assertEqual(len(everything), 10)
        self.assertEqual(unknown, [])
        ticked, anded, either = self.data["union"]
        self.assertEqual(ticked, ["queue/q-run", "queue/q-held"])
        self.assertEqual(anded, [])
        self.assertEqual(either, ["t-open", "t-waits", "t-done", "c-1", "h-1", "queue/q-ok", "queue/q-bad"])

    def test_the_counts_are_the_tasks_and_the_live_queue_jobs(self):
        self.assertEqual(self.data["counts"], {"open": 4, "work": 1, "waits": 1, "ended": 3, "running": 1, "waiting": 2, "held": 1, "failed": 1})

    def test_kind_lists_every_task_kind_and_every_queue_job_kind_of_the_data_with_its_count(self):
        self.assertEqual(self.data["kinds"], [
            {"value": "command", "count": 1, "group": "tasks"}, {"value": "hotfix", "count": 1, "group": "tasks"}, {"value": "queue", "count": 5, "group": "tasks"}, {"value": "task", "count": 3, "group": "tasks"},
            {"value": "build", "count": 1, "group": "queue"}, {"value": "deploy", "count": 1, "group": "queue"}, {"value": "swarm", "count": 1, "group": "queue"}, {"value": "test", "count": 1, "group": "queue"},
            {"value": "test/review", "count": 2, "group": "queue"},
        ])

    def test_kind_reads_the_task_kind_and_a_queue_job_s_own_kind(self):
        self.assertEqual(self.data["kindRows"], [["queue/q-wait"], ["queue/q-run", "queue/q-wait", "queue/q-held", "queue/q-ok", "queue/q-bad"], ["c-1", "queue/q-held"]])

    def test_the_queue_views_read_a_live_job_as_the_tasks_views_read_its_row(self):
        self.assertEqual(self.data["jobs"], {"all": ["q-run", "q-wait", "q-held", "q-new"], "running": ["q-run"], "waiting": ["q-wait", "q-new"], "held": ["q-held"], "open": [],
                                             "kind": ["q-wait", "q-new"], "both": ["q-wait", "q-new"], "other": ["q-run", "q-wait", "q-held", "q-new"]})

    def test_the_boxes_read_only_known_statuses_of_positive_tokens(self):
        self.assertEqual(self.data["ticks"], [["running", "held"], ["open"], []])

    def test_a_tick_from_nothing_shows_it_alone_a_hide_ticks_every_other_and_all_ticked_is_nothing_ticked(self):
        found = self.data["with"]
        self.assertEqual(found["tickFromNone"], ["running"])
        self.assertEqual(found["hideFromNone"], ["open", "work", "waits", "ended", "waiting", "held", "failed"])
        self.assertEqual(found["showLast"], [])
        self.assertEqual(found["untick"], ["waiting"])
        self.assertEqual(found["lastOff"], [])
        self.assertEqual(self.data["shows"], [True, False, True])

    def test_the_clock_switches_write_the_filter_s_status_token_and_hide_only_their_jobs(self):
        chips = self.data["chips"]
        self.assertEqual(chips["hidden"], "agent:Main status:open,work,waits,ended,waiting,held,failed")
        self.assertEqual(chips["hiddenTicks"], ["open", "work", "waits", "ended", "waiting", "held", "failed"])
        self.assertEqual(chips["hiddenJobs"], ["q-wait", "q-held", "q-new"])
        self.assertEqual(chips["bothJobs"], ["q-held"])
        self.assertEqual(chips["back"], "agent:Main")
        self.assertNotIn("queue/q-run", chips["hiddenRows"])
        self.assertEqual(len(chips["hiddenRows"]), 9)


if __name__ == "__main__":
    unittest.main()
