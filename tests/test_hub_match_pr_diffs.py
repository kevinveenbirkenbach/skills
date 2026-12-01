"""Exercise requirement 135 in the hub: the wanted pull request refs of the open Match cards, served to the host GitHub
client only, and the stored diffs reaching the card payload with their state, moved head and per-card cap."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from kvb_orchestrator import prdiffs

HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MOVED = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
PIN = "abcdef1234567"
MERGE = f"gh pr merge 44 --repo a/b --match-head-commit {PIN}"
VIEWS = "gh pr view 7 -R c/d && gh pr view 9 -R e/f"
GUARD = {"X-Kvb-Orchestrator": "1"}


def diff_file(path: str, lines: int) -> dict:
    return {"path": path, "status": "M", "additions": lines, "deletions": 0, "patch": "\n".join(["+x"] * lines), "capped": False, "url": f"https://github.com/a/b/pull/44/files#diff-{path}"}


def stored(heads: dict, diffs: dict, errors: dict) -> dict:
    return {"version": prdiffs.VERSION, "t": 1, "heads": heads, "diffs": diffs, "errors": errors}


class PrDiffCase(HubCase):
    def setUp(self):
        super().setUp()
        rows = {
            "operator/merge-ab": {"title": MERGE, "workdir": "/repo", "description": "merge the a/b PR", "check": "done", "roles": {"Skills": "A", "Operator": "R"}},
            "operator/view-two": {"title": VIEWS, "workdir": "/repo", "description": "read two PRs", "check": "done", "roles": {"Skills": "A", "Operator": "R"}},
            "operator/plain": {"title": "make test", "workdir": "/repo", "description": "run the tests", "check": "done", "roles": {"Skills": "A", "Operator": "R"}},
        }
        self.write_council({"rasci.json": rows})
        (self.kept / "github").mkdir()

    def store(self, data: dict) -> None:
        (self.kept / "github" / prdiffs.DIFFS_FILE).write_text(json.dumps(data), encoding="utf-8")

    def cards(self) -> dict[str, dict]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return {card["id"]: card for card in json.loads(body)["cards"]}

    def wanted(self, headers: dict[str, str]) -> tuple[int, bytes]:
        status, _, body = self.call("GET", "/api/github/wanted", None, {"Host": self.host, **headers})
        return status, body


class TestWanted(PrDiffCase):
    def test_the_hub_lists_every_pull_request_and_pin_its_open_cards_name(self):
        status, body = self.wanted(GUARD)
        self.assertEqual(status, 200, body)
        refs = json.loads(body)["refs"]
        self.assertCountEqual(refs, [{"repo": "a/b", "number": 44, "sha": PIN}, {"repo": "c/d", "number": 7, "sha": ""}, {"repo": "e/f", "number": 9, "sha": ""}])

    def test_negative_control_the_page_or_a_foreign_origin_gets_no_list(self):
        for headers in ({}, {**GUARD, "Origin": f"http://{self.host}"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.wanted(headers)[0], 403)


class TestCardPayload(PrDiffCase):
    def test_before_a_sync_every_reference_loads_and_a_card_without_one_is_unchanged(self):
        cards = self.cards()
        self.assertEqual([(diff["slug"], diff["state"]) for diff in cards["operator:operator/merge-ab"]["pr_diffs"]], [("a/b#44", "loading")])
        self.assertEqual([diff["slug"] for diff in cards["operator:operator/view-two"]["pr_diffs"]], ["c/d#7", "e/f#9"])
        self.assertNotIn("pr_diffs", cards["operator:operator/plain"])

    def test_a_stored_diff_reaches_the_card_with_the_pinned_range_the_moved_head_and_the_gh_error(self):
        self.store(stored(
            {"a/b#44": {"base": "main", "sha": MOVED, "t": 1}, "c/d#7": {"base": "dev", "sha": HEAD, "t": 1}},
            {f"a/b@main...{PIN}": {"files": [diff_file("src/app.py", 2)], "t": 1}, f"c/d@dev...{HEAD}": {"files": [diff_file("README.md", 1), {"path": "evil", "url": "https://evil.example/"}], "t": 1}},
            {"e/f#9": {"error": "gh: Not Found (HTTP 404)", "t": 1}},
        ))
        cards = self.cards()
        merge = cards["operator:operator/merge-ab"]["pr_diffs"][0]
        self.assertEqual({key: merge[key] for key in ("slug", "url", "pinned", "base", "head", "moved", "state", "error")}, {
            "slug": "a/b#44", "url": "https://github.com/a/b/pull/44", "pinned": PIN, "base": "main", "head": MOVED, "moved": True, "state": "ready", "error": "",
        })
        self.assertEqual(merge["files"], [diff_file("src/app.py", 2)])
        two = cards["operator:operator/view-two"]["pr_diffs"]
        self.assertEqual([(diff["state"], diff["moved"], [file["path"] for file in diff["files"]], diff["error"]) for diff in two], [("ready", False, ["README.md"], ""), ("error", False, [], "gh: Not Found (HTTP 404)")])

    def test_negative_control_a_diff_of_another_head_is_not_shown_as_the_pinned_one(self):
        self.store(stored({"a/b#44": {"base": "main", "sha": MOVED, "t": 1}}, {f"a/b@main...{MOVED}": {"files": [diff_file("src/app.py", 2)], "t": 1}}, {}))
        merge = self.cards()["operator:operator/merge-ab"]["pr_diffs"][0]
        self.assertEqual((merge["state"], merge["files"], merge["moved"]), ("loading", [], True))


class TestCaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def shown(self, files: dict[str, list[dict]], card: dict) -> dict:
        heads = {f"{slug}#1": {"base": "main", "sha": HEAD, "t": 1} for slug in files}
        diffs = {f"{slug}@main...{HEAD}": {"files": rows, "t": 1} for slug, rows in files.items()}
        (self.folder / prdiffs.DIFFS_FILE).write_text(json.dumps(stored(heads, diffs, {})), encoding="utf-8")
        return prdiffs.with_diffs([card], self.folder)[0]

    def test_files_past_3000_lines_per_card_keep_name_counts_and_link_without_the_patch(self):
        card = {"id": "c", "command": "gh pr view 1 -R a/b && gh pr view 1 -R c/d", "reason": "", "directory": "/repo"}
        first = [diff_file(f"a{index}", 400) for index in range(5)]
        second = [diff_file("b0", 401), diff_file("b1", 400), diff_file("b2", 400), diff_file("b3", 300), diff_file("b4", 200)]
        shown = self.shown({"a/b": first, "c/d": second}, card)
        files = [(file["path"], file["capped"], bool(file["patch"]), file["additions"], file["url"]) for diff in shown["pr_diffs"] for file in diff["files"]]
        capped = [(path, additions, url) for path, over, patch, additions, url in files if over and not patch]
        self.assertEqual(capped, [("b0", 401, diff_file("b0", 1)["url"]), ("b3", 300, diff_file("b3", 1)["url"])])
        self.assertEqual([path for path, over, patch, _, _ in files if patch and not over], ["a0", "a1", "a2", "a3", "a4", "b1", "b2", "b4"])

    def test_negative_control_a_github_card_gets_no_second_diff(self):
        card = {"id": "g", "github": True, "kind": "pr", "command": "gh pr view 1 -R a/b", "reason": "a/b#1", "directory": "/repo"}
        self.assertNotIn("pr_diffs", self.shown({"a/b": [diff_file("one", 1)]}, card))


if __name__ == "__main__":
    unittest.main()
