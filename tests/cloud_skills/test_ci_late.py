"""A refused log beside other red jobs, a run red again, reviews and a probe that stays gone."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
from unittest import main, mock

from cloud_skills import test_ci as ci

BARRED = {"error": "gh: Resource not accessible by integration (HTTP 403)"}
UNREAD = "log not readable, its cause is open"


def pull(opener: str, branch: str) -> dict:
    return {"text": json.dumps({"state": "open", "user": {"login": opener}, "head": {"sha": ci.HEAD, "ref": branch, "repo": {"full_name": ci.REPO}}})}


def lint(ident: int, run: int, attempt: int) -> dict:
    return {**ci.job(ident, "failure"), "name": "lint", "run_id": run, "run_attempt": attempt}


class TestRefusedLog(ci.CloudCase):
    red = ci.TestTrack.red

    def test_a_refused_log_hides_no_other_red_job_and_a_rate_limit_is_asked_again(self):
        target = self.red()
        self.answer(f"actions/runs?head_sha={ci.HEAD}", {"items": [ci.run(8, "failure"), ci.run(7, "failure")]})
        self.answer("actions/runs/8/jobs", {"items": [lint(3, 8, 1)]})
        self.answer("actions/jobs/3/logs", {"error": "gh: API rate limit exceeded (HTTP 403)"})
        self.assertEqual(self.track("poll", target).returncode, 3)
        self.answer("actions/jobs/3/logs", BARRED)
        done = self.track("poll", target)
        found = {line.split("\t")[2]: line.split("\t")[4] for line in done.stdout.splitlines()}
        self.assertEqual((done.returncode, set(found)), (10, {"lint", "deploy"}), done.stderr)
        self.assertIn(UNREAD, found["lint"])
        self.assertIn("rest: run 7 is red", done.stderr)
        self.assertEqual(self.track("poll", target).stdout, "")

    def test_a_refused_log_of_another_run_or_attempt_is_news_again(self):
        target = self.red()
        for ident, run, attempt in ((3, 8, 1), (4, 9, 1), (5, 9, 2)):
            with self.subTest(run=run, attempt=attempt):
                self.answer(f"actions/runs?head_sha={ci.HEAD}", {"items": [ci.run(run, "failure")]})
                self.answer(f"actions/runs/{run}/jobs", {"items": [lint(ident, run, attempt)]})
                self.answer(f"actions/jobs/{ident}/logs", BARRED)
                self.track("add", "pr", ci.REPO, "42")
                done = self.track("poll", target)
                self.assertIn(UNREAD, done.stdout, done.stderr)

    def test_a_run_that_is_red_again_within_one_wait_is_said_to_be_red_again(self):
        notes = io.StringIO()
        with mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(notes):
            rest = self.module("rest")
            for end in ("failure", "failure", None, "failure"):
                self.answer("actions/runs/7/jobs", {"items": [ci.job(1, end)]})
                self.assertEqual(rest.gh(["api", f"{ci.BASE}/actions/runs/7/jobs", "--jq", "."])[0], 0)
        self.assertEqual([line.split(":")[1] for line in notes.getvalue().splitlines()], [" run 7 is red", " run 7 is not done", " run 7 is red"])


class TestEveryWord(ci.CloudCase):
    def test_every_word_but_a_sessions_is_news_whoever_opened_the_pull_request(self):
        talk = [ci.said(1, "bot", "Leak"), ci.said(2, "owner", "Stop"), ci.said(3, "owner", f"a radio post{ci.FOOTER}")]
        thread = [ci.said(11, "bot", "typo"), ci.said(12, "owner", "Please keep it"), ci.said(13, "owner", f"Kept.{ci.FOOTER}")]
        reviews = [(21, "owner", "Revert this", "COMMENTED"), (22, "bot", "", "APPROVED"), (23, "owner", "half a thought", "PENDING")]
        self.answer("issues/42/comments", {"items": talk})
        self.answer("pulls/42/comments", {"items": thread})
        self.answer("pulls/42/reviews", {"items": [{**ci.said(*said), "state": state} for *said, state in reviews]})
        self.answer("pulls/42/ccr/review_threads", {"text": json.dumps([{"resolved": False, "path": "a.py", "line": 4, "comment_ids": [11, 12, 13]}])})
        for opener, branch in (("owner", ci.BRANCH), ("owner", "cloud/other"), ("bot", ci.BRANCH)):
            with self.subTest(opener=opener, branch=branch):
                shutil.rmtree(self.home / "council", ignore_errors=True)
                self.answer("pulls/42", pull(opener, branch))
                done = self.track("poll", self.add("comments", ci.REPO, "42")[0])
                self.assertEqual({line.split("\t")[4] for line in done.stdout.splitlines()}, {"Leak", "Stop", "Revert this", "a.py:4 Please keep it"}, done.stderr)


    def test_a_session_that_may_not_ask_for_its_login_still_reads_every_word(self):
        self.answers["/user"] = BARRED
        self.answer("issues/42/comments", {"items": [ci.said(1, "bot", "Leak"), ci.said(2, "owner", f"a radio post{ci.FOOTER}")]})
        self.answer("pulls/42/comments", {"items": []})
        self.answer("pulls/42/ccr/review_threads", {"text": "[]"})
        for branch, news in ((ci.BRANCH, 1), ("cloud/other", 2)):
            with self.subTest(branch=branch):
                shutil.rmtree(self.home / "council", ignore_errors=True)
                self.answer("pulls/42", pull("owner", branch))
                done = self.track("poll", self.add("comments", ci.REPO, "42")[0])
                self.assertEqual((done.returncode, len(done.stdout.splitlines())), (10, news), done.stderr)


class TestGoneProbe(ci.CloudCase):
    def test_a_change_beside_a_probe_that_stays_gone_is_reported_once(self):
        log = self.base / "a.log"
        words = (f"log:{log}:ERROR", f"ref:{self.base}/copy:HEAD")
        call = ["--interval", "1", "--timeout", "1", *words]
        with mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()) as out:
            wait = self.module("wait")
            wait.keep(words, {words[0]: "0", words[1]: wait.GONE})
            self.assertEqual(wait.main(call), 3)
            log.write_text("ERROR\n", encoding="utf-8")
            self.assertEqual([wait.main(call) for _ in range(2)], [10, 3])
        self.assertEqual(out.getvalue(), f"{words[0]}: 0 -> 1\n")


if __name__ == "__main__":
    main()
