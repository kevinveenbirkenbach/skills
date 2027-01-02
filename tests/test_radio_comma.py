"""A name that holds a comma is one name while nobody bears a part of it."""

from __future__ import annotations

import json
import unittest

from radio_support import RadioCase

WHOLE = "Plan, build, test"


class TestCommaName(RadioCase):
    def setUp(self) -> None:
        super().setUp()
        self.name("s4", WHOLE)

    def to(self) -> list[list[str]]:
        return [row["to"] for row in self.rows()]

    def test_an_agent_whose_name_holds_a_comma_is_addressed_alone_and_hears_it(self) -> None:
        self.send("s1", "post", "see the plan", "--to", WHOLE)
        self.assertEqual(self.to(), [[WHOLE]])
        self.assertIn("see the plan", self.delivered("mailbox", "s4"))
        self.assertNotIn("see the plan", self.delivered("mailbox", "s2"))

    def test_a_call_to_its_session_and_a_second_name_beside_it_pass(self) -> None:
        self.send("s1", "send", "call", "now", "--to", f" {WHOLE} ", "--sid", "s4")
        self.send("s1", "post", "both", "--to", WHOLE, "--to", "Two,Three")
        self.assertEqual(self.to(), [[WHOLE], [WHOLE, "Two", "Three"]])

    def test_a_title_that_lists_an_agent_a_principal_or_an_office_takes_none_of_its_mail(self) -> None:
        self.plant()
        (self.root / "radio-acl.json").write_text(json.dumps({"principals": {"p": {"name": "Hermes", "read": ["post"], "post": []}}}), encoding="utf-8")
        for title, wanted in (("Two,Three", ["Two", "Three"]), ("Two, gone", ["Two", "gone"]), ("gone, two (work)", ["gone", "two (work)"]), ("gone,Operator", ["gone", "Operator"]), ("gone,hermes", ["gone", "hermes"])):
            with self.subTest(title=title):
                self.name("s5", title)
                self.send("s1", "post", "for the two", "--to", title)
                self.assertEqual(self.to()[-1], wanted)

    def test_a_title_that_lists_an_agent_whose_claim_ended_takes_none_of_its_mail(self) -> None:
        office = self.root / "work" / "gone"
        office.mkdir(parents=True)
        (office / "claim.json").write_text(json.dumps({"session": "s9", "runtime": "claude-code", "name": "Nine", "beat": 1}), encoding="utf-8")
        self.name("s5", "Nine, build")
        self.send("s1", "post", "for nine", "--to", "Nine, build")
        self.assertEqual(self.to(), [["Nine", "build"]])

    def test_a_name_nobody_bears_is_split_as_before_and_an_empty_one_is_refused(self) -> None:
        self.send("s1", "post", "x", "--to", "Plan, build")
        self.assertEqual(self.to(), [["Plan", "build"]])
        refused = self.radio(self.home, "s1", "", "post", "x", "--to", " , ")
        self.assertEqual((refused.returncode, "names nobody" in refused.stderr), (2, True))
        many = self.radio(self.home, "s1", "", "send", "call", "x", "--to", "Two,Three", "--sid", "s2")
        self.assertIn("--sid takes a call with a single --to", many.stderr)


if __name__ == "__main__":
    unittest.main()
