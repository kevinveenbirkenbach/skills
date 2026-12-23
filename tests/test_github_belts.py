from __future__ import annotations

import datetime
import importlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

importlib.import_module("hub_support")

facts = importlib.import_module("github_belts")
NOW = 1_800_000_000.0
DAY = 86400
CORE = "infinito-nexus/core"
SKILLS = "Co-Authored-By: Skills <skills@example.org>"
DOCS = "Co-Authored-By: Docs <docs@example.org>"


def iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.UTC).isoformat().replace("+00:00", "Z")


def oid(digit: int) -> str:
    return f"{digit:x}" * 40


class GitHub:
    """Args:
        branches: per owner/name the commits of its default branch, newest first, each (oid, time, message).
        size: the commits a history page holds.
    """

    def __init__(self, branches: dict[str, list[tuple[str, float, str]]], size: int):
        self.branches = branches
        self.size = size
        self.failure = ""
        self.asked: list[list[str]] = []

    def history(self, chain: list[tuple[str, float, str]], cursor: int) -> dict:
        page = chain[cursor:cursor + self.size]
        more = cursor + self.size < len(chain)
        nodes = [{"oid": name, "committedDate": iso(ts), "message": message} for name, ts, message in page]
        return {"oid": chain[0][0], "history": {"pageInfo": {"hasNextPage": more, "endCursor": str(cursor + self.size) if more else None}, "nodes": nodes}}

    def __call__(self, body: dict) -> tuple[dict | None, str]:
        found = body["variables"]
        names = [f"{found[f'o{at}']}/{found[f'n{at}']}" for at in range(len([key for key in found if key.startswith("o")]))]
        self.asked.append(names)
        if self.failure:
            return None, self.failure
        data: dict = {"rateLimit": {"remaining": 5000}}
        for at, name in enumerate(names):
            chain, cursor, tip = self.branches.get(name), int(found[f"c{at}"] or 0), found.get(f"t{at}")
            if chain is None:
                data[f"r{at}"] = None
            elif tip is None:
                data[f"r{at}"] = {"defaultBranchRef": {"target": self.history(chain, cursor)} if chain else None}
            else:
                start = next((index for index, (name_, _ts, _message) in enumerate(chain) if name_ == tip), None)
                data[f"r{at}"] = {"object": None if start is None else self.history(chain[start:], cursor)}
        return {"data": data}, ""


class TestGithubBelts(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.out = Path(scratch.name)

    def sync(self, github: GitHub, repos: list[str], now: float) -> tuple[list[str], list[str]]:
        kept = facts.sync(facts.Sampler(self.out, {name: "ADMIN" for name in repos}, github, now, self.read, self.write))
        found, unknown = facts.commit_facts(kept, now)
        stored, unknown_stored = facts.commit_facts(self.read(self.out / facts.OUTPUT), now)
        self.assertEqual((sorted(stored), unknown_stored), (sorted(found), unknown))
        return sorted(lines for _ts, lines in found), unknown

    def read(self, path: Path) -> object:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def write(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")

    def test_only_commits_github_reports_on_the_default_branch_count_with_their_co_authored_by_lines(self):
        branch = [(oid(3), NOW - DAY, f"feat: c\n\n{SKILLS}"), (oid(2), NOW - 2 * DAY, "chore: none"), (oid(1), NOW - 3 * DAY, f"feat: a\n\nbody\n{DOCS}\nSigned-off-by: T <t@x>")]
        github = GitHub({CORE: branch, "agent/junk": [(oid(9), NOW, f"feat: junk\n\n{SKILLS}")]}, 100)
        self.assertEqual(self.sync(github, [CORE], NOW), ([DOCS, SKILLS], []))
        github.branches[CORE] = [(oid(4), NOW - 100, f"feat: rewritten\n\n{SKILLS}")]
        self.assertEqual(self.sync(github, [CORE], NOW + facts.FRESH), ([SKILLS], []))

    def test_a_new_commit_on_top_is_read_down_to_the_last_known_tip_and_added(self):
        github = GitHub({CORE: [(oid(2), NOW - DAY, f"b\n\n{DOCS}"), (oid(1), NOW - 2 * DAY, f"a\n\n{SKILLS}")]}, 1)
        self.assertEqual(self.sync(github, [CORE], NOW), ([DOCS, SKILLS], []))
        github.branches[CORE].insert(0, (oid(3), NOW, f"c\n\n{SKILLS}"))
        github.asked.clear()
        self.assertEqual(self.sync(github, [CORE], NOW + facts.FRESH), ([DOCS, SKILLS, SKILLS], []))
        self.assertEqual(len(github.asked), 2)

    def test_a_failed_query_keeps_the_last_known_facts_and_names_the_repository_unknown(self):
        github = GitHub({CORE: [(oid(1), NOW - DAY, f"a\n\n{SKILLS}")]}, 100)
        self.assertEqual(self.sync(github, [CORE], NOW), ([SKILLS], []))
        github.failure = "HTTP 502"
        self.assertEqual(self.sync(github, [CORE], NOW + facts.FRESH), ([SKILLS], [CORE]))
        github.failure = ""
        self.assertEqual(self.sync(github, [CORE], NOW + facts.FRESH + 1), ([SKILLS], []))

    def test_a_repository_github_sends_no_history_for_is_unknown_and_never_counted_as_empty(self):
        github = GitHub({}, 100)
        self.assertEqual(self.sync(github, [CORE], NOW), ([], [CORE]))
        github.branches[CORE] = []
        self.assertEqual(self.sync(github, [CORE], NOW + 1), ([], []))

    def test_a_future_dated_commit_time_is_kept_as_the_time_of_the_run_that_first_saw_it(self):
        github = GitHub({CORE: [(oid(2), NOW + 365 * DAY, f"b\n\n{DOCS}"), (oid(1), NOW - DAY, f"a\n\n{SKILLS}")]}, 100)
        self.sync(github, [CORE], NOW)
        github.branches[CORE].insert(0, (oid(3), NOW + 10, "c"))
        kept = facts.sync(facts.Sampler(self.out, {CORE: "ADMIN"}, github, NOW + facts.FRESH, self.read, self.write))
        self.assertEqual(sorted(facts.commit_facts(kept, NOW + facts.FRESH)[0]), [(NOW - DAY, SKILLS), (NOW, DOCS)])

    def test_a_long_branch_is_read_page_by_page_over_runs_and_is_unknown_until_read_whole(self):
        branch = [(oid(digit), NOW - digit * DAY, f"m{digit}\n\n{SKILLS}") for digit in range(1, 6)]
        github = GitHub({CORE: branch}, 2)
        with mock.patch.object(facts, "REQUESTS", 1):
            self.assertEqual(self.sync(github, [CORE], NOW), ([], [CORE]))
            self.assertEqual(self.sync(github, [CORE], NOW + 1), ([], [CORE]))
            self.assertEqual(self.sync(github, [CORE], NOW + 2), ([SKILLS] * 5, []))

    def test_a_repository_read_whole_within_fresh_is_not_asked_again(self):
        github = GitHub({CORE: [(oid(1), NOW - DAY, f"a\n\n{SKILLS}")]}, 100)
        self.sync(github, [CORE], NOW)
        github.asked.clear()
        self.sync(github, [CORE], NOW + facts.FRESH - 1)
        self.assertEqual(github.asked, [])
        self.sync(github, [CORE], NOW + facts.FRESH)
        self.assertEqual(github.asked, [[CORE]])

    def test_facts_read_whole_longer_than_stale_ago_are_unknown(self):
        github = GitHub({CORE: [(oid(1), NOW - DAY, f"a\n\n{SKILLS}")]}, 100)
        kept = facts.sync(facts.Sampler(self.out, {CORE: "ADMIN"}, github, NOW, self.read, self.write))
        self.assertEqual(facts.commit_facts(kept, NOW + facts.STALE)[1], [])
        self.assertEqual(facts.commit_facts(kept, NOW + facts.STALE + 1)[1], [CORE])

    def test_facts_of_another_shape_are_refused(self):
        for raw in (None, {"version": facts.VERSION + 1, "repos": {}}, {"version": facts.VERSION, "repos": []}):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                facts.commit_facts(raw, NOW)

    def test_a_trailer_credits_only_the_agent_it_names_exactly(self):
        messages = [f"feat: a\n\nCo-Authored-By: {name} <n@x>" for name in ("Stage 2.0", "Stage")] + ["docs: d\n\nco-authored-by: Stage", "x Co-Authored-By: Stage"]
        self.assertEqual(facts.trailer_commits(messages, "Stage"), 2)
        self.assertEqual(facts.trailer_commits(messages, "Stage 2.0"), 1)
        self.assertEqual(facts.trailer_lines("feat: x\n\nbody\nCo-Authored-By: A <a@x>\nSigned-off-by: B <b@x>"), "Co-Authored-By: A <a@x>")


if __name__ == "__main__":
    unittest.main()
