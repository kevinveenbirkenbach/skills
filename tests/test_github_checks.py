"""Requirement 387 on the host: the check runs of a card's branch and pull request."""

from __future__ import annotations

import http.server
import json
import tempfile
import threading
import unittest.mock
from pathlib import Path

from github_support import sampler

github_checks = sampler.github_checks
pr_refs = github_checks.pr_refs
NOW = 1_800_000_000
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
PULL = ("a/b", HEAD)
BRANCH = ("a/b", "heads/feature/x")
LIMIT = "gh: API rate limit exceeded for user ID 1. (HTTP 403)"
UNKNOWN = "gh: No commit found for SHA: heads/feature/x (HTTP 422)"


def path_of(slug: str, ref: str) -> str:
    return f"repos/{slug}/commits/{ref.replace('/', '%2F')}/check-runs?per_page={github_checks.RUNS_LIMIT}"


class FakeGh:
    """Args:
        states: the status of each check run by (slug, ref).
        failures: the error line of each (slug, ref) GitHub refuses.
    """

    def __init__(self, states: dict, failures: dict) -> None:
        self.states = {path_of(*head): found for head, found in states.items()}
        self.failures = {path_of(*head): line for head, line in failures.items()}
        self.calls: list[str] = []

    def __call__(self, argv: list[str]) -> tuple[object, str]:
        self.calls.append(argv[1])
        if argv[1] in self.failures:
            return None, self.failures[argv[1]]
        return {"total_count": 1, "check_runs": [{"status": state} for state in self.states[argv[1]]]}, ""


class ChecksCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def sync(self, heads: list[tuple[str, str]], gh: FakeGh, now: float) -> dict:
        return github_checks.sync(self.out, heads, gh, now, github_checks.Files(sampler.read_json, lambda path, data: path.write_text(json.dumps(data), encoding="utf-8")))["checks"]


class TestSync(ChecksCase):
    def test_a_head_is_open_while_one_of_its_runs_is_queued_or_in_progress(self):
        cases = {("queued", "completed"): True, ("completed", "in_progress"): True, ("completed", "completed"): False, (): False}
        for states, expected in cases.items():
            with self.subTest(states=states):
                (self.out / github_checks.OUTPUT).unlink(missing_ok=True)
                self.assertEqual(self.sync([PULL], FakeGh({PULL: states}, {}), NOW), {f"a/b@{HEAD}": {"open": expected, "t": NOW, "error": ""}})

    def test_a_head_is_asked_once_per_window_however_many_cards_name_it(self):
        gh = FakeGh({PULL: ["queued"], BRANCH: ["completed"]}, {})
        heads = [PULL, BRANCH, PULL, ("A/B", HEAD)]
        self.sync(heads, gh, NOW)
        self.sync(heads, gh, NOW + github_checks.CHECK_SECONDS - 1)
        self.assertEqual(gh.calls, [path_of(*PULL), path_of(*BRANCH)])
        self.sync(heads, gh, NOW + github_checks.CHECK_SECONDS)
        self.assertEqual(gh.calls[2:], [path_of(*PULL), path_of(*BRANCH)])

    def test_a_network_error_leaves_the_head_not_open_and_waits_before_it_asks_again(self):
        self.sync([PULL], FakeGh({PULL: ["queued"]}, {}), NOW)
        gh = FakeGh({}, {PULL: "error connecting to api.github.com"})
        later = NOW + github_checks.CHECK_SECONDS
        self.assertEqual(self.sync([PULL], gh, later), {f"a/b@{HEAD}": {"open": False, "t": later, "error": "gh: error connecting to api.github.com"}})
        self.sync([PULL], gh, later + pr_refs.RETRY_SECONDS - 1)
        self.assertEqual(len(gh.calls), 1)

    def test_a_rate_limit_ends_the_run_and_leaves_the_other_heads_as_they_were(self):
        self.sync([BRANCH], FakeGh({BRANCH: ["queued"]}, {}), NOW)
        gh = FakeGh({}, {PULL: LIMIT})
        found = self.sync([PULL, BRANCH, ("c/d", HEAD)], gh, NOW + github_checks.CHECK_SECONDS)
        self.assertEqual(gh.calls, [path_of(*PULL)])
        self.assertEqual({key: (entry["open"], entry["t"]) for key, entry in found.items()}, {f"a/b@{HEAD}": (False, NOW + github_checks.CHECK_SECONDS), "a/b@heads/feature/x": (True, NOW)})

    def test_a_branch_nobody_pushed_has_no_check_run_and_no_error(self):
        self.assertEqual(self.sync([BRANCH], FakeGh({}, {BRANCH: UNKNOWN}), NOW), {"a/b@heads/feature/x": {"open": False, "t": NOW, "error": ""}})

    def test_a_malformed_answer_is_an_error_and_a_head_no_card_names_any_more_is_dropped(self):
        found = self.sync([PULL], lambda _argv: ({"message": "?"}, ""), NOW)
        self.assertEqual((found[f"a/b@{HEAD}"]["open"], found[f"a/b@{HEAD}"]["error"]), (False, "gh: unexpected answer to the check runs"))
        self.assertEqual(self.sync([], FakeGh({}, {}), NOW), {})

    def test_only_a_branch_that_may_go_into_an_api_path_is_asked(self):
        self.assertEqual(github_checks.branch({"repo": "a/b", "branch": "feature/x"}), BRANCH)
        for raw in ({"repo": "a/b", "branch": "../x"}, {"repo": "a/b", "branch": "x/../../y"}, {"repo": "a/b", "branch": "x?y"}, {"repo": "../b", "branch": "x"}, {"repo": "a/b/c", "branch": "x"}, {"repo": "a/b", "branch": 1}, {"repo": "a/b"}, "a/b"):
            with self.subTest(raw=raw):
                self.assertIsNone(github_checks.branch(raw))


class HeadsHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"heads": [{"repo": "a/b", "branch": "feature/x"}, {"repo": "a/b", "branch": ".."}]} if self.path == github_checks.WANTED_ROUTE else {}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return None


class TestSampler(ChecksCase):
    def test_a_run_asks_for_the_heads_of_the_pull_requests_and_for_the_branches_the_hub_lists(self):
        (self.out / sampler.github_diffs.OUTPUT).write_text(json.dumps({"version": sampler.github_diffs.VERSION, "heads": {"a/b#44": {"base": "main", "sha": HEAD, "t": NOW}}}), encoding="utf-8")
        gh = FakeGh({PULL: ["queued"], BRANCH: ["completed"]}, {})
        with http.server.HTTPServer(("127.0.0.1", 0), HeadsHub) as hub:
            served = threading.Thread(target=hub.handle_request)
            served.start()
            with unittest.mock.patch.object(sampler, "gh_rest", gh):
                sampler.card_checks(self.out, hub.server_address[1])
            served.join(10)
        stored = json.loads((self.out / github_checks.OUTPUT).read_text(encoding="utf-8"))["checks"]
        self.assertEqual({key: entry["open"] for key, entry in stored.items()}, {f"a/b@{HEAD}": True, "a/b@heads/feature/x": False})


if __name__ == "__main__":
    unittest.main()
