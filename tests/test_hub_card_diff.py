from __future__ import annotations

import json
import time
import unittest.mock
from threading import Event

from _diff_support import MASK_TEXT, SECRET, scratch_repo
from _match_support import MatchCase, git, staged_repo
from hub_support import ASK
from kvb_orchestrator import batches, diffs
from test_hub_match import merge_repo
from test_hub_operator_tasks import permission_hook

AGENT = "Skills"
AGAIN = "Skills has to send the card again"


class CardDiffCase(MatchCase):
    def staged(self) -> tuple[str, dict]:
        """Returns:
            The id of a review that shipped no diff, and its card once the
            runner sent the diff of its staged tree.
        """
        self.repo = staged_repo(self.work)
        return self.drawn_of(self.repo, "feature/match")

    def drawn_of(self, repo, branch: str) -> tuple[str, dict]:
        arguments = {**self.arguments("feat: match", "", self.page("match.html", "<!doctype html><title>m</title>")), "repo": str(repo / ".git"), "worktree": str(repo), "branch": branch, "tree": git(repo, "write-tree").strip()}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        review = result["structuredContent"]["id"]
        self.run_runner(register=False)
        return review, self.card(f"review:{review}")

    def commit_ask(self, repo) -> str:
        """Returns:
            The id of the ask the permission hook sends for a commit in repo,
            with the diff it builds.
        """
        asked = {**{name: ASK[name] for name in ("tool", "session", "agent")}, "command": "git commit -m 'feat: match'", "cwd": str(repo)}
        shown = permission_hook.bound_shown(permission_hook.commit_shown(asked, self.rules)[1], "ab" * 32, "")
        return permission_hook.create(f"http://{self.host}", asked, 60, shown, {})[0]

    def item(self, item_id: str) -> dict:
        return next(item for item in self.snapshot()["inbox"] if item["id"] == item_id)

    def stored(self, kind_name: str, item_id: str):
        return self.httpd.hub.reviews.pages / f"{item_id}{diffs.DIFF_SUFFIX[kind_name]}"

    def forge(self, kind_name: str, item_id: str) -> None:
        file = self.stored(kind_name, item_id)
        found = json.loads(file.read_text(encoding="utf-8"))["diff"]
        file.write_bytes(diffs.diff_bytes([{**found[0], "patch": f"{found[0]['patch']}+never signed\n"}, *found[1:]]))

    def release(self, kind_name: str, item_id: str, signer) -> tuple[int, bytes]:
        entries = [self.entry(kind_name, item_id, "", "")]
        status, _, body = self.post_json("/api/sign", {"items": entries}, self.guard(self.host))
        if status != 200:
            return status, body
        status, _, body = self.approve(entries, self.signed(entries, signer))
        return status, body

    def take_back(self, review: str, signer) -> None:
        self.taken_back(self.entry("review", review, "", ""), signer)

    def taken_back(self, entry: dict, signer) -> None:
        """Args:
            entry: what approves a card that waits, released and undone again
                while its runner drew on.
            signer: the pinned passkey that signs the release.
        """
        entries = [entry]
        with unittest.mock.patch.object(batches, "UNDO", 30):
            status, _, body = self.approve(entries, self.signed(entries, signer))
            self.assertEqual(status, 202, body)
            self.assertNotIn(f"{entry['kind']}:{entry['id']}", {card["id"] for card in self.cards()})
            self.run_runner(register=False)
            self.assertEqual(self.call("POST", f"/api/inbox/undo/{json.loads(body)['id']}", b"", self.guard(self.host))[0], 200)
        self.run_runner(register=False)

    def refuse(self, kind_name: str, item_id: str) -> None:
        entry = {"kind": kind_name, "id": item_id, "verb": "reject", "label": "", "sha256": "", "channel": "call", "reason": "send it again", "to": self.item(item_id)["to"]}
        status, _, body = self.approve([entry], self.signed([entry], self.pin()))
        self.assertEqual(status, 202, body)


class TestRunnerDiff(CardDiffCase):
    def test_a_commit_card_whose_diff_the_runner_drew_keeps_it_over_an_undo_and_is_approved_then(self):
        review, before = self.staged()
        self.assertEqual([entry["path"] for entry in before["files"]], ["app.py", "notes.md"])
        signer = self.pin()
        self.take_back(review, signer)
        card = self.card(f"review:{review}")
        self.assertEqual((card["files"], card["undrawn"]), (before["files"], ""))
        self.assertEqual(self.release("review", review, signer)[0], 202)
        self.settle(lambda: self.status(review) == "approved")

    def test_the_list_shows_the_diff_the_runner_drew_like_a_shipped_one(self):
        review, card = self.staged()
        self.assertEqual(self.item(review)["diff"], 2)
        status, _, body = self.get(f"/api/diffs/review/{review}")
        self.assertEqual((status, json.loads(body)["diff"]), (200, card["files"]))

    def test_the_list_shows_the_diff_the_runner_sent_when_the_stored_copy_is_damaged_or_gone(self):
        review, card = self.staged()
        for name, damage in (("damaged", lambda: self.forge("review", review)), ("gone", self.stored("review", review).unlink)):
            with self.subTest(name=name):
                damage()
                status, _, body = self.get(f"/api/diffs/review/{review}")
                self.assertEqual((status, self.item(review)["undrawn"]), (200, ""))
                self.assertEqual(json.loads(body)["diff"], card["files"])

    def test_the_runner_still_tells_that_head_moved_after_the_diff_was_stored(self):
        review, _ = self.staged()
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "elsewhere")
        self.run_runner(register=False)
        self.assertEqual(self.card(f"review:{review}")["stale_reason"], "HEAD moved since it was added")

    def test_a_card_whose_diff_the_runner_could_not_draw_names_the_agent(self):
        repo = staged_repo(self.work)
        arguments = {**self.arguments("feat: gone", "", self.page("gone.html", "<!doctype html><title>g</title>")), "repo": str(repo / ".git"), "worktree": str(repo), "branch": "feature/match", "tree": "0" * 40}
        review = self.tool("review_request", arguments)["structuredContent"]["id"]
        self.assertEqual(self.card(f"review:{review}")["undrawn"], "")
        self.run_runner(register=False)
        self.assertIn(AGAIN, self.card(f"review:{review}")["undrawn"])
        self.assertEqual(self.release("review", review, self.pin())[0], 400)


class TestStoredDiff(CardDiffCase):
    def cases(self) -> dict[str, tuple[str, str]]:
        self.claim("s1", AGENT)
        repo = staged_repo(self.work)
        shipped = self.add(repo)
        (self.work / "other").mkdir()
        drawn = self.drawn_of(staged_repo(self.work / "other"), "feature/other")[0]
        return {"shipped": ("review", shipped), "drawn": ("review", drawn), "asked": ("ask", self.commit_ask(repo))}

    def files(self, kind_name: str, item_id: str) -> list[dict] | None:
        return self.card(f"{kind_name}:{item_id}")["files"]

    def test_the_diff_of_each_card_is_read_and_approved_after_a_new_start_of_the_hub(self):
        cases = self.cases()
        before = {name: self.files(*case) for name, case in cases.items()}
        self.assertTrue(all(before.values()), before)
        self.reopen()
        self.assertEqual({name: self.files(*case) for name, case in cases.items()}, before)
        signer = self.pin()
        for name, case in cases.items():
            with self.subTest(name=name):
                status, body = self.release(*case, signer)
                self.assertEqual(status, 202, body)

    def test_a_command_that_merges_keeps_its_diff_over_an_undo_and_a_new_start_and_is_approved_then(self):
        repo, target = merge_repo(self.work)
        self.operator_row("operator/merge", f"git merge --ff-only {target}", str(repo))
        self.card("operator:operator/merge")
        self.run_runner(register=False)
        card, signer = self.card("operator:operator/merge"), self.pin()
        entry = {**self.entry("operator", "operator/merge", "", card["sha256"]), "payload": card["hash"]}
        self.assertEqual([file["path"] for file in card["files"]], ["app.py"])
        self.taken_back(entry, signer)
        self.reopen()
        self.assertEqual(self.card("operator:operator/merge")["files"], card["files"])
        status, _, body = self.approve([entry], self.signed([entry], signer))
        self.assertEqual(status, 202, body)
        self.settle(lambda: [job["task"] for job in self.runner_jobs()] == ["operator/merge"])

    def test_a_stored_diff_that_does_not_fit_the_signed_hash_blocks_every_way_to_approve_and_can_be_refused(self):
        cases = self.cases()
        signer = self.pin()
        for name, (kind_name, item_id) in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.item(item_id)["undrawn"], "")
                self.httpd.hub.merge_previews.remove(f"{kind_name}:{item_id}")
                self.forge(kind_name, item_id)
                card, item = self.card(f"{kind_name}:{item_id}"), self.item(item_id)
                self.assertIsNone(card["files"])
                self.assertIn("does not fit the hash", card["undrawn"])
                self.assertIn(AGAIN, card["undrawn"])
                self.assertEqual((item["undrawn"], item["green"]), (card["undrawn"], False))
                status, body = self.release(kind_name, item_id, signer)
                self.assertEqual(status, 400, body)
                self.assertIn(b"does not fit the hash", body)
                route = f"/reviews/{item_id}/approve" if kind_name == "review" else f"/api/asks/{item_id}/allow"
                status, _, body = self.call("POST", route, json.dumps({"proof": None}).encode(), self.guard(self.host))
                self.assertEqual(status, 400, body)
                self.assertIn(b"does not fit the hash", body)
                self.refuse(kind_name, item_id)

    def test_a_card_whose_stored_diff_is_gone_says_so_and_names_the_agent(self):
        for name, (kind_name, item_id) in self.cases().items():
            with self.subTest(name=name):
                self.httpd.hub.merge_previews.remove(f"{kind_name}:{item_id}")
                self.stored(kind_name, item_id).unlink()
                card = self.card(f"{kind_name}:{item_id}")
                self.assertEqual((card["files"], card["undrawn"]), (None, f"Its diff is no longer in the hub: {AGAIN}"))

    def test_a_made_up_key_is_hidden_on_the_card_and_in_the_store(self):
        self.claim("s1", AGENT)
        repo = scratch_repo(self.work)
        (repo / "logo.png").unlink()
        git(repo, "add", "-A")
        for kind_name, item_id in (("review", self.drawn_of(repo, "main")[0]), ("ask", self.commit_ask(repo))):
            with self.subTest(kind=kind_name):
                patch = next(entry["patch"] for entry in self.files(kind_name, item_id) if entry["path"] == "app.py")
                stored = self.stored(kind_name, item_id).read_text(encoding="utf-8")
                self.assertIn(MASK_TEXT, patch)
                self.assertIn(MASK_TEXT, stored)
                self.assertNotIn(SECRET, patch + json.loads(stored)["diff"][0]["patch"])
                self.assertNotIn(SECRET.partition('"')[2].rstrip('"'), stored)

    def test_the_stored_diff_of_the_runner_leaves_with_its_card(self):
        review, _ = self.staged()
        file, hub = self.stored("review", review), self.httpd.hub
        later = time.time() + (hub.settings.get()["pages"]["days"] + 1) * 86400
        hub.drop_pages(later, Event())
        self.assertTrue(file.is_file())
        self.refuse("review", review)
        self.settle(lambda: self.status(review) == "rejected")
        hub.drop_pages(later, Event())
        self.assertFalse(file.exists())


if __name__ == "__main__":
    unittest.main()
