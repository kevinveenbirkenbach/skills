"""Exercise requirement 130 in the hub: a queue job's title is its headline, its command below, and the Tasks search matches it."""

from __future__ import annotations

import json
import subprocess
import unittest

import hub_support
import resources as sampler
from kvb_orchestrator import queue_order, tasks
from test_council_root import load

TEMPLATES = hub_support.HUB / "templates"
titles = load(hub_support.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "titles.py", "hub_queue_titles_blanks")
TITLE = "Queue stacked card lint"
CMD = "make lint"
PROBE = r"""
const Kanban = require(process.argv[1]);
const QueueTab = require(process.argv[2]);
const Resources = require(process.argv[3]);
const title = process.argv[4];
const row = (queue) => ({task: "queue/test-7", title: queue.title || queue.cmd, worker: "Stage", branch: "-", workdir: "/w", objective: "-", kind: "queue", queue});
const titled = row({title, cmd: "make lint"});
const plain = row({title: "", cmd: "make lint"});
const task = {task: "work/a", title: "Write docs", worker: "Docs", branch: "b", workdir: "/w", objective: "-", kind: "task", queue: null};
const hits = (q) => [titled, plain, task].filter((one) => Kanban.searchTexts(one).some((text) => text.includes(q))).map((one) => `${one.task}:${one.queue ? one.queue.title : ""}`);
const live = [{id: "test-7", status: "waiting", title, cmd: "make lint"}, {id: "test-8", status: "waiting", title: "", cmd: "make test"}];
const mark = {steps: [{id: "test-7", reason: "", from: 1, to: 2}, {id: "test-8", reason: "", from: 2, to: 3}], hung: [], jobs: {"test-8": {agent: "Docs", task: "work/a"}}};
console.log(JSON.stringify({
  command: [Kanban.commandOf(titled), Kanban.commandOf(plain), Kanban.commandOf(task)],
  stacked: hits("stacked card"),
  lint: hits("make lint"),
  none: hits("no such words"),
  headline: [QueueTab.headline(live[0]), QueueTab.headline(live[1]), QueueTab.headline({id: "x", title: "   ", cmd: "c"}), QueueTab.headline(null)],
  cards: QueueTab.cards(live).map((card) => [card.id, card.headline, card.command]),
  heads: Resources.queueRows(mark, live).heads.map((one) => [one.id, one.title || null, one.command || null, one.agent]),
}));
"""


class TestNodeHeadlineAndSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "kanban.js"), str(TEMPLATES / "queuetab.js"), str(TEMPLATES / "resources.js"), TITLE],
                              capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_only_a_titled_queue_job_shows_its_command_below(self):
        self.assertEqual(self.data["command"], [CMD, "", ""])

    def test_the_search_finds_the_job_by_its_title(self):
        self.assertEqual(self.data["stacked"], [f"queue/test-7:{TITLE}"])

    def test_the_search_still_finds_a_titled_job_by_its_command(self):
        self.assertEqual(self.data["lint"], [f"queue/test-7:{TITLE}", "queue/test-7:"])

    def test_negative_control_words_in_no_row_find_nothing(self):
        self.assertEqual(self.data["none"], [])

    def test_the_queue_card_headline_is_the_title_with_the_command_else_the_id(self):
        self.assertEqual(self.data["headline"], [{"headline": TITLE, "command": CMD}, {"headline": "test-8", "command": ""}, {"headline": "x", "command": ""}, {"headline": "", "command": ""}])
        self.assertEqual(self.data["cards"], [["test-7", TITLE, CMD], ["test-8", "test-8", ""]])

    def test_the_queue_head_popup_rows_carry_the_live_title_and_command(self):
        self.assertEqual(self.data["heads"], [["test-7", TITLE, CMD, ""], ["test-8", None, None, "Docs"]])


class TestHubRows(unittest.TestCase):
    def test_job_title_strips_control_characters_and_caps(self):
        self.assertEqual(tasks.job_title(f"a\nb\x1b{chr(0x202E)}c"), "a b c")
        self.assertEqual(len(tasks.job_title("t" * 400)), tasks.TITLE_SHOWN)
        self.assertEqual([tasks.job_title(None), tasks.job_title(3)], ["", ""])

    def test_job_title_reads_every_blank_filler_of_titles_py_as_a_space(self):
        self.assertEqual(tasks.BLANKS, titles.BLANKS)
        for char in sorted(titles.BLANKS):
            with self.subTest(code=hex(ord(char))):
                self.assertEqual(tasks.job_title(f"lint{char}now"), "lint now")
                self.assertEqual(queue_order.queue_job({"id": "t", "status": "waiting", "title": f"lint{char}now"})["title"], "lint now")
        self.assertNotIn("title", queue_order.queue_job({"id": "t", "status": "waiting", "title": chr(0x3164) * 3}))

    def test_negative_control_a_visible_letter_next_to_a_filler_stays(self):
        self.assertEqual(tasks.job_title(f"Gate{chr(0x3163)}wt1"), f"Gate{chr(0x3163)}wt1")

    def test_a_titled_queue_row_heads_with_its_title_and_keeps_its_command(self):
        row = tasks.queue_row({"id": "test-7", "cmd": CMD, "kind": "test", "task": "work/a", "workdir": "/w", "title": TITLE, "status": "waiting"}, 1.0, [])
        self.assertEqual((row["title"], row["queue"]["title"], row["queue"]["cmd"]), (TITLE, TITLE, CMD))

    def test_negative_control_an_untitled_queue_row_heads_with_its_command(self):
        row = tasks.queue_row({"id": "test-8", "cmd": CMD, "kind": "test", "task": "work/a", "workdir": "/w", "status": "waiting"}, 1.0, [])
        self.assertEqual((row["title"], row["queue"]["title"]), (CMD, ""))

    def test_the_board_row_carries_a_cleaned_title_and_the_command(self):
        job = queue_order.queue_job({"id": "test-7", "status": "waiting", "title": "x\n\x07y", "cmd": CMD})
        self.assertEqual((job["title"], job["cmd"]), ("x y", CMD))
        self.assertNotIn("title", queue_order.queue_job({"id": "test-8", "status": "waiting", "title": ["no"]}))
        self.assertNotIn("title", queue_order.queue_job({"id": "test-9", "status": "waiting", "title": "\n\x07"}))

    def test_the_sampler_keeps_a_cleaned_title_only_when_one_is_left(self):
        rows = [{"id": "a", "agent": "Stage", "task": "t", "title": "Lint\x1b now"}, {"id": "b", "agent": "Docs", "task": "u", "title": "\n"}]
        self.assertEqual(sampler.job_owners(rows, ["a", "b"]), {"a": {"agent": "Stage", "task": "t", "title": "Lint now"}, "b": {"agent": "Docs", "task": "u"}})


if __name__ == "__main__":
    unittest.main()
