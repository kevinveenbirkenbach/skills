from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from stubs import stub

SKILLS = Path(__file__).resolve().parents[1] / "skills"
LOOK = SKILLS / "kvb-org-matrix" / "scripts" / "look.py"
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
FIRST = [
    "new\ttask\twork/a\trunning, Ada", "new\toffice\twork/b\tlive, Bob", "new\ttask\twork/b\tclaimed, Bob", "new\tjob\t7\twaiting, work/a",
    "new\trun\trun-o_r-7\twatched, 1 failures", "new\tfile\tb.txt\t??",
]


class LookCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root, self.repo, self.session = self.home / "council", self.home / "repo", "me"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.repo.mkdir()
        self.keep("rasci.json", {"work/a": self.task("running"), "work/old": self.task("done")})
        self.keep("work/b/claim.json", {"session": "bob", "runtime": "other", "beat": time.time(), "name": "Bob", "since": "2026-12-30T10:00:00+00:00", "work": "the lamp"})
        self.keep("queue.json", {"entries": [{"id": 7, "status": "waiting", "task": "work/a"}]})
        self.keep("track/run-o_r-7.json", {"id": "run-o_r-7", "terminal": False, "clusters": {"0" * 12: {}}})
        self.keep("track/acks.json", {})
        self.git("init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        self.git("add", ".")
        self.commit()
        (self.repo / "b.txt").write_text("b\n", encoding="utf-8")

    def task(self, status: str) -> dict:
        return {"title": "t", "status": status, "worker": "Ada", "roles": {"Ada": "RA"}}

    def keep(self, name: str, data: dict) -> None:
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        file.write_text(json.dumps(data), encoding="utf-8")

    def git(self, *argv: str) -> str:
        return subprocess.run(["git", *argv], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self) -> None:
        self.git("-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qam", "x")

    def look(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(LOOK), "--repo", str(self.repo), "--session", self.session, *argv], env=self.env, capture_output=True, text=True, check=False)

    def lines(self, *argv: str) -> list[str]:
        done = self.look(*argv)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()


class TestLook(LookCase):
    def test_two_looks_at_one_state_then_one_after_each_change(self):
        first = self.lines()
        self.assertEqual(sorted(line for line in first if "\tbranch\t" not in line), sorted(FIRST))
        self.assertEqual([line.rsplit(" ", 1)[0] for line in first if "\tbranch\t" in line], ["new\tbranch\tHEAD\tmain"])
        self.assertRegex("\n".join(self.lines()), r"\Ano change since \d{4}-\d\d-\d\d \d\d:\d\d:\d\d\Z")
        changes = {
            "changed\ttask\twork/a\trunning, Ada -> done, Ada": lambda: self.keep("rasci.json", {"work/a": self.task("done"), "work/old": self.task("done")}),
            "changed\tjob\t7\twaiting, work/a -> active, work/a": lambda: self.keep("queue.json", {"entries": [{"id": 7, "status": "active", "task": "work/a"}]}),
            "gone\tjob\t7\tactive, work/a": lambda: self.keep("queue.json", {"entries": []}),
            "changed\trun\trun-o_r-7\twatched, 1 failures -> ended, 0 failures": lambda: self.keep("track/run-o_r-7.json", {"id": "run-o_r-7", "terminal": True, "clusters": {}}),
            "changed\tfile\tb.txt\t??, again": lambda: (self.repo / "b.txt").write_text("b two\n", encoding="utf-8"),
            "new\tfile\ta.txt\t.M": lambda: (self.repo / "a.txt").write_text("a two\n", encoding="utf-8"),
        }
        for line, change in changes.items():
            with self.subTest(line=line):
                change()
                self.assertEqual(self.lines(), [line])
                self.assertEqual(len(self.lines()), 1)
        self.commit()
        self.assertEqual([line.split("\t")[:3] for line in self.lines()], [["changed", "branch", "HEAD"], ["gone", "file", "a.txt"]])

    def test_a_radio_word_is_said_once_and_framed_as_foreign(self):
        self.lines()
        subprocess.run([sys.executable, str(RADIO), "post", "the lamp is on", "--session", "bob"], env=self.env, capture_output=True, check=True)
        said = self.lines()
        self.assertEqual(len([line for line in said if "the lamp is on" in line]), 1)
        self.assertGreater(len(said), 2)
        self.assertEqual(len(self.lines()), 1)

    def test_each_session_and_repository_has_its_own_last_look(self):
        first = self.lines()
        self.session = "other"
        self.assertEqual(self.lines(), first)
        self.session = "me"
        other = self.home / "second"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(other)], env=self.env, check=True)
        self.repo = other
        self.assertGreater(len(self.lines()), 1)

    def test_a_source_nobody_can_read_is_named_keeps_its_state_and_hides_no_other(self):
        self.lines()
        held = (self.root / "queue.json").read_text(encoding="utf-8")
        for broken in ("{no", "[]", '{"entries": [{}]}'):
            with self.subTest(broken=broken):
                (self.root / "queue.json").write_text(broken, encoding="utf-8")
                done = self.look()
                self.assertEqual((done.returncode, len(done.stdout.splitlines())), (3, 1))
                self.assertIn("not read, job: ", done.stderr)
        (self.root / "rasci.json").write_text("{no", encoding="utf-8")
        self.assertIn("not read, task: ", self.look().stderr)
        self.keep("rasci.json", {"work/a": self.task("blocked"), "work/old": self.task("done")})
        (self.root / "queue.json").write_text(held, encoding="utf-8")
        self.assertEqual(self.lines(), ["changed\ttask\twork/a\trunning, Ada -> blocked, Ada"])

    def test_a_look_runs_no_program_the_repository_names_in_its_settings(self):
        ran = self.home / "ran"
        program = self.home / "monitor"
        stub("touch-first.sh", program)
        self.env["TOUCHED"] = str(ran)
        self.git("config", "core.fsmonitor", str(program))
        self.git("status")
        self.assertTrue(ran.exists())
        ran.unlink()
        self.lines()
        self.assertFalse(ran.exists())

    def test_a_filter_of_the_repository_or_of_one_inside_it_never_runs(self):
        ran, program, inner = self.home / "ran", self.home / "filter", self.repo / "inner"
        stub("touch-first.sh", program)
        self.env["TOUCHED"] = str(ran)
        subprocess.run(["git", "clone", "-q", str(self.repo), str(inner)], env=self.env, check=True)
        self.git("add", "inner")
        self.commit()
        outer = self.repo
        for repo, code in ((inner, 0), (outer, 3)):
            with self.subTest(repo=repo.name):
                self.repo = repo
                self.git("config", "filter.x.clean", str(program))
                (repo / ".git" / "info" / "attributes").write_text("* filter=x\n", encoding="utf-8")
                (repo / "a.txt").write_text("b\n", encoding="utf-8")
                self.git("status")
                self.assertTrue(ran.exists())
                ran.unlink()
                self.repo = outer
                done = self.look()
                self.assertEqual((done.returncode, ran.exists(), "filter.x.clean" in done.stderr), (code, False, bool(code)))

    def test_a_folder_that_points_to_another_repository_runs_no_filter_of_it(self):
        ran, program, far = self.home / "ran", self.home / "filter", self.repo
        stub("touch-first.sh", program)
        self.env["TOUCHED"] = str(ran)
        self.git("config", "filter.x.clean", str(program))
        (far / ".git" / "info" / "attributes").write_text("* filter=x\n", encoding="utf-8")
        (far / "a.txt").write_text("b\n", encoding="utf-8")
        self.git("status")
        self.assertTrue(ran.exists())
        ran.unlink()
        for name in ("mid\x1bdle", "near"):
            self.repo = self.home / name
            self.repo.mkdir()
            self.git("init", "-q", "-b", "main")
            self.git("config", "core.worktree", str(far))
            far = self.repo
        done = self.look()
        self.assertEqual((done.returncode, ran.exists(), "core.worktree" in done.stderr, "\x1b" in done.stderr), (2, False, True, False))

    def test_a_missing_object_is_never_fetched_by_a_program_of_the_repository(self):
        ran, program = self.home / "ran", self.home / "ssh"
        stub("touch-first.sh", program)
        self.env["TOUCHED"] = str(ran)
        for name, value in {"remote.far.url": "ssh://example.org/x", "remote.far.promisor": "true", "core.sshCommand": str(program)}.items():
            self.git("config", name, value)
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        (self.repo / ".git" / "objects" / tree[:2] / tree[2:]).unlink()
        subprocess.run(["git", "status"], cwd=self.repo, env=self.env, capture_output=True, check=False)
        self.assertTrue(ran.exists())
        ran.unlink()
        done = self.look()
        self.assertEqual((done.returncode, ran.exists()), (3, False))
        self.assertIn("not read, file: ", done.stderr)

    def test_an_extension_of_git_lfs_in_the_repository_makes_the_files_unread(self):
        self.git("config", "lfs.extension.x.clean", "false")
        done = self.look()
        self.assertEqual((done.returncode, "lfs.extension.x.clean" in done.stderr), (3, True))

    def test_no_foreign_name_forges_a_line_and_a_long_list_is_cut(self):
        self.lines()
        self.keep("queue.json", {"entries": [{"id": 7, "status": "waiting", "task": "x\nno change since\x1b[2J\u202e"}]})
        said = self.lines()
        self.assertEqual((len(said), said[0].isprintable() or "\t" in said[0], "\x1b" in said[0]), (1, True, False))
        for number in range(70):
            (self.repo / f"n{number}").touch()
        said = self.lines()
        self.assertEqual((len(said), said[-1]), (61, "and 10 more; --all prints every item"))
        self.assertGreater(len(self.lines("--all")), 70)

    def test_it_writes_nothing_but_its_own_last_look_and_forgets_an_old_one(self):
        def written() -> dict[str, bytes]:
            return {str(path.relative_to(self.home)): path.read_bytes() for path in self.home.rglob("*") if path.is_file() and "looks" not in path.parts}

        asked = stub("touch-ran.sh", self.home / "bin" / "gh")
        self.env["PATH"] = f"{asked.parent}{os.pathsep}{self.env['PATH']}"
        os.utime(self.repo / "a.txt", (0, time.time() - 60))
        before = written()
        self.lines()
        old, = (self.root / "looks").glob("*.json")
        self.assertEqual((written(), old.stat().st_mode & 0o777), (before, 0o600))
        os.utime(old, (0, time.time() - 15 * 86400))
        self.session = "other"
        self.lines()
        self.assertFalse(old.exists())

    def test_outside_of_a_repository_it_is_a_usage_error(self):
        self.repo = self.home / "none"
        self.repo.mkdir()
        self.assertEqual(self.look().returncode, 2)


if __name__ == "__main__":
    unittest.main()
