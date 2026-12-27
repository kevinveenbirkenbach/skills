from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import stub

sys.path.insert(0, str(Path(__file__).resolve().parent / "e2e"))

import firefox_kit

NO_NAMESPACE = "Sandbox: CanCreateUserNamespace() clone() failure: ENOSPC"


class TestFirefoxFault(unittest.TestCase):
    def setUp(self):
        firefox_kit.firefox_fault.cache_clear()
        self.addCleanup(firefox_kit.firefox_fault.cache_clear)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.browser = stub("hub/e2e-firefox-no-namespace.sh", Path(tmp.name) / "firefox")

    def test_a_firefox_on_the_path_that_dies_at_launch_is_unavailable_and_the_reason_quotes_its_error(self):
        self.assertTrue(shutil.which(str(self.browser)))
        self.assertEqual(firefox_kit.firefox_fault(str(self.browser)), f"Firefox does not start: browser exited with 1: {NO_NAMESPACE}")

    def test_the_launch_probe_runs_once_per_binary(self):
        first = firefox_kit.firefox_fault(str(self.browser))
        second = firefox_kit.firefox_fault(str(self.browser))
        self.assertEqual((second, self.browser.with_name("firefox.launches").read_text(encoding="utf-8").splitlines()), (first, ["launch"]))

    def test_a_missing_firefox_is_named(self):
        missing = self.browser.with_name("gone")
        self.assertEqual(firefox_kit.firefox_fault(str(missing)), f"no Firefox: {missing} is not on PATH")


if __name__ == "__main__":
    unittest.main()
