"""The laptop takes an answer only from a run whose code only the operator could have changed."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest.mock
from pathlib import Path

from review_support import git, script

ROOT = Path(__file__).resolve().parent.parent
review_answer = script("review_answer")
review_pins = review_answer.review_pins

FILES = (*review_answer.TRUSTED[:-1], f"{review_answer.SCRIPTS}/security.py")
RUN = {"id": 7, "event": "push", "path": review_answer.WORKFLOW, "conclusion": "success", "repository": {"full_name": review_answer.HOME}, "head_repository": {"full_name": review_answer.HOME}}
TAKER = """import json, pathlib, sys
given = dict(zip(sys.argv[2::2], sys.argv[3::2]))
given["--certificate"] = pathlib.Path(given["--certificate"]).read_text()
given["--answer"] = pathlib.Path(given["--answer"]).read_text()
pathlib.Path(__file__).with_name("given.json").write_text(json.dumps([sys.argv[1], given]))
print("taken: 3 files")
"""
GH = """#!/bin/sh
[ "$FAKE_GH" = 0 ] || exit 1
for word; do folder=$word; done
[ -z "$FAKE_FILE" ] || echo locked > "$folder/$FAKE_FILE"
"""


class TestReviewAnswer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "feature/a")
        git(self.repo, "remote", "add", "origin", f"git@github.com:{review_answer.HOME}.git")
        for path in (*FILES, "app.py"):
            self.write(path, path)
        self.commit()
        git(self.repo, "update-ref", "refs/remotes/origin/release/v1", "HEAD")
        self.write("app.py", "changed")
        self.commit()
        taker = self.base / "answer.py"
        taker.write_text(TAKER, encoding="utf-8")
        self.runs = [{**RUN, "head_sha": self.head()}]
        gh = self.base / "bin/gh"
        gh.parent.mkdir()
        gh.write_text(GH, encoding="utf-8")
        gh.chmod(0o755)
        path = f"{gh.parent}{os.pathsep}{os.environ['PATH']}"
        for patch in (unittest.mock.patch.object(review_answer, "TAKER", taker), unittest.mock.patch.dict(os.environ, {"PATH": path, "FAKE_GH": "0", "FAKE_FILE": review_answer.ANSWER})):
            patch.start()
            self.addCleanup(patch.stop)
        asked = unittest.mock.patch.object(review_pins, "asked", side_effect=lambda route: {"workflow_runs": self.runs})
        self.asked = asked.start()
        self.addCleanup(asked.stop)

    def write(self, path: str, text: str) -> None:
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text, encoding="utf-8")

    def commit(self) -> None:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "x")

    def head(self) -> str:
        return git(self.repo, "rev-parse", "HEAD").strip()

    def take(self) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = review_answer.main(["--repo", str(self.repo), "--key", str(self.base / "key.pem")])
        return code, said.getvalue().strip()

    def test_an_answer_of_the_pushed_commit_is_taken(self):
        self.assertEqual(self.take(), (0, "taken: 3 files"))
        self.assertIn(self.head(), self.asked.call_args.args[0])
        word, given = json.loads((self.base / "given.json").read_text(encoding="utf-8"))
        tip = git(self.repo, "rev-parse", "refs/remotes/origin/release/v1").strip()
        self.assertEqual((word, given), ("take", {"--repo": str(self.repo), "--base": tip, "--head": self.head(), "--answer": "locked\n", "--certificate": review_answer.CERTIFICATE, "--key": str(self.base / "key.pem")}))

    def test_no_request_names_the_key_or_holds_it(self):
        (self.base / "key.pem").write_text("the key of the laptop\n", encoding="utf-8")
        gh = self.base / "bin/gh"
        gh.write_text(GH.replace("#!/bin/sh\n", f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> '{self.base}/words'\nenv >> '{self.base}/words'\ncat >> '{self.base}/words'\n"), encoding="utf-8")
        self.assertEqual(self.take(), (0, "taken: 3 files"))
        sent = (self.base / "words").read_text(encoding="utf-8") + repr(self.asked.call_args_list)
        self.assertIn(review_answer.ARTIFACT, sent)
        self.assertEqual([word for word in ("key.pem", "the key of the laptop") if word in sent], [])

    def test_no_file_of_the_repository_holds_a_private_key(self):
        found = subprocess.run(["git", "grep", "-lE", "^-----BEGIN [A-Z ]*PRIVATE KEY-----$"], cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual((found.returncode, found.stdout), (1, ""), found.stderr)

    def test_an_artifact_that_is_gone_or_holds_something_else_is_no_answer(self):
        for changed in ({"FAKE_GH": "1"}, {"FAKE_FILE": ""}, {"FAKE_FILE": "other.cms"}):
            with self.subTest(changed=changed), unittest.mock.patch.dict(os.environ, changed):
                self.assertEqual(self.take(), (1, "no answer: run 7 gives no artifact script-review"))

    def test_a_run_of_anything_else_counts_for_nothing(self):
        fork = {"full_name": "someone/skills"}
        for name, value in (("event", "pull_request"), ("path", ".github/workflows/other.yml"), ("head_sha", "0" * 40), ("conclusion", "failure"), ("conclusion", None), ("head_repository", fork), ("repository", fork)):
            with self.subTest(name=name, value=value):
                self.runs = [{**RUN, "head_sha": self.head(), name: value}]
                code, said = self.take()
                self.assertEqual((code, said.split(":")[0]), (1, "no answer"))

    def test_a_change_of_the_scan_itself_is_scanned_here(self):
        for path in (*FILES, f"{review_answer.SCRIPTS}/new.py"):
            with self.subTest(path=path):
                before = self.head()
                self.write(path, "changed")
                self.commit()
                self.runs = [{**RUN, "head_sha": self.head()}]
                self.assertEqual(self.take()[0], 1)
                git(self.repo, "reset", "-q", "--hard", before)

    def test_a_raised_version_the_scan_does_not_read_keeps_the_answer(self):
        self.write("cloud/tools.json", "raised")
        self.commit()
        self.runs = [{**RUN, "head_sha": self.head()}]
        self.assertEqual(self.take(), (0, "taken: 3 files"))

    def test_only_a_branch_nobody_pushes_to_vouches_for_the_scan(self):
        tip = git(self.repo, "rev-parse", "refs/remotes/origin/release/v1").strip()
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/release/v1")
        git(self.repo, "update-ref", "refs/remotes/origin/feature/own", tip)
        self.assertEqual(self.take()[0], 1)
        git(self.repo, "update-ref", "refs/remotes/origin/master", tip)
        self.assertEqual(self.take()[0], 0)

    def test_a_branch_called_main_beside_the_default_branch_vouches_for_nothing(self):
        tip = git(self.repo, "rev-parse", "refs/remotes/origin/release/v1").strip()
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/release/v1")
        git(self.repo, "update-ref", "refs/remotes/origin/master", self.other())
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
        git(self.repo, "update-ref", "refs/remotes/origin/main", tip)
        self.assertEqual(self.take()[0], 1)
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertEqual(self.take()[0], 0)

    def other(self) -> str:
        """Returns:
            A commit whose scan differs from the one of HEAD.
        """
        before = self.head()
        self.write(FILES[-1], "another scan")
        self.commit()
        other = self.head()
        git(self.repo, "reset", "-q", "--hard", before)
        return other

    def test_another_repository_gets_no_answer_and_asks_nobody(self):
        git(self.repo, "remote", "set-url", "origin", "git@github.com:someone/skills.git")
        self.assertEqual(self.take()[0], 1)
        self.asked.assert_not_called()

    def test_github_without_an_answer_is_named(self):
        self.asked.side_effect = review_pins.Unanswered("gh does not start")
        self.assertEqual(self.take(), (1, "no answer: gh does not start"))

    def test_a_list_of_runs_in_another_shape_is_named(self):
        for listed in ([], {"runs": []}, {"workflow_runs": [{"id": 7}]}, {"workflow_runs": 5}):
            with self.subTest(listed=listed):
                self.asked.side_effect, self.asked.return_value = None, listed
                code, said = self.take()
                self.assertEqual((code, said.split(" (")[0].startswith("no answer: GitHub lists the runs in another shape")), (1, True), said)

    def test_a_taker_that_breaks_off_is_named(self):
        review_answer.TAKER.write_text("raise SystemExit(3)\n", encoding="utf-8")
        self.assertEqual(self.take(), (1, "no answer: answer.py broke off"))

    def test_what_the_taker_refuses_is_said(self):
        review_answer.TAKER.write_text(f"print({json.dumps('refused: another scanner')})\nraise SystemExit(1)\n", encoding="utf-8")
        self.assertEqual(self.take(), (1, "no answer: another scanner"))


if __name__ == "__main__":
    unittest.main()
