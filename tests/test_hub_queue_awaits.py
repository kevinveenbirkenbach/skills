from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest import TestCase, main, mock

from github_support import CLIENT, sampler
from kvb_org_queue import support as fixtures

sys.path.insert(0, str(CLIENT.parent))
from kvb_orchestrator import queuewaits

github_waits = sampler.github_waits
ROW_HOLD = fixtures.REPO_ROOT / "tests" / "fixtures" / "row_hold.py"
WAITING_ROW = ROW_HOLD.with_name("waiting-row.sh")
NOW = 1_800_000_000
RUN, PULL = "https://github.com/a/b/actions/runs/77", "https://github.com/a/b/pull/7"
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
JOBS = [("completed", "success"), ("completed", "skipped"), ("completed", "failure"), ("in_progress", None), ("queued", None), ("completed", "cancelled")]
COUNTS = {"green": 2, "running": 2, "red": 2}


def rows(states: list[tuple[str, str | None]]) -> list[dict]:
    return [{"status": status, "conclusion": conclusion} for status, conclusion in states]


class GitHub:
    def __init__(self) -> None:
        self.calls, self.failure, self.jobs = [], "", rows(JOBS)

    def __call__(self, argv: list[str]) -> tuple[object, str]:
        self.calls.append(argv)
        if self.failure:
            return None, self.failure
        path, _, query = argv[1].partition("?")
        page = int(query.rpartition("=")[2]) if query else 1
        part = slice((page - 1) * 100, page * 100)
        answers = {
            "repos/a/b/actions/runs/77/jobs": {"total_count": len(self.jobs), "jobs": self.jobs[part]},
            "repos/a/b/pulls/7": {"head": {"sha": HEAD}},
            f"repos/a/b/commits/{HEAD}/check-runs": {"total_count": len(self.jobs), "check_runs": self.jobs[part]},
            f"repos/a/b/commits/{HEAD}/status": {"total_count": 1, "statuses": [{"state": "pending"}]},
        }
        return answers[path], ""


class Council(TestCase):
    def setUp(self):
        self.base = fixtures.scratch(self)
        self.council, self.out = self.base / "council", self.base / "github"
        (self.council / "logs").mkdir()
        self.out.mkdir()
        self.github = GitHub()

    def entry(self, log: str, text: str, **fields: object) -> dict:
        (self.council / "logs" / f"{log}.log").write_text(text, encoding="utf-8")
        return {"id": f"operator-{log}", "status": "active", "row": True, "log": log, **fields}

    def queued(self, *entries: dict) -> None:
        (self.council / "queue.json").write_text(json.dumps({"seq": 9, "entries": list(entries)}), encoding="utf-8")

    def sync(self, now: int) -> dict:
        return github_waits.sync(github_waits.Sync(
            out=self.out, council=self.council, run=self.github, now=now, read=sampler.read_json, write=lambda path, data: path.write_text(json.dumps(data), encoding="utf-8"),
        ))

    def shown(self, *ids: str) -> list[dict | None]:
        return [job.get("awaits") for job in queuewaits.with_waits([{"id": name, "status": "active"} for name in ids], self.council, self.out)]


class TestPlaces(TestCase):
    def test_a_run_and_a_pull_request_on_github_com_count_with_whatever_follows_their_number(self):
        for line, url in {RUN: RUN, f"{RUN}/job/5?pr=7": RUN, f"{RUN}/attempts/2": RUN, PULL: PULL, f"the checks of {PULL}/files#diff": PULL, f"{PULL}.": PULL}.items():
            with self.subTest(line=line):
                self.assertEqual(github_waits.place(line)["url"], url)

    def test_no_other_address_and_no_words_count(self):
        for line in ("", "the build", "https://github.com", "https://github.com/a/b", "https://github.com/a/b/issues/7", "https://github.com/a/b/pull/0", "https://github.com/a/b/pull/7x",
                     "http://github.com/a/b/pull/7", "https://github.com.evil.example/a/b/pull/7", "https://evil.example/https://github.com/a/b/pull/7", "https://x@github.com/a/b/pull/7",
                     "https://github.com/a/../pull/7", "https://github.com/a/b/actions/runs/new", f"https://evil.example/x {PULL}"):
            with self.subTest(line=line):
                self.assertIsNone(github_waits.place(line))


class TestSync(Council):
    def test_the_jobs_of_a_run_and_the_checks_and_statuses_of_the_newest_commit_are_counted(self):
        self.queued(self.entry("1", f"x\nKVB-WAITS {RUN}\n\n"), self.entry("2", f"KVB-WAITS {PULL}"))
        self.assertEqual(self.sync(NOW)["places"], {RUN: {"t": NOW, **COUNTS}, PULL: {"t": NOW, **COUNTS, "running": 3}})

    def test_every_page_of_a_long_run_is_counted_and_one_too_long_to_read_gives_no_number(self):
        self.queued(self.entry("1", f"KVB-WAITS {RUN}\n"))
        self.github.jobs = rows([("completed", "success")] * 250)
        self.assertEqual(self.sync(NOW)["places"][RUN]["green"], 250)
        self.github.jobs = rows([("completed", "success")] * 501)
        self.assertEqual(self.sync(NOW + 300), {"version": 1, "t": NOW + 300, "places": {RUN: {"t": NOW, "green": 250, "running": 0, "red": 0}}, "errors": {RUN: "more than 500 jobs"}})

    def test_without_an_answer_the_old_numbers_stay_and_age_until_github_answers_again(self):
        self.queued(self.entry("1", f"KVB-WAITS {RUN}\n"))
        self.sync(NOW)
        self.github.failure = "gh: HTTP 502"
        for later in (300, 600):
            self.assertEqual(self.sync(NOW + later)["places"], {RUN: {"t": NOW, **COUNTS}})
        self.assertEqual(self.sync(NOW + 900)["errors"], {RUN: "gh: HTTP 502"})
        self.github.failure = ""
        self.assertEqual((self.sync(NOW + 1200)["places"][RUN]["t"], self.sync(NOW + 1200)["errors"]), (NOW + 1200, {}))

    def test_a_sync_asks_github_a_bounded_number_of_times_and_keeps_the_old_numbers_of_the_rest(self):
        self.queued(self.entry("1", f"KVB-WAITS {RUN}\n"), self.entry("2", f"KVB-WAITS {PULL}\n"))
        self.sync(NOW)
        self.github.calls.clear()
        with mock.patch.object(github_waits, "CALLS_LIMIT", 2):
            found = self.sync(NOW + 300)
        self.assertEqual(len(self.github.calls), 2)
        self.assertEqual({url: numbers["t"] for url, numbers in found["places"].items()}, {RUN: NOW + 300, PULL: NOW})
        self.assertEqual(found["errors"], {PULL: "more than 2 requests in one sync"})

    def test_a_log_behind_a_link_or_with_a_second_name_is_not_read(self):
        entry = self.entry("1", f"KVB-WAITS {RUN}\n")
        log, moved = self.council / "logs" / "1.log", self.base / "elsewhere"
        self.queued(entry)
        self.assertEqual(list(self.sync(NOW)["places"]), [RUN])
        (self.base / "second").hardlink_to(log)
        self.assertEqual(self.sync(NOW)["places"], {})
        (self.base / "second").unlink()
        (self.council / "logs").rename(moved)
        (self.council / "logs").symlink_to(moved)
        self.assertEqual(self.sync(NOW)["places"], {})

    def test_only_rows_that_wait_right_now_ask_github_each_address_once(self):
        self.queued(
            self.entry("1", f"KVB-WAITS {RUN}\n"), self.entry("2", f"KVB-WAITS {RUN}/job/5\n"), self.entry("3", f"KVB-WAITS {PULL}\nuploading\n"),
            self.entry("4", f"KVB-WAITS {PULL}\n", status="waiting"), self.entry("5", f"KVB-WAITS {PULL}\n", row=False), self.entry("6", "KVB-WAITS the mail\n"),
            {"id": "x", "status": "active", "row": True, "log": "../queue"}, {"id": "y", "status": "active", "row": True, "log": "gone"}, "odd",
        )
        self.assertEqual(list(self.sync(NOW)["places"]), [RUN])
        self.assertEqual(len(self.github.calls), 1)
        self.queued()
        self.assertEqual(self.sync(NOW)["places"], {})


class TestHub(Council):
    def test_the_hub_hands_on_the_numbers_their_time_and_the_address_and_asks_nobody(self):
        self.queued(self.entry("1", f"KVB-WAITS {RUN}/job/5\n"), self.entry("2", f"KVB-WAITS {PULL}\nuploading\n"))
        self.sync(NOW)
        asked = len(self.github.calls)
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("the hub asked")):
            for _ in range(2):
                waits, goes_on = self.shown("operator-1", "operator-2")
        self.assertEqual((waits["url"], waits["jobs"], goes_on), (RUN, {"t": NOW, **COUNTS}, None))
        self.assertEqual(len(self.github.calls), asked)

    def test_a_line_without_a_counted_place_shows_its_words_with_every_credential_masked(self):
        token = "ghp_" + "a1B2c3D4" * 5
        self.queued(self.entry("1", f"KVB-WAITS the mail of {token}\n"), self.entry("2", f"KVB-WAITS {PULL}\n"))
        words, uncounted = self.shown("operator-1", "operator-2")
        self.assertEqual((words["url"], words["jobs"], token in words["text"], words["text"].startswith("the mail of ")), (None, None, False, True))
        self.assertEqual((uncounted["url"], uncounted["jobs"], uncounted["text"]), (PULL, None, PULL))

    def test_an_address_behind_many_words_is_read_whole(self):
        self.queued(self.entry("1", f"KVB-WAITS {'x' * 260} {RUN}5678901\n"))
        self.assertEqual(self.shown("operator-1")[0]["url"], f"{RUN}5678901")

    def test_a_start_of_the_wait_that_lies_ahead_or_is_no_time_is_none(self):
        self.queued(self.entry("1", "KVB-WAITS x\n"))
        for value, since in (("1700000000", 1700000000), (str(int(time.time()) + 600), None), ("9" * 30, None), ("0", None), ("-5", None), ("soon", None)):
            with self.subTest(value=value):
                os.setxattr(self.council / "logs" / "1.log", github_waits.SINCE, value.encode())
                self.assertEqual(self.shown("operator-1")[0]["since"], since)

    def test_a_broken_or_foreign_sync_file_gives_no_number(self):
        self.queued(self.entry("1", f"KVB-WAITS {RUN}\n"))
        for text in ("", "[]", '{"version": 2, "places": {}}', json.dumps({"version": 1, "places": {RUN: {"t": NOW, "green": "2", "running": 0, "red": 0}}})):
            with self.subTest(text=text):
                (self.out / github_waits.OUTPUT).write_text(text, encoding="utf-8")
                self.assertIsNone(self.shown("operator-1")[0]["jobs"])


class TestRealRow(fixtures.Commands, TestCase):
    def held(self) -> tuple[subprocess.Popen, Path]:
        """Returns:
            A real row under the queue that says it waits for RUN, and the
            folder whose files again, on and end let it say so once more, go
            on and end.
        """
        signs = self.base / "signs"
        signs.mkdir()
        env = {**self.env, "KVB_ROW_COMMAND": "wait", "KVB_ROW_SHELL": str(WAITING_ROW), "KVB_ROW_PATH": "/usr/bin:/bin", "PATH": f"{CLIENT}:{self.env['PATH']}", "ROW_SIGNS": str(signs), "ROW_PLACE": RUN}
        hold = subprocess.Popen([sys.executable, str(ROW_HOLD), str(fixtures.QUEUE), "hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "runner-row", "a" * 16],
                                cwd=self.base, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        return hold, signs

    def said(self) -> list[dict]:
        return list(github_waits.waiting(sampler.read_json(self.root / "queue.json"), lambda name: github_waits.plainlog.open_log(self.root, name)).values())

    def test_a_sync_without_an_answer_keeps_the_numbers_of_a_real_row_until_it_goes_on(self):
        hold, signs = self.held()
        self.wait_for(self.said)
        [entry] = self.entries()
        github, out, now = GitHub(), self.base / "github", int(time.time())
        out.mkdir()

        def synced(at: int) -> dict | None:
            github_waits.sync(github_waits.Sync(out=out, council=self.root, run=github, now=at, read=sampler.read_json, write=lambda path, data: path.write_text(json.dumps(data), encoding="utf-8")))
            return queuewaits.with_waits([{"id": entry["id"], "status": "active"}], self.root, out)[0].get("awaits")

        counted = {"t": now, **COUNTS}
        first = synced(now)
        self.assertEqual((first["url"], first["jobs"]), (RUN, counted))
        github.failure = "no answer"
        self.assertEqual(synced(now + 60)["jobs"], counted)
        self.assertGreater(len(github.calls), 1)
        (signs / "again").touch()
        (signs / "on").touch()
        self.wait_for(lambda: not self.said())
        self.assertIsNone(synced(now + 120))
        (signs / "end").touch()
        self.assertEqual(hold.wait(timeout=30), 0)

    def test_a_row_under_the_queue_waits_since_its_first_waiting_line_and_goes_on(self):
        hold, signs = self.held()
        said = self.said
        before = int(time.time())
        self.wait_for(lambda: said())
        [first] = said()
        self.assertEqual(first["text"], RUN)
        self.assertTrue(before <= first["since"] <= time.time())
        self.wait_for(lambda: time.time() > first["since"] + 1.1)
        (signs / "again").touch()
        [log] = (self.root / "logs").glob("*.log")
        self.wait_for(lambda: log.read_text(encoding="utf-8").count("KVB-WAITS") == 2)
        self.wait_for(lambda: said() == [first])
        (signs / "on").touch()
        self.wait_for(lambda: not said())
        (signs / "end").touch()
        self.assertEqual(hold.wait(timeout=30), 0)


if __name__ == "__main__":
    main()
