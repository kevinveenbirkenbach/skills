from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB, iso
from kvb_orchestrator import assisting, crons, ledger, queue_order, transcripts
from test_hub_queue_controls import LEARNED, LEARNED_QUEUE
from test_hub_queue_overlay import calls, fake_queue

TEMPLATES = HUB / "templates"
FOLLOW_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8").replace(process.argv[2], "");
const answers = [200, 304, 304, 200, 200, 304, 304, 304];
const fetched = [];
let tick = 0;
const context = {
  ui: {screen: "stream"}, live: () => true, document: {hidden: false}, window: {}, stream: {quiet: false, rested: false},
  fetchEvents: () => { fetched.push(tick); context.stream.quiet = answers.shift() === 304; },
};
vm.runInNewContext(source, context);
for (tick = 1; tick <= 10; tick += 1) {
  context.follow();
}
console.log(JSON.stringify(fetched));
"""
REST_LINE = "stream.rested = stream.quiet && !stream.rested;"


def line(session: str, ts: float, text: str) -> str:
    return json.dumps({"type": "user", "sessionId": session, "timestamp": iso(ts), "message": {"role": "user", "content": text}}) + "\n"


class TestTranscriptScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = time.time()
        self.hot = self.root / "-repo" / "s1.jsonl"
        self.cold = self.root / "-old" / "s2.jsonl"
        for path in (self.hot, self.cold):
            path.parent.mkdir(parents=True)
        self.hot.write_text(line("s1", self.now - 30, "hot one"), encoding="utf-8")
        self.cold.write_text(line("s2", self.now - 2 * 86400, "cold one"), encoding="utf-8")
        os.utime(self.cold, (self.now - 86400, self.now - 86400))
        self.store = transcripts.Transcripts(self.root)
        patch = mock.patch.object(transcripts, "STREAM_SCAN", 0)
        patch.start()
        self.addCleanup(patch.stop)
        self.store.refresh()

    def texts(self) -> list[str]:
        return sorted(entry["text"] for entry in self.store.since(0))

    def test_a_refresh_without_a_change_opens_no_transcript(self):
        self.assertEqual(self.texts(), ["cold one", "hot one"])
        with mock.patch.object(Path, "open", side_effect=AssertionError("an unchanged transcript was opened")):
            self.store.refresh()
        self.assertEqual(self.texts(), ["cold one", "hot one"])

    def test_a_hot_file_and_a_new_folder_show_at_the_next_refresh_and_a_cold_one_at_the_next_sweep(self):
        with self.hot.open("a", encoding="utf-8") as handle:
            handle.write(line("s1", self.now, "hot two"))
        fresh = self.root / "-repo" / "s1" / "subagents" / "agent-a.jsonl"
        fresh.parent.mkdir(parents=True)
        fresh.write_text(line("s1", self.now, "sub one"), encoding="utf-8")
        with self.cold.open("a", encoding="utf-8") as handle:
            handle.write(line("s2", self.now, "cold two"))
        os.utime(self.cold, (self.now - 86400, self.now - 86400))
        self.store.refresh()
        self.assertEqual(self.texts(), ["cold one", "hot one", "hot two", "sub one"])
        self.store.swept = -float("inf")
        self.store.refresh()
        self.assertEqual(self.texts(), ["cold one", "cold two", "hot one", "hot two", "sub one"])

    def test_a_gone_folder_leaves_the_listing(self):
        self.cold.unlink()
        self.cold.parent.rmdir()
        self.store.swept = -float("inf")
        self.store.refresh()
        self.assertNotIn(str(self.cold.parent), self.store.folders)


class TestBuildMemos(unittest.TestCase):
    def test_a_ledger_sorts_once_per_write_and_keeps_its_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ledger.Ledger(Path(tmp) / "items.json")
            first = store.add({"status": "pending"})
            with mock.patch.object(ledger, "sorted", create=True, wraps=sorted) as sorts:
                listed = store.listed()
                self.assertEqual(store.listed(), listed)
                self.assertEqual(sorts.call_count, 1)
                with self.assertRaises(TypeError):
                    listed[0]["status"] = "changed by a reader"
                listed.clear()
                self.assertEqual([record["status"] for record in store.listed()], ["pending"])
                second = store.add({"status": "pending"})
                self.assertEqual([record["id"] for record in store.listed()], [record["id"] for record in sorted((first, second), key=lambda record: (record["created"], record["id"]))])
                self.assertEqual(sorts.call_count, 2)

    def test_an_output_is_masked_once_however_often_a_build_shows_it(self):
        assisting.SHOWN.clear()
        output = "token=abc123 " + "x" * 5000
        with mock.patch.object(assisting, "masked", wraps=assisting.masked) as masks:
            self.assertEqual(assisting.shown_output(output), assisting.shown_output(output))
        self.assertEqual(masks.call_count, 1)
        self.assertNotIn("abc123", assisting.shown_output(output))

    def test_a_growing_output_keeps_only_its_shown_tails_never_the_whole_texts(self):
        assisting.SHOWN.clear()
        output = ""
        for _ in range(50):
            output += "line of a running job\n" * 2000
            assisting.shown_output(output)
        self.assertEqual(len(assisting.SHOWN), 50)
        self.assertLessEqual(sum(len(key) + len(value) for key, value in assisting.SHOWN.items()), 50 * (16 + assisting.OUTPUT_LIMIT))

    def test_the_same_history_list_is_grouped_once(self):
        rows = [{"id": "test-1-1", "start": 100.0}, {"id": "test-1-2", "start": 200.0}]
        live = crons.queue_live
        with mock.patch.object(live, "grouped_jobs", wraps=live.grouped_jobs) as groups:
            self.assertIs(live.history_jobs(rows), live.history_jobs(rows))
            self.assertEqual(live.history_jobs(list(rows))["test-1"], rows)
        self.assertEqual(groups.call_count, 2)


class TestStreamBackoff(unittest.TestCase):
    def ticks(self, removed: str) -> list[int]:
        done = subprocess.run(["node", "-e", FOLLOW_PROBE, str(TEMPLATES / "page-load.js"), removed], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout)

    def test_an_unchanged_answer_skips_one_tick_and_a_change_polls_every_tick_again(self):
        self.assertEqual(self.ticks(""), [1, 2, 4, 6, 7, 8, 10])

    def test_negative_control_without_the_rest_every_tick_polls(self):
        self.assertIn(REST_LINE, (TEMPLATES / "page-load.js").read_text(encoding="utf-8"))
        self.assertEqual(self.ticks(REST_LINE), list(range(1, 11)))


class TestLearnedShared(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.order = queue_order.QueueOrder(script=fake_queue(base / "skills", LEARNED_QUEUE, LEARNED), council=base, home=base)

    def test_every_caller_within_the_window_shares_one_pair_of_runs(self):
        first = self.order.learned(1000.0)
        self.assertIs(self.order.learned(1000.0 + queue_order.LEARNED_SECONDS - 1), first)
        self.assertEqual(first["learned"], LEARNED)
        self.assertEqual(calls(self.order.script), ["learned --json", "priority list --json"])

    def test_a_stale_queue_runs_it_again_before_it_answers(self):
        first = self.order.learned(1000.0)
        self.order.stale()
        again = self.order.learned(1000.0)
        self.assertIsNot(again, first)
        self.assertIs(self.order.learned(1000.0), again)
        self.assertEqual(len(calls(self.order.script)), 4)

    def test_after_the_window_everyone_gets_the_last_answer_while_one_thread_runs_it_again(self):
        first = self.order.learned(1000.0)
        late = 1000.0 + queue_order.LEARNED_SECONDS
        running, go, runs = threading.Event(), threading.Event(), []
        output = queue_order.queue_output

        def held(script: Path, args: tuple[str, ...], *rest: object) -> str | None:
            runs.append(args)
            running.set()
            go.wait(30)
            return output(script, args, *rest)

        with mock.patch.object(queue_order, "queue_output", held):
            self.assertIs(self.order.learned(late), first)
            self.assertTrue(running.wait(10))
            self.assertIs(self.order.learned(late), first)
            go.set()
            with self.order.learned_lock:
                second = self.order.learned_read[2]
        self.assertIsNot(second, first)
        self.assertEqual(runs, [queue_order.LEARNED_ARGS, queue_order.PRIORITY_ARGS])
        self.assertIs(self.order.learned(late), second)

    def test_a_refresh_that_gets_no_thread_keeps_the_last_answer_and_frees_the_lock(self):
        first = self.order.learned(1000.0)
        with mock.patch.object(threading, "Thread", side_effect=RuntimeError("can't start new thread")):
            self.assertIs(self.order.learned(1000.0 + queue_order.LEARNED_SECONDS), first)
        self.assertFalse(self.order.learned_lock.locked())


if __name__ == "__main__":
    unittest.main()
