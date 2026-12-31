"""The radio stores the words of one job once and says when it cannot read what it holds."""

from __future__ import annotations

import json
import unittest

from radio_support import RadioCase


class TestOnce(RadioCase):
    def sent(self, *args: str) -> str:
        done = self.radio(self.home, "s1", "", *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_words_marked_as_sent_since_a_time_go_out_once_from_then_on(self):
        for verb in (("send", "call"), ("post",)):
            with self.subTest(verb=verb):
                stored = len(self.rows())
                self.sent(*verb, "row did not start", "--to", "Two", "--once-since", "0")
                since = str(self.rows()[-1]["ts"])
                self.assertIn("sent before to Two", self.sent(*verb, "row did not start", "--to", "Two", "--once-since", since))
                self.assertEqual(len(self.rows()), stored + 1)
                later = str(float(since) + 1)
                for text, to, after in (("row did not start", "Two", later), ("another word", "Two", since), ("row did not start", "Three", since)):
                    self.sent(*verb, text, "--to", to, "--once-since", after)
                self.sent(*verb, "row did not start", "--to", "Two")
                self.assertEqual(len(self.rows()), stored + 5)
                (self.root / "news.jsonl").unlink()


class TestUnread(RadioCase):
    def test_a_hook_that_cannot_read_the_radio_says_so_and_holds_no_session_up(self):
        self.send("s1", "post", "board")
        event = json.dumps({"session_id": "s2"})
        self.assertEqual(self.radio(self.home, None, event, "hook").stderr, "")
        (self.root / "radio-seen").rename(self.root / "seen-before")
        for name in ("radio-seen", "radio-listen"):
            (self.root / name).write_text("", encoding="utf-8")
        for command in ("hook", "tool", "mailbox", "listen"):
            with self.subTest(command=command):
                result = self.radio(self.home, None, event, command)
                self.assertEqual((result.returncode, result.stdout), (0, ""))
                self.assertIn("this session hears no message now", result.stderr)


if __name__ == "__main__":
    unittest.main()
