from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from _channels_case import ALICE, CAROL, TEAM_ROOM, ChannelsCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-373-shots")
LOOK = (HERE / "channels_hands.js").read_text(encoding="utf-8")
SIZES = ((390, 844), (1920, 1080))
HANDS = ("mouse", "key")
WORDS = "Release on Monday"
KEY = "Enter"
REACHES = "Reaches Ada (Radio), Bo (Radio), Alice (Matrix, Mail), Carol (Matrix)."
MISSES = "No address for Ada (Matrix, Mail), Bo (Matrix, Mail), Alice (Radio), Carol (Radio, Mail)."


def looked(what: str, name: str = "") -> str:
    return LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("@WHAT@", what).replace("@NAME@", name)


def done(hand: str, selector: str, key: str | None = None) -> dict:
    """Args:
        hand: mouse or key.
        key: what presses the element once Tab reached it, None for KEY.
    """
    return {"click": selector} if hand == "mouse" else {"tabTo": selector, "keys": [KEY if key is None else key]}


def turned(hand: str, page: str) -> dict:
    return done(hand, f'[data-pager="rules/circles"] .leaf-pager-dot[aria-label="{page}"]')


class HandsCase(ChannelsCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    counted = 0

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        alice = self.person("Alice", ALICE, email="alice@example.org")
        carol = self.person("Carol", CAROL)
        self.circle("inner", "--agent", "Bo", "--person", carol)
        self.circle("team", "--agent", "Ada", "--person", alice, "--circle", "inner")
        self.matrix_runs()
        self.mail_runs()

    def walked(self, size: tuple[int, int], screen: str, steps: list[dict]) -> list[dict]:
        """Args:
            screen: the address of the page after its #.
            steps: what the operator does there.

        Returns:
            What each step with a probe found.
        """
        self.counted += 100
        first = {"url": f"http://localhost:{self.port}/?{self.counted}#{screen}", **steps[0]}
        window = {"width": size[0], "height": size[1]}
        data = self.drive([{**window, **step} for step in (first, *steps[1:])], {**self.authenticator(), "signCount": self.counted})
        self.assertEqual(data["errors"], [])
        found = [value for value in data["results"] if value is not None]
        for value in found:
            self.assertNotIn("error", value, value)
            self.assertFalse(value["wide"], value)
        return found


@needs_chromium
class TestCirclesChannels(HandsCase):
    def written_to(self, size: tuple[int, int]) -> None:
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                name = f"All {hand} {size[0]}"
                ticks = [done(hand, f'.channel-form input[value="{value}"]', "Space") for value in ("team", "radio", "matrix", "mail")]
                steps = [turned(hand, "Channels"), done(hand, '[data-change="new"]'), {"type": name}, *ticks]
                (made,) = self.walked(size, "rules/circles", [*steps, {**done(hand, ".channel-form button[type=submit]"), "probe": looked("made", name), "shot": str(OUT / f"chromium-{size[0]}-channel-{hand}.png")}])
                self.assertEqual(made["reach"], [REACHES, MISSES])
                write = {"probe": looked("picked", name)}
                text = {**done(hand, ".radio-speak form.composer textarea", "End"), "type": f"{WORDS} "}
                send = {**done(hand, ".radio-speak form.composer button[type=submit]"), "probe": looked("sent", name), "shot": str(OUT / f"chromium-{size[0]}-message-{hand}.png")}
                picked, sent = self.walked(size, "radio", [write, text, send])
                self.assertEqual(picked["status"], f"{REACHES} {MISSES}")
                self.assertIn("handed over", sent["toast"])
                self.assertEqual(sorted(row["to"][0] for row in self.news() if row["text"].endswith(WORDS)), ["Ada", "Bo"])
                (self.council / "news.jsonl").unlink()
        self.matrix_runs()
        self.mail_runs()
        self.assertEqual((len(self.homeserver.posted()), len(self.box.sent)), (len(HANDS) * 2, len(HANDS)))

    def test_a_channel_is_made_and_written_to_on_a_phone(self):
        self.written_to(SIZES[0])

    def test_a_channel_is_made_and_written_to_on_a_desktop(self):
        self.written_to(SIZES[1])

    def mirrored(self, size: tuple[int, int]) -> None:
        self.homeserver.joined = {ALICE: "Alice", "@zed:hs.test": "Zed"}
        form = "[data-mirror-form]"
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                self.walked(size, "rules/circles", [turned(hand, "Mirrored groups"), {**done(hand, f'{form} input[name="room"]', "End"), "type": TEAM_ROOM}, {**done(hand, f"{form} button[type=submit]"), "probe": looked("mirrored")}])
                self.matrix_runs()
                (found,) = self.walked(size, "rules/circles", [{**turned(hand, "Mirrored groups"), "probe": looked("mirrored"), "shot": str(OUT / f"chromium-{size[0]}-mirror-{hand}.png")}])
                self.assertEqual(found["rows"], ["Alice", "Zed unmapped"])
                (ended,) = self.walked(size, "rules/circles", [turned(hand, "Mirrored groups"), {**done(hand, "[data-unmirror]"), "probe": looked("unmirrored")}])
                self.assertTrue(ended["gone"])
                self.assertEqual(self.view()["sources"], [])

    def test_a_circle_mirrors_a_room_on_a_phone(self):
        self.mirrored(SIZES[0])

    def test_a_circle_mirrors_a_room_on_a_desktop(self):
        self.mirrored(SIZES[1])


if __name__ == "__main__":
    unittest.main()
