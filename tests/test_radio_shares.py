from __future__ import annotations

import time
import unittest

from radio_support import REPO_ROOT, RadioCase, load


class TestShares(RadioCase):
    def test_a_sender_that_floods_the_radio_pushes_out_its_own_rows_only(self):
        now = time.time()
        quiet = [{"ts": now - 900 + number, "from": "Two", "to": [], "text": f"quiet {number}", "class": "newsletter", "v": 2} for number in range(40)]
        loud = [{"ts": now - 800 + number, "from": "Three", "to": [], "text": f"loud {number}", "class": "newsletter", "v": 2} for number in range(460)]
        self.plant(*quiet, *loud)
        self.send("s3", "post", "loud again")
        self.send("s1", "post", "first word")
        rows = self.rows()
        self.assertEqual((rows[:40], [row["text"] for row in rows[-3:]]), (quiet, ["loud 459", "loud again", "first word"]))
        self.assertEqual((len(rows), rows[40]["text"]), (500, "loud 2"))
        archived = "".join(file.read_text(encoding="utf-8") for file in (self.root / "archive").iterdir())
        self.assertEqual([part in archived for part in ("quiet", "loud 0", "loud 1\"", "loud 2\"")], [False, True, True, False])

    def test_of_two_that_hold_as_much_the_older_row_leaves_and_what_joins_counts_for_its_sender(self):
        shares = load(REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "shares.py")
        rows = [{"ts": number, "from": name} for number, name in enumerate(("Two", "Three", "Two", "Three"))]
        for entries, left in (([{"from": "One"}], [0]), ([{"from": "Three"}], [1]), ([{"from": "Three"}, {"from": "Three"}], [1, 3])):
            with self.subTest(entries=entries):
                self.assertEqual([row["ts"] for row in shares.spared(rows, entries, 4, 0.0)[1]], left)

    def test_a_call_of_the_loudest_stays_while_a_calm_row_of_its_own_can_leave(self):
        shares = load(REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "shares.py")
        rows = [{"ts": number, "from": "One", "class": name} for number, name in enumerate(("call", "security", "post", "newsletter"))]
        for more, left in ((1, [2]), (2, [2, 3]), (3, [0, 2, 3])):
            with self.subTest(more=more):
                self.assertEqual([row["ts"] for row in shares.spared(rows, [{"from": "One"}] * more, 4, 0.0)[1]], left)

    def test_a_row_that_reaches_nobody_anymore_leaves_before_one_that_still_does(self):
        now = time.time()
        gone = [{"ts": now - 10 * 86400 + number, "from": f"Past {number % 250}", "to": [], "text": "old", "class": "newsletter", "v": 2} for number in range(500)]
        self.plant(*gone)
        for number in range(5):
            self.send("s3", "post", f"live {number}")
        self.assertEqual([row["text"] for row in self.rows()[-6:]], ["old", *(f"live {number}" for number in range(5))])

    def test_names_with_commas_between_them_each_get_the_post_and_no_name_is_refused(self):
        self.send("s1", "post", "both read this", "--to", "Two, Three")
        self.assertEqual(self.rows()[-1]["to"], ["Two", "Three"])
        for sid in ("s2", "s3"):
            with self.subTest(sid=sid):
                self.assertIn("both read this", self.delivered("mailbox", sid))
        self.assertEqual((self.radio(self.home, "s1", "", "post", "x", "--to", " , ").returncode, len(self.rows())), (2, 1))


if __name__ == "__main__":
    unittest.main()
