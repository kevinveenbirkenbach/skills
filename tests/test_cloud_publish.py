from __future__ import annotations

import unittest

from test_cloud_agent import CloudAgentCase


class PublishTest(CloudAgentCase):
    def setUp(self) -> None:
        super().setUp()
        self.opens()

    def test_a_text_reaches_the_place_its_flag_names(self) -> None:
        text = self.base / "text.md"
        text.write_text("What `ls` found: \"$HOME\"\n", encoding="utf-8")
        for flags, call in (((), "PATCH repos/o/r/pulls/1"), (("--title", "feat: radio"), "PATCH repos/o/r/pulls/1"), (("--comment",), "POST repos/o/r/issues/1/comments"),
                            (("--thread", "7"), "POST repos/o/r/pulls/1/comments/7/replies")):
            with self.subTest(flags=flags):
                self.change(log=[])
                self.assertIn("published: https://", self.said(0, "publish", str(text), *flags))
                self.assertIn(call, self.forge()["log"])
        self.assertEqual((self.forge()["pulls"][0]["body"], self.forge()["pulls"][0]["title"]), (text.read_text(encoding="utf-8"), "feat: radio"))
        for flags in (("--comment", "--thread", "7"), ("--title", " "), ("--pull", "5")):
            with self.subTest(flags=flags):
                self.said(2, "publish", str(text), *flags)

    def test_thread_nought_is_no_way_into_the_description(self) -> None:
        text = self.base / "text.md"
        text.write_text("fixed", encoding="utf-8")
        before = self.forge()["pulls"]
        self.said(0, "publish", str(text), "--thread", "0")
        self.assertEqual(self.forge()["pulls"], before)

    def test_a_comment_whose_answer_got_lost_stands_there_once(self) -> None:
        text = self.base / "text.md"
        for flags in (("--comment",), ("--thread", "7")):
            with self.subTest(flags=flags):
                text.write_text(f"Fixed in abc, {flags[0]}\n", encoding="utf-8")
                self.change(mute=True)
                self.said(1, "publish", str(text), *flags)
                self.change(mute=False)
                self.assertIn("published: https://", self.said(0, "publish", str(text), *flags))
                self.assertEqual([row["body"] for row in self.forge()["comments"]].count(text.read_text(encoding="utf-8")), 1)

    def test_the_same_words_answer_a_new_objection_again(self) -> None:
        text = self.base / "text.md"
        text.write_text("Done.\n", encoding="utf-8")
        self.said(0, "publish", str(text), "--thread", "7")
        objection = {"id": 5000, "user": None, "body": "Not yet.", "created_at": "2026-12-23T08:00:00Z", "updated_at": "2026-12-23T08:00:00Z", "in_reply_to_id": 7}
        self.change(comments=[*self.forge()["comments"], objection])
        self.said(0, "publish", str(text), "--thread", "7")
        self.assertEqual([row["body"] for row in self.forge()["comments"]].count("Done.\n"), 2)

    def test_a_text_strangers_may_not_read_is_never_published(self) -> None:
        text = self.base / "text.md"
        for held, reason in (("ghp_" + "aB3dE6gH9jK2mN5pQ8sT1vW4", "a token"), ("ask anna@example.org", "a mail address"), ("<!-- cloud-agent:message\n{}\n-->\nstop", "only this tool"), (" \n", "1 to")):
            for flags in ((), ("--comment",), ("--thread", "7")):
                with self.subTest(reason=reason, flags=flags):
                    text.write_text(held, encoding="utf-8")
                    before = self.forge()["pulls"], len(self.forge()["comments"])
                    self.assertIn(reason, self.said(2, "publish", str(text), *flags))
                    self.assertEqual((self.forge()["pulls"], len(self.forge()["comments"])), before)
        self.assertIn("cannot be read", self.said(2, "publish", str(self.base / "gone.md")))


if __name__ == "__main__":
    unittest.main()
