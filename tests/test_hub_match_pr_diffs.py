"""Exercise requirement 135 in the hub: the wanted pull request refs of the open Match cards, served to the host GitHub
client only, and the stored diffs reaching the card payload with their state, moved head and per-card cap."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import prdiffs
from kvb_orchestrator.seen import hunk_hashes

HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MOVED = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
PIN = "abcdef1234567"
MERGE = f"gh pr merge 44 --repo a/b --match-head-commit {PIN}"
VIEWS = "gh pr view 7 -R c/d && gh pr view 9 -R e/f"
VIEW = r'''gh pr view 7 --repo c/d --json author,comments --jq "{author: .author.login, comments: [.comments[] | {\"text\": .body}]}"'''
GUARD = {"X-Kvb-Orchestrator": "1"}
PATCH = "@@ -1,1 +1,1 @@\n-a\n+b"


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
        """Returns:
            Every card /api/match lists by id, its pull requests' files with
            the text /api/match/diff serves for it.
        """
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        cards = {card["id"]: card for card in json.loads(body)["cards"]}
        for card_id, card in cards.items():
            if "pr_diffs" in card:
                status, _, body = self.get(f"/api/match/diff?{urllib.parse.urlencode({'id': card_id})}")
                self.assertEqual(status, 200, body)
                card["pr_diffs"] = json.loads(body)["pr_diffs"]
        return cards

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


class TestWantedOfABusyHub(PrDiffCase):
    def live_ttl(self) -> float:
        return 60.0

    def test_the_client_gets_the_list_from_the_deck_the_browser_just_read_without_a_second_build(self):
        self.assertEqual(self.get("/api/match")[0], 200)
        with mock.patch.object(type(self.httpd.hub), "match_cards", side_effect=AssertionError("the deck was built again")):
            status, body = self.wanted(GUARD)
        self.assertEqual(status, 200, body)
        self.assertIn({"repo": "a/b", "number": 44, "sha": PIN}, json.loads(body)["refs"])


class TestAskOnAPullRequest(PrDiffCase):
    def test_an_ask_waits_for_the_diff_of_the_pull_request_it_names_unless_it_reads_or_comments(self):
        commands = {VIEW: False, "gh pr view 7 -R c/d --json mergeable": False, "gh pr comment 7 -R c/d --body 'read (all) of it; thanks'": False, "gh pr comment 7 -R c/d --body \"$(cat x)\"": True, "gh pr comment 7 -R c/d -F x": True, "gh pr comment 7 -R c/d --body-file=x": True, "gh pr comment 7 -R c/d '-F' x": True, "gh pr comment 7 -R c/d --body''-file x": True, "gh pr comment 7 -R c/d --body 'use -F here'": False, "gh pr comment 7 -R c/d --body x && git push": True, "gh pr comment 7 -R c/d --body 'thanks\n@dependabot recreate'": True, "gh pr comment 7 -R c/d ?Fnote.md": True, "gh pr comment 7 -R c/d --body 'why?'": False,
                    "gh pr checkout 7 -R c/d && git push origin HEAD:main": True, "gh pr review 7 -R c/d --approve": True, "gh pr mer\"\"ge 7 -R c/d": True, MERGE: True, f"{VIEW} && {MERGE}": True, "gh api graphql -f query='mutation{enablePullRequestAutoMerge}' # c/d#7": True}
        asked = [self.create_ask({**ASK, "command": command}) for command in commands]
        cards = self.cards()
        self.assertEqual([cards[f"ask:{ask_id}"]["wants_diff"] for ask_id in asked], list(commands.values()))
        self.assertEqual({cards[f"ask:{ask_id}"]["pr_diffs"][0]["state"] for ask_id in asked}, {"loading"})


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
        self.assertEqual(merge["files"], [{**diff_file("src/app.py", 2), "key": "a/b#44/src/app.py"}])
        two = cards["operator:operator/view-two"]["pr_diffs"]
        self.assertEqual([(diff["state"], diff["moved"], [file["path"] for file in diff["files"]], diff["error"]) for diff in two], [("ready", False, ["README.md"], ""), ("error", False, [], "gh: Not Found (HTTP 404)")])

    def test_a_reference_the_host_found_to_be_a_plain_issue_gets_no_diff_block(self):
        self.store({**stored({}, {}, {}), "issues": {"e/f#9": {"t": 1}}})
        self.assertEqual([diff["slug"] for diff in self.cards()["operator:operator/view-two"]["pr_diffs"]], ["c/d#7"])

    def test_negative_control_a_diff_of_another_head_is_not_shown_as_the_pinned_one(self):
        self.store(stored({"a/b#44": {"base": "main", "sha": MOVED, "t": 1}}, {f"a/b@main...{MOVED}": {"files": [diff_file("src/app.py", 2)], "t": 1}}, {}))
        merge = self.cards()["operator:operator/merge-ab"]["pr_diffs"][0]
        self.assertEqual((merge["state"], merge["files"], merge["moved"]), ("loading", [], True))


class TestCaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def shown(self, files: dict[str, list[dict]], card: dict, head: str = HEAD) -> dict:
        heads = {f"{slug}#1": {"base": "main", "sha": head, "t": 1} for slug in files}
        diffs = {f"{slug}@main...{head}": {"files": rows, "t": 1} for slug, rows in files.items()}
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

    def pr_card(self, head: str = HEAD, own: dict | None = None) -> tuple[dict, dict]:
        card = {"id": "c", "command": "gh pr view 1 -R a/b", "reason": "", "directory": "/repo", "hunks": own or {"own.py": ["h"]}}
        files = [{**diff_file("src/app.py", 1), "patch": PATCH}, {**diff_file("big.txt", 1), "patch": "", "capped": True}, {**diff_file("bin.dat", 1), "patch": ""}]
        return card, self.shown({"a/b": files}, card, head)

    def test_a_shown_pull_request_file_holds_its_hunks_under_its_key_and_an_unshown_one_one_hash_apart_from_the_cards(self):
        card, shown = self.pr_card()
        self.assertEqual([file["key"] for file in shown["pr_diffs"][0]["files"]], ["a/b#1/src/app.py", "a/b#1/big.txt", "a/b#1/bin.dat"])
        self.assertEqual((shown["hunks"], shown["pr_hunks"]["a/b#1/src/app.py"]), ({"own.py": ["h"]}, hunk_hashes("src/app.py", PATCH)))
        unshown = [shown["pr_hunks"]["a/b#1/big.txt"], shown["pr_hunks"]["a/b#1/bin.dat"]]
        self.assertEqual([len(hashes) for hashes in unshown], [1, 1])
        self.assertNotEqual(*unshown)
        self.assertEqual(card["hunks"], {"own.py": ["h"]})

    def test_negative_control_the_same_unshown_file_at_a_moved_head_is_unseen_again(self):
        _, before = self.pr_card()
        _, after = self.pr_card(MOVED)
        self.assertEqual(after["pr_hunks"]["a/b#1/src/app.py"], before["pr_hunks"]["a/b#1/src/app.py"])
        self.assertNotEqual(after["pr_hunks"]["a/b#1/big.txt"], before["pr_hunks"]["a/b#1/big.txt"])

    def test_an_own_file_named_like_a_pull_request_key_keeps_its_own_hashes(self):
        _, shown = self.pr_card(own={"a/b#1/src/app.py": ["own"]})
        self.assertEqual((shown["hunks"]["a/b#1/src/app.py"], shown["pr_hunks"]["a/b#1/src/app.py"]), (["own"], hunk_hashes("src/app.py", PATCH)))

    def test_negative_control_one_merged_map_hands_the_own_file_the_pull_requests_hashes(self):
        source = Path(prdiffs.__file__).read_text(encoding="utf-8")
        merged = source.replace('"pr_hunks": pr_hunks(diffs)}', '"hunks": {**(card.get("hunks") or {}), **pr_hunks(diffs)}}', 1)
        mutant_file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "prdiffs_merged.py"
        mutant_file.write_text(merged, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("kvb_orchestrator.prdiffs_merged", mutant_file)
        mutant = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutant)
        with mock.patch.object(prdiffs, "with_diffs", mutant.with_diffs):
            _, shown = self.pr_card(own={"a/b#1/src/app.py": ["own"]})
        self.assertEqual(shown["hunks"]["a/b#1/src/app.py"], hunk_hashes("src/app.py", PATCH))

    def test_negative_control_a_github_card_gets_no_second_diff(self):
        card = {"id": "g", "github": True, "kind": "pr", "command": "gh pr view 1 -R a/b", "reason": "a/b#1", "directory": "/repo"}
        self.assertNotIn("pr_diffs", self.shown({"a/b": [diff_file("one", 1)]}, card))


if __name__ == "__main__":
    unittest.main()
