"""The limit button and the history of the board page against the routes of a real hub."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from _board_case import CHAIR, BoardCase
from hub_support import HUB, signing
from kvb_orchestrator import boardlimits

CALLER = Path(__file__).resolve().parent / "board_steer.js"
HISTORY = CALLER.with_name("board_history.js")


def drawn(program: Path, asked: dict) -> dict:
    """Args:
        program: a node program that loads the page's parts.
        asked: what it reads from stdin.

    Returns:
        What it saw the page draw, sign and send.
    """
    done = subprocess.run(["node", str(program), str(HUB / "templates")], input=json.dumps(asked), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class SignedCase(BoardCase):
    def replayed(self, seen: dict) -> tuple[int, dict]:
        """Returns:
            The hub's answer to the change the page sent, signed over the item
            the page computed, which has to be the one the hub asks for.
        """
        sign, sent = seen["signed"][0], seen["sent"][0]
        status, asked = self.route(sign["path"], sign["fields"])
        if status != 200:
            return status, asked
        self.assertEqual(asked["payload"]["items"], [signing.item_hash(item) for item in sign["expected"]])
        return self.route(sent["path"], {**sent["body"], "proof": self.signer.proof(asked["payload"], self.origin)})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLimitButton(SignedCase):
    def typed(self, column: str, text: str) -> dict:
        return self.typed_on(self.board(), column, text, {"signed": True, "taken": True})

    def typed_on(self, view: dict, column: str, text: str, answers: dict[str, bool]) -> dict:
        """Args:
            view: what the page read of /api/board last.
            column: the column whose limit is changed on the page.
            text: what the operator types and sends with Enter.
            answers: signed, whether the passkey signs; taken, whether the hub
                takes the change.

        Returns:
            What the page asked the passkey to sign, sent and told.
        """
        asked = {"view": view, "column": {"id": column, "label": column.title(), "count": 0, "cards": 0}, "typed": text, "answers": answers}
        return drawn(CALLER, asked)

    def test_every_column_of_the_board_takes_a_limit_the_operator_types_and_lifts(self):
        for column in ("laptop", "remote", "queued", "running", "review"):
            with self.subTest(column):
                before = self.board()["limits"][column]
                status, after = self.replayed(self.typed(column, "7"))
                self.assertEqual((status, after["limits"][column]), (200, 7))
                status, after = self.replayed(self.typed(column, ""))
                self.assertEqual((status, after["limits"][column]), (200, None))
                self.assertEqual([(row["old"], row["new"]) for row in after["history"][:2]], [(7, None), (before, 7)])

    def test_the_passkey_prompt_names_the_old_and_the_new_limit(self):
        self.assertEqual(self.typed("remote", "4")["signed"][0]["label"], "Limit of Remote, 25 to 4")
        self.assertEqual(self.typed("laptop", "4")["signed"][0]["label"], "Limit of Laptop, ∞ to 4")

    def test_a_limit_the_hub_would_not_take_never_reaches_the_passkey(self):
        most = boardlimits.LIMIT_MOST
        self.assertEqual(self.replayed(self.typed("remote", str(most)))[0], 200)
        for text in (str(most + 1), "-1", "many"):
            with self.subTest(text):
                seen = self.typed("remote", text)
                self.assertEqual((seen["signed"], seen["sent"], len(seen["toasts"]), seen["open"]), ([], [], 1, True))

    def test_the_same_limit_again_asks_for_no_passkey(self):
        seen = self.typed("remote", "25")
        self.assertEqual((seen["signed"], seen["sent"], seen["toasts"], seen["open"]), ([], [], [], False))

    def test_a_refused_signature_sends_nothing_and_a_refusal_leaves_the_field_open_and_asks_again(self):
        unsigned = self.typed_on(self.board(), "remote", "4", {"signed": False, "taken": True})
        self.assertEqual((unsigned["sent"], unsigned["open"]), ([], True))
        refused = self.typed_on(self.board(), "remote", "4", {"signed": True, "taken": False})
        self.assertEqual((refused["toasts"], refused["open"], refused["asked"]), ([["Limit of Remote, 25 to 4 failed", ["refused"], False]], True, True))

    def test_a_limit_somebody_changed_since_the_page_read_it_is_not_written_over(self):
        old = self.board()
        self.set_limit("remote", 25, 9)
        self.assertEqual(self.replayed(self.typed_on(old, "remote", "4", {"signed": True, "taken": True})), (409, {"reason": boardlimits.STALE.format(9)}))
        self.assertEqual(self.board()["limits"]["remote"], 9)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHistory(SignedCase):
    def test_the_history_names_each_change_and_one_click_on_the_newest_of_its_kind_takes_it_back(self):
        self.assertEqual(drawn(HISTORY, {"view": self.board(), "press": ""})["rows"], [])
        self.set_limit("remote", 25, 4)
        self.set_limit("remote", 4, None)
        self.httpd.hub.steer(CHAIR, "lane:work/plain", "regular", "P1")
        view = self.board()
        rows = drawn(HISTORY, {"view": view, "press": ""})["rows"]
        self.assertEqual([(row["words"], row["by"], row["buttons"]) for row in rows], [("Lane of work/plain: regular → P1", f"{CHAIR}, ", 1), ("Limit of Remote: 4 → ∞", "Operator, ", 1), ("Limit of Remote: 25 → 4", "Operator, ", 0)])
        for row in rows[:2]:
            seen = drawn(HISTORY, {"view": view, "press": row["id"]})
            self.assertEqual((len(seen["signed"]), seen["signed"][0]["label"], len(seen["sent"])), (1, f"Take back: {row['words']}", 1))
            self.assertEqual(self.replayed(seen)[0], 200)
        self.assertEqual((self.board()["limits"]["remote"], self.pin_of("work/plain")), (4, None))
        self.assertEqual(self.replayed(drawn(HISTORY, {"view": view, "press": rows[1]["id"]}))[0], 409)

    def test_a_page_that_may_not_steer_shows_the_history_without_a_button(self):
        self.set_limit("remote", 25, 4)
        rows = drawn(HISTORY, {"view": {**self.board(), "may_steer": False}, "press": ""})["rows"]
        self.assertEqual([(row["words"], row["buttons"]) for row in rows], [("Limit of Remote: 25 → 4", 0)])


if __name__ == "__main__":
    unittest.main()
