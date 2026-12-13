from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import PAGE
from kvb_orchestrator import batches
from kvb_orchestrator.seen import REJECTED, SEEN, SeenHunks, hunk_hashes

SHARED = "-old\n+new"


def patch(*hunks: tuple[int, str]) -> str:
    return "\n".join(f"@@ -{line} +{line} @@\n{body}" for line, body in hunks)


def diff(text: str) -> list[dict]:
    return [{"path": "app.py", "status": "M", "mode": "100644", "additions": 2, "deletions": 2, "patch": text, "note": ""}]


def marked(found: dict) -> dict:
    return {path: [mark and (mark["verdict"], mark["card"], mark["title"], isinstance(mark["at"], float)) for mark in marks] for path, marks in found.items()}


class TestHunkHashes(unittest.TestCase):
    def test_the_hash_ignores_the_hunk_numbers_and_includes_the_path(self):
        moved = hunk_hashes("app.py", patch((1, SHARED))), hunk_hashes("app.py", patch((40, SHARED)))
        self.assertEqual(moved[0], moved[1])
        self.assertNotEqual(hunk_hashes("lib.py", patch((1, SHARED))), moved[0])
        self.assertEqual(len(hunk_hashes("app.py", patch((1, SHARED), (9, "+other")))), 2)

    def test_the_store_keeps_the_first_card_across_a_reload_and_never_marks_its_own_hunks(self):
        with tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "seen-hunks.json"
            SeenHunks(file).decide("review:a", "fix(store) a", diff(patch((1, SHARED))), SEEN)
            SeenHunks(file).decide("review:b", "fix(store) b", diff(patch((5, SHARED))), SEEN)
            reloaded = SeenHunks(file)
            self.assertEqual([value[1] for value in json.loads(file.read_text(encoding="utf-8")).values()], ["review:a"])
            self.assertEqual(reloaded.of("review:a", diff(patch((1, SHARED)))), {})
            self.assertEqual(marked(reloaded.of("review:c", diff(patch((3, "+mine"), (7, SHARED))))), {"app.py": [None, (SEEN, "review:a", "fix(store) a", True)]})

    def test_negative_control_a_hunk_that_differs_in_one_line_is_not_marked(self):
        with tempfile.TemporaryDirectory() as scratch:
            store = SeenHunks(Path(scratch) / "seen-hunks.json")
            store.decide("review:a", "a", diff(patch((1, "-old\n+new\n+more"))), SEEN)
            self.assertEqual(store.of("review:b", diff(patch((1, "-old\n+new\n+other")))), {})

    def test_a_rejection_marks_its_hunks_with_its_time_an_approval_replaces_it_and_a_rejection_never_replaces_a_seen_hunk(self):
        with tempfile.TemporaryDirectory() as scratch:
            store = SeenHunks(Path(scratch) / "seen-hunks.json")
            store.decide("review:r", "feat: dropped", diff(patch((1, "+r1"), (9, "+r2"))), REJECTED)
            store.decide("review:s", "fix: kept", diff(patch((4, SHARED))), SEEN)
            later = diff(patch((1, "+r1"), (9, "+r2"), (20, SHARED)))
            self.assertEqual(marked(store.of("review:x", later)), {"app.py": [(REJECTED, "review:r", "feat: dropped", True), (REJECTED, "review:r", "feat: dropped", True), (SEEN, "review:s", "fix: kept", True)]})
            store.decide("review:t", "fix: took one", diff(patch((2, "+r1"))), SEEN)
            store.decide("review:u", "feat: dropped again", diff(patch((4, SHARED), (9, "+r2"))), REJECTED)
            self.assertEqual(marked(store.of("review:x", later)), {"app.py": [(SEEN, "review:t", "fix: took one", True), (REJECTED, "review:u", "feat: dropped again", True), (SEEN, "review:s", "fix: kept", True)]})

    def test_an_entry_179_wrote_reads_as_seen_without_a_title(self):
        with tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "seen-hunks.json"
            file.write_text(json.dumps({hunk_hashes("app.py", patch((1, SHARED)))[0]: [1764000000.0, "review:old"]}), encoding="utf-8")
            self.assertEqual(marked(SeenHunks(file).of("review:x", diff(patch((8, SHARED))))), {"app.py": [(SEEN, "review:old", "", True)]})

    def test_each_hunk_costs_one_lookup(self):
        with tempfile.TemporaryDirectory() as scratch:
            store = SeenHunks(Path(scratch) / "seen-hunks.json")
            store.decide("review:a", "a", diff(patch((1, SHARED), (5, "+x"))), SEEN)
            store.items = mock.MagicMock(wraps=store.items)
            found = store.of("review:b", [*diff(patch((1, SHARED), (5, "+x"), (9, "+y"))), {"path": "lib.py", "patch": patch((2, "+z"))}])
            self.assertEqual(store.items.get.call_count, 4)
            self.assertEqual([mark is not None for mark in found["app.py"]], [True, True, False])


class TestSeenHunksThroughTheHub(HubCase):
    def review(self, branch: str, text: str) -> str:
        result = self.tool("review_request", {**self.arguments(f"feat: {branch}", "", self.page(f"{branch}.html", PAGE)), **self.branched(f"feature/{branch}"), "agent": "Skills", "diff": diff(text)})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def verdicts(self, review_id: str) -> dict:
        status, _, body = self.get(f"/api/diffs/review/{review_id}")
        self.assertEqual(status, 200, body)
        return marked(json.loads(body)["verdicts"])

    def card_verdicts(self, review_id: str) -> dict:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return marked(next(card for card in json.loads(body)["cards"] if card["id"] == f"review:{review_id}")["verdicts"])

    def test_an_approved_card_marks_the_shared_hunk_seen_and_a_rejected_card_marks_its_hunk_rejected_each_with_time_and_card(self):
        signer = self.pin()
        approved = self.review("a", patch((1, SHARED), (20, "+only-a")))
        later = self.review("b", patch((9, SHARED), (30, "+only-b")))
        rejected = self.review("c", patch((2, "+only-b"), (50, "+only-c")))
        self.assertEqual(self.call("POST", f"/reviews/{rejected}/reject", b"", self.guard(self.host))[0], 200)
        proven = self.proven([self.entry("review", approved, "", "")], signer)
        self.assertEqual(self.call("POST", f"/reviews/{approved}/approve", proven, self.guard(self.host))[0], 200)
        expected = {"app.py": [(SEEN, f"review:{approved}", "feat: a", True), (REJECTED, f"review:{rejected}", "feat: c", True)]}
        self.assertEqual(self.verdicts(later), expected)
        self.assertEqual(self.card_verdicts(later), expected)
        self.assertEqual(self.verdicts(approved), {})

    def test_a_grant_through_the_inbox_batch_marks_the_shared_hunk_seen_and_a_batch_reject_marks_its_hunk_rejected(self):
        signer = self.pin()
        approved = self.review("a", patch((1, SHARED)))
        dropped = self.review("c", patch((3, "+only-c")))
        later = self.review("b", patch((9, SHARED), (12, "+only-c")))
        entries = [self.entry("review", approved, "", "")]
        self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
        self.settle(lambda: self.status(approved) == "approved")
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([{**self.entry("review", dropped, "", ""), "verb": "reject"}], None)[0], 202)
            self.settle(lambda: self.status(dropped) == "rejected")
        self.assertEqual(self.verdicts(later), {"app.py": [(SEEN, f"review:{approved}", "feat: a", True), (REJECTED, f"review:{dropped}", "feat: c", True)]})


if __name__ == "__main__":
    unittest.main()
