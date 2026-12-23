from __future__ import annotations

import fcntl
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from council_root_support import QUEUE, REPO_ROOT, Home, load, rows
from stubs import stub

TOOLS = ("bash", "python3", "dirname", "rm", "find", "mkdir", "mktemp", "install", "grep", "sed", "ln", "cat", "id")


class Settings(Home):
    def setUp(self):
        super().setUp()
        self.legacy = self.base / "legacy"
        self.legacy.mkdir(mode=0o700)
        self.settings = self.home / ".claude" / "settings.json"
        self.release = self.home / ".local" / "state" / "agents-release"
        self.allow(["~/.local/state/agents-shared", f"{self.release}/**", "/var/cache/unrelated", "."])

    def allow(self, entries: list[str]) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"sandbox": {"enabled": True, "filesystem": {"allowWrite": entries}}}), encoding="utf-8")

    def preflight(self) -> subprocess.CompletedProcess:
        return self.cli("preflight", "--legacy", str(self.legacy), "--managed", str(self.base / "managed"))

    def settings_file(self, path: Path, entries: list[str]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sandbox": {"filesystem": {"allowWrite": entries}}}), encoding="utf-8")
        return path


class TestPreflight(Settings):
    def test_both_agent_paths_must_be_writable_for_the_sandbox_and_the_host_root_never(self):
        self.assertEqual(self.preflight().returncode, 0, self.preflight().stderr)
        for entries, wanted in (
            (["~/.local/state/agents-shared"], f"add {self.release} to sandbox.filesystem.allowWrite in {self.settings}"),
            ([f"{self.release}"], f"add {self.shared} to sandbox.filesystem.allowWrite in {self.settings}"),
            (["~/.local/state/agents-shared", str(self.release), "~/.local/state/agents-council/**"], f"{self.settings}: drop allowWrite entry '~/.local/state/agents-council/**' ({self.durable})"),
            (["~/.local/state/agents-shared", str(self.release), "~/.local/state"], f"{self.settings}: drop allowWrite entry '~/.local/state' ({self.durable.parent})"),
        ):
            with self.subTest(entries=entries):
                self.allow(entries)
                done = self.preflight()
                self.assertEqual(done.returncode, 2)
                self.assertIn(wanted, done.stderr)
        self.settings.unlink()
        self.assertIn(f"{self.settings} holds no sandbox.filesystem.allowWrite list", self.preflight().stderr)

    def test_every_settings_file_that_can_apply_is_checked_and_named_with_its_entry(self):
        repo = self.home / "Repositories" / "github.com" / "o" / "r"
        worktree = self.home / ".local" / "share" / "worktrees" / "github.com" / "o" / "r" / "fix" / "x"
        widening = (
            (self.base / "managed" / "managed-settings.json", "~"),
            (self.base / "managed" / "managed-settings.d" / "50-widen.json", "~/.local"),
            (self.home / ".claude" / "settings.local.json", "~/.local/state/agents-council"),
            (repo / ".claude" / "settings.json", "~/.local/state"),
            (repo / ".claude" / "settings.local.json", "../../../../.local"),
            (worktree / ".claude" / "settings.json", "~/.local/state/agents-council/resources/**"),
        )
        self.settings_file(repo / "nested" / ".claude" / "settings.json", ["/var/cache/fine"])
        self.assertEqual(self.preflight().returncode, 0, self.preflight().stderr)
        for path, entry in widening:
            with self.subTest(path=path):
                self.settings_file(path, [entry, "/var/cache/fine"])
                done = self.preflight()
                self.assertEqual(done.returncode, 2)
                self.assertIn(f"{path}: drop allowWrite entry {entry!r}", done.stderr)
                self.assertNotIn("add ", done.stderr)
                path.unlink()
        moved = self.home / "Code" / "o" / "r" / ".claude" / "settings.json"
        self.settings_file(moved, ["~/.local/state"])
        self.assertEqual(self.preflight().returncode, 0)
        config = self.home / ".config" / "pkgmgr" / "config.yaml"
        config.parent.mkdir(parents=True)
        config.write_text("directories:\n  repositories: ~/Code/\n  binaries: ~/.local/bin/\n", encoding="utf-8")
        self.assertIn(f"{moved}: drop allowWrite entry '~/.local/state'", self.preflight().stderr)

    def test_the_queue_and_the_preflight_share_one_list_of_settings_files(self):
        managed = self.base / "managed"
        dropin = managed / "managed-settings.d" / "50-deny.json"
        dropin.parent.mkdir(parents=True)
        dropin.write_text(json.dumps({"permissions": {"deny": ["Bash(rm *)"]}}), encoding="utf-8")
        queue = load(QUEUE, f"test_council_root_queue_settings_{id(self)}")
        project = self.base / "project"
        with mock.patch.object(queue.sibling("councilroot"), "MANAGED", managed):
            self.assertIn(dropin, queue.settings_files(project))
            self.assertEqual(queue.permission(["rm -rf x"], project), "deny")

    def test_linked_repositories_linked_files_and_every_session_start_directory_are_checked(self):
        repositories = self.home / "Repositories"
        data = self.base / "data" / "r"
        linked = repositories / "github.com" / "o" / "r"
        linked.parent.mkdir(parents=True)
        linked.symlink_to(data)
        (repositories / "loop").symlink_to(repositories)
        project = self.home / "work" / "proj"
        session = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(project))
        session.mkdir(parents=True)
        (self.home / ".claude" / "projects" / "-gone-project").mkdir()
        target = self.settings_file(self.base / "shared-settings.json", ["~/.local/state"])
        cases = (
            (linked / ".claude" / "settings.json", lambda path: self.settings_file(data / ".claude" / "settings.json", ["~/.local/state"])),
            (project / ".claude" / "settings.local.json", lambda path: self.settings_file(path, ["~/.local/state"])),
            (repositories / "github.com" / "o" / "s" / ".claude" / "settings.json", lambda path: (path.parent.mkdir(parents=True), path.symlink_to(target))),
        )
        self.settings_file(project / "deeper" / ".claude" / "settings.json", ["~/.local/state"])
        self.assertEqual(self.preflight().returncode, 0, self.preflight().stderr)
        for path, make in cases:
            with self.subTest(path=path):
                make(path)
                done = self.preflight()
                self.assertEqual(done.returncode, 2)
                self.assertEqual(done.stderr.count(f"{path}: drop allowWrite entry '~/.local/state'"), 1, done.stderr)
                path.unlink()

    def test_a_council_that_is_not_suspended_is_only_warned_about(self):
        done = self.preflight()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("warning: the agents are not suspended", done.stderr)
        (self.legacy / "night.json").write_text(json.dumps({"mode": "suspend"}), encoding="utf-8")
        done = self.preflight()
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_busy_or_conflicting_legacy_root_is_refused_before_anything_moves(self):
        hold = self.legacy / "holds" / "1-2.lock"
        hold.parent.mkdir()
        hold.write_text("", encoding="utf-8")
        with open(hold, encoding="utf-8") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertIn(f"{hold} is held", self.preflight().stderr)
        (self.legacy / "queue.json").write_text(json.dumps({"seq": 3, "entries": [{"id": "test-3"}]}), encoding="utf-8")
        self.assertIn("holds 1 queue jobs", self.preflight().stderr)
        (self.legacy / "queue.json").write_text(json.dumps({"seq": 3, "entries": []}), encoding="utf-8")
        for name, legacy, shared, ok in (("rasci.json", "a", "b", False), ("night.json", "same", "same", True), ("news.jsonl", '{"id": 1}\n', '{"id": 2}\n', True)):
            (self.legacy / name).write_text(legacy, encoding="utf-8")
            self.shared.mkdir(parents=True, mode=0o700, exist_ok=True)
            (self.shared / name).write_text(shared, encoding="utf-8")
            with self.subTest(name=name):
                self.assertEqual(f"conflict {self.shared / name} differs" in self.preflight().stderr, not ok)
        (self.legacy / "rasci.json").unlink()
        self.assertEqual(self.preflight().returncode, 0, self.preflight().stderr)
        self.assertEqual(sorted(path.name for path in self.legacy.iterdir()), ["holds", "news.jsonl", "night.json", "queue.json"])


class TestInstall(Settings):
    def setUp(self):
        super().setUp()
        self.repo = self.base / "repo"
        for part in (
            "scripts/install.sh", "scripts/orchestrator.sh", "skills/kvb-org-organize/scripts/councilroot.py",
            "skills/kvb-org-organize/scripts/nofollow.py", "skills/kvb-code-review/scripts/review_store.py",
        ):
            (self.repo / part).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / part).write_bytes((REPO_ROOT / part).read_bytes())
        stub("exit/0.sh", self.repo / "scripts" / "tokeneconomizer.sh")
        stubs = self.base / "bin"
        for name, fixture in (("npx", "install/council/npx.py"), ("cp", "install/council/cp.py"), ("systemctl", "exit/1.sh")):
            stub(fixture, stubs / name)
        tools = self.base / "tools"
        tools.mkdir()
        for name in TOOLS:
            (tools / name).symlink_to(shutil.which(name))
        self.record = self.base / "stubs.log"
        self.installed = [self.home / root / "skills" / "kvb-old" / "SKILL.md" for root in (".agents", ".claude")]
        for marker in self.installed:
            marker.parent.mkdir(parents=True)
            marker.write_text("old\n", encoding="utf-8")
        self.env = {
            "PATH": f"{stubs}:{tools}", "HOME": str(self.home), "AGENTS_COUNCIL_LEGACY": str(self.legacy),
            "STUB_RECORD": str(self.record), "STUB_CHECK": str(self.shared / "rasci.json"), "REAL_CP": shutil.which("cp"), "STUB_LATE": "{}",
        }

    def install(self) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.repo / "scripts" / "install.sh")], env=self.env, capture_output=True, text=True, timeout=120, check=False)

    def test_a_refused_preflight_aborts_before_any_copy_and_the_old_skills_keep_the_legacy_state(self):
        (self.legacy / "queue.json").write_text(json.dumps({"seq": 3, "entries": [{"id": "test-3"}]}), encoding="utf-8")
        busy = self.install()
        self.allow(["~/.local/state/agents-shared"])
        (self.legacy / "queue.json").write_text(json.dumps({"seq": 3, "entries": []}), encoding="utf-8")
        unset = self.install()
        for done, reason in ((busy, "holds 1 queue jobs"), (unset, f"add {self.release} to sandbox.filesystem.allowWrite")):
            with self.subTest(reason=reason):
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(reason, done.stderr)
                self.assertIn("skills: install refused before copying anything", done.stderr)
        self.assertFalse(self.record.exists() or self.shared.exists() or (self.repo / ".agents").exists())
        self.assertEqual([marker.read_text(encoding="utf-8") for marker in self.installed], ["old\n", "old\n"])
        self.assertTrue((self.legacy / "queue.json").is_file())

    def test_a_migrate_that_fails_in_any_other_way_aborts_before_the_copy(self):
        script = self.repo / "skills" / "kvb-org-organize" / "scripts" / "councilroot.py"
        script.write_text(script.read_text(encoding="utf-8").replace("report = migrate(args.legacy, root(), args.catch_up)", 'raise RuntimeError("boom")'), encoding="utf-8")
        (self.legacy / "rasci.json").write_text("{}\n", encoding="utf-8")
        done = self.install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("RuntimeError: boom", done.stderr)
        self.assertIn("skills: install refused before copying anything: the council root migration failed", done.stderr)
        self.assertEqual([marker.read_text(encoding="utf-8") for marker in self.installed], ["old\n", "old\n"])
        self.assertTrue((self.legacy / "rasci.json").is_file())

    def test_a_file_that_turns_unmovable_after_the_preflight_aborts_with_the_old_root_intact(self):
        (self.legacy / "rasci.json").write_text('{"work/x": {}}\n', encoding="utf-8")
        (self.legacy / "queue.json").write_text('{"seq": 9, "entries": []}\n', encoding="utf-8")
        self.env["STUB_LINK"] = json.dumps([str(self.legacy / "rasci.json"), str(self.base / "alias")])
        done = self.install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"unmoved {self.legacy / 'rasci.json'}: not a regular file with a single link", done.stdout)
        self.assertIn("skills: install refused before copying anything: the council root migration failed (exit 4)", done.stderr)
        self.assertEqual(sorted(path.name for path in self.legacy.iterdir()), ["queue.json", "rasci.json"])
        self.assertFalse((self.shared / "rasci.json").exists() or (self.shared / "queue.json").exists())
        self.assertEqual([marker.read_text(encoding="utf-8") for marker in self.installed], ["old\n", "old\n"])

    def test_a_partial_move_still_installs_the_new_skills_names_every_file_left_and_fails_at_the_end(self):
        script = self.repo / "skills" / "kvb-org-organize" / "scripts" / "councilroot.py"
        script.write_text(script.read_text(encoding="utf-8").replace(
            "outcome, line = settle(helper, legacy, source, target, catch_up)",
            'outcome, line = ("unmoved", f"unmoved {source}: raced") if source.name == "late.json" else settle(helper, legacy, source, target, catch_up)',
        ), encoding="utf-8")
        (self.legacy / "rasci.json").write_text("{}\n", encoding="utf-8")
        (self.legacy / "late.json").write_text("{}\n", encoding="utf-8")
        done = self.install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertGreaterEqual(done.stderr.count(f"unmoved {self.legacy / 'late.json'}: raced"), 2, done.stderr)
        self.assertTrue((self.shared / "rasci.json").is_file() and (self.legacy / "late.json").is_file())
        self.assertEqual([(marker.parent.parent / "kvb-new" / "SKILL.md").read_text(encoding="utf-8") for marker in self.installed], ["new\n"] * 2)

    def test_a_crash_after_a_partial_move_still_installs_the_new_skills_and_names_the_marker(self):
        script = self.repo / "skills" / "kvb-org-organize" / "scripts" / "councilroot.py"
        settle = "outcome, line = settle(helper, legacy, source, target, catch_up)"
        script.write_text(script.read_text(encoding="utf-8").replace(settle, f'if source.name == "zz.json":\n                raise RuntimeError("boom")\n            {settle}'), encoding="utf-8")
        (self.legacy / "rasci.json").write_text("{}\n", encoding="utf-8")
        (self.legacy / "zz.json").write_text("{}\n", encoding="utf-8")
        done = self.install()
        marker = self.durable / "migrate.started"
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("RuntimeError: boom", done.stderr)
        self.assertIn(f"skills: the council root migration stopped halfway (exit 1): {marker} exists", done.stderr)
        self.assertTrue((self.shared / "rasci.json").is_file() and marker.is_file() and (self.legacy / "zz.json").is_file())
        self.assertEqual([(old.parent.parent / "kvb-new" / "SKILL.md").read_text(encoding="utf-8") for old in self.installed], ["new\n"] * 2)

    def test_rows_and_register_changes_written_meanwhile_arrive_or_are_reported_never_lost(self):
        (self.legacy / "queue-history.jsonl").write_text('{"id": "early"}\n', encoding="utf-8")
        (self.legacy / "news.jsonl").write_text(json.dumps({"from": "A", "text": "before", "ts": 1.0}) + "\n", encoding="utf-8")
        (self.legacy / "rasci.json").write_text("{}\n", encoding="utf-8")
        window = '{"work/x": {"status": "window"}}\n'
        self.env["STUB_LATE"] = json.dumps({
            str(self.legacy / "queue-history.jsonl"): '{"id": "late"}\n',
            str(self.legacy / "news.jsonl"): json.dumps({"from": "B", "text": "posted in the window", "ts": 2.0}) + "\n",
            str(self.legacy / "rasci.json"): window,
        })
        done = self.install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(rows(self.shared / "queue-history.jsonl"), ["early", "late"])
        self.assertEqual([json.loads(line)["text"] for line in (self.shared / "news.jsonl").read_text(encoding="utf-8").splitlines()], ["before", "posted in the window"])
        kept = [path for path in self.shared.iterdir() if path.name.startswith("rasci.json.legacy-")]
        self.assertEqual([path.read_text(encoding="utf-8") for path in kept], [window])
        self.assertEqual((self.shared / "rasci.json").read_text(encoding="utf-8"), "{}\n")
        self.assertIn(f"kept {self.legacy / 'rasci.json'} beside {self.shared / 'rasci.json'} as {kept[0]}", done.stderr)
        self.assertFalse(self.legacy.exists())

    def test_the_skills_are_built_first_and_reach_the_target_only_after_the_legacy_state_moved(self):
        (self.legacy / "rasci.json").write_text("{}\n", encoding="utf-8")
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = self.record.read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls[0], "npx False", done.stderr)
        into_target = [call for call in calls if call.startswith("cp ") and call.split(" ", 2)[2].startswith(str(self.home))]
        self.assertEqual(into_target, [f"cp True {self.home / root / 'skills'}/" for root in (".agents", ".claude")], done.stderr)
        self.assertFalse(self.legacy.exists())
        self.assertEqual(
            [(marker.read_text(encoding="utf-8"), (marker.parent.parent / "kvb-new" / "SKILL.md").read_text(encoding="utf-8")) for marker in self.installed],
            [("old\n", "new\n")] * 2,
        )


if __name__ == "__main__":
    unittest.main()
