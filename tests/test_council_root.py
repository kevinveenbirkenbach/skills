from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

from _council_root_support import (
    COUNCIL_ROOT,
    ORGANIZE,
    QUEUE,
    REPO_ROOT,
    Home,
    load,
    rows,
)
from stubs import free_memory

WATCH = ORGANIZE / "watch.py"
SECURITY = REPO_ROOT / "skills" / "kvb-check-security" / "scripts" / "security.py"
GATES = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py"
LOG = REPO_ROOT / "skills" / "kvb-org-perform" / "scripts" / "log.py"
CLIENT = REPO_ROOT / "orchestrator" / "client"
GATE_SKILL = REPO_ROOT / "skills" / "kvb-check-gate"
SCANNED = ("skills", "orchestrator", "scripts")
FORBIDDEN = re.compile(r"/tmp/(?:agents-council|kvb-git-diff|kvb-orchestrator-approvals|release-)")
LEGACY_LINE = 'LEGACY = Path("/tmp/agents-council")'
DIR_SLASH = re.compile(r"councilroot\.py dir [^)\n]*\)/")
RADIO = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
CLEANUP_SERVICE = REPO_ROOT / "skills" / "kvb-org-queue-cleanup" / "systemd" / "kvb-org-queue-cleanup.service"


class TestResolver(Home):
    def test_agents_share_one_root_and_the_host_keeps_another_by_default(self):
        self.assertEqual((self.councilroot.root(), self.councilroot.durable()), (self.shared, self.durable))
        self.assertNotEqual(self.councilroot.root(), self.councilroot.durable())

    def test_xdg_state_home_moves_both_roots_only_when_absolute(self):
        for value, state in (("/srv/state", Path("/srv/state")), ("relative", self.durable.parent), ("", self.durable.parent)):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"XDG_STATE_HOME": value}):
                self.assertEqual((self.councilroot.root(), self.councilroot.durable()),
                                 (state / "agents-shared", state / "agents-council"))

    def test_agents_council_root_wins_and_an_empty_or_relative_one_means_unset(self):
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": "/srv/council", "XDG_STATE_HOME": "/srv/state"}):
            self.assertEqual((self.councilroot.root(), self.councilroot.durable()), (Path("/srv/council"), Path("/srv/state/agents-council")))
        for value in ("", "relative-council"):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": value}):
                self.assertEqual(self.councilroot.root(), self.shared)

    def test_the_cli_prints_the_roots_and_creates_private_parts(self):
        self.assertEqual(self.cli("root").stdout, f"{self.shared}\n")
        self.assertEqual(self.cli("root", AGENTS_COUNCIL_ROOT=str(self.base / "c")).stdout, f"{self.base / 'c'}\n")
        self.assertEqual(self.cli("durable", AGENTS_COUNCIL_ROOT=str(self.base / "c")).stdout, f"{self.durable}\n")
        for args, made in ((("dir", "gates"), self.shared / "gates"), (("release", "1.2.3"), self.durable.parent / "agents-release" / "1.2.3")):
            with self.subTest(args=args):
                done = self.cli(*args)
                self.assertEqual((done.returncode, done.stdout), (0, f"{made}\n"), done.stderr)
                self.assertEqual(made.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.shared.stat().st_mode & 0o777, 0o700)
        self.assertFalse(self.durable.exists())
        refused = self.cli("dir", "../escape")
        self.assertEqual((refused.returncode, refused.stderr), (2, "councilroot: not a directory name: '../escape'\n"))
        self.assertFalse((self.shared.parent / "escape").exists())

    def test_dir_approvals_names_the_trust_store_home_approval_py_accepts(self):
        approval = importlib.import_module("approval")
        self.assertEqual(self.cli("dir", "approvals").stdout, f"{approval.REPLAY_ROOT}\n")

    def test_a_root_the_sandbox_cannot_create_turns_the_hooks_off_with_the_reason(self):
        state = self.base / "frozen"
        state.mkdir(mode=0o500)
        self.addCleanup(state.chmod, 0o700)
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(state)}):
            watch = load(WATCH, f"test_council_root_frozen_{id(self)}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(watch.guard_root(hook=True), 0)
        self.assertIn(f"cannot create {state / 'agents-shared'}", out.getvalue())

    def test_a_part_the_cli_cannot_create_exits_2_naming_why_and_prints_nothing(self):
        state = self.base / "frozen"
        state.mkdir(mode=0o500)
        self.addCleanup(state.chmod, 0o700)
        done = self.cli("dir", "gates", "slug", XDG_STATE_HOME=str(state))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertTrue(done.stderr.startswith("councilroot: ") and "Permission denied" in done.stderr and "Traceback" not in done.stderr, done.stderr)


class TestKeptCopy(Home):
    def setUp(self):
        super().setUp()
        self.watch = load(WATCH, f"test_council_root_watch_{id(self)}")

    def write_rows(self, path: Path) -> None:
        path.write_text('{"id": "r1", "rule": "R", "path": "p", "sha1": "s"}\n{"id": "r2", "rule": "R", "path": "q", "sha1": "s"}\n', encoding="utf-8")

    def test_agents_write_their_root_and_the_host_keeps_the_copies_apart(self):
        watch = self.watch
        self.assertEqual((watch.ROOT, watch.KEPT), (self.shared, self.durable))
        for origin, kept in watch.MIRRORED:
            with self.subTest(name=origin.name):
                self.assertEqual((origin.parent, kept.parent, origin.name), (self.shared, self.durable, kept.name))
        queue = load(QUEUE, f"test_council_root_queue_{id(self)}")
        self.assertEqual(queue.HISTORIES, (self.shared / "queue-history.jsonl", self.durable / "queue-history.jsonl"))

    def test_the_hook_mirrors_acceptances_and_receipts_into_the_host_root_and_readers_merge_both(self):
        watch = self.watch
        self.shared.mkdir(parents=True, mode=0o700)
        for origin, _ in watch.MIRRORED:
            self.write_rows(origin)
        watch.keep_history()
        for _, kept in watch.MIRRORED:
            with self.subTest(name=kept.name):
                self.assertEqual((rows(kept), kept.stat().st_mode & 0o777), (["r1", "r2"], 0o600))
        self.assertEqual(self.durable.stat().st_mode & 0o777, 0o700)
        with watch.KEPT_ACCEPTED.open("a", encoding="utf-8") as kept:
            kept.write('{"id": "r0", "rule": "R", "path": "o", "sha1": "s"}\n')
        security = load(SECURITY, f"test_council_root_security_{id(self)}")
        self.assertEqual(security.accepted((watch.ACCEPTED, watch.KEPT_ACCEPTED), lambda _row: True), {("R", name, "s", None) for name in "opq"})

    def test_the_mirror_never_follows_a_link_in_the_host_root(self):
        watch = self.watch
        self.shared.mkdir(parents=True, mode=0o700)
        self.durable.mkdir(parents=True, mode=0o700)
        self.write_rows(watch.ACCEPTED)
        outside = self.base / "outside.jsonl"
        outside.write_text("", encoding="utf-8")
        watch.KEPT_ACCEPTED.symlink_to(outside)
        watch.keep_rows(watch.ACCEPTED, watch.KEPT_ACCEPTED)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")
        watch.KEPT_ACCEPTED.unlink()
        os.link(outside, watch.KEPT_ACCEPTED)
        watch.keep_rows(watch.ACCEPTED, watch.KEPT_ACCEPTED)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")
        watch.KEPT_ACCEPTED.unlink()
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        self.durable.rmdir()
        self.durable.symlink_to(elsewhere)
        watch.keep_rows(watch.ACCEPTED, watch.KEPT_ACCEPTED)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_the_watch_hook_never_copies_a_journal_onto_itself(self):
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.durable)}):
            watch = load(WATCH, f"test_council_root_same_{id(self)}")
        self.durable.mkdir(parents=True, mode=0o700)
        for origin, _ in watch.MIRRORED:
            self.write_rows(origin)
        before = {origin: origin.read_bytes() for origin, _ in watch.MIRRORED}
        watch.keep_history()
        self.assertEqual({origin: origin.read_bytes() for origin, _ in watch.MIRRORED}, before)

    def test_an_explicit_root_still_keeps_its_rows_in_the_durable_one(self):
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.base / "council")}):
            watch = load(WATCH, f"test_council_root_explicit_{id(self)}")
        self.assertEqual((watch.ROOT, watch.KEPT), (self.base / "council", self.durable))
        watch.ROOT.mkdir(mode=0o700)
        self.write_rows(watch.HISTORY)
        watch.keep_history()
        self.assertEqual(rows(watch.KEPT_HISTORY), ["r1", "r2"])


class TestHostWriters(Home):
    def outside(self) -> Path:
        path = self.base / "outside"
        path.write_text("", encoding="utf-8")
        return path

    def test_the_subagent_log_lies_in_the_host_root_and_never_follows_a_link(self):
        payload = json.dumps({"session_id": "s1", "tool_input": {"description": "d", "prompt": "task-class: judgement"}})
        state = self.base / "xdg"
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "XDG_STATE_HOME": str(state), **free_memory(self.base)}
        spawn = subprocess.run([sys.executable, str(LOG), "spawn"], input=payload, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(spawn.returncode, 0, spawn.stderr)
        log = state / "agents-council" / "subagent-model.jsonl"
        self.assertEqual(json.loads(log.read_text(encoding="utf-8"))["task_class"], "judgement")
        outside = self.outside()
        log.unlink()
        log.symlink_to(outside)
        subprocess.run([sys.executable, str(LOG), "spawn"], input=payload, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def resources(self) -> ModuleType:
        with mock.patch.object(sys, "path", [str(CLIENT), *sys.path]):
            return load(CLIENT / "resources.py", f"test_council_root_resources_{id(self)}")

    def test_the_resources_sampler_never_follows_a_link(self):
        resources = self.resources()
        state = self.durable / "resources"
        state.mkdir(parents=True, mode=0o700)
        outside = self.outside()
        (state / "samples.jsonl").symlink_to(outside)
        with self.assertRaises(OSError):
            resources.append_rows(state / "samples.jsonl", [{"t": 1}])
        self.assertEqual(outside.read_text(encoding="utf-8"), "")
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        (state / "samples.jsonl").unlink()
        state.rmdir()
        state.symlink_to(elsewhere)
        for write in (lambda: resources.append_rows(state / "tokens.jsonl", [{"t": 1}]), lambda: resources.replace(state / "offsets.json", "{}")):
            with self.assertRaises(OSError):
                write()
        self.assertEqual(list(elsewhere.iterdir()), [])

    def gates(self) -> ModuleType:
        return load(GATES, f"test_council_root_gates_{id(self)}")

    def test_gates_db_is_never_written_through_a_link(self):
        gates = self.gates()
        self.durable.mkdir(parents=True, mode=0o700)
        outside = self.outside()
        (self.durable / "gates.db").symlink_to(outside)
        with self.assertRaises(OSError):
            gates.opened(self.durable / "gates.db", True, self.durable)
        self.assertEqual(outside.read_bytes(), b"")

    def test_an_unusable_council_root_is_named_in_the_gate_hint_instead_of_a_traceback(self):
        target = self.base / "target"
        target.mkdir()
        linked = self.base / "linked"
        linked.symlink_to(target)
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(linked)}):
            gates = self.gates()
        hint = gates.producer(str(self.base), "main", "test", "0" * 40)
        self.assertIn(f"{linked} must be a directory of uid {os.getuid()}", hint)
        self.assertEqual(list(target.iterdir()), [])


class TestRetention(Home):
    def setUp(self):
        super().setUp()
        self.shared.mkdir(parents=True, mode=0o700)
        self.radio = load(RADIO, f"test_council_root_radio_{id(self)}")

    def test_an_oversized_radio_log_still_yields_its_newest_rows(self):
        row = json.dumps({"from": "A", "to": ["B"], "class": "mayday", "text": "mayday", "ts": 2.0}) + "\n"
        filler = json.dumps({"from": "A", "text": "x" * 200, "ts": 1.0}) + "\n"
        self.radio.NEWS.write_text(filler * 20 + row, encoding="utf-8")
        with mock.patch.object(self.radio.organize("nofollow"), "READ_LIMIT", 1024):
            found = self.radio.items()
        self.assertEqual(found[-1]["text"], "mayday")
        self.assertLess(len(found), 6)

    def test_rows_the_radio_drops_go_to_a_dated_archive_the_readers_skip(self):
        with mock.patch.object(self.radio, "KEPT", 3):
            for number in range(5):
                self.radio.store([{"from": "A", "text": f"m{number}"}])
        self.assertEqual([row["text"] for row in self.radio.items()], ["m2", "m3", "m4"])
        archive = self.shared / "archive" / f"news-{time.strftime('%Y-%m-%d')}.jsonl"
        self.assertEqual([json.loads(line)["text"] for line in archive.read_text(encoding="utf-8").splitlines()], ["m0", "m1"])
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)

    def test_old_gate_logs_and_pages_move_to_a_dated_archive_and_links_stay(self):
        old = time.time() - 31 * 86400
        stale = {self.shared / "gates" / "slug" / "gate-a.log", self.shared / "pages" / "branch" / "index.html"}
        fresh = self.shared / "gates" / "slug" / "gate-b.log"
        for path in (*stale, fresh):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        for path in stale:
            os.utime(path, (old, old))
        outside = self.base / "outside.log"
        outside.write_text("keep\n", encoding="utf-8")
        os.utime(outside, (old, old))
        (self.shared / "gates" / "linked.log").symlink_to(outside)
        done = self.cli("retire")
        archive = self.shared / "archive" / time.strftime("%Y-%m-%d")
        self.assertEqual((done.returncode, done.stdout), (0, f"archived 2 files into {archive}\n"), done.stderr)
        self.assertEqual(sorted(str(path.relative_to(archive)) for path in archive.rglob("*") if path.is_file()), ["gates/slug/gate-a.log", "pages/branch/index.html"])
        self.assertTrue(fresh.is_file() and (self.shared / "gates" / "linked.log").is_symlink())
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep\n")
        self.assertIn("ExecStartPre=-/usr/bin/python3 -I %h/.claude/skills/kvb-org-organize/scripts/councilroot.py retire\n", CLEANUP_SERVICE.read_text(encoding="utf-8"))


class TestGuard(unittest.TestCase):
    def test_no_script_or_skill_text_keeps_persistent_data_in_tmp(self):
        hits = []
        for top in SCANNED:
            for path in sorted((REPO_ROOT / top).rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts:
                    continue
                for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if FORBIDDEN.search(line) and not (path == COUNCIL_ROOT and line == LEGACY_LINE):
                        hits.append(f"{path.relative_to(REPO_ROOT)}:{number}")
        self.assertEqual(hits, [])

    def test_no_skill_text_turns_a_failed_dir_call_into_a_root_path(self):
        hits = [str(path.relative_to(REPO_ROOT)) for path in sorted((REPO_ROOT / "skills").rglob("*.md")) if DIR_SLASH.search(path.read_text(encoding="utf-8"))]
        self.assertEqual(hits, [])

    def test_gate_logs_never_go_to_the_temp_directory(self):
        found = [str(path.relative_to(REPO_ROOT)) for path in sorted(GATE_SKILL.rglob("*.py")) if "gettempdir" in path.read_text(encoding="utf-8")]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
