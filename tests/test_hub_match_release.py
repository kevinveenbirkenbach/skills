from __future__ import annotations

import json
import secrets
import threading
import time
import unittest.mock

from _match_support import TOLD, ReleaseCase, git
from hub_support import files_read, key, signing
from kvb_orchestrator import batches, skill_scripts
from kvb_orchestrator.errors import Conflict

mock = unittest.mock


class TestMatchRelease(ReleaseCase):
    def radio(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]

    def test_released_cards_leave_the_stack_for_the_undo_window_and_an_undo_brings_them_back_unchanged(self):
        _, review = self.stack()
        entries = self.decisions(review, "accept")
        before = self.cards()
        with mock.patch.object(batches, "UNDO", 30):
            status, _, body = self.approve(entries, self.signed(entries, self.pin()))
            self.assertEqual(status, 202, body)
            self.assertEqual(self.cards(), [])
            self.assertEqual(self.call("POST", f"/api/inbox/undo/{json.loads(body)['id']}", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.cards(), before)

    def test_a_batch_holds_its_items_until_apply_returns_and_refuses_an_undo_meanwhile(self):
        pending = batches.Pending(lambda: 0.05, settled := mock.Mock())
        applying, finish = threading.Event(), threading.Event()

        def apply(_batch: dict) -> None:
            applying.set()
            finish.wait(10)

        batch = pending.add([{"kind": "review", "id": "r1"}], "operator", None, apply)
        self.assertTrue(applying.wait(10))
        self.assertEqual((pending.holds("review", "r1"), pending.listed(), settled.called), (True, [], False))
        self.assertRaises(Conflict, pending.undo, batch["id"])
        finish.set()
        self.settle(lambda: not pending.holds("review", "r1") and settled.call_count == 1)

    def test_a_commit_card_lists_its_score_line_as_metric_chips_and_a_command_card_none(self):
        _, review = self.stack()
        chips = {card["ref"]: [(metric["id"], metric["value"]) for metric in card["metrics"]] for card in self.cards()}
        self.assertEqual(chips, {review: [("fix", "95"), ("break", "3")], "operator/ship": []})

    def test_every_card_names_the_addressee_its_inbox_entry_shows(self):
        _, review = self.stack()
        shown = {item["id"]: item["to"] for item in self.snapshot()["inbox"]}
        self.assertEqual({card["ref"]: card["to"] for card in self.cards()}, {review: "Skills", "operator/ship": "Skills"})
        self.assertEqual((shown[review], shown["operator/ship"]), ("Skills", "Skills"))

    def test_one_signature_releases_an_accepted_commit_the_commit_check_verifies_and_a_rejection_told_by_call(self):
        repo, review = self.stack()
        entries = self.decisions(review, "accept")
        signer = self.pin()
        proof = self.signed(entries, signer)
        status, _, body = self.approve([entries[0], {**entries[1], "reason": "push it anyway"}], proof)
        self.assertEqual(status, 400, body)
        self.assertIn("list every approved item", body.decode())
        status, _, body = self.approve(entries, key(-8, "stranger").proof(proof["payload"], self.origin))
        self.assertEqual(status, 400, body)
        self.assertIn("not signed", body.decode())
        with mock.patch.object(batches, "UNDO", 0.4):
            status, _, body = self.approve(entries, proof)
            self.assertEqual(status, 202, body)
            self.assertEqual(self.call("POST", f"/api/inbox/undo/{json.loads(body)['id']}", b"", self.guard(self.host))[0], 200)
            self.assertIn("already used", self.approve(entries, proof)[2].decode())
            self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        self.settle(lambda: (skill_scripts.RASCI, ["set", "operator/ship", "--status", "stopped"]) in self.scripts.calls)
        self.settle(lambda: len(self.radio()) == 2)
        approved, sent = sorted(self.radio(), key=lambda args: "Denied by the operator" in args[6])
        self.assertTrue(approved[6].startswith(f"Operator approved: review {review}"), approved)
        self.assertEqual(sent[:6], ["send", "call", "--to", "Skills session", "--session", "Operator"])
        self.assertTrue(sent[6].endswith(f"Denied by the operator: operator command make ship in {self.work} (from Skills). Reason: {TOLD}"), sent)
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"tree {git(repo, 'write-tree').strip()} on feature/match", done.stdout)
        self.assertNotIn(f"review:{review}", [card["id"] for card in self.cards()])

    def test_a_rejected_commit_carries_its_feedback_by_call_and_the_commit_check_refuses_it(self):
        repo, review = self.stack()
        entries = self.decisions(review, "reject")
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "rejected")
        self.settle(lambda: len(self.radio()) == 2)
        told = sorted(sent[6].split("] ", 1)[1] for sent in self.radio())
        self.assertEqual(told[0], f"Denied by the operator: commit feat: match on feature/match (from Skills). Reason: {TOLD}")
        self.assertEqual({tuple(sent[:4]) for sent in self.radio()}, {("send", "call", "--to", "Skills session")})
        stored = self.httpd.hub.reviews.get(review)
        self.assertEqual((stored["channel"], stored["reason"], stored["to"]), ("call", TOLD, "Skills"))
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("rejected", done.stderr)

    def test_a_command_release_binds_the_payload_hash_its_card_showed(self):
        body = self.work / "body.md"
        body.write_text("# Release\n", encoding="utf-8")
        command = f"gh issue create --body-file {body}"
        self.operator_row("operator/ship", command, str(self.work))
        card = self.card("operator:operator/ship")
        inbox = {"kind": "operator", "id": "operator/ship", "verb": "approve", "label": "", "sha256": card["sha256"]}
        entry = {**inbox, "payload": card["hash"]}
        row = signing.item_hash(signing.operator_item("operator/ship", command, str(self.work)))
        bound = signing.match_item("operator:operator/ship", card["hash"])
        self.assertEqual(self.prepare([inbox])["payload"]["items"], sorted([row, signing.item_hash(signing.match_item("operator:operator/ship", ""))]))
        self.assertEqual(sorted(self.prepare([entry])["payload"]["items"]), sorted([row, signing.item_hash(bound)]))
        signer = self.pin()
        bare = signer.proof(signing.approval_payload([row], secrets.token_hex(16), int(time.time()) + 60), self.origin)
        status, _, answer = self.approve([entry], bare)
        self.assertEqual(status, 400, answer)
        self.assertIn("list every approved item", answer.decode())
        for bad, code in (({**entry, "payload": "x"}, 400), ({**entry, "payload": "0" * 64}, 409), ({**entry, "verb": "reject", "channel": "call", "reason": "", "to": "Skills"}, 400)):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/sign", {"items": [bad]}, self.guard(self.host))[0], code)
        body.write_text("# Release, changed\n", encoding="utf-8")
        files_read(self)
        status, _, answer = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
        self.assertEqual(status, 409, answer)
        self.assertIn("stale", answer.decode())
        status, _, answer = self.post_json("/api/match/snapshot", {"task": "operator/ship"}, self.local())
        self.assertEqual(status, 200, answer)
        self.assertNotEqual(json.loads(answer)["hash"], card["hash"])
        self.assertEqual(self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))[0], 409)
        body.write_text("# Release\n", encoding="utf-8")
        files_read(self)
        status, _, answer = self.post_json("/api/match/snapshot", {"task": "operator/ship"}, self.local())
        self.assertEqual(json.loads(answer)["hash"], card["hash"], answer)
        with mock.patch.object(batches, "UNDO", 0.4):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            body.write_text("# Release, changed after the release\n", encoding="utf-8")
            files_read(self)
            self.settle(lambda: any("payload file changed" in row["text"] for row in self.events("kinds=approval")["events"]))
            self.drained()
        self.assertEqual(self.httpd.hub.jobs.listed(), [])
        body.write_text("# Release\n", encoding="utf-8")
        files_read(self)
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.settle(lambda: self.httpd.hub.jobs.listed() != [])
        self.assertEqual([(job["task"], job["status"]) for job in self.httpd.hub.jobs.listed()], [("operator/ship", "queued")])

    def test_a_commit_rejected_without_feedback_stays_a_plain_rejection(self):
        _, review = self.stack()
        entry = {"kind": "review", "id": review, "verb": "reject", "label": "", "sha256": ""}
        for bad in ({**entry, "channel": "call", "reason": "x"}, {**entry, "channel": "mayday", "reason": "x", "to": "Skills"}, {**entry, "reason": "x", "to": "Skills"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/sign", {"items": [bad]}, self.guard(self.host))[0], 400)
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], None)[0], 202)
            self.settle(lambda: self.status(review) == "rejected")
        self.assertEqual(self.radio(), [])


if __name__ == "__main__":
    unittest.main()
