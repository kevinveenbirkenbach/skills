from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import unittest
from unittest import mock

from merge_fixture import (
    URL,
    MergeFixture,
    approval,
    committing,
    config,
    signing,
    staged_tree,
)
from test_hub_operator_tasks import git

BRANCH = "feature/iam"
REF = f"refs/heads/{BRANCH}"
HEAD = "ab" * 20


def listed(*lines: str) -> subprocess.CompletedProcess:
    """Args:
        lines: what git ls-remote prints, each "<id>\\t<ref>".

    Returns:
        Its run with exit code 0.
    """
    return subprocess.CompletedProcess([], 0, "".join(f"{line}\n" for line in lines).encode(), b"")


def heads(branch_head: str, default_head: str):
    """Returns:
        A remote_head() stand-in that names branch_head for BRANCH of URL
        and default_head for URL's default HEAD, and fails for anything
        else.
    """
    return lambda url, branch: {(URL, BRANCH): branch_head, (URL, ""): default_head}[(url, branch)]


class TestUpstreamBranch(MergeFixture):
    def allow(self, *entries: str) -> None:
        self.allowlist.write_text(json.dumps(list(entries)), encoding="utf-8")

    def test_an_old_allowlist_of_urls_still_counts_each_default_head_and_a_branch_counts_only_through_one_entry_binding_its_head(self):
        asked = []
        with mock.patch.object(staged_tree, "remote_head", lambda url, branch: asked.append((url, branch)) or self.side):
            self.assertEqual(staged_tree.counted_upstream(self.repo, self.ledger, URL, ""), f"{URL} {self.side}")
            unbound = (f"{URL} {BRANCH}", f"{URL} {BRANCH} main", f"{URL} {BRANCH} {self.side[:12]}", f"{URL} * {self.side}", f"{URL}  {BRANCH} {self.side}")
            for entries, count in ((unbound, 0), ((f"{URL} {BRANCH} {self.side}", f"{URL} {BRANCH} {self.main}"), 2)):
                self.allow(URL, *entries)
                with self.subTest(entries=entries), self.assertRaisesRegex(signing.Refused, re.escape(f"the allowlist binds {count} heads to {URL} {BRANCH}")):
                    staged_tree.counted_upstream(self.repo, self.ledger, URL, BRANCH)
            self.allow(f"{URL} {BRANCH} {self.side}")
            self.assertEqual(staged_tree.counted_upstream(self.repo, self.ledger, URL, BRANCH), f"{URL} {BRANCH} {self.side}")
            for branch in ("", "main", f"{BRANCH}/x", "feature", BRANCH.upper()):
                with self.subTest(branch=branch), self.assertRaises(signing.Refused):
                    staged_tree.counted_upstream(self.repo, self.ledger, URL, branch)
        self.assertEqual(asked, [(URL, ""), (URL, BRANCH)])

    def test_the_branch_head_is_read_with_ls_remote_of_exactly_its_ref_under_the_safety_of_the_default_head(self):
        decoys = (f"{'cd' * 20}\trefs/heads/x/{REF}", f"{'cd' * 20}\tHEAD", f"{'cd' * 20}\trefs/remotes/fork/{BRANCH}")
        with mock.patch.object(subprocess, "run", return_value=listed(*decoys, f"{HEAD}\t{REF}")) as run:
            self.assertEqual(staged_tree.remote_head(URL, BRANCH), HEAD)
        command, options = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual((command[-3:], options["cwd"], options["env"]["GIT_TERMINAL_PROMPT"], options["stdin"]), (["ls-remote", URL, REF], "/", "0", subprocess.DEVNULL))
        for setting in ("protocol.allow=never", "protocol.https.allow=always", "credential.helper=", "http.sslVerify=true"):
            self.assertLess(command.index(setting), command.index("ls-remote"), setting)

    def test_no_head_two_heads_a_foreign_url_a_bad_branch_or_a_failed_call_is_refused(self):
        answers = {"no head": listed(), "only a longer ref": listed(f"{HEAD}\trefs/heads/x/{REF}"), "only the default head": listed(f"{HEAD}\tHEAD"),
                   "two heads": listed(f"{HEAD}\t{REF}", f"{'cd' * 20}\t{REF}"), "one head twice": listed(f"{HEAD}\t{REF}", f"{HEAD}\t{REF}"),
                   "no object id": listed(f"{REF}\t{REF}"), "exit 128": subprocess.CompletedProcess([], 128, f"{HEAD}\t{REF}\n".encode(), b"fatal: unable to access"),
                   "unreachable": OSError("network is unreachable"), "timeout": subprocess.TimeoutExpired("git", staged_tree.REMOTE_SECONDS)}
        for name, answer in answers.items():
            with self.subTest(case=name), mock.patch.object(subprocess, "run", side_effect=[answer]), self.assertRaisesRegex(signing.Refused, re.escape(f"git ls-remote {URL}")):
                staged_tree.remote_head(URL, BRANCH)
        foreign = [(url, BRANCH) for url in ("http://github.com/example-owner/example-repo", "git@github.com:example-owner/example-repo", "file:///tmp/repo", "https://example.com/owner/repo")]
        named = [(URL, branch) for branch in ("-x", "a b", "x*", "x?", "[x]", "../x", "/x", ".x", "x\N{RIGHT-TO-LEFT OVERRIDE}y", "x\ny", "~x", "x:y", "é", "x" * 201,
                                              "a..b", "a/../b", "x.lock", "a/x.lock/b", "x/", "x.", "a//b", "a/.b", "refs/heads/x", "HEAD")]
        for url, branch in foreign + named:
            with self.subTest(url=url, branch=branch), mock.patch.object(subprocess, "run") as run, self.assertRaises(signing.Refused):
                staged_tree.remote_head(url, branch)
            run.assert_not_called()

    def test_a_side_below_the_allowlisted_branch_head_earns_the_resolution_view_and_one_beyond_it_or_unlisted_names_its_first_gap(self):
        commit = self.merged()
        self.approve(self.main)
        later = self.commit_tree([self.side], "later.txt", "later\n")
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            shown = self.requested(commit, URL, later, BRANCH)
        self.assertEqual(("view" in shown, "upstream" in shown, [entry["path"] for entry in shown["diff"]]), (False, False, ["conf.txt", "side.txt"]))
        self.assertIn(f"the allowlist binds 0 heads to {URL} {BRANCH}", errors.getvalue())
        self.assertIn(f"the first-parent view, as {self.side} is no commit the ledger approved", errors.getvalue())
        self.allow(URL, f"{URL} {BRANCH} {self.side}")
        shown = self.requested(commit, URL, later, BRANCH)
        self.assertEqual((shown["view"], shown["upstream"], [entry["path"] for entry in shown["diff"]]), (signing.RESOLUTION, f"{URL} {BRANCH} {self.side}", ["conf.txt"]))
        base = git(self.repo, "rev-parse", f"{self.side}~1").strip()
        self.allow(URL, f"{URL} {BRANCH} {base}")
        shown = self.requested(commit, URL, later, BRANCH)
        self.assertEqual(("view" in shown, "upstream" in shown, [entry["path"] for entry in shown["diff"]]), (False, False, ["conf.txt", "side.txt"]))
        self.assertIn(staged_tree.gap_reason(self.repo, self.parents, self.side, f"{URL} {BRANCH} {base}"), shown["notes"])
        self.assertEqual(self.view_of(self.side, f"{URL} {BRANCH} {self.side}"), (signing.RESOLUTION, ""))
        self.assertEqual(self.view_of(later, f"{URL} {BRANCH} {self.side}"), ("", later))
        with self.assertRaisesRegex(signing.Refused, re.escape(f"fetch {URL} {BRANCH} first")):
            self.view_of(self.side, f"{URL} {BRANCH} {'0' * 40}")

    def test_past_the_bound_head_the_oldest_uncovered_commit_is_named_and_only_a_branch_gap_asks_to_raise_the_entry(self):
        self.approve(self.main)
        first = self.commit_tree([self.side], "first.txt", "first\n")
        tip = self.commit_tree([first], "tip.txt", "tip\n")
        self.assertEqual((self.view_of(tip, f"{URL} {BRANCH} {self.side}"), self.view_of(tip)), (("", first), ("", tip)))
        said = "the first-parent view, as {} is no commit the ledger approved with its whole side and is no ancestor of {} in {}"
        cases = {"branch side": (first, f"{URL} {BRANCH} {self.side}", said.format(first, self.side, f"{URL} {BRANCH}") + "; raise its allowlist entry to a head that holds it"),
                 "branch first parent": (self.main, f"{URL} {BRANCH} {self.side}", said.format(self.main, self.side, f"{URL} {BRANCH}")),
                 "url only": (first, f"{URL} {self.side}", said.format(first, self.side, URL))}
        for name, (gap, upstream, reason) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(staged_tree.gap_reason(self.repo, f"{self.main} {tip}", gap, upstream), reason)

    def test_an_upstream_branch_without_its_upstream_is_refused_before_anything_counts(self):
        commit = self.merged()
        self.allow(URL, f"{URL} {BRANCH} {self.side}")
        with self.assertRaisesRegex(signing.Refused, "--upstream-branch names a branch of --upstream"):
            self.requested(commit, None, HEAD, BRANCH)

    def test_a_commit_refuses_a_branch_head_moved_off_the_reviewed_one_and_takes_one_that_descends_from_it(self):
        self.approve(self.main)
        bound = {"upstream": f"{URL} {BRANCH} {self.side}"}
        later = self.commit_tree([self.side], "later.txt", "later\n")
        rewound = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        entry = [f"{URL} {BRANCH} {self.side}"]
        moves = {"rewound": (rewound, "request a new review", entry), "sideways": (self.main, "request a new review", entry),
                 "not fetched": ("0" * 40, re.escape(f"fetch {URL} {BRANCH} first"), entry), "branch entry removed, URL kept": (later, "binds 0 heads", [URL]),
                 "entry raised past the review": (later, "binds another head than the reviewed", [URL, f"{URL} {BRANCH} {later}"]),
                 "second head added beside the review's": (later, "binds 2 heads", [*entry, f"{URL} {BRANCH} {later}"])}
        for number, (name, (moved, reason, entries)) in enumerate(moves.items(), 1):
            review_id = f"{number:x}" * 16
            self.allow(*entries)
            with self.subTest(case=name), mock.patch.object(staged_tree, "remote_head", heads(moved, later)), self.assertRaisesRegex(signing.Refused, reason):
                approval.commit_reviewed(self.args(review_id, self.card(review_id, bound, signing.RESOLUTION), ""), self.masking, config, self.ledger)
        self.allow(f"{URL} {BRANCH} {self.side}")
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), set(committing.recorded_commits(self.ledger))), (self.main, {self.main}))
        with mock.patch.object(staged_tree, "remote_head", heads(later, rewound)):
            done = approval.commit_reviewed(self.args("f" * 16, self.card("f" * 16, bound, signing.RESOLUTION), ""), self.masking, config, self.ledger)
        commit = git(self.repo, "rev-parse", "main").strip()
        self.assertTrue(done.startswith(f"committed {commit}"), done)
        self.assertEqual(git(self.repo, "rev-list", "--parents", "-n", "1", commit).split(), [commit, self.main, self.side])
        self.assertEqual(committing.recorded_commits(self.ledger)[commit]["upstream"], bound["upstream"])


if __name__ == "__main__":
    unittest.main()
