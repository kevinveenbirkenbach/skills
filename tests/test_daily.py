from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest.mock
from datetime import UTC, datetime
from pathlib import Path

from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import agentsettings
from test_spend import CONTEXT, MARKER, OPUS, PRICES, load, used

SPEND = load("spend")
DAILY = load("daily")
WINDOW = load("window")
MONDAY, TUESDAY = "2026-03-02", "2026-03-03"
FAMILIES = PRICES["families"]


def at(day: str, clock: str) -> str:
    return f"{day}T{clock}Z"


def said(stamp: str, key: str, **more: object) -> dict:
    message = {"id": key, "model": more.pop("model", OPUS), "usage": more.pop("usage", used(100, 10, 1)), "content": more.pop("content", [])}
    return {"type": "assistant", "uuid": f"u-{key}", "timestamp": stamp, "cwd": "/work", "message": message, **more}


def called(stamp: str, key: str, tool: str) -> dict:
    return said(stamp, f"a-{key}", content=[{"type": "tool_use", "id": key, "name": tool, "input": {"question": MARKER}}])


def answered(stamp: str, key: str, **more: object) -> dict:
    return {"type": "user", "uuid": f"r-{key}", "timestamp": stamp, "message": {"content": [{"type": "tool_result", "tool_use_id": key, "content": MARKER, **more}]}}


class DailyCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.root = self.home / "projects"
        self.when = datetime.fromisoformat(f"{TUESDAY}T12:00:00+00:00").timestamp()

    def write(self, name: str, entries: list[dict], age: float | None = None) -> Path:
        path = self.root / "-work" / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{json.dumps(entry)}\n" for entry in entries), encoding="utf-8")
        when = self.when if age is None else self.when - age
        os.utime(path, (when, when))
        return path

    def measured(self) -> dict[tuple[str, str], dict]:
        rows = DAILY.measured(self.root.glob("**/*.jsonl"), MONDAY, SPEND, FAMILIES)
        return {(row["day"], row["session"]): row for row in rows}

    def one(self, *entries: dict) -> dict:
        self.write("s1", list(entries))
        return self.measured()[MONDAY, "s1"]


class TestDay(DailyCase):
    def test_an_answer_counts_on_its_day_once_although_the_transcript_repeats_it(self):
        first, second = said(at(MONDAY, "09:00:00"), "m1"), said(at(TUESDAY, "09:00:00"), "m2", usage=used(200, 0, 2))
        self.write("s1", [first, {**first, "uuid": "again"}, second])
        found = self.measured()
        self.assertEqual({day: row["steps"] for (day, _), row in found.items()}, {MONDAY: 1, TUESDAY: 1})
        self.assertEqual(found[MONDAY, "s1"]["tokens"], {"input": 0, "cache_read": 100, "cache_write": 10, "output": 1})
        self.assertAlmostEqual(found[MONDAY, "s1"]["cost"], round((100 * 1 + 10 * 5 + 1 * 20) / 1e6, 4))

    def test_a_helper_counts_for_the_session_that_started_it_and_names_neither_its_model_nor_its_size(self):
        self.write("s1", [said(at(MONDAY, "09:00:00"), "m1", effort="high")], age=60)
        self.write("s1/subagents/agent-1", [said(at(MONDAY, "09:05:00"), "m2", model="claude-haiku-9", isSidechain=True)])
        row = self.measured()[MONDAY, "s1"]
        self.assertEqual((row["steps"], row["unpriced"], row["model"], row["effort"], row["size"]), (2, 1, OPUS, "high", 110))

    def test_a_resumed_session_counts_no_line_of_the_one_it_copied(self):
        old = [said(at(MONDAY, "09:00:00"), "m1"), called(at(MONDAY, "09:01:00"), "t1", "Bash"), answered(at(MONDAY, "09:02:00"), "t1", is_error=True)]
        self.write("old", old, age=60)
        self.write("new", [*old, said(at(MONDAY, "10:00:00"), "m3")])
        found = self.measured()
        self.assertEqual([(found[MONDAY, name]["steps"], found[MONDAY, name]["failures"]) for name in ("old", "new")], [(2, 1), (1, 0)])

    def test_a_pause_is_the_time_from_the_line_before_a_compaction_to_its_end(self):
        row = self.one(said(at(MONDAY, "09:00:00"), "m1"), {"type": "system", "subtype": "compact_boundary", "uuid": "c", "timestamp": at(MONDAY, "09:02:30")}, said(at(MONDAY, "09:03:00"), "m2"))
        self.assertEqual((row["pauses"], row["paused"]), (1, 150))

    def test_failures_are_failed_calls_and_answers_the_api_refused(self):
        row = self.one(called(at(MONDAY, "09:00:00"), "t1", "Bash"), answered(at(MONDAY, "09:00:01"), "t1", is_error=True), called(at(MONDAY, "09:00:02"), "t2", "Bash"),
                       answered(at(MONDAY, "09:00:03"), "t2"), {"type": "assistant", "uuid": "e", "timestamp": at(MONDAY, "09:00:04"), "isApiErrorMessage": True, "message": {"content": []}})
        self.assertEqual(row["failures"], 2)


    def test_a_line_or_a_file_no_program_wrote_so_stops_no_measurement(self):
        good = said(at(MONDAY, "09:00:00"), "m1")
        strange = [said(at(MONDAY, "09:00:01"), "m2"), said("0001-01-01T00:00:00+14:00", "m3"), said("9999-12-31T23:59:59-14:00", "m4")]
        strange[0]["message"]["id"] = ["m2"]
        path = self.write("s1", [*strange, good])
        with path.open("a", encoding="utf-8") as file:
            file.write("[" * 200_000 + "\n" + json.dumps(said(at(MONDAY, "09:00:02"), "m5")) + "\n")
        os.utime(path, (self.when, self.when))
        (path.parent / "gone.jsonl").symlink_to(self.home / "nowhere")
        os.mkfifo(path.parent / "pipe.jsonl")
        self.assertEqual({key: row["steps"] for key, row in self.measured().items()}, {(MONDAY, "s1"): 2})

    def test_a_time_or_a_number_no_day_and_no_price_can_hold_stops_no_measurement(self):
        usage = {"input_tokens": 10**400, "output_tokens": -5, "cache_read_input_tokens": 7}
        self.assertEqual(self.one(said("9999-12-31T23:59:59.999999+00:00", "m1"), said(at(MONDAY, "09:00:00"), "m2", usage=usage))["tokens"], {"input": 0, "cache_read": 7, "cache_write": 0, "output": 0})

    def test_a_file_read_in_part_or_not_at_all_is_named_and_the_others_count(self):
        good, long = said(at(MONDAY, "09:00:00"), "m1"), said(at(MONDAY, "09:00:01"), "m2", content=["x" * 5000])
        self.write("long", [good, long])
        self.write("other", [said(at(MONDAY, "09:00:02"), "m3")])
        shut, lines, told = self.write("shut", [good]), SPEND.lines, io.StringIO()

        def opened(path: Path, offset: int) -> object:
            if path == shut:
                raise PermissionError
            return lines(path, offset)

        with unittest.mock.patch.object(SPEND, "LONGEST", 4000), unittest.mock.patch.object(SPEND, "lines", opened), contextlib.redirect_stderr(told):
            self.assertEqual({key: row["steps"] for key, row in self.measured().items()}, {(MONDAY, "long"): 1, (MONDAY, "other"): 1})
        for word in ("long.jsonl: read up to", "shut.jsonl: not measured (PermissionError)"):
            self.assertIn(word, told.getvalue())


    def test_of_a_long_transcript_only_the_days_asked_for_are_read(self):
        old = [said(at("2026-02-20", f"{number // 60:02}:{number % 60:02}:00"), f"o{number}", content=["x" * 900]) for number in range(1400)]
        path = self.write("s1", [*old, called(at("2026-03-01", "23:50:00"), "t1", "AskUserQuestion"), answered(at(MONDAY, "00:10:00"), "t1"), said(at(MONDAY, "09:00:00"), "m1")])
        lines, offsets = SPEND.lines, []
        with unittest.mock.patch.object(SPEND, "lines", lambda path, offset: offsets.append(offset) or lines(path, offset)):
            row = self.measured()[MONDAY, "s1"]
        self.assertEqual((row["steps"], row["stood"], row["folder"]), (1, 1200, "/work"))
        self.assertEqual(offsets[0], 0)
        self.assertLess(path.stat().st_size - offsets[1], 2 * DAILY.NEAR)
        with path.open("rb") as file:
            file.seek(offsets[1] - 1)
            self.assertEqual(file.read(1), b"\n")


class TestStandstill(DailyCase):
    def test_a_question_to_the_operator_stands_still_from_its_first_second(self):
        self.assertEqual(self.one(called(at(MONDAY, "09:00:00"), "t1", "AskUserQuestion"), answered(at(MONDAY, "09:00:40"), "t1"))["stood"], 40)

    def test_any_other_call_stands_still_beyond_the_ten_minutes_a_command_may_run(self):
        self.assertEqual(self.one(called(at(MONDAY, "09:00:00"), "t1", "Bash"), answered(at(MONDAY, "09:10:00"), "t1"))["stood"], 0)
        self.assertEqual(self.one(called(at(MONDAY, "09:00:00"), "t1", "Bash"), answered(at(MONDAY, "09:12:00"), "t1"))["stood"], 120)

    def test_a_helper_that_works_for_an_hour_is_no_standstill(self):
        self.assertEqual(self.one(called(at(MONDAY, "09:00:00"), "t1", "Agent"), answered(at(MONDAY, "10:00:00"), "t1"))["stood"], 0)

    def test_two_calls_that_wait_at_the_same_time_count_their_time_once(self):
        row = self.one(called(at(MONDAY, "09:00:00"), "t1", "AskUserQuestion"), called(at(MONDAY, "09:00:30"), "t2", "ExitPlanMode"), answered(at(MONDAY, "09:01:00"), "t1"), answered(at(MONDAY, "09:01:30"), "t2"))
        self.assertEqual(row["stood"], 90)


class TestBeaten(DailyCase):
    def settings(self, name: str, env: dict | str) -> Path:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(env if isinstance(env, str) else json.dumps({"env": env}), encoding="utf-8")
        return path

    def beaten(self, folder: str = "") -> dict:
        return WINDOW.beaten(str(self.home / folder) if folder else "", self.home, self.home / "managed.json")

    def test_the_file_that_wins_is_named_with_its_value_for_size_and_effort_each(self):
        user = self.settings(".claude/settings.json", {WINDOW.VARIABLE: "250000", WINDOW.LEVEL: "low"})
        local = self.settings("work/.claude/settings.local.json", {WINDOW.VARIABLE: 300000})
        self.assertEqual(self.beaten("work"), {"compact": {"file": str(local), "value": "300000", "read": True}, "effort": {"file": str(user), "value": "low", "read": True}})
        self.assertEqual(self.beaten()["compact"], {"file": str(user), "value": "250000", "read": True})
        managed = self.settings("managed.json", {WINDOW.VARIABLE: "120000"})
        self.assertEqual([self.beaten(folder)["compact"]["file"] for folder in ("", "work")], [str(managed)] * 2)

    def test_without_the_variable_no_file_beats_a_line(self):
        self.settings(".claude/settings.json", {"PATH": "/bin"})
        self.assertEqual(self.beaten("work"), {"compact": None, "effort": None})

    def test_a_file_that_does_not_parse_is_named_and_no_value_but_a_number_or_a_word_is_told(self):
        broken = self.settings(".claude/settings.json", "{")
        self.assertEqual(self.beaten()["compact"], {"file": str(broken), "value": "", "read": False})
        self.settings(".claude/settings.json", {WINDOW.VARIABLE: MARKER})
        self.assertEqual(self.beaten()["compact"], {"file": str(broken), "value": "", "read": True})


    def test_a_file_without_an_end_or_too_deep_is_named_instead_of_read(self):
        place = self.settings("work/.claude/settings.json", "")
        for make in (lambda: os.mkfifo(place), lambda: place.symlink_to("/dev/zero"), lambda: place.write_text("[" * 200_000, encoding="utf-8"),
                     lambda: place.write_text(json.dumps({"env": {WINDOW.VARIABLE: "250000"}}) + " " * WINDOW.SETTINGS_BYTES, encoding="utf-8"), lambda: place.mkdir()):
            place.unlink()
            make()
            self.assertEqual(self.beaten("work")["compact"], {"file": str(place), "value": "", "read": False})
        place.rmdir()
        os.mkfifo(place)
        self.addCleanup(os.close, os.open(place, os.O_RDWR))
        self.assertEqual(self.beaten("work")["compact"]["read"], False)

    def test_a_linked_settings_file_counts(self):
        real = self.settings("dotfiles/settings.json", {WINDOW.VARIABLE: "250000"})
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.json").symlink_to(real)
        self.assertEqual(self.beaten()["compact"]["value"], "250000")


class TestReport(DailyCase):
    span = 7

    def report(self, when: float | None = None) -> dict:
        return DAILY.report(self.root.glob("**/*.jsonl"), DAILY.Span(self.span, self.when if when is None else when), DAILY.Priced(SPEND, PRICES), lambda folder: {"compact": None, "effort": None, "asked": folder}, self.home / "out" / "daily.json")

    def test_a_day_stays_after_its_transcript_is_gone_and_the_last_day_is_measured_again(self):
        path = self.write("s1", [said(at(MONDAY, "09:00:00"), "m1"), said(at(TUESDAY, "09:00:00"), "m2")])
        self.report()
        path.unlink()
        self.write("s2", [said(at(TUESDAY, "11:00:00"), "m3")])
        self.assertEqual([(row["day"], row["session"]) for row in self.report()["rows"]], [(MONDAY, "s1"), (TUESDAY, "s2")])

    def test_the_report_asks_once_per_folder_and_once_for_any_which_files_beat_a_line(self):
        self.write("s1", [said(at(MONDAY, "09:00:00"), "m1"), said(at(TUESDAY, "09:00:00"), "m2")])
        self.assertEqual({folder: found["asked"] for folder, found in self.report()["beaten"].items()}, {"": "", "/work": "/work"})

    def test_a_day_older_than_the_report_leaves(self):
        self.write("s1", [said(at(MONDAY, "09:00:00"), "m1"), said(at(TUESDAY, "09:00:00"), "m2")])
        self.report()
        self.span = 1
        self.assertEqual([row["day"] for row in self.report()["rows"]], [TUESDAY])

    def test_a_broken_file_is_named_and_never_replaced(self):
        out = self.home / "out" / "daily.json"
        out.parent.mkdir()
        out.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(LookupError, "daily.json: no measurement"):
            self.report()
        self.assertEqual(out.read_text(encoding="utf-8"), "{")


class TestCommand(DailyCase):
    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        prices = self.home / "prices.json"
        prices.write_text(json.dumps(PRICES), encoding="utf-8")
        return subprocess.run([sys.executable, "-I", str(CONTEXT), "--root", str(self.root), "--prices", str(prices), *args], capture_output=True, text=True, check=False, timeout=60)

    def test_the_one_command_reports_the_day_and_no_word_of_the_conversation(self):
        now = datetime.now(UTC).isoformat()
        self.when = datetime.now(UTC).timestamp()
        self.write("s1", [called(now, "t1", "Bash"), answered(now, "t1", is_error=True)])
        done = self.run_it("--days", "2", "--daily", "--json")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual([(row["session"], row["steps"], row["failures"]) for row in json.loads(done.stdout)["rows"]], [("s1", 1, 1)])
        self.assertNotIn(MARKER, done.stdout + self.run_it("--days", "2", "--daily").stdout)

    def test_a_young_report_stays_and_an_old_one_is_measured_again(self):
        now, out = datetime.now(UTC), self.home / "daily.json"
        self.when = now.timestamp()
        self.write("s1", [called(now.isoformat(), "t1", "Bash")])
        words = ("--days", "2", "--daily", "--out", str(out), "--older", "55")
        self.assertEqual(self.run_it(*words).returncode, 0)
        first = out.read_text(encoding="utf-8")
        self.assertEqual((self.run_it(*words).returncode, out.read_text(encoding="utf-8")), (0, first))
        for age in (56 * 60, -60):
            with self.subTest(age=age):
                out.write_text(json.dumps({**json.loads(first), "at": self.when - age}), encoding="utf-8")
                self.run_it(*words)
                self.assertLess(abs(json.loads(out.read_text(encoding="utf-8"))["at"] - self.when), 50)
        out.write_text("{}", encoding="utf-8")
        self.assertIn("no measurement", self.run_it(*words).stderr)
        self.assertEqual(self.run_it("--days", "2", "--daily", "--older", "55").returncode, 2)

    def test_the_timer_of_the_hub_writes_the_file_the_hub_reads(self):
        now = datetime.now(UTC)
        self.when = now.timestamp()
        self.write("s1", [called(now.isoformat(), "t1", "Bash")])
        unit = (HUB / "systemd" / "kvb-orchestrator-tokens.service").read_text(encoding="utf-8")
        (line,) = (line.removeprefix("ExecStart=") for line in unit.splitlines() if "context.py" in line)
        kept, there = self.home / "kept", {"${KVB_ORCHESTRATOR_SKILLS}": REPO_ROOT / "skills", "${KVB_ORCHESTRATOR_PROJECTS}": self.root, "%h/.local/share/kvb-orchestrator": HUB}
        for name, value in {**there, "${KVB_ORCHESTRATOR_KEPT}": kept}.items():
            line = line.replace(name, str(value))
        done = subprocess.run(line.split(), capture_output=True, text=True, check=False, env={"PATH": os.environ["PATH"], "HOME": str(self.home)})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual([one["session"] for one in agentsettings.measurement(kept / agentsettings.DAILY)["rows"]], ["s1"])

    def test_a_file_to_keep_needs_the_daily_report(self):
        self.root.mkdir()
        done = self.run_it("--days", "2", "--threshold", "1", "--out", str(self.home / "x"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("--out keeps the report of --daily", done.stderr)


if __name__ == "__main__":
    unittest.main()
