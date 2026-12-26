"""A public reason for a false alarm holds nothing strangers may not read."""

from __future__ import annotations

import shutil
import unittest

import test_security_cloud as cloud


class TestReason(cloud.CloudCase):
    def setUp(self):
        super().setUp()
        self.write("app.py", "a = 1  # MARK-LOW\n")
        self.scan()

    def refused(self, reason: str, said: str) -> None:
        result = self.judge(reason, "FAKE-LOW-3", "app.py", 1)
        self.assertEqual((result.returncode, result.stdout, said in result.stderr, reason in result.stderr), (2, "", True, False), result.stderr)
        self.assertEqual(self.private()[1]["judged"], {})

    def test_a_reason_with_personal_data_is_refused_by_its_kind(self):
        for held, kind in (("10.0.0.5", "a private network address"), ("jo@example.org", "a mail address"), ("nas.fritz.box", "a name of the home network")):
            with self.subTest(kind=kind):
                self.refused(f"only a sample for {held}", kind)

    def test_without_the_check_no_reason_is_taken(self):
        shutil.rmtree(self.skill.with_name("kvb-check-leaks"))
        self.refused("only a sample", "kvb-check-leaks")


if __name__ == "__main__":
    unittest.main()
