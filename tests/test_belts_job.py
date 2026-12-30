from __future__ import annotations

import contextlib
import email.message
import importlib
import io
import json
import os
import shutil
import string
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from hub_support import HUB, iso
from kvb_orchestrator import belts as rules

job = importlib.import_module("belts")
forge = importlib.import_module("beltsforge")
facts = importlib.import_module("github_belts")
AGENT = "Skills"
DAY = 86400
NOW = 1_800_000_000.0
PULL = "https://api.github.com/repos/infinito-nexus/core/pulls/7"
OWN_PULL = "https://api.github.com/repos/alice/tools/pulls/3"
EMPTY = {"merged": [], "reviewed": [], "authored": [], "committed": []}
FIGURES = {
    "alice": {
        **EMPTY,
        "merged": [
            {"url": "issues/1", "repository_url": "https://api.github.com/repos/infinito-nexus/core", "pull_request": {"merged_at": iso(NOW - 3 * DAY)}, "closed_at": iso(NOW - 3 * DAY)},
            {"url": "issues/2", "repository_url": "https://api.github.com/repos/alice/tools", "pull_request": {"merged_at": None}, "closed_at": iso(NOW - 40 * DAY)},
        ],
        "reviewed": [
            {"url": "issues/3", "repository_url": "https://api.github.com/repos/infinito-nexus/core", "pull_request": {"url": PULL}, "user": {"login": "carol"}, "created_at": iso(NOW - 90 * DAY), "updated_at": iso(NOW - DAY)},
            {"url": "issues/4", "repository_url": "https://api.github.com/repos/alice/tools", "pull_request": {"url": OWN_PULL}, "user": {"login": "alice"}, "created_at": iso(NOW - 9 * DAY), "updated_at": iso(NOW - DAY)},
        ],
    },
    "kvb": {
        **EMPTY,
        "merged": [
            {"url": "issues/5", "repository_url": "https://api.github.com/repos/infinito-nexus/core", "pull_request": {"merged_at": iso(NOW - 10 * DAY)}},
            {"url": "issues/6", "repository_url": "https://api.github.com/repos/infinito-nexus/gui", "pull_request": {"merged_at": iso(NOW - 35 * DAY)}},
        ],
    },
    "carol": {**EMPTY, "authored": [{"created_at": iso(NOW - 29 * DAY)}]},
    "dave": {**EMPTY, "committed": [{"commit": {"author": {"date": iso(NOW - 31 * DAY)}}}]},
    "erin": {**EMPTY, "committed": [{"commit": {"author": {"date": iso(NOW - DAY)}}}]},
}
REVIEWS = {
    f"{PULL}/reviews": [
        {"user": {"login": "Alice"}, "state": "APPROVED", "submitted_at": iso(NOW - 60 * DAY)},
        {"user": {"login": "Alice"}, "state": "CHANGES_REQUESTED", "submitted_at": iso(NOW - 5 * DAY)},
        {"user": {"login": "alice"}, "state": "COMMENTED", "submitted_at": iso(NOW - 100 * DAY)},
        {"user": {"login": "bob"}, "state": "APPROVED", "submitted_at": iso(NOW - DAY)},
    ],
    f"{OWN_PULL}/reviews": [{"user": {"login": "alice"}, "state": "APPROVED", "submitted_at": iso(NOW - 130 * DAY)}],
}
ALICE_SCORE = 10.5
CORE = "infinito-nexus/core"
COMMITS = {"1" * 40: [NOW - 10 * DAY, f"Co-Authored-By: {AGENT} <skills@example.org>"], "2" * 40: [NOW - 9 * DAY, f"Co-Authored-By: {AGENT} 2.0 <skills2@example.org>"]}
KNOWN = [("alice", False), ("kvb", True)]
ALICE = rules.human_key("alice", False)
OPERATOR = rules.human_key("kvb", True)
ENTRIES = [
    {"key": "operator", "name": "person-operator-0123456789abcdef", "gravatar": "", "openproject": "", "github": "kvb"},
    {"key": string.hexdigits[:16], "name": "person-0123456789abcdef-fedcba9876543210", "gravatar": "", "openproject": "", "github": "alice"},
    {"key": "participant-0123456789abcdef", "name": "person-participant-0123456789abcdef-fedcba9876543210", "gravatar": "", "openproject": "", "github": "bob"},
]
LEAVES = {"kvb_orchestrator", "kvb_orchestrator.clientfacts", "kvb_orchestrator.records", "kvb_orchestrator.errors", "kvb_orchestrator.council", "kvb_orchestrator.belts", "kvb_orchestrator.lifetimes", "kvb_orchestrator.clientload"}


def probe(url: str) -> tuple[str, str]:
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query)["q"][0]
    login = query.split()[0].split(":", 1)[1]
    if parts.path.endswith("/search/commits"):
        return "committed", login
    if query.startswith("reviewed-by:"):
        return "reviewed", login
    return ("merged" if "is:merged" in query.split() else "authored"), login


class GitHub:
    """Args:
        errors: the error each login's searches raise instead of an answer.
    """

    def __init__(self, errors: dict[str, Exception]):
        self.errors = errors
        self.asked: list[str] = []

    def __call__(self, url: str) -> object:
        self.asked.append(url)
        parts = urllib.parse.urlsplit(url)
        if parts.path.endswith("/reviews"):
            return REVIEWS[f"{parts.scheme}://{parts.netloc}{parts.path}"]
        kind, login = probe(url)
        if login in self.errors:
            raise self.errors[login]
        return {"items": FIGURES[login][kind]}


class Answer:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _limit):
        return self.data


class Opener:
    """Args:
        answers: what each open() returns in turn: the bytes of an answer, or an exception it raises.
    """

    def __init__(self, answers: list[bytes | Exception]):
        self.answers = answers
        self.sent: list[urllib.request.Request] = []

    def open(self, request: urllib.request.Request, timeout: float) -> Answer:
        self.sent.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Answer(answer)


class Served:
    """Args:
        github: the GitHub stand-in whose answers this opener serves to fetch().
    """

    def __init__(self, github: GitHub):
        self.github = github
        self.opened: list[str] = []

    def open(self, request: urllib.request.Request, timeout: float) -> Answer:
        self.opened.append(request.full_url)
        return Answer(json.dumps(self.github(request.full_url)).encode("utf-8"))


def refused(url: str) -> dict:
    raise AssertionError(f"asked {url}")


def http_error(code: int, headers: dict[str, str]) -> urllib.error.HTTPError:
    message = email.message.Message()
    for name, value in headers.items():
        message[name] = value
    return urllib.error.HTTPError(forge.API, code, "refused", message, None)


def loaded(script: str, cwd: Path) -> set[str]:
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": os.pathsep.join([str(HUB / "client"), str(HUB)])}
    done = subprocess.run([sys.executable, "-c", f"import json, sys\n{script}\nprint(json.dumps(sorted(sys.modules)))"], cwd=cwd, env=env, capture_output=True, text=True, timeout=60, check=True)
    return {name for name in json.loads(done.stdout) if name.startswith("kvb_orchestrator")}


def kept(commits: dict[str, list], t: float | None, error: str) -> dict:
    return {"t": t, "head": None if t is None else "f" * 40, "commits": commits, "walk": None, "error": error}


class TestBeltsJob(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.book, self.council, self.overrides, self.transcripts = self.root / "belts.json", self.root / "council", self.root / "belts.yml", self.root / "projects"
        self.claim = self.council / "work" / "s1" / "claim.json"
        self.claim.parent.mkdir(parents=True)
        self.claim.write_text(json.dumps({"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(NOW - 40 * DAY), "beat": NOW, "work": "belts"}), encoding="utf-8")
        (self.council / "rasci.json").write_text(json.dumps({"t1": {"status": "done", "worker": "Skills", "updated": iso(NOW - 2 * DAY)}, "t2": {"status": "active", "worker": "Skills"}}), encoding="utf-8")
        (self.council / "rasci-archive.json").write_text(json.dumps({"t0": {"status": "done", "worker": "Skills (session 1234abcd)", "updated": iso(NOW - 60 * DAY)}}), encoding="utf-8")
        self.transcript(NOW - 40 * DAY)
        self.commits = self.root / "belts-commits.json"
        self.write_commits({CORE: kept(COMMITS, NOW - 3600, "")})
        self.told = ""

    def write_commits(self, repos: dict[str, dict]) -> None:
        self.commits.write_text(json.dumps({"version": facts.VERSION, "checked": NOW, "repos": repos}), encoding="utf-8")

    def transcript(self, first: float) -> None:
        path = self.transcripts / "project" / "s1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"timestamp": iso(ts)}) + "\n" for ts in (first, NOW - 3600)), encoding="utf-8")

    def run_job(self, get, logins=lambda: KNOWN, now: float = NOW) -> int:
        told = io.StringIO()
        with contextlib.redirect_stderr(told):
            code = job.run(job.Places(self.book, self.council, self.commits, self.transcripts, self.overrides), now, logins, get)
        self.told = told.getvalue()
        return code

    def held(self) -> dict:
        return json.loads(self.book.read_text(encoding="utf-8"))

    def scores(self) -> dict[str, tuple[str, float, bool]]:
        held = self.held()
        self.assertEqual(held["computed_at"], NOW)
        return {key: (entry["pool"], entry["score"], entry["override"]) for key, entry in held["belts"].items()}

    def stale_book(self, age: float = 2 * DAY) -> bytes:
        self.book.write_text(json.dumps({"computed_at": NOW - age, "overrides": "", "belts": {ALICE: {"belt": "Blue", "pool": rules.HUMANS, "score": 1, "override": False}}}), encoding="utf-8")
        return self.book.read_bytes()

    def assert_kept(self, before: bytes) -> None:
        self.assertEqual(self.run_job(GitHub({})), 1)
        self.assertEqual(self.book.read_bytes(), before)

    def test_a_run_ranks_both_pools_from_their_own_figures_and_caches_them_with_its_time(self):
        self.assertEqual(self.run_job(GitHub({})), 0)
        self.assertEqual(self.scores(), {ALICE: (rules.HUMANS, ALICE_SCORE, False), OPERATOR: (rules.HUMANS, 8.0, False), AGENT: (rules.AGENTS, 8.0, False)})

    def test_an_agents_lifetime_comes_from_its_transcript_and_not_from_its_claim(self):
        self.transcript(NOW - 100 * DAY)
        self.assertEqual(self.run_job(GitHub({})), 0)
        self.assertEqual(self.scores()[AGENT], (rules.AGENTS, 10.0, False))

    def test_an_event_dated_after_now_keeps_no_agent_active_while_one_before_now_does(self):
        claim = self.council / "work" / "s3" / "claim.json"
        claim.parent.mkdir()
        claim.write_text(json.dumps({"office": "work/s3", "session": "s3", "runtime": "claude", "name": "Docs", "beat": NOW}), encoding="utf-8")
        for ts, ranked in ((NOW + 365 * DAY, False), (NOW - DAY, True)):
            (self.council / "rasci.json").write_text(json.dumps({"t1": {"status": "done", "worker": "Docs", "updated": iso(ts)}}), encoding="utf-8")
            self.book.unlink(missing_ok=True)
            with self.subTest(ts=ts):
                self.assertEqual(self.run_job(GitHub({})), 0)
                self.assertEqual("Docs" in self.scores(), ranked)

    def test_a_repository_whose_commits_are_not_current_counts_what_was_known_and_marks_the_agent_belts(self):
        for entry, partial in ((kept(COMMITS, NOW - 3600, ""), False), (kept(COMMITS, NOW - 3600, "HTTP 502"), True), (kept(COMMITS, NOW - 3 * DAY, ""), True)):
            self.write_commits({CORE: entry, "kevinveenbirkenbach/skills": kept({}, NOW - 3600, "")})
            self.book.unlink(missing_ok=True)
            with self.subTest(entry=entry):
                self.assertEqual(self.run_job(GitHub({})), 0)
                held = self.held()["belts"]
                self.assertEqual((held[AGENT]["score"], held[AGENT].get(job.PARTIAL, False)), (8.0, partial))
                self.assertNotIn(job.PARTIAL, held[ALICE])

    def test_missing_or_misshaped_commit_facts_exit_1_and_keep_the_previous_file(self):
        self.commits.write_text(json.dumps({"version": facts.VERSION + 1, "checked": NOW, "repos": {}}), encoding="utf-8")
        self.assert_kept(self.stale_book())
        self.commits.unlink()
        self.assert_kept(self.stale_book())

    def test_an_open_pr_or_a_commit_keeps_a_human_active_for_30_days(self):
        self.assertEqual(self.run_job(GitHub({}), lambda: [("carol", False), ("dave", False), ("erin", False)]), 0)
        humans = {key for key, (pool, _score, _override) in self.scores().items() if pool == rules.HUMANS}
        self.assertEqual(humans, {rules.human_key("carol", False), rules.human_key("erin", False)})

    def test_a_second_run_within_a_day_asks_nobody_and_keeps_the_file(self):
        self.assertEqual(self.run_job(GitHub({})), 0)
        before = self.book.read_bytes()
        self.assertEqual(self.run_job(refused, lambda: refused("/api/humans/wanted")), 0)
        self.assertEqual(self.book.read_bytes(), before)

    def test_a_changed_overrides_file_is_applied_within_the_day_without_asking_github_and_keeps_the_figures_time(self):
        self.assertEqual(self.run_job(GitHub({})), 0)
        self.overrides.write_text("Skills: black\n", encoding="utf-8")
        self.assertEqual(self.run_job(refused, now=NOW + 3600), 0)
        held = self.held()
        self.assertEqual(held["computed_at"], NOW)
        self.assertEqual((held["belts"][AGENT]["belt"], held["belts"][AGENT]["override"]), ("Black", True))

    def test_a_corrupt_book_counts_as_absent_and_is_rebuilt(self):
        self.book.write_text("{", encoding="utf-8")
        self.assertEqual(self.run_job(GitHub({})), 0)
        self.assertIn(ALICE, self.scores())

    def _shown(self, pulls: list[dict]) -> forge.Get:
        """A search over pulls that shows only its first 1000 results, as GitHub does."""
        def get(url: str) -> dict:
            asked = {key: values[0] for key, values in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
            self.assertEqual((asked["sort"], asked["order"]), ("created", "asc"))
            since = asked["q"].partition(" created:>=")[2]
            size, page = int(asked["per_page"]), int(asked["page"])
            self.assertLessEqual(size * page, 1000)
            return {"items": [pull for pull in pulls if pull["created_at"] >= since][size * (page - 1):size * page]}
        return get

    def test_a_search_of_more_results_than_github_shows_goes_on_by_date_and_counts_each_once(self):
        for count in (1, 100, 101, 999, 1000, 1001, 2345):
            pulls = [{"url": f"{PULL}{number}", "created_at": iso(NOW + number // 3)} for number in range(count)]
            with self.subTest(count=count):
                self.assertEqual(forge.searched("q", self._shown(pulls)), pulls)

    def test_a_search_that_cannot_go_on_by_date_fails_the_lookup(self):
        for created in (iso(NOW), ""):
            pulls = [{"url": f"{PULL}{number}", "created_at": created} for number in range(1001)]
            with self.subTest(created=created), self.assertRaises(forge.SourceFailed):
                forge.searched("q", self._shown(pulls))

    def test_reviews_beyond_the_page_cap_fail_the_lookup(self):
        page = [{"user": {"login": "alice"}, "state": "APPROVED", "submitted_at": iso(NOW)}] * forge.PER_PAGE
        answers = iter([page, page, page[:1]])
        self.assertEqual(len(forge.review_times("alice", f"{PULL}/reviews", lambda _url: next(answers))), 2 * forge.PER_PAGE + 1)
        with self.assertRaises(forge.SourceFailed):
            forge.review_times("alice", f"{PULL}/reviews", lambda _url: page)

    def test_only_approving_or_change_requesting_reviews_of_another_authors_pull_request_count(self):
        reviews = [{"user": {"login": "Alice"}, "state": state, "submitted_at": iso(NOW - index)} for index, state in enumerate(("APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING"))]
        self.assertEqual(forge.review_times("alice", f"{PULL}/reviews", lambda _url: reviews), [NOW - 1, NOW])
        items = [{"pull_request": {"url": PULL}, "updated_at": iso(NOW), "user": {"login": author}} for author in ("carol", "ALICE", None)]
        self.assertEqual([pr["pr"] for pr in forge.reviewed_prs("alice", lambda _url: {"items": items})], ["infinito-nexus/core#7"])

    def test_a_search_request_carries_no_token_and_no_personal_header(self):
        opener = Opener([b'{"items": []}'])
        with mock.patch.object(forge.time, "sleep"):
            self.assertEqual(forge.fetch(f"{forge.API}?q=author%3Aalice", opener), {"items": []})
        self.assertEqual(sorted(dict(opener.sent[0].header_items())), ["Accept", "User-agent"])
        self.assertNotIn("alice", opener.sent[0].get_header("User-agent"))

    def test_fetch_sends_nothing_outside_the_api_and_asks_a_pull_requests_reviews(self):
        opener = Opener([b"[]"])
        with mock.patch.object(forge.time, "sleep"):
            for url in ("file:///etc/hostname#", "https://evil.example/repos/a/b/pulls/1/reviews", "https://api.github.com.evil.example/x", "http://api.github.com/x"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    forge.fetch(url, opener)
            self.assertEqual(opener.sent, [])
            self.assertEqual(forge.fetch(f"{PULL}/reviews?per_page=100&page=1", opener), [])
        self.assertEqual(len(opener.sent), 1)

    def test_the_github_opener_opens_no_file_and_no_plain_http_url(self):
        plain = self.root / "plain.txt"
        plain.write_text("x", encoding="utf-8")
        with urllib.request.build_opener().open(plain.as_uri()) as answer:
            self.assertEqual(answer.read(), b"x")
        for url in (plain.as_uri(), "http://127.0.0.1:9/"):
            with self.subTest(url=url), self.assertRaises(urllib.error.URLError):
                forge.github_opener().open(url, timeout=1)

    def test_a_redirect_is_followed_only_within_the_api(self):
        handler, request = forge.WithinApi(), urllib.request.Request(f"{forge.API}?q=x")
        for url in ("https://evil.example/x", "file:///etc/hostname", "http://api.github.com/x"):
            with self.subTest(url=url):
                self.assertIsNone(handler.redirect_request(request, None, 302, "Found", {}, url))
        self.assertEqual(handler.redirect_request(request, None, 302, "Found", {}, f"{forge.API}?q=y").full_url, f"{forge.API}?q=y")

    def test_a_planted_reviews_url_in_the_figures_file_is_never_asked_while_a_real_one_is(self):
        served = Served(GitHub({}))

        def get(url: str) -> object:
            return forge.fetch(url, served)

        path = self.book.with_name(forge.FIGURES)
        with mock.patch.object(forge.time, "sleep"):
            self.assertEqual(self.run_job(get), 0)
            self.assertIn(f"{PULL}/reviews", [url.split("?")[0] for url in served.opened])
            for planted in ("file:///etc/hostname#", "https://evil.example/repos/a/b/pulls/7/reviews"):
                raw = json.loads(path.read_text(encoding="utf-8"))
                raw["logins"]["alice"]["reviewed"][0]["reviews"] = planted
                raw["reviews"] = {}
                path.write_text(json.dumps(raw), encoding="utf-8")
                self.assertNotIn("alice", forge.held_figures(path)["logins"])
                self.overrides.write_text(f"# {planted}\n", encoding="utf-8")
                served.opened.clear()
                with self.subTest(planted=planted):
                    self.assertEqual(self.run_job(get, now=NOW + 3600), 0)
                    self.assertEqual([url for url in served.opened if not url.startswith(f"{forge.ROOT}/")], [])
                    self.assertIn(f"{PULL}/reviews", [url.split("?")[0] for url in served.opened])

    def test_a_rate_limit_waits_the_seconds_github_names_then_asks_again(self):
        opener = Opener([http_error(403, {"Retry-After": "7"}), b'{"items": []}'])
        with mock.patch.object(forge.time, "sleep") as slept:
            self.assertEqual(forge.fetch(f"{forge.API}?q=author%3Aalice", opener), {"items": []})
        self.assertIn(mock.call(7.0), slept.call_args_list)

    def test_a_wait_beyond_the_cap_fails_instead_of_sleeping(self):
        wait = forge.RETRY_CAP + 1
        opener = Opener([http_error(429, {"Retry-After": str(wait)})] * (forge.RETRIES + 1))
        with mock.patch.object(forge.time, "sleep") as slept, self.assertRaises(urllib.error.HTTPError):
            forge.fetch(f"{forge.API}?q=author%3Aalice", opener)
        self.assertNotIn(mock.call(float(wait)), slept.call_args_list)

    def test_a_refused_overrides_file_exits_1_and_writes_nothing(self):
        self.overrides.write_text("github:alice: Rainbow\n", encoding="utf-8")
        self.assertEqual(self.run_job(refused), 1)
        self.assertFalse(self.book.exists())

    def test_an_override_wins_over_the_score(self):
        self.overrides.write_text("Skills: black\n", encoding="utf-8")
        self.assertEqual(self.run_job(GitHub({})), 0)
        held = self.held()["belts"]
        self.assertEqual((held[AGENT]["belt"], held[AGENT]["override"]), ("Black", True))

    def test_a_failing_search_exits_1_and_keeps_the_previous_file(self):
        before = self.stale_book()
        self.assertEqual(self.run_job(GitHub({"alice": OSError("unreachable"), "kvb": OSError("unreachable")})), 1)
        self.assertEqual(self.book.read_bytes(), before)

    def test_one_login_failing_after_another_succeeded_writes_nothing_and_the_next_run_asks_only_it(self):
        self.assertEqual(self.run_job(GitHub({"kvb": http_error(500, {})})), 1)
        self.assertFalse(self.book.exists())
        again = GitHub({})
        self.assertEqual(self.run_job(again), 0)
        self.assertEqual({probe(url)[1] for url in again.asked if "/search/" in url}, {"kvb"})
        self.assertEqual(self.scores()[ALICE], (rules.HUMANS, ALICE_SCORE, False))

    def test_a_login_github_does_not_know_is_skipped_named_and_the_rest_ranked(self):
        self.assertEqual(self.run_job(GitHub({"ghost": http_error(422, {})}), lambda: [("alice", False), ("ghost", False)]), 0)
        self.assertEqual(sorted(key for key in self.scores() if key.startswith("github:")), [ALICE])
        self.assertIn("ghost", self.told)
        self.assertIn("422", self.told)

    def test_review_lookups_beyond_the_core_budget_wait_for_the_next_run(self):
        with mock.patch.object(forge, "CORE_BUDGET", 0):
            self.assertEqual(self.run_job(GitHub({})), 0)
        self.assertFalse(self.book.exists())
        again = GitHub({})
        self.assertEqual(self.run_job(again), 0)
        self.assertEqual([urllib.parse.urlsplit(url).path for url in again.asked], [urllib.parse.urlsplit(PULL).path + "/reviews"])
        self.assertEqual(self.scores()[ALICE], (rules.HUMANS, ALICE_SCORE, False))

    def test_figures_of_an_open_round_are_not_searched_again_the_next_day(self):
        with mock.patch.object(forge, "CORE_BUDGET", 0):
            self.assertEqual(self.run_job(GitHub({})), 0)
            again = GitHub({})
            self.assertEqual(self.run_job(again, now=NOW + DAY + 3600), 0)
        self.assertEqual(again.asked, [])

    def test_a_complete_book_a_day_old_starts_a_new_round_that_searches_every_login(self):
        self.assertEqual(self.run_job(GitHub({})), 0)
        again = GitHub({})
        self.assertEqual(self.run_job(again, now=NOW + DAY), 0)
        self.assertEqual({probe(url)[1] for url in again.asked if "/search/" in url}, {"alice", "kvb"})

    def test_lookups_still_waiting_exit_1_only_once_the_book_is_older_than_two_days(self):
        with mock.patch.object(forge, "CORE_BUDGET", 0):
            self.stale_book(2 * DAY)
            self.assertEqual(self.run_job(GitHub({})), 0)
            before = self.stale_book(2 * DAY + 1)
            self.assertEqual(self.run_job(GitHub({})), 1)
        self.assertEqual(self.book.read_bytes(), before)

    def test_a_missing_transcripts_root_exits_1_and_keeps_the_previous_file(self):
        shutil.rmtree(self.transcripts)
        self.assert_kept(self.stale_book())

    def test_a_missing_register_exits_1_and_keeps_the_previous_file_while_a_missing_archive_holds_no_row(self):
        (self.council / "rasci-archive.json").unlink()
        self.assertEqual(self.run_job(GitHub({})), 0)
        (self.council / "rasci.json").unlink()
        self.assert_kept(self.stale_book())

    def test_a_malformed_claim_is_named_and_skipped_while_the_other_agents_are_ranked(self):
        broken = self.council / "work" / "s2" / "claim.json"
        broken.parent.mkdir()
        broken.write_text("{", encoding="utf-8")
        self.assertEqual(self.run_job(GitHub({})), 0)
        self.assertEqual(self.scores()[AGENT], (rules.AGENTS, 8.0, False))
        self.assertIn("work/s2", self.told)

    def test_an_unreadable_radio_log_exits_1_and_keeps_the_previous_file_while_a_missing_one_holds_no_message(self):
        self.assertEqual(self.run_job(GitHub({})), 0)
        (self.council / "news.jsonl").mkdir()
        self.assert_kept(self.stale_book())

    def test_the_radio_log_is_read_from_its_last_bytes_only(self):
        lines = [json.dumps({"from": f"Agent{index}", "ts": NOW}) for index in range(3)]
        (self.council / "news.jsonl").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        self.assertEqual([row["from"] for row in job.radio_rows(self.council)], ["Agent0", "Agent1", "Agent2"])
        with mock.patch.object(job, "NEWS_TAIL", len(lines[1]) + len(lines[2]) + 2 + 5):
            self.assertEqual([row["from"] for row in job.radio_rows(self.council)], ["Agent1", "Agent2"])

    def test_a_hub_answer_without_avatars_exits_1_and_keeps_the_previous_file(self):
        before = self.stale_book()
        with mock.patch.object(job.hub_api, "call", return_value={"people": []}):
            self.assertEqual(self.run_job(GitHub({}), lambda: job.logins_of(8080)), 1)
        self.assertEqual(self.book.read_bytes(), before)

    def test_the_hub_names_the_operator_and_persons_but_no_participant_to_rank(self):
        with mock.patch.object(job.hub_api, "call", return_value={"avatars": ENTRIES}):
            self.assertEqual(job.logins_of(8080), [("alice", False), ("kvb", True)])

    def test_a_hub_naming_more_people_than_the_job_reads_fails_instead_of_dropping_them(self):
        with mock.patch.object(job.hub_api, "call", return_value={"avatars": ENTRIES[:1] * job.avatars.WANTED_LIMIT}):
            self.assertEqual(job.logins_of(8080), [("kvb", True)])
        with mock.patch.object(job.hub_api, "call", return_value={"avatars": ENTRIES[:1] * (job.avatars.WANTED_LIMIT + 1)}), self.assertRaises(forge.SourceFailed):
            job.logins_of(8080)

    def test_the_host_clients_load_only_the_hub_modules_that_import_no_more_than_the_standard_library_and_each_other(self):
        self.assertTrue(loaded("import avatars, belts", self.root) <= LEAVES)
        self.assertIn("kvb_orchestrator.signed", loaded("import kvb_orchestrator.humans", self.root))


if __name__ == "__main__":
    unittest.main()
