from __future__ import annotations

import ast
import contextlib
import copy
import json
import mmap
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import weakref
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import (
    accounts,
    agentlife,
    council,
    flowtime,
    jobs,
    ledger,
    presence,
    receipts,
    records,
    register,
    routing,
    sources,
    timeline,
    view,
)
from kvb_orchestrator.names import Directory
from kvb_orchestrator.needsyou import NEEDS_YOU

ORCHESTRATOR = Path(records.__file__).resolve().parents[1]
HOST_PYTHON = (3, 11)
HOST_CLIENTS = ("avatars", "belts", "beltsforge")


class Counted:
    """A function that counts its calls."""

    def __init__(self, function: object) -> None:
        self.function = function
        self.calls = 0

    def __call__(self, *args: object, **named: object) -> object:
        self.calls += 1
        return self.function(*args, **named)


def spoil(value: object) -> None:
    """Tries to change value and every dict, list and set in it, as a careless caller would."""
    if isinstance(value, dict):
        within, changes = list(value.values()), (lambda: value.update(spoiled=True), lambda: value.pop(next(iter(value))), value.clear)
    elif isinstance(value, list):
        within, changes = list(value), (lambda: value.append("spoiled"), value.reverse, value.clear)
    elif isinstance(value, set):
        within, changes = [], (lambda: value.add("spoiled"), value.clear)
    else:
        within, changes = list(value) if isinstance(value, tuple) else [], ()
    for item in within:
        spoil(item)
    for change in changes:
        with contextlib.suppress(TypeError, StopIteration):
            change()


class TestHostPython(unittest.TestCase):
    def test_every_hub_module_a_host_client_imports_is_valid_for_the_oldest_host_python(self):
        code = f"import sys; sys.path[:0] = {[str(ORCHESTRATOR), str(ORCHESTRATOR / 'client')]!r}; import {', '.join(HOST_CLIENTS)}; print(*(module.__file__ for name, module in sys.modules.items() if name.startswith('kvb_orchestrator.')), sep='\\n')"
        found = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True).stdout.split("\n")[:-1]
        self.assertIn(records.__file__, found)
        for file in found:
            with self.subTest(file=Path(file).name):
                ast.parse(Path(file).read_text(encoding="utf-8"), feature_version=HOST_PYTHON)


class TestReadRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "news.jsonl"
        self.parsed = Counted(records.parse_line)
        patched = mock.patch.object(records, "parse_line", self.parsed)
        patched.start()
        self.addCleanup(patched.stop)

    def read(self) -> tuple[list[dict], int]:
        before = self.parsed.calls
        return list(records.read_rows(self.file)), self.parsed.calls - before

    def test_a_file_is_parsed_once_until_it_grows_is_cut_or_is_replaced(self):
        self.file.write_text('{"n": 1}\n{"n": 2}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 2))
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 0))
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write('{"n": 3}\n{"half')
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}, {"n": 3}], 4))
        self.assertEqual(self.read()[1], 0)
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        other = self.file.with_name("other")
        other.write_text('{"n": 9}\n', encoding="utf-8")
        times = self.file.stat()
        os.utime(other, ns=(times.st_atime_ns, times.st_mtime_ns))
        other.replace(self.file)
        self.assertEqual(self.read(), ([{"n": 9}], 1))

    def test_a_change_that_leaves_the_size_and_the_times_shows_at_the_next_read(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        with self.file.open("r+b") as handle, mmap.mmap(handle.fileno(), 0) as mapped:
            mapped[6:7] = b"2"
            self.assertEqual(self.read()[0], [{"n": 2}])
            mapped[6:7] = b"3"
            self.assertEqual(self.read(), ([{"n": 3}], 1))

    def test_a_failed_read_is_empty_keeps_nothing_and_is_tried_again(self):
        self.assertEqual(self.read(), ([], 0))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        with mock.patch.object(records, "read_bytes", side_effect=OSError("busy")):
            self.assertEqual(self.read(), ([], 0))
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        self.file.write_bytes(b"\xff\n")
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([], 0), False))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([{"n": 1}], 1), True))
        self.file.unlink()
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([], 0), False))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        linked = self.file.with_name("linked")
        linked.symlink_to(self.file)
        self.assertEqual(list(records.read_rows(linked)), records.read_jsonl(linked))

    def test_a_file_that_grows_while_it_is_read_is_read_again(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        whole = records.read_bytes

        def slow(path: Path, limit: int | None) -> bytes:
            data = whole(path, limit)
            with path.open("a", encoding="utf-8") as handle:
                handle.write('{"n": 2}\n')
            return data

        with mock.patch.object(records, "read_bytes", slow):
            self.assertEqual(self.read()[0], [{"n": 1}])
        self.assertEqual(self.read()[0], [{"n": 1}, {"n": 2}])

    def test_the_old_rows_are_gone_before_the_new_ones_are_parsed(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        old, alive = weakref.ref(records.read_rows(self.file)), []
        self.file.write_text('{"n": 2}\n', encoding="utf-8")
        with mock.patch.object(records, "parse_line", lambda line: alive.append(old()) or json.loads(line)):
            self.assertEqual(records.read_rows(self.file), [{"n": 2}])
        self.assertEqual(alive, [None])

    def test_two_threads_that_miss_the_same_file_parse_it_once_and_share_its_rows(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        look, missed, found = records.Held.held, threading.Event(), []
        second = threading.Thread(target=lambda: found.append(records.read_rows(self.file)))

        def looked(*args: object) -> object:
            held = look(*args)
            if threading.current_thread() is second and held is None:
                missed.set()
            return held

        def parse(line: str) -> dict | None:
            if threading.current_thread() is not second:
                second.start()
                self.assertTrue(missed.wait(10))
            return self.parsed(line)

        with mock.patch.object(records.Held, "held", looked), mock.patch.object(records, "parse_line", parse):
            first = records.read_rows(self.file)
            second.join(10)
        self.assertEqual((first, self.parsed.calls), ([{"n": 1}], 1))
        self.assertIs(found[0], first)

    def test_a_parse_holds_up_no_reader_of_another_file(self):
        other = self.file.with_name("other.jsonl")
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        other.write_text('{"n": 2}\n', encoding="utf-8")
        found = []

        def parse(line: str) -> dict | None:
            if '"n": 1' in line:
                reader = threading.Thread(target=lambda: found.append(records.read_rows(other)), daemon=True)
                reader.start()
                reader.join(10)
            return json.loads(line)

        with mock.patch.object(records, "parse_line", parse):
            records.read_rows(self.file)
            self.assertEqual(found, [[{"n": 2}]])

    def test_only_the_last_files_are_held(self):
        for number in range(records.HELD_FILES + 1):
            file = self.file.with_name(f"{number}.jsonl")
            file.write_text("{}\n", encoding="utf-8")
            records.read_rows(file)
        self.assertLessEqual(len(records.held_rows.found), records.HELD_FILES)
        self.assertEqual(len(records.held_rows.turns), 0)

    def test_a_row_nested_deeper_than_calls_may_go_is_read_and_locked_to_its_last_level(self):
        depth = 3 * sys.getrecursionlimit()
        self.file.write_text('{"n": 1}\n{"ref": ' + "[" * depth + "]" * depth + "}\n", encoding="utf-8")
        rows = records.read_rows(self.file)
        self.assertEqual((len(rows), rows[0]), (len(records.read_jsonl(self.file)), {"n": 1}))
        level, levels = rows[1]["ref"], 1
        while level:
            level, levels = level[0], levels + 1
        self.assertEqual(levels, depth)
        with self.assertRaises(TypeError):
            level.append("spoiled")

    def test_a_caller_that_changes_a_row_or_the_list_changes_nothing_for_the_next_one(self):
        line = {"n": 1, "to": ["One"], "ref": {"ids": [1, {"deep": []}]}}
        self.file.write_text(json.dumps(line) + "\n", encoding="utf-8")
        spoil(records.read_rows(self.file))
        self.assertEqual(self.read(), ([line], 0))
        for own in (copy.deepcopy(records.read_rows(self.file)), [copy.deepcopy(row) for row in records.read_rows(self.file)]):
            own[0]["ref"]["ids"][1]["deep"].append(2)
            own.append({})
        self.assertEqual(self.read(), ([line], 0))


class TestDerived(unittest.TestCase):
    def test_a_result_is_kept_per_function_for_the_same_rows_and_the_same_other_objects_alone(self):
        def both(rows: list[dict], other: object) -> tuple[int, object]:
            return len(rows), other

        rows, count, other = records.Rows([{"n": 1}]), Counted(both), object()
        self.assertEqual([records.derived(rows, count, other) for _ in range(3)], [(1, other)] * 3)
        self.assertEqual(count.calls, 1)
        changed = object()
        self.assertEqual(records.derived(rows, count, changed), (1, changed))
        self.assertEqual(records.derived(rows, len), 1)
        for others in (records.Rows([*rows, {}]), [*rows, {}], [*rows, {}]):
            self.assertEqual(records.derived(others, count, changed), (2, changed))
        self.assertEqual(count.calls, 5)


class TestLedgerRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = ledger.Ledger(Path(tmp.name) / "asks.json")

    def test_rows_stand_until_a_change_and_every_change_shows_in_the_next_ones(self):
        first = self.ledger.add({"status": "pending", "n": 1})["id"]
        second = self.ledger.add({"status": "pending", "n": 2})["id"]
        changes = {
            "note": lambda: self.ledger.note(first, {"n": 3}),
            "change": lambda: self.ledger.change(first, {"n": 4}),
            "decide": lambda: self.ledger.decide(first, {"status": "approved"}),
            "once": lambda: self.ledger.once(second, "marks", "a", 1),
            "add": lambda: self.ledger.add({"status": "pending", "n": 5}),
            "batch": lambda: self.ledger.batch(lambda _rows: None, {second: {"n": 6}}, [{"status": "pending"}]),
            "remove": lambda: self.ledger.remove(first),
            "keep": lambda: self.ledger.keep(lambda record: record["id"] == second),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                before = self.ledger.rows()
                self.assertIs(self.ledger.rows(), before)
                old = json.dumps(before)
                change()
                self.assertEqual(json.dumps(before), old)
                self.assertEqual({row["id"]: row for row in self.ledger.rows()}, self.ledger.items)
                self.assertEqual(self.ledger.rows(), self.ledger.listed())
                self.assertEqual(self.ledger.pending(), [row for row in self.ledger.listed() if row["status"] == "pending"])

    def test_a_listed_record_is_a_copy_its_reader_may_change(self):
        self.ledger.add({"status": "pending", "n": 1})
        for listing in (self.ledger.listed, self.ledger.pending):
            listing()[0]["n"] = 2
            self.assertEqual(self.ledger.rows()[0]["n"], 1)


    def test_a_reader_that_changes_what_it_got_changes_nothing_for_the_next_one(self):
        fields = {"status": "pending", "options": [{"id": "a", "rows": []}], "ref": {"ids": [1]}}
        item_id = self.ledger.add(fields)["id"]
        fields["options"][0]["rows"].append("spoiled")
        reads = {
            "rows": lambda store: store.rows(), "listed": lambda store: store.listed(), "pending": lambda store: store.pending(),
            "copied": lambda store: store.copied(lambda _record: True), "get": lambda store: store.get(item_id), "wait": lambda store: store.wait(item_id, 0),
            "note": lambda store: store.note(item_id, {"seen": [1]}), "change": lambda store: store.change(item_id, {"seen": [1]}),
        }
        stored = self.ledger.change(item_id, {"seen": [1]})
        self.assertEqual(stored["options"], [{"id": "a", "rows": []}])
        before = copy.deepcopy(stored)
        for store in (self.ledger, ledger.Ledger(self.ledger.file), accounts.AccountLedger(self.ledger.file)):
            for name, read in reads.items():
                with self.subTest(read=name, ledger=type(store).__name__):
                    spoil(read(store))
                    self.assertEqual((store.rows(), store.get(item_id)), ([before], before))


class TestStatePasses(HubCase):
    def grown(self, rows: list[dict]) -> None:
        with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl(rows))

    def test_the_page_reads_parse_the_news_once_per_change(self):
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([{"ts": now - number, "from": f"Agent {number}", "to": [], "text": "x"} for number in range(50, 0, -1)])})
        hub, parsed = self.httpd.hub, Counted(records.parse_line)
        with mock.patch.object(records, "parse_line", parsed):
            def reads() -> tuple[int, int]:
                before = parsed.calls
                state = hub.state(now - 60, time.time(), time.time(), 0)
                hub.match_cards()
                hub.events({})
                return len(state["radio"]), parsed.calls - before

            self.assertEqual(reads(), (50, 50))
            self.assertEqual(reads(), (50, 0))
            self.grown([{"ts": now, "from": "New", "to": [], "text": "y"}])
            self.assertEqual(reads(), (51, 51))

    def test_the_routing_log_is_parsed_once_per_change_and_is_empty_without_it(self):
        def session(name: str, is_open: bool) -> str:
            return json.dumps({"kind": "session", "agent": name, "open": is_open, "url": "https://claude.ai/code/session_01abc"}) + "\n"

        log = self.council / routing.DECISIONS
        log.write_text(session("One", True), encoding="utf-8")
        hub, parsed = self.httpd.hub, Counted(routing.routing_lines)
        with mock.patch.object(routing, "routing_lines", parsed):
            self.assertEqual([list(hub.cloud_view()) for _ in range(3)], [["One"]] * 3)
            self.assertEqual(parsed.calls, 1)
            with log.open("a", encoding="utf-8") as handle:
                handle.write(session("Two", True) + session("One", False))
            self.assertEqual((list(hub.cloud_view()), len(hub.routing_decisions()), parsed.calls), (["Two"], 3, 2))
            log.unlink()
            self.assertEqual((hub.cloud_view(), hub.routing_decisions(), log in routing.held_decisions.found), ({}, [], False))

    def test_a_state_asks_each_name_once_and_each_reader_window_once(self):
        now = time.time()
        rows = {f"work/t{number}": {"requirement": f"r{number}", "worker": "Same Worker", "status": "open"} for number in range(40)}
        self.write_council({"rasci.json": json.dumps(rows), "news.jsonl": self.jsonl([{"ts": now - 5, "from": "One", "to": [], "text": "x"}])})
        shown, inline = Counted(register.shown_name), Counted(view.inline)
        with mock.patch.object(register, "shown_name", shown), mock.patch.object(view, "inline", inline):
            register.renamed(rows, Directory([]), now)
            self.assertLessEqual(shown.calls, 2)
            self.httpd.hub.state(now - view.RADIO_WINDOW, now, now, 0)
            self.assertEqual(inline.calls, 1)
            self.httpd.hub.state(now - 5 * view.RADIO_WINDOW, now - 3 * view.RADIO_WINDOW, now, 0)
            self.assertEqual(inline.calls, 3)
            self.assertEqual(self.httpd.hub.inlined_twice(records.Rows([]), (now - 60, now), now), ({}, {}))
            self.assertEqual(inline.calls, 4)

    def test_one_reader_pass_over_two_windows_answers_like_a_pass_over_each(self):
        now = time.time()
        day = view.RADIO_WINDOW
        news = records.Rows([{"ts": now - age, "from": "One", "to": [], "class": "broadcast", "text": str(age)} for age in (5 * day, 2 * day, day + 1, day - 1, 3600, 5)])
        hub = self.httpd.hub
        for window in ((now - day, now), (now - 3 * day, now), (now - 3600, now - 60), (now - 6 * day, now - day), (now - 6 * day, now - 3 * day)):
            with self.subTest(window=window):
                self.assertEqual(hub.inlined_twice(news, window, now), (hub.inlined(news, window, now), hub.inlined(news, (now - day, now), now)))

    def test_an_error_in_one_reader_window_leaves_the_other_whole(self):
        now = time.time()
        day = view.RADIO_WINDOW

        def failing(*args: object) -> dict[float, dict]:
            begin, end = args[-2]
            if begin <= now - 7200 <= end:
                raise ValueError("a row nobody can read")
            return {now - 60: {"readers": [], "acks": []}}

        with mock.patch.object(view, "inline", failing):
            self.assertEqual(self.httpd.hub.inlined_twice(records.Rows([]), (now - 3600, now), now), ({now - 60: {"readers": [], "acks": []}}, {}))
            self.assertEqual(self.httpd.hub.inlined_twice(records.Rows([]), (now - day, now), now), ({}, {}))

    def test_signs_of_life_are_read_again_only_for_changed_records_or_names(self):
        epochs = Counted(agentlife.epoch)
        news = records.Rows([{"from": "Radio", "ts": float(number)} for number in range(1, 30)])
        empty = [records.Rows([]) for _ in range(3)]
        names = Directory([])

        def newest(rows: list[dict], directory: Directory) -> dict[str, float]:
            return agentlife.newest(agentlife.Signs({}, rows, *empty, queue=[], changes=[]), directory)

        with mock.patch.object(agentlife, "epoch", epochs):
            first = newest(news, names)
            self.assertEqual((list(first.values()), epochs.calls), ([29.0], 29))
            self.assertEqual((newest(news, names), epochs.calls), (first, 29))
            newest(news, Directory([]))
            self.assertEqual(epochs.calls, 58)
            self.assertEqual(list(newest(records.Rows([*news, {"from": "Radio", "ts": 99.0}]), names).values()), [99.0])

    def test_only_rows_in_the_window_are_asked_for_their_class(self):
        radio = mock.Mock(NEVER=0.0)
        radio.kind = Counted(lambda row: row["class"])
        news = records.Rows([{"ts": float(number), "from": "One", "to": [], "class": "broadcast"} for number in range(1, 101)])
        receipts.readers_and_acks(radio, news, (91.0, 100.0), {}, Directory([]), {})
        self.assertEqual(radio.kind.calls, 10)

    def test_the_newest_row_of_a_kind_is_searched_by_its_kind_not_row_by_row(self):
        audit = self.httpd.hub.audit
        audit.extend("ask", "hub", [("a", {}), ("b", {})])
        audit.append("job", "hub", "c", {})
        newest = audit.rows()[-1]["seq"]
        self.assertEqual((audit.last_seq("job"), audit.last_seq("ask"), audit.last_seq("job", newest), audit.last_seq("none")), (newest, newest - 1, 0, 0))
        asked: list[str] = []
        whole = audit.reading

        @contextlib.contextmanager
        def traced() -> Iterator[sqlite3.Connection]:
            with whole() as db:
                db.set_trace_callback(asked.append)
                yield db
                db.set_trace_callback(None)

        with mock.patch.object(audit, "reading", traced):
            audit.last_seq("job")
        with audit.reading() as db:
            plans = [row["detail"] for query in asked if query.startswith("SELECT") for row in db.execute(f"EXPLAIN QUERY PLAN {query}")]
        self.assertEqual(len(plans), 1, asked)
        self.assertRegex(plans[0], r"^SEARCH .*\(kind=")

    def test_the_state_and_the_deck_copy_no_ledger_that_grows_with_every_day(self):
        self.request("feat: one", "")
        self.create_ask(ASK)
        hub = self.httpd.hub
        grown = {id(getattr(hub, name)): name for name in ("jobs", "reviews", "asks", "decisions", "messages")}
        copied: list[str] = []
        whole = ledger.Ledger.copied

        def counted(store: ledger.Ledger, wanted: object) -> list[dict]:
            if id(store) in grown:
                copied.append(grown[id(store)])
            return whole(store, wanted)

        now = time.time()
        with mock.patch.object(ledger.Ledger, "copied", counted):
            hub.match_cards()
            hub.state(now - 60, now, now, 0)
        self.assertEqual(copied, [])

    def test_the_event_stream_copies_no_ledger_and_checks_each_command_once(self):
        commands = [f"rm -rf build-{number} && sudo reboot" for number in range(3)]
        for command in (*commands, commands[0]):
            self.create_ask({**ASK, "command": command})
        hub, checked = self.httpd.hub, Counted(timeline.signing.warnings)
        timeline.warned.cache_clear()
        with mock.patch.object(timeline.signing, "warnings", checked), mock.patch.object(ledger.Ledger, "copied", side_effect=AssertionError("a whole ledger was copied")) as copied:
            first = [row for row in hub.events({})["events"] if row["kind"] == "ask"]
            self.assertEqual([row for row in hub.events({})["events"] if row["kind"] == "ask"], first)
        self.assertEqual((len(first), checked.calls, copied.call_count), (4, 3, 0))
        self.assertEqual([row["ref"]["warnings"] for row in first], [timeline.signing.warnings(row["text"]) for row in first])
        self.assertTrue(all(row["ref"]["warnings"] for row in first))

    def test_a_second_state_deck_and_stream_compute_nothing_from_unchanged_rows_again(self):
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([
            {"ts": now - 50, "from": "One", "to": ["Two"], "class": "call", "text": "x"}, {"ts": now - 40, "from": "Two", "to": [], "class": "receipt", "call": now - 50, "text": "y"},
        ])})
        self.create_ask(ASK)
        hub, computed = self.httpd.hub, []
        plain = {
            council: ("with_ts",), presence: ("answered_calls", "named_calls"), receipts: ("answers", "shared_ts"), sources: ("first_named",), view: ("first_ts", "first_created"),
            agentlife: ("of_news", "of_asks", "of_decisions", "of_reviews"), jobs: ("still_open", "consoles_of"), ledger: ("still_pending",),
        }

        def noted(name: str, function: Callable[..., object]) -> Callable[..., object]:
            def call(*args: object) -> object:
                computed.append(name)
                return function(*args)
            return call

        with contextlib.ExitStack() as patches:
            for module, names in plain.items():
                for name in names:
                    patches.enter_context(mock.patch.object(module, name, noted(name, getattr(module, name))))

            def reads() -> list[str]:
                computed.clear()
                hub.state(now - 60, time.time(), time.time(), 0)
                hub.match_cards()
                hub.events({})
                return sorted(set(computed))

            self.assertEqual(reads(), sorted(name for names in plain.values() for name in names))
            self.assertEqual(reads(), [])
            self.grown([{"ts": now, "from": "One", "to": [], "text": "z"}])
            self.assertEqual(reads(), sorted(["with_ts", "answered_calls", "named_calls", "answers", "shared_ts", "first_named", "first_ts", "of_news"]))

    def test_nothing_a_state_deck_or_stream_keeps_can_be_changed_by_a_caller(self):
        now = time.time()
        self.write_council({
            "news.jsonl": self.jsonl([
                {"ts": now - 50, "from": "One", "to": ["Two"], "to_sessions": ["s2"], "class": "call", "text": "x"},
                {"ts": now - 40, "from": "Two", "to": [], "class": "receipt", "call": now - 50, "text": "y"}, {"ts": now - 40, "from": "Two", "to": [], "text": "z"},
            ]),
            routing.DECISIONS: self.jsonl([{"name": "One", "open": True, "url": "https://claude.ai/code/session_1", "why": ["a"]}]),
            "rasci.json": {"operator/one": {"title": "make one", "workdir": "/repo", "check": "done", "roles": {"Operator": "R"}}},
        })
        self.create_ask(ASK)
        self.request("feat: one", "")
        hub = self.httpd.hub
        hub.jobs.add(self.running_job("operator/one"))
        hub.decisions.add({"status": "pending", "agent": "One", "question": "?", "options": [], "created_ts": now})

        def kept() -> dict[str, object]:
            hub.state(now - 60, now, now, 0)
            hub.match_cards()
            hub.events({})
            stores = {"news": records.read_rows(self.council / "news.jsonl"), "routing": hub.routing_decisions(), **{name: getattr(hub, name).rows() for name in ("jobs", "reviews", "asks", "decisions", "messages")}}
            computed = {f"{name}.{compute.__name__}": rows.known[compute][1] for name, rows in stores.items() for compute in rows.known}
            return {**stores, **computed, "register": register.read_register(self.council / "rasci.json"), "consoles": hub.consoles(), "warned": timeline.warned("sudo reboot")}

        first = kept()
        empty = {name for name, value in first.items() if not value}
        self.assertLessEqual({"news", "routing", "jobs", "reviews", "asks", "decisions", "register", "consoles", "warned", "news.with_ts", "news.named_calls", "news.answered_calls", "news.answers", "news.shared_ts", "news.first_named", "news.of_news", "jobs.still_open", "jobs.consoles_of", "asks.of_asks", "decisions.of_decisions", "reviews.of_reviews", "asks.first_created"}, set(first) - empty)
        before = copy.deepcopy(first)
        for name, value in first.items():
            with self.subTest(kept=name):
                spoil(value)
                self.assertEqual(kept()[name], before[name])

    def running_job(self, task: str) -> dict:
        return {"kind": "operator", "task": task, "status": "running", "command": "gh auth login", "directory": "/repo", "output": "", "code": None, "created_ts": time.time(), "started": time.time(),
                "finished": None, "dismissed": False, NEEDS_YOU: {"kind": "confirm", "prompt": "Go on?", "code": "", "url": "", "enter": False, "until": None}}

    def asking_job(self) -> tuple[str, Callable[[], tuple[object, ...]]]:
        """Returns:
            The id of a running job that waits for the operator, and a read of
            one state as (its status in the inbox, in the job list, its
            prompts, its runner rows).
        """
        hub, now = self.httpd.hub, time.time()
        self.write_council({"rasci.json": {"operator/one": {"title": "make one", "workdir": "/repo", "check": "done", "roles": {"Operator": "R"}}}})
        job = hub.jobs.add(self.running_job("operator/one"))
        hub.runner_markers.mkdir(parents=True, exist_ok=True)
        (hub.runner_markers / "one.json").write_text(json.dumps({"pid": 1, "job": job["id"], "task": job["task"], "started": now}), encoding="utf-8")

        def told() -> tuple[object, ...]:
            state = hub.state(now - 60, now, now, 0)
            shown = [item["job"]["status"] for item in state["inbox"] if item["id"] == job["task"]]
            return shown, [row["status"] for row in state["jobs"]], [row["job"] for row in state["needs_you"]], [row["job"] for row in state["runner"]]

        return job["id"], told

    def test_one_state_tells_one_moment_of_a_job_in_the_inbox_its_prompt_and_its_runner(self):
        job_id, told = self.asking_job()
        jobs = self.httpd.hub.jobs
        whole = jobs.rows

        def moving() -> list[dict]:
            rows = whole()
            jobs.transition(job_id, "running", {"status": "done", "code": 0})
            return rows

        with mock.patch.object(jobs, "rows", moving):
            self.assertEqual(told(), (["running"], ["running"], [job_id], [job_id]))
        self.assertEqual(told(), (["done"], ["done"], [], []))

    def test_a_job_that_ends_while_a_state_is_built_shows_as_ended_in_it(self):
        job_id, told = self.asking_job()
        hub = self.httpd.hub
        whole = hub.queue_order.get

        def slow(*args: object) -> object:
            hub.jobs.transition(job_id, "running", {"status": "done", "code": 0})
            return whole(*args)

        with mock.patch.object(hub.queue_order, "get", slow):
            self.assertEqual(told(), (["done"], ["done"], [], []))

    def test_only_the_queue_rows_of_today_are_timed_and_only_starts_in_the_window_look_for_an_agent(self):
        now = time.time()
        rows = [{"id": f"q{age}", "kind": "test", "start": now - age - 1, "end": now - age, "enqueued": now - age - 2, "workdir": "/x"} for age in (0, 3 * 86400, 5 * 86400)]
        self.write_council({"queue-history.jsonl": self.jsonl(rows)})
        with mock.patch.object(flowtime, "record", Counted(flowtime.record)) as timed:
            self.httpd.hub.flow_today(now)
        self.assertEqual(timed.calls, 1)
        with mock.patch.object(council, "home", Counted(council.home)) as asked:
            council.grants(rows, (now - 3600, now), [], {})
        self.assertEqual(asked.calls, 1)

    def test_rows_are_sorted_under_the_lock_of_the_ledger(self):
        self.create_ask(ASK)
        asks, entered = self.httpd.hub.asks, []
        asks.order = (None, records.Rows([]))

        def watched(*args: object, **named: object) -> list[dict]:
            other = threading.Thread(target=lambda: entered.append(asks.changed.acquire(blocking=False)))
            other.start()
            other.join()
            return sorted(*args, **named)

        with mock.patch.object(ledger, "sorted", watched, create=True):
            self.assertEqual([row["command"] for row in asks.rows()], [ASK["command"]])
        self.assertEqual(entered, [False])


if __name__ == "__main__":
    unittest.main()
