"""Exercise requirement 099: a Match card's headline is cut to 120 characters, its command and hash stay whole."""

from __future__ import annotations

import unittest

import hub_support  # noqa: F401
from kvb_orchestrator import payloads
from kvb_orchestrator.matching import HEADLINE, headline
from test_hub_match import MatchCase

LONG = "gh workflow run entry-manual-steer.yml --repo kevinveenbirkenbach/infinito-nexus-core " + " ".join(f"-f priority{index}=drv-intel#0@host+clearnet%debian:amd64" for index in range(15))


class TestHeadline(unittest.TestCase):
    def test_a_title_that_fits_stays_unchanged(self):
        card = {"title": "x" * HEADLINE}
        self.assertIs(headline(card), card)

    def test_a_long_title_is_cut_at_the_last_word_boundary_and_keeps_its_full_text(self):
        cut = headline({"title": LONG})
        self.assertLessEqual(len(cut["title"]), HEADLINE)
        self.assertTrue(cut["title"].endswith("…"))
        self.assertTrue(LONG.startswith(cut["title"][:-1]))
        self.assertEqual(LONG[len(cut["title"]) - 1], " ")
        self.assertEqual(cut["title_full"], LONG)

    def test_a_single_word_longer_than_the_limit_is_cut_inside_the_word(self):
        cut = headline({"title": "a" * 500})
        self.assertEqual(cut["title"], "a" * (HEADLINE - 1) + "…")

    def test_a_command_card_is_titled_by_the_first_sentence_of_its_reason(self):
        address = "https://github.com/acme/tool/pull/7"
        cases = {
            "Publish pkgmgr 2.27.0. It needs one click.": "Publish pkgmgr 2.27.0.",
            "Takes the patch of J. Doe. Nothing after that.": "Takes the patch of J. Doe.",
            "Ready to merge? Every check is green.": "Ready to merge?",
            "No end in sight\nsecond line": "No end in sight",
            "Ship it. It takes a minute.": "Ship it.",
            "Merge PR 7. Then nothing.": "Merge PR 7.",
            "Merge PR 7. Decide the rest later.": "Merge PR 7.",
            "Run it in CI. It is slow here.": "Run it in CI.",
            "Nimm z. B. den ersten. Then go.": "Nimm z. B. den ersten.",
            "See Nr. 7 first. Then go.": "See Nr. 7 first.",
            "Es beginnt am 5. Dezember. Then go.": "Es beginnt am 5. Dezember.",
            "1. Build it now. 2. Ship it.": "1. Build it now.",
            "Startet den 2. Versuch der Ablage. Danach nichts.": "Startet den 2. Versuch der Ablage.",
            "Es kommt Fr. Muster. Then go.": "Es kommt Fr. Muster.",
            "Merge #7. Then nothing.": "Merge #7.",
            "Takes the disk below 40.": "Takes the disk below 40.",
            f"Merge [pull request 7]({address}) with **one click**. Then `make install`.": "Merge pull request 7 with one click.",
        }
        for reason, title in cases.items():
            with self.subTest(reason=reason):
                card = headline({"kind": "command", "title": LONG, "reason": reason})
                self.assertEqual((card["title"], card["title_full"], card["reason"]), (title, LONG, reason))

    def test_a_first_sentence_that_is_too_long_is_cut_like_any_title(self):
        card = headline({"kind": "command", "title": "make ship", "reason": "word " * 60})
        self.assertLessEqual(len(card["title"]), HEADLINE)
        self.assertTrue(card["title"].endswith("…"))
        self.assertEqual(card["title_full"], "make ship")

    def test_only_a_command_card_with_a_reason_changes_its_title(self):
        for card in ({"kind": "command", "title": "make ship", "reason": "-"}, {"kind": "command", "title": "make ship", "reason": ""}, {"kind": "commit", "title": "fix: x", "reason": "Why. More."}):
            with self.subTest(card=card):
                self.assertIs(headline(card), card)


class TestHeadlineCard(MatchCase):
    def test_a_long_command_card_carries_its_reason_as_title_the_full_command_and_the_uncut_hash(self):
        self.operator_row("operator/steer", LONG, str(self.work))
        card = self.card("operator:operator/steer")
        self.assertEqual((card["title"], card["command"], card["title_full"]), ("ship the release notes", LONG, LONG))
        self.assertEqual(card["hash"], payloads.shown_files.payload_hash(LONG, str(self.work), payloads.shown_files.bound(payloads.shown_files.listed(LONG, str(self.work), []))))


if __name__ == "__main__":
    unittest.main()
