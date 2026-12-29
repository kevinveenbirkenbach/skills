from __future__ import annotations

import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import REPO_ROOT

SCRIPTS = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts"
SPEC = importlib.util.spec_from_file_location("kvb_test_agent_mode", SCRIPTS / "agent_mode.py")
agent_mode = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent_mode)
sessions = importlib.import_module("sessions")

HOME = Path("/home/agent")
PROJECT = HOME / "repo"
SCRATCH = "/tmp/claude"  # nocheck: security.temp-path -- Claude Code's sandbox allowWrite entry as a settings value; no test touches the path
GUARDED = {"enabled": True, "allowUnsandboxedCommands": False, "filesystem": {"denyRead": ["~/.ssh"], "allowWrite": [SCRATCH, "."]}}


def guards_of(sandbox: dict) -> dict[str, bool]:
    return agent_mode.guards(sandbox, HOME, PROJECT)


class TestDerive(unittest.TestCase):
    def test_every_guard_and_a_blocked_probe_is_guarded(self):
        self.assertEqual(agent_mode.derive(guards_of(GUARDED), agent_mode.BLOCKED), agent_mode.GUARDED)

    def test_the_sandbox_off_is_free_whatever_the_probe(self):
        for probe in agent_mode.PROBES:
            with self.subTest(probe=probe):
                self.assertEqual(agent_mode.derive(guards_of({**GUARDED, "enabled": False}), probe), agent_mode.FREE)
                self.assertEqual(agent_mode.derive(guards_of({}), probe), agent_mode.FREE)

    def test_negative_control_declared_guarded_with_a_writable_probe_is_partly_guarded(self):
        held = guards_of(GUARDED)
        self.assertTrue(all(held.values()), held)
        self.assertEqual(agent_mode.derive(held, agent_mode.WRITABLE), agent_mode.PARTLY)

    def test_a_single_missing_guard_is_partly_guarded_even_with_a_blocked_probe(self):
        for name, sandbox in (
            ("escape hatch", {**GUARDED, "allowUnsandboxedCommands": True}),
            ("escape hatch by default", {key: value for key, value in GUARDED.items() if key != "allowUnsandboxedCommands"}),
            ("no denyRead", {**GUARDED, "filesystem": {"allowWrite": [SCRATCH]}}),
            ("home writable", {**GUARDED, "filesystem": {"denyRead": ["~/.ssh"], "allowWrite": ["~"]}}),
            ("root writable", {**GUARDED, "filesystem": {"denyRead": ["~/.ssh"], "allowWrite": ["/"]}}),
        ):
            with self.subTest(name=name):
                self.assertEqual(agent_mode.derive(guards_of(sandbox), agent_mode.BLOCKED), agent_mode.PARTLY)

    def test_every_guard_with_the_probe_not_run_yet_is_unknown(self):
        self.assertEqual(agent_mode.derive(guards_of(GUARDED), agent_mode.PENDING), agent_mode.UNKNOWN)


class TestEffectiveSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        managed = mock.patch.object(agent_mode, "MANAGED", self.root / "no-managed.json")
        managed.start()
        self.addCleanup(managed.stop)

    def write(self, name: str, data: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_later_files_win_scalars_and_lists_join(self):
        user = self.write("user.json", {"sandbox": {"enabled": False, "filesystem": {"allowWrite": ["/a"]}}})
        managed = self.write("managed.json", {"sandbox": {"enabled": True, "filesystem": {"allowWrite": ["/b", "/a"], "denyRead": ["~/.ssh"]}}})
        merged = agent_mode.effective([user, self.root / "missing.json", managed])
        self.assertEqual(merged["sandbox"], {"enabled": True, "filesystem": {"allowWrite": ["/a", "/b"], "denyRead": ["~/.ssh"]}})

    def test_observe_writes_the_json_and_the_mode_line_the_beat_and_kvb_mode_read(self):
        home, project, folder = self.root / "home", self.root / "home" / "repo", self.root / "state"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude" / "settings.json").write_text(json.dumps({"sandbox": GUARDED}), encoding="utf-8")
        folder.mkdir()
        (folder / "s1.probe").write_text("writable\n", encoding="utf-8")
        seen = agent_mode.observe("s1", project, home, folder)
        self.assertEqual((seen["mode"], seen["probe"]), (agent_mode.PARTLY, agent_mode.WRITABLE))
        self.assertEqual(json.loads((folder / "s1.json").read_text(encoding="utf-8"))["mode"], agent_mode.PARTLY)
        self.assertEqual((folder / "s1.mode").read_text(encoding="utf-8").strip(), agent_mode.PARTLY)


    def test_observe_writes_through_no_link(self):
        outside, folder = self.root / "outside", self.root / "scratch" / "state"
        outside.mkdir()
        (outside / "mine").write_text("mine", encoding="utf-8")
        folder.mkdir(parents=True)
        for name in ("s1.json", "s1.mode"):
            (folder / f".{name}.{os.getpid()}").symlink_to(outside / "mine")
            (folder / name).symlink_to(outside / "mine")
        agent_mode.observe("s1", self.root, self.root, folder)
        self.assertEqual((outside / "mine").read_text(encoding="utf-8"), "mine")
        self.assertFalse((folder / "s1.mode").is_symlink())
        folder.rename(self.root / "scratch" / "was")
        folder.symlink_to(outside)
        with self.assertRaises(OSError):
            agent_mode.observe("s1", self.root, self.root, folder)
        self.assertEqual([path.name for path in outside.iterdir()], ["mine"])


@unittest.skipUnless(shutil.which("sh") and shutil.which("touch"), "no sh")
class TestProbe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "state"
        self.folder.mkdir()

    def source(self, target: Path) -> subprocess.CompletedProcess:
        lines = agent_mode.env_lines("s1", self.root, self.folder).replace(str(self.root / ".kvb-mode-probe-s1"), str(target))
        env_file = self.root / "env.sh"
        env_file.write_text(lines, encoding="utf-8")
        return subprocess.run(["sh", "-c", f'. "{env_file}"; printf "%s" "${{KVB_MODE:-}}"'], capture_output=True, text=True, timeout=30, check=False,
                              env={"PATH": os.environ["PATH"]})

    def test_a_writable_target_reports_writable_and_leaves_no_file(self):
        target = self.root / "outside" / "probe"
        target.parent.mkdir()
        self.assertEqual(self.source(target).returncode, 0)
        self.assertEqual((self.folder / "s1.probe").read_text(encoding="utf-8").strip(), agent_mode.WRITABLE)
        self.assertFalse(target.exists())

    def test_a_blocked_target_reports_blocked_and_the_mode_file_becomes_kvb_mode(self):
        (self.folder / "s1.mode").write_text("guarded\n", encoding="utf-8")
        done = self.source(self.root / "no-such-folder" / "probe")
        self.assertEqual((self.folder / "s1.probe").read_text(encoding="utf-8").strip(), agent_mode.BLOCKED)
        self.assertEqual(done.stdout, "guarded")

    def test_the_probe_runs_once_per_session(self):
        (self.folder / "s1.probe").write_text("blocked\n", encoding="utf-8")
        target = self.root / "probe"
        self.source(target)
        self.assertEqual((self.folder / "s1.probe").read_text(encoding="utf-8").strip(), agent_mode.BLOCKED)


class TestBeatCarriesTheMode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.hook = sessions
        for patched in (mock.patch.dict(os.environ, {"KVB_MODE_DIR": str(self.folder)}), mock.patch.object(agent_mode, "MANAGED", self.folder / "no-managed.json")):
            patched.start()
            self.addCleanup(patched.stop)

    def test_the_session_file_agent_mode_writes_is_what_the_beat_sends(self):
        seen = agent_mode.observe("s1", self.folder / "project", self.folder / "home", self.folder)
        self.assertEqual(self.hook.session_mode("s1"), {"mode": {"mode": seen["mode"], "probe": seen["probe"], "isolation": seen["isolation"]}})

    def test_a_file_written_before_310_sends_no_isolation(self):
        (self.folder / "s4.json").write_text(json.dumps({"mode": "guarded", "probe": "blocked"}), encoding="utf-8")
        self.assertEqual(self.hook.session_mode("s4"), {"mode": {"mode": "guarded", "probe": "blocked"}})

    def test_a_missing_or_foreign_file_sends_no_mode(self):
        self.assertEqual(self.hook.session_mode("s2"), {})
        (self.folder / "s3.json").write_text(json.dumps({"mode": "root", "probe": "blocked"}), encoding="utf-8")
        self.assertEqual(self.hook.session_mode("s3"), {})

    def test_both_sides_name_the_same_modes_and_probes(self):
        self.assertEqual(set(self.hook.MODES), {agent_mode.GUARDED, agent_mode.PARTLY, agent_mode.FREE, agent_mode.UNKNOWN})
        self.assertEqual(set(self.hook.PROBES), set(agent_mode.PROBES))
        self.assertEqual(set(self.hook.ISOLATIONS), set(agent_mode.ISOLATIONS))
        self.assertEqual(self.hook.MODE_ROOT, agent_mode.STATE_ROOT)


class TestIsolation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.detect = self.root / "detect-virt"
        self.answer("none")
        patched = mock.patch.object(agent_mode, "DETECT_VIRT", str(self.detect))
        patched.start()
        self.addCleanup(patched.stop)

    def answer(self, word: str) -> None:
        self.detect.write_text(f"#!/bin/sh\necho {word}\n", encoding="utf-8")
        self.detect.chmod(0o755)

    def test_bubblewrap_is_sandbox_and_none_is_no_isolation_on_bare_metal(self):
        self.assertEqual(agent_mode.isolation(guards_of(GUARDED), self.root), agent_mode.SANDBOX)
        self.assertEqual(agent_mode.isolation(guards_of({}), self.root), agent_mode.NO_ISOLATION)

    def test_a_container_marker_or_a_detected_vm_is_vm_with_or_without_bubblewrap(self):
        for marker in agent_mode.CONTAINER_MARKERS:
            with self.subTest(marker=marker):
                found = self.root / "fs" / marker
                found.parent.mkdir(parents=True, exist_ok=True)
                found.touch()
                self.assertEqual(agent_mode.isolation(guards_of({}), self.root / "fs"), agent_mode.VM)
                found.unlink()
        self.answer("kvm")
        self.assertEqual(agent_mode.isolation(guards_of(GUARDED), self.root), agent_mode.VM)

    def test_negative_control_an_isolation_blind_to_the_markers_says_sandbox_in_a_container(self):
        (self.root / ".dockerenv").touch()
        with mock.patch.object(agent_mode, "CONTAINER_MARKERS", ()):
            self.assertEqual(agent_mode.isolation(guards_of(GUARDED), self.root), agent_mode.SANDBOX)


if __name__ == "__main__":
    unittest.main()
