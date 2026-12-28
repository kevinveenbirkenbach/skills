"""Exercise requirement 130: the pre-Bash hook keeps a Bash call's description and queue.py hold makes it the job title."""

from __future__ import annotations

import json
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from kvb_org_queue.support import OPEN_MEMORY, QUEUE
from stubs import queue_env
from test_council_root import load

TITLES = QUEUE.parent / "titles.py"
NOW = 1_800_000_000.0
DESCRIPTION = "Queue full tests/lint"


def titles():
    return load(TITLES, f"queue_titles_{id(object())}")


class TestClean(unittest.TestCase):
    def test_control_and_format_characters_and_newlines_become_one_space(self):
        self.assertEqual(titles().clean(f"Queue\n\tfull\x1b[31m tests{chr(0x202E)}/lint{chr(0x2028)}now\x00"), "Queue full [31m tests /lint now")

    def test_the_title_is_cut_to_the_cap(self):
        mod = titles()
        self.assertEqual(len(mod.clean("x" * 500)), mod.TITLE_CAP)

    def test_a_non_string_or_blank_description_gives_none(self):
        mod = titles()
        self.assertEqual([mod.clean(None), mod.clean(7), mod.clean(" \n\x07 ")], [None, None, None])

    def test_negative_control_plain_text_stays_as_it_is(self):
        self.assertEqual(titles().clean("Queue stacked card · lint"), "Queue stacked card · lint")

    def test_blank_rendering_fillers_are_stripped_and_a_title_without_a_letter_or_digit_is_none(self):
        mod = titles()
        fillers = "".join(chr(code) for code in (0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0x180E, 0x2000, 0x200A, 0x1D159))
        self.assertEqual(mod.clean(f"Gate{fillers}wt1"), "Gate wt1")
        self.assertEqual([mod.clean(fillers), mod.clean("-- · --"), mod.clean(f"{chr(0x301)} 🚀")], [None, None, None])

    def test_negative_control_a_single_letter_or_digit_keeps_the_title(self):
        mod = titles()
        self.assertEqual([mod.clean("· 7 ·"), mod.clean("é")], ["· 7 ·", "é"])


def held(command: str, cwd: str | None) -> list[dict]:
    return [{"argv": ["--kind", "test", "--task", "t", "--", command], "cwd": cwd}]


class TestStore(unittest.TestCase):
    def setUp(self):
        self.mod = titles()

    def entry(self, session: str, command: str, at: float):
        return self.placed(session, command, at, None)

    def placed(self, session: str, command: str, at: float, cwd: str | None):
        return self.mod.entry(session, command, DESCRIPTION, held(command, cwd), at)

    def claim(self, stored: list[dict], session: str, command: str, cwd: str, now: float):
        return self.mod.claimed(stored, session, held(command, None)[0]["argv"], cwd, now)

    def test_claimed_takes_the_oldest_fresh_entry_of_the_own_session_and_argv_and_removes_it(self):
        old = {**self.entry("s1", "make test", NOW - 60), "title": "older"}
        new = self.entry("s1", "make test", NOW - 10)
        title, kept = self.claim([new, old], "s1", "make test", "/w", NOW)
        self.assertEqual((title, kept), ("older", [new]))
        self.assertEqual(self.claim(kept, "s1", "make test", "/w", NOW), (DESCRIPTION, []))
        self.assertEqual(self.claim([], "s1", "make test", "/w", NOW), (None, []))

    def test_a_known_directory_must_match_the_holds_own(self):
        one, two = {**self.placed("s1", "make test", NOW - 20, "/wt1"), "title": "Gate wt1"}, {**self.placed("s1", "make test", NOW - 10, "/wt2"), "title": "Gate wt2"}
        self.assertEqual(self.claim([one, two], "s1", "make test", "/wt2", NOW), ("Gate wt2", [one]))
        self.assertEqual(self.claim([one, two], "s1", "make test", "/wt3", NOW)[0], None)

    def test_one_entry_with_two_holds_titles_each_hold_once(self):
        both = self.mod.entry("s1", "x", DESCRIPTION, [*held("a", None), *held("b", None)], NOW)
        title, kept = self.claim([both], "s1", "a", "/w", NOW)
        self.assertEqual((title, [row["holds"] for row in kept]), (DESCRIPTION, [both["holds"][1:]]))
        self.assertEqual(self.claim(kept, "s1", "a", "/w", NOW)[0], None)

    def test_negative_control_another_session_or_argv_finds_nothing(self):
        stored = [self.entry("s1", "make test", NOW - 10)]
        self.assertEqual(self.claim(stored, "s2", "make test", "/w", NOW), (None, stored))
        self.assertEqual(self.claim(stored, "s1", "make lint", "/w", NOW), (None, stored))

    def test_an_entry_expires_after_ten_minutes(self):
        stored = [self.entry("s1", "make test", NOW)]
        self.assertEqual(self.claim(stored, "s1", "make test", "/w", NOW + self.mod.TTL_SECONDS)[0], DESCRIPTION)
        self.assertIsNone(self.claim(stored, "s1", "make test", "/w", NOW + self.mod.TTL_SECONDS + 1)[0])
        self.assertEqual(self.mod.recorded(stored, self.entry("s2", "true", NOW + 601), NOW + 601), [self.entry("s2", "true", NOW + 601)])

    def test_the_store_keeps_at_most_entry_cap_entries_oldest_dropped(self):
        kept: list[dict] = []
        for n in range(self.mod.ENTRY_CAP + 10):
            kept = self.mod.recorded(kept, self.entry("s1", f"cmd {n}", NOW + n * 0.001), NOW + 1)
        self.assertEqual(len(kept), self.mod.ENTRY_CAP)
        self.assertEqual(kept[0]["key"], self.mod.key_of("cmd 10"))

    def test_the_store_stays_under_its_byte_cap(self):
        kept: list[dict] = []
        for n in range(40):
            kept = self.mod.recorded(kept, self.entry("s1", f"{n} " + "y" * 4000, NOW), NOW)
        self.assertLessEqual(len(self.mod.dumped(kept).encode("utf-8")), self.mod.BYTE_CAP)
        self.assertGreater(len(kept), 1)

    def test_the_same_command_sent_twice_keeps_one_entry_per_call(self):
        once = self.mod.recorded([], {**self.entry("s1", "make test", NOW), "title": "first"}, NOW)
        twice = self.mod.recorded(once, {**self.entry("s1", "make test", NOW + 1), "title": "second"}, NOW + 1)
        self.assertEqual([row["title"] for row in twice], ["first", "second"])
        title, kept = self.claim(twice, "s1", "make test", "/w", NOW + 2)
        self.assertEqual((title, self.claim(kept, "s1", "make test", "/w", NOW + 2)[0]), ("first", "second"))

    def test_a_command_over_the_cap_or_without_a_title_or_session_keeps_nothing(self):
        holds = held("true", None)
        self.assertIsNone(self.mod.entry("s1", "x" * (self.mod.COMMAND_CAP + 1), DESCRIPTION, holds, NOW))
        self.assertIsNone(self.mod.entry("s1", "true", "\n", holds, NOW))
        self.assertIsNone(self.mod.entry("s1", "true", f"{chr(0x3164)} · {chr(0x2800)}", holds, NOW))
        self.assertIsNone(self.mod.entry("", "true", DESCRIPTION, holds, NOW))
        self.assertIsNone(self.mod.entry("s1", "true", DESCRIPTION, [], NOW))

    def test_a_corrupt_store_reads_as_empty_and_invalid_entries_are_left_out(self):
        good = self.entry("s1", "true", NOW)
        self.assertEqual(self.mod.entries_of("{not json"), [])
        self.assertEqual(self.mod.entries_of(json.dumps([good])), [])
        bad = [{"session": 1}, "x", {**good, "holds": [[1]]}, {**good, "holds": [["true"]]}, {**good, "holds": [{"words": "a", "cwd": 3}]}, {**good, "holds": [{"words": ["a"], "cwd": None}]}, {**good, "holds": []}]
        self.assertEqual(self.mod.entries_of(json.dumps({"entries": [good, *bad]})), [good])


class TestHookAndHold(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "council"
        self.root.mkdir()
        home = self.base / "home"
        home.mkdir()
        self.config = self.base / "config.json"
        self.config.write_text(json.dumps({
            "disk": str(self.base), "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0}, "projection_minutes": 30,
            "slot_need_gb": {"test": 0.001}, "slot_limits": {"test": 1},
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1, "band_low": 99, "band_high": 100},
            "budget_percent": {"ram": 75, "cpu": 100}, "memory_limits": {stage: OPEN_MEMORY for stage in ("warn", "stop")},
            "heavy_commands": ["^make compose-deploy"], "never_block": [],
        }), encoding="utf-8")
        (self.root / "rasci.json").write_text(json.dumps({"work/a": {"roles": {}, "status": "running"}}), encoding="utf-8")
        self.env = queue_env(self.base, self.root, self.config)
        self.store = self.root / "queue-titles.json"
        self.held = ["--kind", "test", "--task", "work/a", "--", "cat", str(self.root / "queue.json")]

    def hook(self, session: str, command: str, description: object) -> subprocess.CompletedProcess:
        return self.send({"session_id": session, "tool_name": "Bash", "tool_input": {"command": command, "description": description}})

    def hook_in(self, cwd: Path, session: str, command: str, description: str) -> subprocess.CompletedProcess:
        return self.send({"session_id": session, "cwd": str(cwd), "tool_name": "Bash", "tool_input": {"command": command, "description": description}})

    def send(self, payload: dict) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(QUEUE), "block"], cwd=self.base, env=self.env, input=json.dumps(payload),
                              capture_output=True, text=True, timeout=60, check=False)

    def agent_line(self) -> str:
        return self.line_of(shlex.join(self.held))

    @staticmethod
    def line_of(words: str) -> str:
        return f"~/.agents/skills/kvb-org-queue/scripts/queue.py hold {words} 2>&1 | tee /tmp/x.log"

    def hold(self, env: dict, *extra: str) -> dict:
        return self.hold_in(self.base, self.held, env, *extra)

    def hold_in(self, cwd: Path, held: list[str], env: dict, *extra: str) -> dict:
        done = subprocess.run([sys.executable, str(QUEUE), "hold", *extra, *held], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        [entry] = json.loads(done.stdout)["entries"]
        return entry

    def mine(self) -> dict:
        return {**self.env, "CLAUDE_CODE_SESSION_ID": "sess-1"}

    def test_two_calls_of_one_session_in_two_worktrees_each_title_their_own_job(self):
        one, two = self.base / "wt1", self.base / "wt2"
        one.mkdir()
        two.mkdir()
        self.hook_in(self.base, "sess-1", f"cd wt1 && {self.agent_line()}", "Gate wt1")
        self.hook_in(self.base, "sess-1", f"cd {two} && {self.agent_line()}", "Gate wt2")
        self.assertEqual(self.hold_in(two, self.held, self.mine())["title"], "Gate wt2")
        self.assertEqual(self.hold_in(one, self.held, self.mine())["title"], "Gate wt1")

    def test_negative_control_a_claimed_title_or_another_directory_titles_nothing(self):
        one = self.base / "wt1"
        one.mkdir()
        self.hook_in(self.base, "sess-1", f"cd wt1 && {self.agent_line()}", "Gate wt1")
        self.assertIsNone(self.hold(self.mine())["title"])
        self.assertEqual(self.hold_in(one, self.held, self.mine())["title"], "Gate wt1")
        self.assertIsNone(self.hold_in(one, self.held, self.mine())["title"])

    def test_the_same_command_sent_twice_titles_each_job_with_its_own_description_in_order(self):
        self.hook_in(self.base, "sess-1", self.agent_line(), "First gate")
        self.hook_in(self.base, "sess-1", self.agent_line(), "Second gate")
        self.assertEqual([self.hold(self.mine())["title"] for _ in range(3)], ["First gate", "Second gate", None])

    def test_home_and_variables_are_expanded_like_the_shell_does(self):
        target = Path(self.env["HOME"]) / "q.json"
        target.write_text("", encoding="utf-8")
        start = self.held
        self.hook_in(self.base, "sess-1", self.line_of(shlex.join(start) + " ~/q.json ${HOME}/q.json $HOME/q.json"), "Expanded")
        self.assertEqual(self.hold_in(self.base, [*start, *[str(target)] * 3], self.mine())["title"], "Expanded")

    def test_no_word_of_a_command_and_no_value_of_a_variable_is_stored(self):
        self.env["CREDENTIAL"] = "value-of-the-variable"
        self.hook("sess-1", self.line_of("--kind test --task work/a -- bash -c 'curl -u me:$CREDENTIAL word-of-the-command'"), DESCRIPTION)
        stored = self.store.read_text(encoding="utf-8")
        self.assertIn(DESCRIPTION, stored)
        self.assertNotRegex(stored, "value-of-the-variable|word-of-the-command")

    def test_negative_control_a_glob_stays_unmatched(self):
        target = Path(self.env["HOME"]) / "q.json"
        target.write_text("", encoding="utf-8")
        start = self.held
        self.hook_in(self.base, "sess-1", self.line_of(shlex.join(start) + " ~/q.j*"), "Globbed")
        self.assertIsNone(self.hold_in(self.base, [*start, str(target)], self.mine())["title"])

    def test_a_call_the_hook_refuses_keeps_no_title(self):
        settings = self.base / "project" / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"permissions": {"deny": ["Bash(cat:*)"]}}), encoding="utf-8")
        self.assertEqual(self.hook_in(self.base, "sess-1", self.agent_line(), DESCRIPTION).returncode, 2)
        self.assertFalse(self.store.exists())

    def test_a_described_bash_call_gives_its_hold_the_title(self):
        self.assertEqual(self.hook("sess-1", self.agent_line(), DESCRIPTION).returncode, 0)
        self.assertEqual(stat.S_IMODE(self.store.stat().st_mode), 0o600)
        self.assertEqual(self.hold({**self.env, "CLAUDE_CODE_SESSION_ID": "sess-1"})["title"], DESCRIPTION)

    def test_negative_control_a_hold_started_by_hand_has_no_title(self):
        self.assertIsNone(self.hold({**self.env, "CLAUDE_CODE_SESSION_ID": "sess-1"})["title"])

    def test_negative_control_another_sessions_description_is_never_attached(self):
        self.hook("sess-1", self.agent_line(), DESCRIPTION)
        self.assertIsNone(self.hold({**self.env, "CLAUDE_CODE_SESSION_ID": "sess-2"})["title"])
        self.assertIsNone(self.hold(self.env, "--session", "sess-1")["title"])

    def test_the_hook_keeps_nothing_for_a_command_without_a_hold(self):
        self.assertEqual(self.hook("sess-1", "make test 2>&1 | tee /tmp/x.log", DESCRIPTION).returncode, 0)
        self.assertFalse(self.store.exists())

    def test_a_corrupt_store_never_blocks_the_hook_and_is_replaced(self):
        self.store.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.hook("sess-1", self.agent_line(), DESCRIPTION).returncode, 0)
        self.assertEqual([row["title"] for row in json.loads(self.store.read_text(encoding="utf-8"))["entries"]], [DESCRIPTION])

    def test_an_unwritable_store_never_blocks_the_hook(self):
        self.store.mkdir()
        done = self.hook("sess-1", self.agent_line(), DESCRIPTION)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_linked_store_is_never_followed(self):
        outside = self.base / "outside.json"
        outside.write_text(json.dumps({"entries": [{"session": "sess-1", "key": "k", "title": "planted", "holds": [{"words": titles().words_key(self.held), "cwd": None}], "at": time.time()}]}), encoding="utf-8")
        self.store.symlink_to(outside)
        self.assertIsNone(self.hold({**self.env, "CLAUDE_CODE_SESSION_ID": "sess-1"})["title"])
        self.assertEqual(self.hook("sess-1", self.agent_line(), DESCRIPTION).returncode, 0)
        self.assertIn("planted", outside.read_text(encoding="utf-8"))
        self.assertFalse(self.store.is_symlink())

    def test_the_title_is_sanitised_before_it_reaches_the_queue(self):
        self.hook("sess-1", self.agent_line(), "Queue\nfull\x1b tests" + "z" * 300)
        title = self.hold({**self.env, "CLAUDE_CODE_SESSION_ID": "sess-1"})["title"]
        self.assertTrue(title.startswith("Queue full tests"))
        self.assertEqual(len(title), 120)


if __name__ == "__main__":
    unittest.main()
