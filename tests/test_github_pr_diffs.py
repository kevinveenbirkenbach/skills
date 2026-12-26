"""Exercise requirement 135 on the host: the pull request refs, the pinned head, the cache key, the caps and the sync of
client/github_diffs.py against a stubbed gh."""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from github_support import CLIENT, sampler

github_diffs = sampler.github_diffs
pr_refs = github_diffs.pr_refs
TEMPLATES = CLIENT.parent / "templates"
NOW = 1_800_000_000
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MOVED = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
PIN = "abcdef1234567"
HOME = "/home/x/Repositories/github.com/infinito-nexus/gui"
PARITY = [
    [["gh pr merge 108 --repo infinito-nexus/gui --disable-auto"], ""],
    [["gh pr view 7 -R a/b"], ""],
    [["https://github.com/a/b/pull/7"], ""],
    [["see http://www.github.com/a/b/pull/7"], ""],
    [["a/b#7"], ""],
    [["gh pr view 7 -R a/b", "see https://github.com/a/b/pull/7 and a/b#7"], ""],
    [["gh pr merge 108"], HOME],
    [["gh pr merge 108"], HOME + "/.worktrees/feature/x"],
    [["gh pr merge 108"], "/tmp/x"],
    [["gh pr merge 9 --repo=a/b"], HOME],
    [["cd /tmp && gh pr merge --squash 9 -R 'a/b' ; echo done"], ""],
    [[None, "follows up on a/b#7."], ""],
    [["A/B#7 a/b#7"], ""],
    [["a/b#1 a/b#2 c/d#3 e/f#4 g/h#5"], ""],
    [["https://evil.example/a/b/pull/7"], ""],
    [["https://github.com.evil.example/a/b/pull/7 https://evil.example/a/b#7"], ""],
    [["a/b#0 a/b#12345678"], ""],
    [['gh pr view 7 --repo "a b/c"'], HOME],
    [["gh pr merge 7 --repo a/b/c"], HOME],
    [["gh pr list --repo a/b"], HOME],
    [[f"{'a' * 101}/b#7"], ""],
    [["gh pr merge 44 --repo a/b --match-head-commit 1234567 && gh pr view 45 -R c/d"], ""],
]
NODE_PARITY = r"""
const vm = require("vm");
const sandbox = {out: null, cases: JSON.parse(process.argv[2])};
vm.runInNewContext(process.argv[1] + "\nout = cases.map(([texts, directory]) => PrLinks.refs(texts.map((text) => text === null ? undefined : text), directory).map((ref) => [ref.slug, ref.url]));", sandbox, {});
console.log(JSON.stringify(sandbox.out));
"""


def compare_answer(*files: dict) -> dict:
    return {"base_commit": {"sha": "0" * 40}, "commits": [], "files": list(files)}


def gh_file(name: str, status: str, patch: str | None) -> dict:
    found = {"filename": name, "status": status, "additions": 3, "deletions": 1, "changes": 4}
    return {**found, "patch": patch} if patch is not None else found


class FakeGh:
    """Args:
        heads: the head sha the pulls answer of each "owner/repo#n" gives.
        failures: the error line of each argv path that fails.
    """

    def __init__(self, heads: dict[str, str], failures: dict[str, str]) -> None:
        self.heads, self.failures = heads, failures
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> tuple[object, str]:
        self.calls.append(argv)
        path = argv[1]
        if path in self.failures:
            return None, self.failures[path]
        parts = path.split("/")
        if parts[3] == "issues":
            return {"number": int(parts[4])}, ""
        if parts[3] == "pulls":
            return {"number": int(parts[4]), "base": {"ref": "main"}, "head": {"sha": self.heads[f"{parts[1]}/{parts[2]}#{parts[4]}"]}}, ""
        return compare_answer(gh_file("src/app.py", "modified", "@@ -1,2 +1,2 @@\n-old\n+new\n ctx"), gh_file("logo.png", "added", None), gh_file("big.txt", "added", "\n".join(f"+{n}" for n in range(500)))), ""


class SyncCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def write(self, path: Path, data: dict) -> None:
        path.write_text(json.dumps(data), encoding="utf-8")

    def sync(self, raw: list[object], gh: FakeGh, now: float) -> dict:
        return github_diffs.sync(self.out, raw, gh, now, sampler.read_json, self.write)


class TestRefs(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_python_parser_names_the_same_pull_requests_as_prlinks_js(self):
        done = subprocess.run(["node", "-e", NODE_PARITY, (TEMPLATES / "prlinks.js").read_text(encoding="utf-8"), json.dumps(PARITY)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        expected = json.loads(done.stdout)
        found = [[[ref["slug"], ref["url"]] for ref in pr_refs.refs(texts, directory)] for texts, directory in PARITY]
        self.assertEqual(found, expected)
        self.assertIn([["infinito-nexus/gui#108", "https://github.com/infinito-nexus/gui/pull/108"]], found)

    def test_a_gh_pr_merge_call_pins_the_head_it_names_and_nothing_else_does(self):
        self.assertEqual(pr_refs.pinned(f"gh pr merge 44 --repo a/b --match-head-commit {PIN.upper()}", ""), {"a/b#44": PIN})
        self.assertEqual(pr_refs.pinned(f"cd /x && gh pr merge 108 --match-head-commit={HEAD} --squash", HOME), {"infinito-nexus/gui#108": HEAD})
        self.assertEqual(pr_refs.pinned(f"gh pr view 44 -R a/b --match-head-commit {PIN}", ""), {})
        self.assertEqual(pr_refs.pinned("gh pr merge 44 -R a/b --match-head-commit main", ""), {})
        self.assertEqual(pr_refs.pinned("gh pr merge 44 -R a/b", ""), {})

    def test_a_wanted_ref_passes_only_with_strict_parts_and_a_hex_sha(self):
        self.assertEqual(pr_refs.wanted_ref({"repo": "a/b", "number": 44, "sha": PIN}), {"owner": "a", "repo": "b", "number": 44, "sha": PIN})
        self.assertEqual(pr_refs.wanted_ref({"repo": "a.b/c_d-e", "number": 1, "sha": ""})["repo"], "c_d-e")

    def test_negative_control_a_malformed_wanted_ref_is_refused(self):
        for raw in (
            {"repo": "../x", "number": 1, "sha": ""}, {"repo": "a/..", "number": 1, "sha": ""}, {"repo": "a b/c", "number": 1, "sha": ""}, {"repo": "a/b/c", "number": 1, "sha": ""},
            {"repo": "a/b", "number": 0, "sha": ""}, {"repo": "a/b", "number": 12345678, "sha": ""}, {"repo": "a/b", "number": True, "sha": ""}, {"repo": "a/b", "number": "1", "sha": ""},
            {"repo": "a/b", "number": 1, "sha": "main"}, {"repo": "a/b", "number": 1, "sha": "abc"}, {"repo": "a/b", "number": 1}, {"repo": "a/b", "number": 1, "sha": "", "x": 1}, "a/b#1",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(pr_refs.wanted_ref(raw))

    def test_the_cache_key_is_owner_repo_at_base_dot_dot_dot_sha_with_the_repo_lowercased(self):
        self.assertEqual(pr_refs.diff_key("Infinito-Nexus", "GUI", "main", HEAD), f"infinito-nexus/gui@main...{HEAD}")
        self.assertEqual(pr_refs.pr_key("A", "B", 7), "a/b#7")

    def test_a_file_past_400_lines_or_past_the_budget_keeps_its_counts_without_the_patch(self):
        small = {"path": "a", "additions": 1, "deletions": 0, "patch": "\n".join(["x"] * 300)}
        big = {"path": "b", "additions": 401, "deletions": 0, "patch": "\n".join(["x"] * 401)}
        kept, used = pr_refs.cap([small, big, small, small], 700)
        self.assertEqual([(file["path"], file["capped"], bool(file["patch"])) for file in kept], [("a", False, True), ("b", True, False), ("a", False, True), ("a", True, False)])
        self.assertEqual((used, kept[1]["additions"]), (600, 401))
        self.assertEqual(pr_refs.cap([{**small, "patch": "\n".join(["x"] * 400)}], pr_refs.CARD_LINES)[0][0]["capped"], False)


class TestSync(SyncCase):
    def test_a_wanted_ref_runs_pulls_then_compare_and_maps_the_files_to_the_viewer_format(self):
        gh = FakeGh({"a/b#44": HEAD}, {})
        written = self.sync([{"repo": "a/b", "number": 44, "sha": ""}], gh, NOW)
        self.assertEqual(gh.calls, [["api", "repos/a/b/pulls/44"], ["api", f"repos/a/b/compare/main...{HEAD}"]])
        self.assertEqual(written["heads"], {"a/b#44": {"base": "main", "sha": HEAD, "t": NOW}})
        files = written["diffs"][f"a/b@main...{HEAD}"]["files"]
        anchor = hashlib.sha256(b"src/app.py").hexdigest()
        self.assertEqual(files[0], {"path": "src/app.py", "status": "M", "additions": 3, "deletions": 1, "patch": "@@ -1,2 +1,2 @@\n-old\n+new\n ctx", "capped": False, "url": f"https://github.com/a/b/pull/44/files#diff-{anchor}"})
        self.assertEqual([(file["path"], file["status"], file["patch"], file["capped"]) for file in files[1:]], [("logo.png", "A", "", False), ("big.txt", "A", "", True)])
        self.assertEqual(json.loads((self.out / github_diffs.OUTPUT).read_text(encoding="utf-8")), written)

    def test_a_pinned_ref_compares_against_the_pinned_sha(self):
        gh = FakeGh({"a/b#44": MOVED}, {})
        written = self.sync([{"repo": "a/b", "number": 44, "sha": PIN}], gh, NOW)
        self.assertEqual(gh.calls[1], ["api", f"repos/a/b/compare/main...{PIN}"])
        self.assertEqual((list(written["diffs"]), written["heads"]["a/b#44"]["sha"]), ([f"a/b@main...{PIN}"], MOVED))

    def test_a_fetched_sha_is_never_fetched_again_and_the_head_is_read_again_after_head_seconds(self):
        gh = FakeGh({"a/b#44": HEAD}, {})
        raw = [{"repo": "a/b", "number": 44, "sha": ""}]
        self.sync(raw, gh, NOW)
        self.sync(raw, gh, NOW + 300)
        self.assertEqual(len(gh.calls), 2)
        self.sync(raw, gh, NOW + github_diffs.HEAD_SECONDS)
        self.assertEqual(gh.calls[2:], [["api", "repos/a/b/pulls/44"]])
        gh.heads["a/b#44"] = MOVED
        written = self.sync(raw, gh, NOW + 2 * github_diffs.HEAD_SECONDS)
        self.assertEqual(gh.calls[4:], [["api", f"repos/a/b/compare/main...{MOVED}"]])
        self.assertEqual(list(written["diffs"]), [f"a/b@main...{MOVED}"])

    def test_negative_control_without_a_fresh_head_every_run_reads_the_head_again(self):
        gh = FakeGh({"a/b#44": HEAD}, {})
        raw = [{"repo": "a/b", "number": 44, "sha": ""}]
        with mock.patch.object(github_diffs, "HEAD_SECONDS", 0):
            self.sync(raw, gh, NOW)
            self.sync(raw, gh, NOW + 1)
        self.assertEqual(len(gh.calls), 3)

    def test_an_unreadable_repo_stores_the_gh_error_and_waits_ten_minutes_before_it_retries(self):
        gh = FakeGh({}, {"repos/a/private/pulls/3": "gh: Not Found (HTTP 404)", "repos/a/private/issues/3": "gh: Not Found (HTTP 404)"})
        raw = [{"repo": "a/private", "number": 3, "sha": ""}]
        written = self.sync(raw, gh, NOW)
        self.assertEqual((written["errors"], written["issues"]), ({"a/private#3": {"error": "gh: Not Found (HTTP 404)", "t": NOW}}, {}))
        self.sync(raw, gh, NOW + pr_refs.RETRY_SECONDS - 1)
        self.assertEqual(len(gh.calls), 2)
        again = self.sync(raw, gh, NOW + pr_refs.RETRY_SECONDS)
        self.assertEqual((len(gh.calls), again["errors"]["a/private#3"]["t"]), (4, NOW + pr_refs.RETRY_SECONDS))

    def test_a_shorthand_naming_a_plain_issue_is_kept_as_an_issue_never_as_an_error_and_never_fetched_again(self):
        gh = FakeGh({}, {"repos/a/b/pulls/7": "gh: Not Found (HTTP 404)"})
        raw = [{"repo": "a/b", "number": 7, "sha": ""}]
        written = self.sync(raw, gh, NOW)
        self.assertEqual(gh.calls, [["api", "repos/a/b/pulls/7"], ["api", "repos/a/b/issues/7"]])
        self.assertEqual((written["errors"], written["issues"]), ({}, {"a/b#7": {"t": NOW}}))
        self.sync(raw, gh, NOW + 2 * pr_refs.RETRY_SECONDS)
        self.assertEqual(len(gh.calls), 2)

    def test_negative_control_a_404_on_a_pull_request_listed_as_one_by_issues_stays_an_error(self):
        gh = FakeGh({}, {"repos/a/b/pulls/7": "gh: Not Found (HTTP 404)"})
        with mock.patch.object(FakeGh, "__call__", lambda self, argv: (self.calls.append(argv), (None, self.failures[argv[1]]) if argv[1] in self.failures else ({"number": 7, "pull_request": {}}, ""))[1]):
            written = self.sync([{"repo": "a/b", "number": 7, "sha": ""}], gh, NOW)
        self.assertEqual((written["errors"]["a/b#7"]["error"], written["issues"]), ("gh: Not Found (HTTP 404)", {}))

    def test_negative_control_a_malformed_ref_is_never_fetched_and_an_unwanted_one_is_dropped(self):
        gh = FakeGh({"a/b#44": HEAD}, {})
        self.sync([{"repo": "a/b", "number": 44, "sha": ""}], gh, NOW)
        written = self.sync([{"repo": "../x", "number": 1, "sha": ""}, {"repo": "a/b", "number": "44; rm", "sha": ""}, "a/b#44"], gh, NOW + 1)
        self.assertEqual(len(gh.calls), 2)
        self.assertEqual((written["heads"], written["diffs"], written["errors"]), ({}, {}, {}))

    def test_a_malformed_github_answer_is_an_error_and_not_a_diff(self):
        gh = FakeGh({"a/b#44": "not-a-sha"}, {})
        written = self.sync([{"repo": "a/b", "number": 44, "sha": ""}], gh, NOW)
        self.assertEqual((len(gh.calls), written["errors"]["a/b#44"]["error"]), (1, "gh: unexpected answer to the pull request"))


STUB = """#!{python}
import json, os, sys
with open(os.environ["STUB_RECORD"], "a", encoding="utf-8") as record:
    record.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[2].endswith("/pulls/9"):
    sys.stderr.write("gh: Not Found (HTTP 404)\\n")
    sys.exit(1)
print(json.dumps({{"base": {{"ref": "main"}}, "head": {{"sha": "{head}"}}, "files": []}}))
"""


class TestGhRest(SyncCase):
    def test_the_host_runs_gh_api_without_a_shell_and_reads_its_json_or_its_first_error_line(self):
        bin_dir = self.out / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "gh"
        stub.write_text(STUB.format(python=sys.executable, head=HEAD), encoding="utf-8")
        stub.chmod(0o755)
        record = self.out / "record.jsonl"
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir), "STUB_RECORD": str(record)}):
            found = sampler.gh_rest(["api", "repos/a/b/pulls/44"])
            failed = sampler.gh_rest(["api", "repos/a/b/pulls/9"])
        self.assertEqual(found, ({"base": {"ref": "main"}, "head": {"sha": HEAD}, "files": []}, ""))
        self.assertEqual(failed, (None, "gh: Not Found (HTTP 404)"))
        self.assertEqual([json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()], [["api", "repos/a/b/pulls/44"], ["api", "repos/a/b/pulls/9"]])

    def test_negative_control_a_hub_that_does_not_answer_leaves_the_diffs_as_they_are(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with mock.patch.object(sampler, "gh_rest", side_effect=AssertionError("gh must not run")), mock.patch("sys.stderr"):
            sampler.pr_diffs(self.out, port)
        self.assertFalse((self.out / github_diffs.OUTPUT).exists())


class BusyHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(0.5)
        body = json.dumps({"refs": [{"repo": "a/b", "number": 44, "sha": ""}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return None


class TestWantedOfABusyHub(unittest.TestCase):
    def test_the_client_waits_for_a_hub_that_builds_its_deck_longer_than_a_poll_may_take(self):
        with http.server.HTTPServer(("127.0.0.1", 0), BusyHub) as hub:
            served = threading.Thread(target=hub.handle_request)
            served.start()
            with mock.patch.object(github_diffs.hub_api, "SLACK", 0.1):
                found = github_diffs.wanted(hub.server_address[1])
            served.join(10)
        self.assertEqual(found, [{"repo": "a/b", "number": 44, "sha": ""}])


if __name__ == "__main__":
    unittest.main()
