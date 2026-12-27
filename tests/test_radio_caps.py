from __future__ import annotations

import json
import time
import unittest

from radio_support import ATTACK, RadioCase, frames

LATEST = 253402300799
ROWS = 20


class TestWakeLinesInTheFrame(RadioCase):
    def wake(self, *entries: dict) -> None:
        self.root.mkdir(mode=0o700, exist_ok=True)
        (self.root / "radio-wake.json").write_text(json.dumps({"entries": list(entries)}), encoding="utf-8")

    def entries(self) -> list[dict]:
        return json.loads((self.root / "radio-wake.json").read_text(encoding="utf-8"))["entries"]

    def test_a_wake_line_alone_is_framed_and_its_names_are_cut_with_the_instruction_inside(self):
        to = f"Four {ATTACK} " + "x" * 300
        self.name("s4", to)
        self.wake({"to": to, "session": f"s9 {ATTACK}", "since": time.time(), "row": 1.5})
        output = self.delivered("tool", "s3")
        body = self.inside_only(output, ATTACK)
        (line,) = body
        room = 100 - len(f"Four {ATTACK} ")
        self.assertEqual((line.startswith("wake: SendMessage to Four "), "x" * room in line, "x" * (room + 1) in line), (True, True, False))
        self.assertEqual(frames(output)[1], [])

    def test_wake_lines_count_toward_the_frame_and_the_rest_wait_untaken_for_the_next_delivery(self):
        now = time.time()
        for n in range(ROWS + 5):
            self.name(f"a{n}", f"Agent{n}")
        self.wake(*({"to": f"Agent{n}", "session": None, "since": now + n / 100, "row": 1.5} for n in range(ROWS + 5)))
        ((_, _, first),), outside = frames(self.delivered("tool", "s3"))
        self.assertEqual((len(first), outside, sum("taken" in entry for entry in self.entries())), (ROWS, [], ROWS))
        ((_, _, second),), _ = frames(self.delivered("tool", "s3"))
        self.assertEqual([line.split(": ")[1] for line in second], [f"SendMessage to Agent{n}" for n in range(ROWS, ROWS + 5)])

    def test_negative_control_without_a_due_entry_the_tool_hook_hands_nothing(self):
        self.wake({"to": "Three", "session": "s3", "since": time.time(), "row": 1.5})
        self.assertEqual(self.delivered("tool", "s3"), "")


class TestPlantedTimes(RadioCase):
    def test_a_row_with_a_400_digit_or_a_year_9999_time_is_dropped_and_later_rows_still_arrive(self):
        self.plant(
            {"ts": int("9" * 400), "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": "digits"},
            {"ts": LATEST, "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": "year 9999"},
        )
        for n in range(2):
            self.send("s1", "send", "call", f"live {n}", "--to", "Two")
            body = self.inside_only(self.delivered("tool", "s2"), f"live {n}")
            with self.subTest(n=n):
                self.assertFalse(any("digits" in line or "year 9999" in line for line in body))
        self.assertTrue(all(row["ts"] < time.time() + 300 for row in self.rows()))

    def test_negative_control_a_row_a_minute_ahead_still_arrives(self):
        self.plant({"ts": time.time() + 60, "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": "a minute ahead"})
        self.inside_only(self.delivered("tool", "s2"), "a minute ahead")


class TestRowsLeftOut(RadioCase):
    def flood(self, count: int) -> None:
        now = time.time() - 100
        alarms = [{"ts": now + n, "class": "pan-pan", "v": 2, "from": "Three", "to": [], "text": f"alarm {n}"} for n in range(count)]
        self.plant(*alarms, {"ts": now + count, "class": "call", "v": 2, "from": "One", "to": ["Two"], "text": "the later call"})

    def test_a_call_behind_a_flood_of_alarms_arrives_with_the_next_delivery(self):
        self.flood(ROWS + 5)
        ((_, _, first),), outside = frames(self.delivered("tool", "s2"))
        self.assertEqual((len(first), any("the later call" in line for line in first)), (ROWS, False))
        self.assertTrue(outside[0].startswith("RADIO 6 more items: "), outside)
        ((_, _, second),), _ = frames(self.delivered("tool", "s2"))
        self.assertEqual((len(second), sum("the later call" in line for line in second)), (6, 1))

    def test_negative_control_without_the_flood_the_call_arrives_at_once(self):
        self.flood(3)
        ((_, _, body),), outside = frames(self.delivered("tool", "s2"))
        self.assertEqual((len(body), sum("the later call" in line for line in body), outside), (4, 1, []))


class TestOperatorRowsWhole(RadioCase):
    WORDS = "o" * 600

    def broadcasts(self, peers: int, sender: str, cls: str = "broadcast") -> None:
        now = time.time() - 100
        rows = [{"ts": now + n, "class": "broadcast", "v": 2, "from": "Three", "to": [], "text": f"peer {n}"} for n in range(peers)]
        self.plant(*rows, {"ts": now + peers, "class": cls, "v": 2, "from": sender, "to": [], "text": self.WORDS})

    def texts(self, command: str) -> tuple[list[str], list[str]]:
        ((_, _, body),), outside = frames(self.delivered(command, "s2"))
        return [line.split(": ", 1)[1] for line in body], outside

    def test_an_operator_broadcast_among_five_peer_broadcasts_arrives_whole(self):
        now = time.time() - 100
        self.plant(
            {"ts": now, "class": "broadcast", "v": 2, "from": "Operator", "to": [], "text": self.WORDS},
            *({"ts": now + 1 + n, "class": "broadcast", "v": 2, "from": "Three", "to": [], "text": f"peer {n}"} for n in range(5)),
        )
        self.assertEqual(self.texts("hook"), ([self.WORDS, *(f"peer {n}" for n in range(5))], []))

    def test_seven_peer_broadcasts_hold_an_operator_broadcast_for_the_next_delivery_and_never_skip_it(self):
        self.broadcasts(7, "Operator")
        self.assertEqual(self.texts("hook"), ([f"peer {n}" for n in range(5)], ["RADIO 3 more items: radio.py show --all --since 1d"]))
        self.assertEqual(self.texts("hook"), (["peer 5", "peer 6", self.WORDS], []))

    def test_an_operator_newsletter_arrives_whole_in_the_mailbox(self):
        self.broadcasts(0, "Operator", "newsletter")
        self.assertEqual(self.texts("mailbox"), ([self.WORDS], []))

    def test_negative_control_a_long_peer_broadcast_is_cut(self):
        self.broadcasts(0, "Three")
        ((text,), outside) = self.texts("hook")
        self.assertEqual((text.endswith("…"), self.WORDS in text, outside), (True, False, []))


if __name__ == "__main__":
    unittest.main()
