from __future__ import annotations

import ast
import contextlib
import io
import json
import mmap
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from unittest import TestCase, main, mock, skipUnless

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import (
    agentlife,
    cloudasking,
    flowtime,
    jobs,
    matching,
    presence,
    receipts,
    records,
    sharedrows,
    sources,
    view,
)
from kvb_orchestrator.errors import Lacking
from kvb_orchestrator.frozen import Rows, derived
from kvb_orchestrator.names import Directory

ORCHESTRATOR = Path(records.__file__).resolve().parents[1]
HOST_CLIENTS = ORCHESTRATOR / "client"
HOST_PYTHON = (3, 11)
HOST_COMMAND = "python{}.{}".format(*HOST_PYTHON)
IMPORTED = Path(__file__).with_name("_host_imports.py")
OF_NEWS = {sharedrows: ("with_moment",), presence: ("answered_calls", "named_calls"), receipts: ("parted",), sources: ("first_heard",), view: ("first_ts",), agentlife: ("of_news",)}
OF_JOBS = {jobs: ("still_open", "newest_consoles")}
OF_DECK = {matching: ("latest_handed",)}
OF_FLOW = {flowtime: ("measured_jobs", "measured_decisions", "measured_commits")}
OF_VIEW = {view: ("withdrawn", "recent_reasons"), cloudasking: ("asked_in_lanes",)}
OF_RECORDS = {agentlife: ("of_asks", "of_decisions", "of_reviews"), **OF_JOBS, **OF_DECK, **OF_FLOW, **OF_VIEW}


class TestHostPython(TestCase):
    def test_every_hub_module_a_host_client_imports_is_valid_for_the_oldest_host_python(self):
        found = subprocess.run([sys.executable, "-B", str(IMPORTED), str(HOST_CLIENTS)], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertIn(records.__file__, found)
        for file in found:
            with self.subTest(file=Path(file).name):
                ast.parse(Path(file).read_text(encoding="utf-8"), feature_version=HOST_PYTHON)

    @skipUnless(shutil.which(HOST_COMMAND), f"no {HOST_COMMAND} here")
    def test_the_host_clients_start_on_the_oldest_host_python(self):
        run = subprocess.run([HOST_COMMAND, "-B", str(IMPORTED), str(HOST_CLIENTS)], capture_output=True, text=True, check=False)
        self.assertEqual((run.returncode, run.stderr), (0, ""))


class TestSharedFile(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "news.jsonl"
        patched = mock.patch.object(records, "parse_line", wraps=records.parse_line)
        self.parsed = patched.start()
        self.addCleanup(patched.stop)

    def read(self) -> tuple[list[dict], int]:
        """Returns:
            The rows read_rows() gives, which equal those of a whole parse,
            and how many lines it parsed for them.
        """
        before = self.parsed.call_count
        rows = sharedrows.read_rows(self.file)
        lines = self.parsed.call_count - before
        self.assertEqual(rows, records.read_jsonl(self.file))
        return list(rows), lines

    def append(self, text: str) -> None:
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write(text)

    def test_an_unchanged_file_is_not_parsed_again_and_a_grown_one_only_past_its_whole_lines(self):
        self.append('{"n": 1}\n{"n": 2}\n')
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 2))
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 0))
        self.assertIs(sharedrows.read_rows(self.file), sharedrows.read_rows(self.file))
        self.append('{"n": 3}\n{"n": ')
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}, {"n": 3}], 2))
        self.append('4}')
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}, {"n": 3}, {"n": 4}], 1))
        self.append('\r{"n": 5}\u2028{"n": 6}\n\n[7]\nno json\n')
        self.assertEqual(self.read()[0], [{"n": number} for number in range(1, 7)])

    def test_a_read_that_breaks_off_loses_no_row_of_the_next_one(self):
        self.append('{"n": 1}\n')
        self.read()
        self.append('{"n": 2}\n{"n": 3}\n')
        with mock.patch.object(sharedrows, "frozen", side_effect=MemoryError), self.assertRaises(MemoryError):
            sharedrows.read_rows(self.file)
        self.assertEqual(self.read()[0], [{"n": 1}, {"n": 2}, {"n": 3}])

    def test_a_cut_a_rewritten_and_a_replaced_file_are_parsed_anew(self):
        self.append('{"n": 1}\n{"n": 2}\n')
        self.read()
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        self.file.write_text('{"n": 8}\n{"n": 2}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 8}, {"n": 2}], 2))
        other = self.file.with_name("other")
        other.write_text('{"n": 9}\n{"n": 2}\n', encoding="utf-8")
        times = self.file.stat()
        os.utime(other, ns=(times.st_atime_ns, times.st_mtime_ns))
        other.replace(self.file)
        self.assertEqual(self.read(), ([{"n": 9}, {"n": 2}], 2))

    def test_a_change_that_leaves_the_size_and_the_times_shows_at_the_next_read(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        with self.file.open("r+b") as handle, mmap.mmap(handle.fileno(), 0) as mapped:
            mapped[6:7] = b"2"
            self.assertEqual(self.read()[0], [{"n": 2}])
            mapped[6:7] = b"3"
            self.assertEqual(self.read(), ([{"n": 3}], 1))

    def test_a_failed_read_is_empty_keeps_nothing_and_is_tried_again(self):
        self.assertEqual(self.read(), ([], 0))
        self.append('{"n": 1}\n')
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        with mock.patch.object(sharedrows, "read_bytes", side_effect=OSError("busy")), mock.patch.object(records, "read_bytes", side_effect=OSError("busy")):
            self.assertEqual(self.read(), ([], 0))
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        with self.file.open("ab") as handle:
            handle.write(b'{"n": 2}\n\xff\n')
        self.assertEqual(self.read()[0], [])
        self.file.write_text('{"n": 1}\n{"n": 2}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 2))
        linked = self.file.with_name("linked")
        linked.symlink_to(self.file)
        self.assertEqual((sharedrows.read_rows(linked), records.read_jsonl(linked)), ([], []))

    def test_two_threads_that_miss_the_same_file_parse_it_once_and_share_its_rows(self):
        self.append('{"n": 1}\n')
        found: list[list[dict]] = []
        second = threading.Thread(target=lambda: found.append(sharedrows.read_rows(self.file)))

        def parse(line: str) -> dict:
            if not second.is_alive():
                second.start()
            second.join(0.2)
            return json.loads(line)

        with mock.patch.object(records, "parse_line", side_effect=parse) as parsed:
            first = sharedrows.read_rows(self.file)
            second.join(10)
        self.assertEqual((first, parsed.call_count), ([{"n": 1}], 1))
        self.assertIs(found[0], first)

    def test_a_parse_holds_up_no_reader_of_another_file(self):
        other = self.file.with_name("other.jsonl")
        self.append('{"n": 1}\n')
        other.write_text('{"n": 2}\n', encoding="utf-8")
        found = []

        def parse(line: str) -> dict:
            if line == '{"n": 1}':
                reader = threading.Thread(target=lambda: found.append(sharedrows.read_rows(other)), daemon=True)
                reader.start()
                reader.join(10)
            return json.loads(line)

        with mock.patch.object(records, "parse_line", side_effect=parse):
            sharedrows.read_rows(self.file)
        self.assertEqual(found, [[{"n": 2}]])

    def test_only_the_last_files_are_kept(self):
        for number in range(sharedrows.SHARED_KEPT + 1):
            file = self.file.with_name(f"{number}.jsonl")
            file.write_text("{}\n", encoding="utf-8")
            sharedrows.read_rows(file)
        self.assertEqual(len(sharedrows.shared_files), sharedrows.SHARED_KEPT)

    def test_no_caller_changes_a_row_the_next_one_reads(self):
        line = {"n": 1, "to": ["One"], "ref": {"ids": [1, {"deep": []}]}}
        self.append(json.dumps(line))
        rows = sharedrows.read_rows(self.file)
        for write in (lambda: rows.append({}), lambda: rows[0].update(n=2), lambda: rows[0]["to"].clear(), lambda: rows[0]["ref"]["ids"][1]["deep"].append(1)):
            with self.assertRaises(TypeError):
                write()
        self.assertEqual(self.read(), ([line], 0))


def counted(rows: list[dict], calls: list[object], other: object) -> dict:
    calls.append(other)
    return {"rows": len(rows), "names": [row["n"] for row in rows]}


def broken(rows: list[dict], calls: list[object]) -> None:
    calls.append(len(rows))
    raise ValueError("a row nobody can read")


class TestDerived(TestCase):
    def test_a_result_is_kept_for_the_same_rows_and_the_same_other_objects_alone(self):
        rows, calls, one, two = Rows([{"n": 1}]), [], object(), object()
        first = derived(rows, counted, calls, one)
        self.assertIs(derived(rows, counted, calls, one), first)
        self.assertEqual((first, calls), ({"rows": 1, "names": [1]}, [one]))
        derived(rows, counted, calls, two)
        derived(Rows([*rows, {"n": 2}]), counted, calls, two)
        self.assertEqual(calls, [one, two, two])
        self.assertEqual(derived(rows, len), 1)

    def test_a_plain_list_which_its_owner_may_change_keeps_nothing(self):
        rows, calls = [{"n": 1}], []
        self.assertEqual(derived(rows, counted, calls, None)["rows"], 1)
        rows.append({"n": 2})
        self.assertEqual(derived(rows, counted, calls, None)["rows"], 2)

    def test_no_caller_changes_a_kept_result_and_a_failed_one_is_not_kept(self):
        rows, calls = Rows([{"n": 1}]), []
        for write in (lambda found: found.update(rows=2), lambda found: found["names"].append(2)):
            with self.assertRaises(TypeError):
                write(derived(rows, counted, calls, None))
        for _ in range(2):
            with self.assertRaises(ValueError):
                derived(rows, broken, calls)
        self.assertEqual(calls, [None, 1, 1])


class TestReaderWindows(HubCase):
    def news(self, now: float) -> Rows:
        day = view.RADIO_WINDOW
        return Rows([{"ts": now - age, "from": "One", "to": [], "class": "broadcast", "text": str(age)} for age in (5 * day, 2 * day, day + 1, day - 1, 3600, 5)])

    def test_the_readers_of_a_live_window_and_of_the_last_day_come_from_one_pass(self):
        now, day = time.time(), view.RADIO_WINDOW
        hub = self.httpd.hub
        with mock.patch.object(view, "inline", wraps=view.inline) as passes:
            hub.state(now - day, now, now, 0)
            self.assertEqual(passes.call_count, 1)
            hub.state(now - 60, now, now, 0)
            self.assertEqual(passes.call_count, 2)
            hub.state(now - 5 * day, now - 3 * day, now, 0)
            self.assertEqual(passes.call_count, 4)

    def test_one_pass_over_two_windows_answers_like_a_pass_over_each(self):
        now, day = time.time(), view.RADIO_WINDOW
        hub, news = self.httpd.hub, self.news(now)
        self.write_council({"radio-seen/" + "1" * 8 + "-1111-4111-8111-" + "1" * 12 + ".json": {"radio": now - 60}})
        self.assertEqual(len(hub.inlined(news, (now - 6 * day, now), now)), len(news))
        for window in ((now - day, now), (now - 3 * day, now), (now - 3600, now - 60), (now - 6 * day, now - day), (now - 6 * day, now - 3 * day)):
            with self.subTest(window=window):
                self.assertEqual(hub.inlined_twice(news, window, now), (hub.inlined(news, window, now), hub.inlined(news, (now - day, now), now)))

    def test_an_error_in_one_window_leaves_the_other_whole(self):
        now, day = time.time(), view.RADIO_WINDOW
        found = {now - 60: {"readers": [], "acks": []}}

        def failing(*args: object) -> dict[float, dict]:
            begin, end = args[-2]
            if begin <= now - 7200 <= end:
                raise ValueError("a row nobody can read")
            return found

        with mock.patch.object(view, "inline", failing), mock.patch.dict(Lacking.told, clear=True), contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(self.httpd.hub.inlined_twice(Rows(()), (now - 3600, now), now), (found, {}))
            self.assertEqual(self.httpd.hub.inlined_twice(Rows(()), (now - day, now), now), ({}, {}))
        self.assertEqual(said.getvalue().splitlines(), ["the radio shows no readers: ValueError: a row nobody can read; check the receipts and the news in the council root"])


class TestSignsOfLife(TestCase):
    def newest(self, directory: Directory, **kept: list[dict]) -> dict[str, float]:
        plain = {"beats": {}, "news": [], "asks": [], "decisions": [], "reviews": [], "queue": [], "changes": []}
        return agentlife.newest(agentlife.Signs(**{**plain, **kept}), directory)

    def test_the_newest_sign_counts_whatever_kind_it_is_and_follows_a_new_directory(self):
        session = "1" * 8 + "-1111-4111-8111-" + "1" * 12
        directory = Directory([{"session": session, "name": "One", "first_seen": 1.0, "source": "claim"}])
        kept = {
            "news": Rows([{"from": "One", "ts": 5.0}, {"from": "One", "ts": 4.0}, {"from": 7, "ts": 9.0}, {"from": "One", "ts": "never"}]),
            "asks": Rows([{"session": session, "created_ts": 6.0}, {"session": ["no"], "created_ts": 9.0}]),
            "decisions": Rows([{"agent": "One", "created_ts": 7.0}, {"created_ts": 9.0}]),
            "reviews": Rows([{"agent": "Two", "agent_session": session, "created": "1970-01-01T00:00:08+00:00"}, {"agent": "Two", "created": "1970-01-01T00:00:03+00:00"}]),
        }
        for count, moment in enumerate((5.0, 6.0, 7.0, 8.0), 1):
            with self.subTest(kinds=count):
                self.assertEqual(self.newest(directory, **dict(list(kept.items())[:count]))[session], moment)
        self.assertEqual(self.newest(directory, **kept), {session: 8.0, "name:Two": 3.0})
        self.assertEqual(self.newest(Directory([]), **kept), {session: 8.0, "name:One": 7.0, "name:Two": 3.0})


class TestOneReadOfTheJobs(HubCase):
    def add_job(self, status: str) -> str:
        now = time.time()
        return self.httpd.hub.jobs.add({"task": "work/alpha", "command": "make", "directory": "/", "sha256": "", "status": status, "proof": None, "head": "", "code": None, "output": "", "created_ts": now, "started": now, "finished": None, "dismissed": False})["id"]

    def ending(self, job: str, before: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object) -> object:
            self.httpd.hub.jobs.change(job, {"status": "done"})
            return before(*args)

        return call

    def test_a_job_that_ends_while_a_state_is_built_is_shown_at_one_moment(self):
        hub = self.httpd.hub
        hub.runner_markers.mkdir(exist_ok=True)
        for place, name in ((view, "graph"), (type(hub), "match_open"), (type(hub), "rule_rows"), (view, "night_parts")):
            with self.subTest(during=name):
                job = self.add_job("running")
                marker = hub.runner_markers / f"{job}.json"
                marker.write_text(json.dumps({"pid": 1, "job": job, "task": "work/alpha", "started": time.time()}), encoding="utf-8")
                with mock.patch.object(place, name, self.ending(job, getattr(place, name))):
                    state = hub.state(time.time() - 60, time.time(), time.time(), 0)
                shown = {row["id"]: row["status"] for row in state["jobs"]}[job]
                running = int(shown == "running")
                self.assertEqual((state["badges"]["artifacts"], [row["job"] for row in state["runner"]]), (running, [job] * running))
                marker.unlink()


class TestPageReads(HubCase):
    def grown(self, rows: list[dict]) -> None:
        with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl(rows))

    def test_a_state_a_deck_and_an_event_stream_parse_each_radio_row_once(self):
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([{"ts": now - number, "from": f"Agent {number}", "to": [], "text": "x"} for number in range(50, 0, -1)])})
        hub = self.httpd.hub

        def reads() -> tuple[int, int]:
            with mock.patch.object(records, "parse_line", wraps=records.parse_line) as parsed:
                state = hub.state(now - 60, time.time(), time.time(), 0)
                hub.match_cards()
                hub.events({})
            return len(state["radio"]), parsed.call_count

        self.assertEqual(reads(), (50, 50))
        self.assertEqual(reads(), (50, 0))
        self.grown([{"ts": now, "from": "New", "to": [], "text": "y"}])
        self.assertEqual(reads(), (51, 1))

    def watched(self) -> list[str]:
        """Returns:
            A list each function of OF_NEWS and OF_RECORDS adds its name to
            when it runs, from now to the end of the test.
        """
        ran: list[str] = []

        def noted(name: str, function: Callable[..., object]) -> Callable[..., object]:
            def call(*args: object) -> object:
                ran.append(name)
                return function(*args)

            return call

        for module, names in (*OF_NEWS.items(), *OF_RECORDS.items()):
            for name in names:
                patched = mock.patch.object(module, name, noted(name, getattr(module, name)))
                patched.start()
                self.addCleanup(patched.stop)
        return ran

    def test_a_second_answer_computes_nothing_from_unchanged_rows_again(self):
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([{"ts": now - 50, "from": "One", "to": ["Two"], "class": "call", "text": "x"}, {"ts": now - 40, "from": "Two", "to": [], "class": "receipt", "call": now - 50, "text": "y"}])})
        hub, ran = self.httpd.hub, self.watched()

        def answered() -> list[str]:
            ran.clear()
            hub.state(now - 60, time.time(), time.time(), 0)
            hub.match_cards()
            hub.events({})
            hub.flow_view({})
            hub.cloud_agents()
            return sorted(ran)

        of_news, of_records = ([name for names in kept.values() for name in names] for kept in (OF_NEWS, OF_RECORDS))
        self.assertEqual(answered(), sorted(of_news + of_records))
        self.assertEqual(answered(), [])
        self.grown([{"ts": now, "from": "One", "to": [], "text": "z"}])
        self.assertEqual(answered(), sorted(of_news))
        self.create_ask(ASK)
        self.assertEqual(answered(), ["of_asks"])
        self.httpd.hub.jobs.add({"task": "work/alpha", "command": "make", "directory": "/", "sha256": "", "status": "running", "proof": None, "code": None, "output": "", "created_ts": now, "started": now, "finished": None, "dismissed": False})
        self.assertEqual(answered(), sorted([*(name for names in (*OF_JOBS.values(), *OF_DECK.values()) for name in names), "measured_jobs"]))


if __name__ == "__main__":
    main()
