from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SWEEP_PY = REPO_ROOT / "skills" / "kvb-git-gc" / "scripts" / "sweep.py"
DAY = 86400
TTL_DAYS = 7
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def loaded(path: Path):
    spec = importlib.util.spec_from_file_location(f"kvb_test_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SWEEP = loaded(SWEEP_PY)


class SweepCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.now = time.time()
        self.root = self.base / "root"
        self.root.mkdir()
        self.origin = self.base / "origin.git"
        work = self.base / "work"
        work.mkdir()
        self.git(work, "init", "-q", "-b", "main")
        (work / "app.py").write_text("print(1)\n", encoding="utf-8")
        self.git(work, "add", "app.py")
        self.commit(work, "base", self.now - 30 * DAY)
        self.git(self.base, "clone", "-q", "--bare", str(work), str(self.origin))
        self.config = self.write_config({"ttl_days": TTL_DAYS, "roots": [str(self.root)], "lines": ["main"]})

    def git(self, cwd: Path, *args: str, when: float | None = None) -> str:
        dated = {} if when is None else {"GIT_AUTHOR_DATE": f"@{int(when)} +0000", "GIT_COMMITTER_DATE": f"@{int(when)} +0000"}
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **GIT_ENV, **dated}, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, cwd: Path, message: str, when: float) -> None:
        self.git(cwd, "commit", "-q", "--allow-empty", "-m", message, when=when)

    def clone(self, name: str) -> Path:
        path = self.root / name
        self.git(self.base, "clone", "-q", "--shared", str(self.origin), str(path))
        return path

    def write_config(self, data: dict) -> Path:
        path = self.base / f"gc-{len(list(self.base.glob('gc-*.json')))}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def scan(self):
        return SWEEP.scan(SWEEP.config_of(self.config), self.now)


class TestFilters(SweepCase):
    def test_a_clean_clone_whose_head_is_in_a_line_and_older_than_the_ttl_is_listed(self):
        merged = self.clone("merged")
        found, kept = self.scan()
        self.assertEqual([(clone.path, clone.line) for clone in found], [(merged, "main")])
        self.assertEqual(kept, {})
        self.assertGreater(found[0].size, 0)

    def test_each_unfit_clone_is_kept_for_its_own_reason(self):
        merged = self.clone("merged")
        untracked = self.clone("untracked")
        (untracked / "draft.md").write_text("only copy\n", encoding="utf-8")
        modified = self.clone("modified")
        (modified / "app.py").write_text("print(2)\n", encoding="utf-8")
        unmerged = self.clone("unmerged")
        self.git(unmerged, "switch", "-q", "-c", "topic")
        self.commit(unmerged, "topic work", self.now - 30 * DAY)
        young = self.clone("young")
        self.commit(young, "fresh", self.now - DAY)
        self.git(young, "push", "-q", "origin", "HEAD:main")
        referenced = self.clone("referenced")
        (self.root / "nested").mkdir()
        self.git(self.base, "clone", "-q", "--shared", "--no-checkout", str(referenced), str(self.root / "nested" / "holder"))
        found, kept = self.scan()
        expected = {
            untracked: "it holds changed or untracked files",
            modified: "it holds changed or untracked files",
            unmerged: "no line contains its HEAD",
            young: f"its last commit is younger than {TTL_DAYS} days",
            referenced: "an alternates file points into it",
        }
        for path, reason in expected.items():
            with self.subTest(clone=path.name):
                self.assertEqual(kept.get(path), reason)
        self.assertEqual([clone.path for clone in found], [merged])


class TestConfiguration(SweepCase):
    def test_a_configuration_without_ttl_or_roots_or_lines_is_refused_before_any_scan(self):
        self.clone("merged")
        complete = {"ttl_days": TTL_DAYS, "roots": [str(self.root)], "lines": ["main"]}
        for key in complete:
            with self.subTest(missing=key):
                path = self.write_config({name: value for name, value in complete.items() if name != key})
                with self.assertRaisesRegex(SWEEP.Usage, key):
                    SWEEP.config_of(path)
                done = subprocess.run([sys.executable, str(SWEEP_PY), "scan", "--config", str(path)], capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, SWEEP.USAGE, done.stderr)
                self.assertEqual(done.stdout, "")


class TestCard(SweepCase):
    def run_sweep(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, **GIT_ENV, "HOME": str(self.base), "AGENTS_COUNCIL_ROOT": str(self.base / "council")}
        return subprocess.run([sys.executable, str(SWEEP_PY), *args, "--config", str(self.config)], capture_output=True, text=True, env=env, check=False)

    def rows(self) -> dict:
        register = self.base / "council" / "rasci.json"
        tasks = json.loads(register.read_text(encoding="utf-8")) if register.exists() else {}
        return {task: row for task, row in tasks.items() if task.startswith("operator/")}

    def test_a_sweep_with_candidates_adds_one_card_listing_each_and_deletes_nothing_before_the_pick(self):
        stale = [self.clone("first"), self.clone("second")]
        dirty = self.clone("dirty")
        (dirty / "draft.md").write_text("only copy\n", encoding="utf-8")
        found, _ = self.scan()
        done = self.run_sweep("card", "--session", "s-gc")
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        row = next(iter(rows.values()))
        self.assertEqual(row["check"], "decision")
        for clone in found:
            with self.subTest(clone=clone.path.name):
                self.assertIn(f"{clone.path} ({clone.size / SWEEP.MIB:.1f} MiB, in main, last commit {clone.last})", row["description"])
        self.assertNotIn(str(dirty), row["description"])
        self.assertTrue(all(path.exists() for path in [*stale, dirty]))
        picked = subprocess.run(shlex.split(row["title"]), capture_output=True, text=True, env={**os.environ, **GIT_ENV}, check=False)
        self.assertEqual(picked.returncode, 0, picked.stderr)
        self.assertEqual([path.exists() for path in stale], [False, False])
        self.assertTrue(dirty.exists())

    def test_a_sweep_without_candidates_adds_no_card(self):
        dirty = self.clone("dirty")
        (dirty / "draft.md").write_text("only copy\n", encoding="utf-8")
        done = self.run_sweep("card", "--session", "s-gc")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.rows(), {})

    def test_a_delete_of_a_clone_the_fresh_scan_no_longer_lists_removes_none(self):
        listed, changed = self.clone("listed"), self.clone("changed")
        (changed / "draft.md").write_text("written after the card\n", encoding="utf-8")
        done = self.run_sweep("delete", str(listed), str(changed))
        self.assertEqual(done.returncode, SWEEP.REFUSED, done.stderr)
        self.assertTrue(listed.exists() and changed.exists())


if __name__ == "__main__":
    unittest.main()
