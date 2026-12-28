from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import tempfile
import threading
import time
import types
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from _acks_support import NOW, REPO_ROOT, T, message, receipt
from hub_case import HubCase
from kvb_orchestrator import (
    choosing,
    council,
    hub,
    messaging,
    receipts,
    records,
    skill_scripts,
)
from kvb_orchestrator.names import Directory
from kvb_orchestrator.presence import SNAPSHOT, SNAPSHOT_STALE
from kvb_orchestrator.view import RADIO_WINDOW


class TestRadioRun(unittest.TestCase):
    def test_a_run_killed_at_the_timeout_returns_the_ts_line_it_printed_before(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        script = base / "skills" / skill_scripts.RADIO
        script.parent.mkdir(parents=True)
        script.write_text("import sys, time\nprint('ts: 1800000000.5', flush=True)\ntime.sleep(30)\n", encoding="utf-8")
        with mock.patch.object(skill_scripts, "SCRIPT_TIMEOUT", 1):
            run = skill_scripts.Scripts(base / "skills", base / "council", base).run(skill_scripts.RADIO, ["send", "call"])
        self.assertEqual((run["code"], run["stdout"], messaging.stored_ts(run["stdout"])), (-1, "ts: 1800000000.5\n", 1800000000.5))


class TestServedReceipts(HubCase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.t = self.now - 600

    def sessions(self, records: dict[str, str], written: float | None = None) -> None:
        payload = {"written": time.time() if written is None else written, "sessions": {sid: {"name": name, "running": True} for sid, name in records.items()}}
        (self.state / SNAPSHOT).write_text(json.dumps(payload), encoding="utf-8")

    def marks(self, marks: dict[str, dict]) -> None:
        self.write_council({f"{receipts.SEEN}/{sid}.json": mark for sid, mark in marks.items()})

    def fixture(self) -> None:
        t = self.t
        self.sessions({"s1": "One", "s2": "Two", "s3": "Three"})
        self.write_council({"news.jsonl": self.jsonl([
            message("post", t + 1, ["Two"]),
            message("call", t + 2, ["Two", "Three"]),
            message("broadcast", t + 3, []),
            receipt("Two", t + 4, t + 2),
            receipt("Three", t + 5, t + 2),
        ])})
        self.marks({"s2": {"radio": t + 10, "mail": t + 10}, "s3": {"radio": t + 10}})

    def served(self, rows: list[dict]) -> dict[float, tuple]:
        return {row["ts"]: ([(reader["session"], reader["name"], reader["read"]) for reader in row["readers"]], row["acks"]) for row in rows}

    def test_the_state_carries_readers_and_acks_per_message_and_serves_no_receipt_row(self):
        self.fixture()
        t = self.t
        state = self.snapshot()
        self.assertEqual([row["class"] for row in state["radio"]], ["post", "call", "broadcast"])
        self.assertEqual(self.served(state["radio"]), {
            t + 1: ([("s2", "Two", None)], []),
            t + 2: ([("s2", "Two", t + 4), ("s3", "Three", t + 5)], ["s2", "s3"]),
            t + 3: ([("s3", "Three", None), ("s2", "Two", None)], []),
        })
        self.assertNotIn(council.RECEIPT, {edge["class"] for edge in state["graph"]["edges"]})
        self.assertIn("const Receipts = ", self.loaded())
        status, _, body = self.get(f"/api/state?from={t!r}&to={t + 3!r}")
        self.assertEqual(status, 200, body)
        narrowed = json.loads(body)["radio"]
        self.assertEqual(self.served(narrowed)[t + 2], ([("s2", "Two", t + 4), ("s3", "Three", t + 5)], ["s2", "s3"]))
        self.assertEqual(len(narrowed), 3)

    def test_the_stream_carries_readers_and_acks_in_the_ref_and_no_receipt_entry(self):
        self.fixture()
        t = self.t
        radio = [entry for entry in self.events("view=funk")["events"] if entry["kind"] == "radio"]
        self.assertEqual([entry["part"] for entry in radio], ["post", "call", "broadcast"])
        self.assertEqual(self.served([entry["ref"] | {"ts": entry["ts"]} for entry in radio]), {
            t + 1: ([("s2", "Two", None)], []),
            t + 2: ([("s2", "Two", t + 4), ("s3", "Three", t + 5)], ["s2", "s3"]),
            t + 3: ([("s3", "Three", None), ("s2", "Two", None)], []),
        })

    def test_an_advanced_mark_shows_its_reader_on_the_next_state_build(self):
        self.fixture()
        t = self.t
        self.marks({"s2": {"radio": t + 10}})
        self.assertEqual(self.served(self.snapshot()["radio"])[t + 1], ([], []))
        self.marks({"s2": {"radio": t + 10, "mail": t + 10}})
        self.assertEqual(self.served(self.snapshot()["radio"])[t + 1], ([("s2", "Two", None)], []))

    def test_a_session_only_the_sighting_thread_saw_keeps_its_name_after_it_left(self):
        t = self.t
        self.sessions({"s9": "Nine"})
        stop = threading.Event()
        thread = hub.sighting(self.httpd.hub, stop)
        self.settle(lambda: any(entry["session"] == "s9" for entry in self.httpd.hub.receipt_names.listed()))
        stop.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(thread.daemon)
        self.sessions({})
        self.write_council({"news.jsonl": self.jsonl([message("call", t + 1, ["Nine"]), receipt("Nine", t + 2, t + 1)])})
        self.marks({"s9": {"radio": t + 10}})
        self.assertEqual(self.served(self.snapshot()["radio"]), {t + 1: ([("s9", "Nine", t + 2)], ["s9"])})
        self.assertTrue((self.state / receipts.NAMES).is_file())
        self.assertFalse((self.council / receipts.NAMES).exists())

    def test_a_malformed_receipt_store_does_not_break_the_state(self):
        self.fixture()
        damaged = self.state / "damaged.json"
        bad = [{"session": "s2", "name": "Two", "first_seen": "soon", "source": "session"}, {"session": "s3", "name": {"x": 1}, "first_seen": 1.0, "source": "session"}]
        damaged.write_text(json.dumps({"entries": bad, "observed": {"s2\x00session": 5}, "sighted": {"s2": "x"}}), encoding="utf-8")
        self.httpd.hub = dataclasses.replace(self.httpd.hub, receipt_names=receipts.ReceiptNames(damaged))
        served = self.served(self.snapshot()["radio"])
        self.assertEqual(served[self.t + 2], ([("s2", "Two", self.t + 4), ("s3", "Three", self.t + 5)], ["s2", "s3"]))
        self.assertEqual(self.events("view=funk")["events"][1]["ref"]["acks"], ["s2", "s3"])

    def test_the_sighting_thread_logs_one_line_per_failing_pass_and_survives_all_but_a_system_exit(self):
        real, calls = receipts.session_directory, []

        def flaky(store: receipts.ReceiptNames, sessions: dict[str, dict], now: float) -> Directory:
            calls.append(now)
            if len(calls) <= 3:
                raise (ValueError, TypeError, OSError)[len(calls) - 1]("broken\npass")
            return real(store, sessions, now)

        self.sessions({"s9": "Nine"})
        stop = threading.Event()
        names = self.httpd.hub.receipt_names
        with mock.patch.object(receipts, "session_directory", flaky), mock.patch.object(hub, "SIGHTING", 0.01), contextlib.redirect_stderr(io.StringIO()) as logged:
            thread = hub.sighting(self.httpd.hub, stop)
            self.settle(lambda: any(entry["session"] == "s9" for entry in names.listed()))
            alive = thread.is_alive()
            stop.set()
            thread.join(5)
        self.assertEqual((alive, len(calls) >= 4, thread.is_alive()), (True, True, False))
        self.assertEqual(logged.getvalue().splitlines(), [f"receipts: sighting pass failed: {kind}('broken\\npass')" for kind in ("ValueError", "TypeError", "OSError")])
        with self.assertRaises(SystemExit):
            receipts.sight(mock.Mock(side_effect=SystemExit(3)), self.httpd.hub.receipt_reads, threading.Event(), 0.01)

    def test_a_failed_pass_counts_as_one_that_did_not_look(self):
        reads, stop, calls = self.httpd.hub.receipt_reads, threading.Event(), []

        def step(now: float) -> None:
            calls.append(now)
            if len(calls) == 2:
                raise OSError("council unreadable")
            if len(calls) == 3:
                stop.set()
            reads.see({("s2", T + n) for n in range(len(calls))}, NOW + 15 * len(calls), T, True)

        with contextlib.redirect_stderr(io.StringIO()) as logged:
            receipts.sight(step, reads, stop, 0)
        self.assertEqual(reads.listed(NOW + 99), {("s2", T): None, ("s2", T + 1): None, ("s2", T + 2): None})
        self.assertEqual(logged.getvalue().splitlines(), ["receipts: sighting pass failed: OSError('council unreadable')"])

    def test_a_failing_receipt_store_write_leaves_the_state_and_the_stream_without_readers(self):
        self.fixture()
        with mock.patch.object(receipts.ReceiptNames, "save", side_effect=OSError(28, "No space left on device")):
            state = self.snapshot()
            radio = [entry for entry in self.events("view=funk")["events"] if entry["kind"] == "radio"]
        self.assertEqual([(row["class"], row["readers"], row["acks"]) for row in state["radio"]], [("post", [], []), ("call", [], []), ("broadcast", [], [])])
        self.assertEqual([(entry["ref"]["readers"], entry["ref"]["acks"]) for entry in radio], [([], [])] * 3)

    def test_a_reader_shows_about_the_first_sighting_that_found_its_mark_and_none_for_rows_read_before_the_hub_looked(self):
        self.fixture()
        t, hub_ = self.t, self.httpd.hub

        def sight(reads: receipts.ReceiptReads, now: float) -> None:
            receipts.sighting_pass(hub_.scripts.skills, hub_.council, hub_.receipt_names, reads, hub_.agent_sessions, RADIO_WINDOW, now)

        first = time.time() - 30
        self.sessions({"s1": "One", "s2": "Two", "s3": "Three"}, first - 1)
        sight(hub_.receipt_reads, first)
        self.write_council({"news.jsonl": self.jsonl([*records.read_jsonl(self.council / council.NEWS), message("post", t + 20, ["Three"])])})
        self.marks({"s2": {"radio": t + 10, "mail": t + 10}, "s3": {"radio": t + 10, "mail": t + 20}})
        sight(hub_.receipt_reads, first + 5)
        sight(hub_.receipt_reads, first + 10)
        served = {row["ts"]: [(entry["session"], entry["read"], entry["approximate"]) for entry in row["readers"]] for row in self.snapshot()["radio"]}
        self.assertEqual(served, {
            t + 1: [("s2", None, False)],
            t + 2: [("s2", t + 4, False), ("s3", t + 5, False)],
            t + 3: [("s3", None, False), ("s2", None, False)],
            t + 20: [("s3", first + 5, True)],
        })
        restarted = receipts.ReceiptReads(self.state / receipts.READS)
        self.write_council({"news.jsonl": self.jsonl([*records.read_jsonl(self.council / council.NEWS), message("post", t + 30, ["Three"])])})
        self.marks({"s2": {"radio": t + 10, "mail": t + 10}, "s3": {"radio": t + 10, "mail": t + 30}})
        sight(restarted, first + 15)
        self.httpd.hub = dataclasses.replace(hub_, receipt_reads=restarted)
        served = {row["ts"]: [(entry["session"], entry["read"]) for entry in row["readers"]] for row in self.snapshot()["radio"]}
        self.assertEqual((served[t + 20], served[t + 30]), ([("s3", first + 5)], [("s3", None)]))

    def ledger(self, created: float, to: str = "Two") -> dict:
        return self.httpd.hub.messages.add({"to": to, "address": to, "text": "ping  me", "upload": None, "voice": None, "voice_sha256": "", "class": "call", "created_ts": created})

    def relay(self, record: dict, ts: float, **changes: object) -> dict:
        return {"ts": ts, "from": "Operator", "to": [record["address"]], "text": f"[kvb-orchestrator msg {record['id']}] ping me", "class": "call", "v": 2, **changes}

    def sent(self) -> dict[str, tuple]:
        return {row["id"]: ([reader["session"] for reader in row["readers"]], row["acks"]) for row in self.snapshot()["messages"]}

    def append(self, rows: list[dict]) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        with (self.council / council.NEWS).open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl(rows))

    def radio_runs(self, stamps: list[float], extra: Callable[[dict], list[dict]] = lambda row: [], code: int = 0, written: bool = True) -> contextlib.AbstractContextManager:
        def run(script: str, args: list[str]) -> dict:
            cls = args[1] if args[0] == "send" else ("post" if "--to" in args else "newsletter")
            stdout = ""
            if stamps:
                row = {"ts": stamps.pop(0), "from": "Operator", "to": [args[args.index("--to") + 1]] if "--to" in args else [], "text": args[-1], "class": cls, "v": 2}
                self.append([row, *extra(row)] if written else extra(row))
                stdout = f"ts: {row['ts']!r}\nsent {cls}\n"
            return {"command": script, "code": code, "stdout": stdout, "stderr": "killed"}

        return mock.patch.object(self.scripts, "run", run)

    def test_a_run_that_fails_after_storing_keeps_the_ts_it_printed_and_one_that_printed_none_keeps_nothing(self):
        t = self.t
        self.sessions({"s2": "Two"})
        written, timed_out, refused, forged, missing = (self.ledger(t + 10 * n) for n in range(1, 6))
        with self.radio_runs([t + 10.5], code=1):
            self.httpd.hub.radioed(written, ["send", "call"])
        with self.radio_runs([t + 20.5], code=-1):
            self.httpd.hub.radioed(timed_out, ["send", "call"])
        with self.radio_runs([], code=1):
            self.httpd.hub.radioed(refused, ["send", "call"])

        def held_lock(script: str, args: list[str]) -> dict:
            self.append([self.relay(forged, t + 40.5), receipt("Two", t + 40.6, t + 40.5)])
            return {"command": script, "code": -1, "stdout": "", "stderr": "timed out after 60 seconds"}

        with mock.patch.object(self.scripts, "run", held_lock):
            self.httpd.hub.radioed(forged, ["send", "call"])
        with self.radio_runs([t + 50.5], written=False):
            self.httpd.hub.radioed(missing, ["send", "call"])
        self.append([receipt("Two", t + 11, t + 10.5)])
        self.marks({"s2": {"radio": t + 60}})
        records = (written, timed_out, refused, forged, missing)
        self.assertEqual([self.httpd.hub.messages.get(record["id"]).get("relay_ts") for record in records], [t + 10.5, t + 20.5, None, None, None])
        self.assertEqual(self.sent(), {
            written["id"]: (["s2"], ["s2"]), timed_out["id"]: (["s2"], []), refused["id"]: ([], []), forged["id"]: ([], []), missing["id"]: ([], []),
        })

    def test_the_printed_ts_counts_only_as_the_whole_first_line_with_a_valid_epoch(self):
        self.assertEqual(
            [messaging.stored_ts(text) for text in (
                "ts: 1800000000.25\nsent call to Two\nts: 1800000000.75\n", "ts: 1800000000.25", "sent call to Two\nts: 1800000000.75\n",
                "...\nts: 1800000000.75\n", "ts: 2e11\n", " ts: 1800000000.25\n", "ts: 1800000000.25 \n", "ts: nan\n", "ts: 1e999\n",
            )],
            [1800000000.25, 1800000000.25, None, None, None, None, None, None, None],
        )

    def test_a_row_appended_with_the_relay_rows_ts_leaves_that_ts_without_readers_or_acks(self):
        t = self.t
        self.sessions({"s2": "Two", "s9": "Nine"})
        record = self.ledger(t + 10)
        with self.radio_runs([t + 10.5]):
            self.httpd.hub.radioed(record, ["send", "call"])
        self.append([receipt("Two", t + 11, t + 10.5)])
        self.marks({"s2": {"radio": t + 50, "mail": t + 50}, "s9": {"radio": t + 50, "mail": t + 50}})
        self.assertEqual(self.sent(), {record["id"]: (["s2"], ["s2"])})
        self.append([message("broadcast", t + 10.5, [], "Nine"), receipt("Nine", t + 12, t + 10.5)])
        self.assertEqual(self.sent(), {record["id"]: ([], [])})
        self.assertEqual([(row["readers"], row["acks"]) for row in self.snapshot()["radio"] if row["ts"] == t + 10.5], [([], [])] * 2)

    def test_a_broadcast_waking_a_hundred_sessions_keeps_the_ts_radio_py_printed_first(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        sessions = home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        for n in range(100):
            (sessions / f"s{n}.json").write_text(json.dumps({"sessionId": f"s{n}", "name": f"Agent {n:03d} on the long wake list"}), encoding="utf-8")
        record = self.ledger(self.t + 10, "*")
        with mock.patch.object(self.scripts, "run", skill_scripts.Scripts(REPO_ROOT / "skills", self.council, home).run):
            run = self.httpd.hub.radioed(record, ["send", "broadcast"])
        lines = run["stdout"].splitlines()
        self.assertEqual(self.httpd.hub.messages.get(record["id"]).get("relay_ts"), records.read_jsonl(self.council / council.NEWS)[-1]["ts"], run["stderr"])
        self.assertEqual(
            (run["code"], lines[1], lines[-2].startswith("wake: SendMessage to Agent "), len(run["stdout"]) <= skill_scripts.OUTPUT_LIMIT + skill_scripts.FIRST_LINE_LIMIT + 8),
            (0, skill_scripts.ELIDED, True, True),
        )

    def test_a_message_shows_the_readers_and_acks_of_exactly_the_row_its_relay_run_wrote(self):
        t = self.t
        self.sessions({"s2": "Two", "s9": "Nine"})
        record = self.ledger(t + 10)
        self.write_council({"news.jsonl": self.jsonl([self.relay(record, t + 10.1), receipt("Two", t + 10.15, t + 10.1)])})
        with self.radio_runs([t + 10.5]):
            self.httpd.hub.radioed(record, ["send", "call"])
        self.assertEqual(self.httpd.hub.messages.get(record["id"])["relay_ts"], t + 10.5)
        self.append([
            self.relay(record, t + 10.3), receipt("Two", t + 10.35, t + 10.3),
            self.relay(record, t + 10.4, to_sessions=["s9"]), receipt("Nine", t + 10.45, t + 10.4),
            self.relay(record, t + 11), receipt("Two", t + 11.5, t + 11),
        ])
        self.marks({"s2": {"radio": t + 10.2}, "s9": {"radio": t + 50}})
        self.assertEqual(self.sent(), {record["id"]: ([], [])})
        self.append([receipt("Two", t + 12, t + 10.5)])
        self.marks({"s2": {"radio": t + 50}, "s9": {"radio": t + 50}})
        self.assertEqual(self.sent(), {record["id"]: (["s2"], ["s2"])})

    def test_a_copy_of_the_relay_row_landing_with_it_lends_the_message_nothing(self):
        t = self.t
        self.sessions({"s2": "Two"})
        record = self.ledger(t + 10)
        with self.radio_runs([t + 10.5], lambda row: [{**row, "ts": t + 10.4}, receipt("Two", t + 10.7, t + 10.4)]):
            self.httpd.hub.radioed(record, ["send", "call"])
        self.marks({"s2": {"radio": t + 50}})
        self.assertEqual(self.httpd.hub.messages.get(record["id"])["relay_ts"], t + 10.5)
        self.assertEqual(self.sent(), {record["id"]: (["s2"], [])})

    def test_every_one_of_forty_choice_requests_keeps_its_own_relay_row_however_late_it_lands(self):
        signer = self.pin()
        payload = {"class": "post", "to": [f"Agent {n}" for n in range(choosing.RECIPIENT_LIMIT)]}
        status, _, body = self.post_json("/api/choices/sign", payload, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        base = time.time() - 300
        stamps = [base + 1.6 * (n + 1) for n in range(choosing.RECIPIENT_LIMIT)]
        with mock.patch.object(messaging, "time", types.SimpleNamespace(time=lambda: base)), self.radio_runs(list(stamps)):
            status, _, body = self.post_json("/api/choices", {**payload, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 201, body)
        ids = json.loads(body)["ids"]
        self.assertEqual([self.httpd.hub.messages.get(record_id)["relay_ts"] for record_id in ids], stamps)
        self.assertGreater(stamps[-1], base + skill_scripts.SCRIPT_TIMEOUT)
        self.sessions({"s39": "Agent 39"})
        self.append([receipt("Agent 39", base + 70, stamps[-1])])
        self.marks({"s39": {"mail": base + 80}})
        served = self.sent()
        self.assertEqual((served[ids[-1]], served[ids[0]]), ((["s39"], ["s39"]), ([], [])))

    def test_a_ledger_record_from_before_voice_notes_serves_without_readers_and_relays_its_text(self):
        t = self.t
        self.fixture()
        old = self.httpd.hub.messages.add({"to": "Two", "address": "Two", "text": "hi  there", "upload": None, "created_ts": t + 10})
        self.append([self.relay(old, t + 10.1, text=f"[kvb-orchestrator msg {old['id']}] hi there"), receipt("Two", t + 10.2, t + 10.1)])
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        served = [row for row in json.loads(body)["messages"] if row["id"] == old["id"]]
        self.assertEqual([(row["readers"], row["acks"], row["voice"], row["class"]) for row in served], [([], [], None, "")])
        self.assertEqual(self.httpd.hub.relay_text(old), f"[kvb-orchestrator msg {old['id']}] hi there")

    def test_a_session_born_while_the_snapshot_was_stale_reads_at_no_time_and_later_rows_at_their_sighting(self):
        t, hub_ = self.t, self.httpd.hub
        first = time.time() - 60

        def sight(now: float) -> None:
            receipts.sighting_pass(hub_.scripts.skills, hub_.council, hub_.receipt_names, hub_.receipt_reads, hub_.agent_sessions, RADIO_WINDOW, now)

        self.write_council({"news.jsonl": self.jsonl([message("call", t + 20, ["Seven"])])})
        self.marks({"s7": {"radio": t + 20}})
        self.sessions({"s7": "Seven"}, first - SNAPSHOT_STALE - 1)
        sight(first)
        self.sessions({"s7": "Seven"}, first + 14)
        sight(first + 15)
        self.append([message("call", t + 40, ["Seven"])])
        self.marks({"s7": {"radio": t + 40}})
        sight(first + 30)
        served = {row["ts"]: [(entry["session"], entry["read"]) for entry in row["readers"]] for row in self.snapshot()["radio"]}
        self.assertEqual(served, {t + 20: [("s7", None)], t + 40: [("s7", first + 30)]})

    def test_without_an_installed_radio_every_row_has_no_reader(self):
        self.fixture()
        with mock.patch.object(receipts, "radio_module", return_value=None):
            state = self.snapshot()
        self.assertEqual({row["ts"]: (row["readers"], row["acks"]) for row in state["radio"]}, {self.t + n: ([], []) for n in (1, 2, 3)})


if __name__ == "__main__":
    unittest.main()
