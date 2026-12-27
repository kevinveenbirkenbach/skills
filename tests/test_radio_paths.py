from __future__ import annotations

import contextlib
import io
import json
import math
import os
import sys
import time
import unittest
from unittest import mock

from radio_support import ATTACK, RADIO, UNTRUSTED, RadioCase, frames, load, unframed

LOOKALIKES = (
    0x003C, 0x003E, 0x2039, 0x203A, 0x3008, 0x3009, *range(0x276C, 0x2772), 0x27E8, 0x27E9, 0x2329, 0x232A,
    0xFE64, 0xFE65, 0xFF1C, 0xFF1E, 0x02C2, 0x02C3, 0x1438, 0x1433, 0x227A, 0x2AA1, 0x1F8A8,
)


class TestRadioPaths(RadioCase):
    def test_angle_brackets_and_their_look_alikes_arrive_escaped_and_a_blank_braille_cell_by_code_point(self):
        text = " ".join(f"{chr(point)}/x{chr(point)}" for point in LOOKALIKES)
        self.plant({"ts": time.time(), "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": f"{text} (a) {chr(0x2800)} {ATTACK}"})
        (row,) = [line for line in self.inside_only(self.delivered("tool", "s2"), ATTACK) if ATTACK in line]
        for point in LOOKALIKES:
            with self.subTest(point=f"U+{point:04X}"):
                self.assertEqual((row.count(chr(point)), row.count(f"{chr(point)}\\")), (2, 2))
        self.assertEqual((chr(0x2800) in row, "[U+2800]" in row, "(a)" in row), (False, True, True))

    def test_a_cut_never_ends_on_a_look_alike_without_its_escape(self):
        untrusted = load(UNTRUSTED)
        for point in (0xFE64, 0xFF1C, 0x3009):
            escaped = untrusted.escaped(chr(point) * 9)
            with self.subTest(point=f"U+{point:04X}"):
                self.assertTrue(escaped[:5].endswith(chr(point)))
                self.assertEqual(untrusted.cut(escaped, 5), f"{chr(point)}\\" * 2)

    def test_the_senders_own_lines_put_a_peer_chosen_name_inside_a_frame(self):
        self.name("s3", f"Three {ATTACK}")
        sent = self.radio(self.home, "s1", "", "send", "broadcast", "status")
        self.assertEqual(sent.returncode, 0, sent.stderr)
        body = self.inside_only(sent.stdout, ATTACK)
        self.assertIn("sent broadcast to all", body)
        self.assertTrue(any(line.startswith("wake: SendMessage to Three ") for line in body))
        self.assertTrue(sent.stdout.startswith("ts: "))
        with self.assertRaises(AssertionError):
            self.inside_only(f"ts: 1.5\nsent broadcast to all\nwake: SendMessage to Three {ATTACK}", ATTACK)

    def test_clear_puts_the_holder_a_peer_chose_inside_a_frame(self):
        self.root.mkdir(mode=0o700)
        silence = self.root / "radio-silence.json"
        silence.write_text(json.dumps({"since": time.time(), "until": time.time() + 600, "by": f"One {ATTACK}", "text": "x"}), encoding="utf-8")
        held = self.radio(self.home, "s2", "", "clear")
        self.assertEqual(held.returncode, 3, held.stderr)
        self.inside_only(held.stdout, ATTACK)
        forced = self.radio(self.home, "s2", "", "clear", "--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.inside_only(forced.stdout, ATTACK)
        self.assertFalse(silence.exists())

    def test_a_flood_of_calls_and_a_giant_address_list_stay_within_the_frame_caps(self):
        untrusted = load(UNTRUSTED)
        now = time.time()
        giant = {"ts": now - 1, "class": "call", "v": 2, "from": "Three", "to": ["Two", *(f"n{n}" * 50 for n in range(5000))], "text": "giant"}
        calls = [{"ts": now + n, "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": f"call {n}"} for n in range(untrusted.ROWS + 10)]
        self.plant(giant, *calls)
        ((_, _, body),), outside = frames(self.delivered("tool", "s2"))
        self.assertLessEqual(len(body), untrusted.ROWS)
        self.assertTrue(all(len(line) <= untrusted.WIDTH for line in body))
        self.assertEqual([line.startswith(f"RADIO {len(calls) + 1 - len(body)} more items: radio.py show ") for line in outside], [True])
        self.assertRegex(body[0], r" and \d+ more: giant$")

    def test_rows_with_an_infinite_or_absurd_time_are_refused_and_the_radio_stays_awake(self):
        self.plant(
            {"ts": math.inf, "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": "infinite"},
            {"ts": 1e18, "class": "call", "v": 2, "from": "Three", "to": ["Two"], "text": "absurd"},
        )
        for n in range(2):
            self.send("s1", "send", "call", f"live {n}", "--to", "Two")
            body = self.inside_only(self.delivered("tool", "s2"), f"live {n}")
            with self.subTest(n=n):
                self.assertFalse(any("infinite" in line or "absurd" in line for line in body))
        self.assertTrue(all(math.isfinite(row["ts"]) and row["ts"] < 1e11 for row in self.rows()))

    def test_a_silence_without_since_or_by_breaks_no_hook_show_or_clear(self):
        self.root.mkdir(mode=0o700)
        (self.root / "radio-silence.json").write_text(json.dumps({"until": time.time() + 600}), encoding="utf-8")
        self.send("s1", "send", "call", "still here", "--to", "Two")
        body = self.inside_only(self.delivered("hook", "s2"), "still here")
        self.assertTrue(any(line.startswith("MAYDAY ACTIVE since --:-- by ") for line in body))
        shown = self.radio(self.home, "s3", "", "show", "--all")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertTrue(any(line.startswith("MAYDAY ACTIVE") for line in unframed(shown.stdout)))
        cleared = self.radio(self.home, "s3", "", "clear", "--force")
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertFalse((self.root / "radio-silence.json").exists())

    def test_a_row_that_cannot_be_rendered_becomes_a_notice_inside_the_frame_and_the_rest_arrive(self):
        untrusted = load(UNTRUSTED)
        out = untrusted.delivery([], [{"text": "lost"}, {"from": "One", "text": "fine"}], lambda row: f"RADIO CALL 12:00 {row['from']}: {row['text']}", [], 0, "RADIO")
        ((_, _, body),), outside = frames("\n".join(out))
        self.assertEqual((len(body), body[1], outside), (2, "RADIO CALL 12:00 One: fine", []))
        self.assertIn("radio.py show", body[0])
        self.assertNotIn("lost", body[0])

    def test_a_block_that_fails_while_a_mayday_holds_refuses_the_writing_tool(self):
        self.root.mkdir(mode=0o700)
        with mock.patch.dict(os.environ, self.env(self.home, None)):
            radio = load(RADIO)
        payload = json.dumps({"session_id": "s2", "tool_name": "Edit", "tool_input": {"file_path": "x"}})
        silence = self.root / "radio-silence.json"
        for held, code in ((True, 2), (False, 0)):
            silence.write_text(json.dumps({"since": time.time(), "until": time.time() + (600 if held else -600), "by": "One", "text": "x"}), encoding="utf-8")
            err = io.StringIO()
            with self.subTest(held=held), mock.patch.object(radio, "name_of", side_effect=RuntimeError("council down")), mock.patch.object(sys, "stdin", io.StringIO(payload)), contextlib.redirect_stderr(err):
                self.assertEqual(radio.cmd_block(None), code)
            self.assertEqual("MAYDAY" in err.getvalue(), held)


if __name__ == "__main__":
    unittest.main()
