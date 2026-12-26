"""Exercise history.py of kvb-check-history: which earlier commits a staged change meets on the same lines."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import change, git

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-history" / "scripts" / "history.py"
WAIT = "    time.sleep(RETRY_SECONDS)\n"
PLAIN = "def fetch():\n    return answer_of_the_server()\n"
FIXED = f"def fetch():\n{WAIT}    return answer_of_the_server()\n"


class TestHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        change(self.repo, {"net.py": PLAIN}, "feat: fetch")

    def call(self, repo: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(repo), *args], capture_output=True, text=True, check=False)

    def leads(self, files: dict[str, str]) -> list[tuple]:
        for name, text in files.items():
            (self.repo / name).write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        done = self.call(self.repo, "--json")
        found = json.loads(done.stdout)
        self.assertEqual(done.returncode, 3 if found else 0, done.stderr)
        return [(lead["kind"], lead["path"], lead["line"], lead["lines"], lead["subject"]) for lead in found]

    def test_deleting_the_line_of_a_fix_names_that_fix_and_its_line(self):
        change(self.repo, {"net.py": FIXED}, "fix(net): wait before the next try")
        self.assertEqual(self.leads({"net.py": PLAIN}), [("undoes", "net.py", 2, 1, "fix(net): wait before the next try")])

    def test_the_same_deletion_is_no_lead_when_a_feature_wrote_the_line(self):
        change(self.repo, {"net.py": FIXED}, "feat(net): wait before the next try")
        self.assertEqual(self.leads({"net.py": PLAIN}), [])

    def test_a_change_beside_the_fix_is_no_lead(self):
        change(self.repo, {"net.py": FIXED}, "fix(net): wait before the next try")
        self.assertEqual(self.leads({"net.py": f"{FIXED}\n\ndef other_function():\n    pass\n"}), [])

    def test_adding_a_removed_line_again_names_the_commit_that_removed_it(self):
        change(self.repo, {"net.py": FIXED}, "feat: wait")
        change(self.repo, {"net.py": PLAIN}, "refactor: no waiting")
        self.assertEqual(self.leads({"net.py": FIXED}), [("restores", "net.py", None, 1, "refactor: no waiting")])

    def test_adding_a_deleted_file_again_names_the_deletion(self):
        change(self.repo, {"old.py": FIXED}, "feat: old")
        git(self.repo, "rm", "-q", "old.py")
        git(self.repo, "commit", "-q", "-m", "chore: drop old")
        self.assertEqual(self.leads({"old.py": FIXED}), [("restores", "old.py", None, 2, "chore: drop old")])

    def test_a_short_line_that_returns_is_no_lead(self):
        change(self.repo, {"net.py": f"{PLAIN}pass\n"}, "feat: pass")
        change(self.repo, {"net.py": PLAIN}, "refactor: no pass")
        self.assertEqual(self.leads({"net.py": f"{PLAIN}pass\n"}), [])

    def test_a_fix_is_found_through_a_rename(self):
        body = "".join(f"value_number_{number} = {number}\n" for number in range(20))
        change(self.repo, {"net.py": body}, "feat: values")
        change(self.repo, {"net.py": f"{body}{WAIT}"}, "fix: wait")
        git(self.repo, "mv", "net.py", "web.py")
        self.assertEqual(self.leads({"web.py": body}), [("undoes", "net.py", 21, 1, "fix: wait")])

    def test_nothing_staged_and_a_shallow_clone_are_refused_and_never_read_as_clean(self):
        change(self.repo, {"net.py": FIXED}, "fix: wait")
        shallow = self.root / "shallow"
        git(self.root, "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow))
        for repo in (self.repo, shallow, self.root):
            with self.subTest(repo=repo.name):
                done = self.call(repo)
                self.assertEqual((done.returncode, done.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
