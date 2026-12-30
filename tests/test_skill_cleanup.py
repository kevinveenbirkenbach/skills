"""Exercise legacy.py: renames chained through history, deletions, project and unknown skills."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _git_witness import signed, witness

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-skill-cleanup" / "scripts" / "legacy.py"
LIMITED = REPO_ROOT / "tests" / "fixtures" / "stubs" / "skills" / "git-limited.sh"
REWORDED = """---
name: {name}
description: probe
---

The probe keeps this first line as it is.
{name}: the first renamed line.
{name}: the second renamed line.
{name}: the third renamed line.
It keeps this closing line as it is too.
"""


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestLegacy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(base),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        }
        self.repo = base / "skills-repo"
        self._skill(self.repo / "skills" / "old")
        (self.repo / "skills-lock.json").write_text(
            json.dumps({"skills": {"caveman": {}}}), encoding="utf-8"
        )
        self._git(self.repo, "init", "-q", "-b", "main")
        self._commit(self.repo, "add old")
        self._git(self.repo, "mv", "skills/old", "skills/mid")
        self._commit(self.repo, "rename old to mid")
        self._git(self.repo, "mv", "skills/mid", "skills/kvb-x-new")
        self._commit(self.repo, "rename mid to kvb-x-new")
        self._skill(self.repo / "skills" / "gone")
        self._commit(self.repo, "add gone")
        self._git(self.repo, "rm", "-q", "-r", "skills/gone")
        self._commit(self.repo, "remove gone")

        self.home = base / "home" / ".claude" / "skills"
        for name in ("old", "mid", "gone", "kvb-x-new", "caveman", "mine"):
            self._skill(self.home / name)
        (self.home / "notaskill").mkdir()

        self.project = base / "project"
        self._skill(self.project / "skills" / "p-own")
        self._git(self.project, "init", "-q", "-b", "main")
        self._commit(self.project, "own skill")
        self.installed = self.project / ".claude" / "skills"
        for name in ("p-own", "old"):
            self._skill(self.installed / name)

    def _skill(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text(
            f"---\nname: {path.name}\ndescription: probe\n---\n\nBody of the probe skill.\n",
            encoding="utf-8",
        )

    def _git(self, cwd: Path, *args: str) -> None:
        subprocess.run(["git", *args], check=True, capture_output=True, env=self.env, cwd=cwd)

    def _commit(self, cwd: Path, message: str) -> None:
        self._git(cwd, "add", "-A")
        self._git(cwd, "commit", "-q", "-m", message)

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            check=False,
            capture_output=True,
            text=True,
            env=self.env,
        )

    def test_every_installed_skill_gets_its_verdict(self):
        result = self._run(
            "--skills-repo", str(self.repo),
            "--root", str(self.home),
            "--root", str(self.installed),
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        home, project = str(self.home), str(self.installed)
        rows = sorted(
            (str(Path(row["path"]).parent), Path(row["path"]).name, row["verdict"], row["successor"])
            for row in json.loads(result.stdout)
        )
        self.assertEqual(
            rows,
            sorted(
                [
                    (home, "caveman", "current", None),
                    (home, "gone", "removed", None),
                    (home, "kvb-x-new", "current", None),
                    (home, "mid", "legacy", "kvb-x-new"),
                    (home, "mine", "unknown", None),
                    (home, "old", "legacy", "kvb-x-new"),
                    (project, "old", "legacy", "kvb-x-new"),
                    (project, "p-own", "project", None),
                ]
            ),
        )

    def test_no_program_the_repository_names_is_started(self):
        signed(self.repo, self.env)
        seen = witness(self.repo, Path(self.tmp.name))
        result = self._run("--skills-repo", str(self.repo), "--root", str(self.home), "--root", str(self.installed), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("kvb-x-new", {row["successor"] for row in json.loads(result.stdout)})
        self.assertFalse(seen.exists())
        subprocess.run(["git", "log", "-1", "--format=%s"], cwd=self.repo, env=self.env, capture_output=True, check=True)
        self.assertTrue(seen.exists(), "the probe must start under a bare git")

    def test_a_rename_that_rewrites_its_name_throughout_keeps_its_successor(self):
        (self.repo / "skills" / "night-old").mkdir()
        (self.repo / "skills" / "night-old" / "SKILL.md").write_text(REWORDED.format(name="night-old"), encoding="utf-8")
        self._commit(self.repo, "add night-old")
        self._git(self.repo, "mv", "skills/night-old", "skills/kvb-x-night")
        (self.repo / "skills" / "kvb-x-night" / "SKILL.md").write_text(REWORDED.format(name="kvb-x-night"), encoding="utf-8")
        self._commit(self.repo, "rename night-old to kvb-x-night")
        default = subprocess.run(
            ["git", "diff", "-M", "--diff-filter=R", "--name-only", "HEAD~1", "HEAD"],
            cwd=self.repo, env=self.env, capture_output=True, text=True, check=True,
        )
        self.assertEqual(default.stdout.strip(), "", "the probe must stay below git's default rename similarity")
        self._skill(self.home / "night-old")
        result = self._run("--skills-repo", str(self.repo), "--root", str(self.home), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = {Path(row["path"]).name: (row["verdict"], row["successor"]) for row in json.loads(result.stdout)}
        self.assertEqual(rows["night-old"], ("legacy", "kvb-x-night"))

    def _deleted(self, *names: str) -> subprocess.CompletedProcess:
        return self._run("--skills-repo", str(self.repo), "--root", str(self.home), *[part for name in names for part in ("--delete", str(self.home / name))])

    def test_a_confirmed_old_name_leaves_the_home_folder_and_the_others_stay(self):
        result = self._deleted("old", "gone", "old")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.splitlines(), [f"deleted {self.home / 'old'}", f"deleted {self.home / 'gone'}"])
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), ["caveman", "kvb-x-new", "mid", "mine", "notaskill"])

    def test_a_skill_somebody_else_put_under_an_old_name_stays(self):
        (self.home / "old" / "SKILL.md").write_text("---\nname: old\ndescription: mine\n---\n\nWritten by somebody else.\n", encoding="utf-8")
        result = self._deleted("old", "gone")
        self.assertEqual((result.returncode, result.stdout), (1, f"deleted {self.home / 'gone'}\n"))
        self.assertIn(f"kept {self.home / 'old'}: its SKILL.md is none that", result.stderr)
        self.assertTrue((self.home / "old" / "SKILL.md").is_file())

    def test_an_old_skill_with_a_file_of_somebody_else_stays_and_the_file_is_named(self):
        cache = self.home / "gone" / "scripts" / "__pycache__"
        cache.mkdir(parents=True)
        (cache / "probe.pyc").write_bytes(b"cache")
        (self.home / "old" / "notes").mkdir()
        (self.home / "old" / "notes" / "mine.md").write_text("my own notes\n", encoding="utf-8")
        result = self._deleted("old", "gone")
        self.assertEqual((result.returncode, result.stdout), (1, f"deleted {self.home / 'gone'}\n"))
        self.assertIn("never held under this name: notes/mine.md;", result.stderr)
        self.assertTrue((self.home / "old" / "notes" / "mine.md").is_file())

    def test_every_entry_nobody_ever_shipped_is_named(self):
        old = self.home / "old"
        (old / "scripts" / "__pycache__").mkdir(parents=True)
        (old / "scripts" / "__pycache__" / "probe.cpython-312.pyc").write_bytes(b"cache")
        (old / "scripts" / "__pycache__" / "todo.txt").write_text("mine\n", encoding="utf-8")
        (old / "scripts" / "empty").mkdir()
        (old / "nowhere").symlink_to("gone.md")
        (old / "elsewhere").symlink_to(self.home / "mine")
        os.mkfifo(old / "pipe")
        result = self._deleted("old")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("never held under this name: elsewhere, nowhere, pipe, scripts/__pycache__/todo.txt, scripts/empty/;", result.stderr)
        self.assertTrue((old / "SKILL.md").is_file())

    def test_a_link_the_repository_shipped_itself_goes_with_its_skill(self):
        shipped = self.repo / "skills" / "linked"
        self._skill(shipped)
        (shipped / "LICENSE").symlink_to("../../nowhere")
        self._commit(self.repo, "a skill with a link")
        shutil.copytree(shipped, self.home / "linked", symlinks=True)
        shutil.rmtree(shipped)
        self._commit(self.repo, "without it")
        result = self._deleted("linked")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertFalse((self.home / "linked").exists())

    @unittest.skipIf(os.geteuid() == 0, "root reads and empties every folder")
    def test_what_nobody_may_read_or_empty_keeps_the_skill_whole_and_is_named(self):
        old = self.home / "old"
        (old / "notes").mkdir()
        (old / "notes" / "mine.md").write_text("mine\n", encoding="utf-8")
        for path, mode, why in ((old / "notes", 0o000, "notes cannot be read"), (old / "notes", 0o500, "notes cannot be read or emptied"), (old / "notes" / "mine.md", 0o000, "notes/mine.md cannot be read"), (self.home, 0o500, f"nothing in {self.home} may be deleted")):
            with self.subTest(path=path.name, mode=oct(mode)):
                before = path.stat().st_mode
                path.chmod(mode)
                try:
                    result = self._deleted("old")
                finally:
                    path.chmod(before)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn(f"kept {old}: {why}", result.stderr)
                self.assertNotIn("SKILL.md", result.stderr)
                self.assertTrue((old / "SKILL.md").is_file())

    def test_a_git_that_fails_or_does_not_know_its_object_format_keeps_the_skill_and_is_named(self):
        limited = Path(self.tmp.name) / "limited"
        limited.mkdir()
        shutil.copy(LIMITED, limited / "git")
        self.env |= {"REAL_GIT": shutil.which("git"), "PATH": f"{limited}:{self.env['PATH']}"}
        for lacks, why in (("format", "git does not name its object format"), ("log", "git log failed")):
            with self.subTest(lacks=lacks):
                self.env["LACKS"] = lacks
                result = self._deleted("old")
                self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
                self.assertRegex(result.stderr, rf"(?m)^\S+: kept {self.home / 'old'}: .*{why};")
                self.assertTrue((self.home / "old" / "SKILL.md").is_file())

    def test_a_very_long_list_of_files_is_judged_like_a_short_one(self):
        notes = self.home / "old" / "notes"
        notes.mkdir()
        for number in range(9000):
            (notes / f"{number:05}-{'x' * 240}.md").write_text("mine\n", encoding="utf-8")
        result = self._deleted("old")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("never held under this name: notes/00000-", result.stderr)

    def test_only_a_listed_old_skill_can_be_deleted(self):
        for name, why in (("caveman", "the scan lists it as current"), ("mine", "the scan lists it as unknown"), ("../skills/old", "does not list it"), ("notaskill", "does not list it")):
            with self.subTest(name):
                result = self._deleted(name)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn(why, result.stderr)
        self.assertEqual(len(list(self.home.iterdir())), 7)

    def test_a_link_and_the_old_folder_it_leads_to_both_go_in_either_order(self):
        for order in ((0, 1), (1, 0)):
            with self.subTest(order=order):
                target, link = self.home / "old", self.home.parent / "mirror" / "old"
                shutil.rmtree(target)
                self._skill(target)
                link.parent.mkdir(exist_ok=True)
                link.symlink_to(target)
                pair = [str((target, link)[place]) for place in order]
                result = self._run("--skills-repo", str(self.repo), "--root", str(self.home), "--root", str(link.parent), "--delete", pair[0], "--delete", pair[1])
                self.assertEqual((result.returncode, result.stderr, result.stdout.splitlines()), (0, "", [f"deleted {path}" for path in pair]))
                self.assertFalse(link.is_symlink() or target.exists())
                target.mkdir()

    def test_a_link_goes_without_its_target(self):
        target = self.home.parent / "kept" / "old"
        self._skill(target)
        shutil.rmtree(self.home / "old")
        (self.home / "old").symlink_to(target)
        self.assertEqual(self._deleted("old").returncode, 0)
        self.assertFalse((self.home / "old").is_symlink())
        self.assertTrue((target / "SKILL.md").is_file())

    def test_invalid_input_exits_2(self):
        missing = self._run("--skills-repo", str(self.repo), "--root", str(self.home / "nope"))
        self.assertEqual(missing.returncode, 2)
        no_repo = self._run("--skills-repo", str(self.home), "--root", str(self.home))
        self.assertEqual(no_repo.returncode, 2)


if __name__ == "__main__":
    unittest.main()
