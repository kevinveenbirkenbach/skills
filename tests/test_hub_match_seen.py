from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
PROBE = r"""
const vm = require("vm");
const sandbox = {
  SignItems: require(process.argv[2]),
  matchOpenKey: () => "k", diffView: {opened: new Set(["k\na.py", "k\nb.py"])}, revealedKeys: () => new Set(),
  unopenedOf: (key, files, whole, opened) => files.filter((file) => !opened.has(`${key}\n${file.path}`)).map((file) => file.path),
  unrevealedOf: (key, files) => files.filter((file) => file.note === "masked"),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (card) => vm.runInNewContext("filesSeen", sandbox)(card);
const files = [{path: "a.py"}, {path: "b.py", note: "masked"}, {path: "c.py"}];
console.log(JSON.stringify({
  partial: run({kind: "commit", files}),
  all: run({kind: "commit", files: files.filter((file) => file.path === "a.py")}),
  command: run({kind: "command", files}),
  asked: run({kind: "ask", diff_sha256: "d", raw: false, files}),
  context: run({kind: "ask", diff_sha256: "", raw: false, files}),
  none: run({kind: "commit", files: []}),
}));
"""


def probed(source: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        What PROBE found.
    """
    block = re.search(r"^  function filesSeen\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
    done = subprocess.run(["node", "-e", PROBE, block, str(MATCH.with_name("signitems.js"))], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestFilesSeen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_an_unopened_file_and_an_unrevealed_masked_file_count_as_unseen(self):
        self.assertEqual(self.data["partial"], {"seen": 1, "total": 3})

    def test_a_card_whose_files_are_all_opened_counts_all_seen(self):
        self.assertEqual(self.data["all"], {"seen": 1, "total": 1})

    def test_only_cards_whose_files_the_grant_signs_count(self):
        self.assertEqual((self.data["command"], self.data["none"], self.data["context"]), (None, None, None))
        self.assertEqual(self.data["asked"], self.data["partial"])

    def test_negative_control_a_counter_blind_to_masked_blocks_counts_them_seen(self):
        blind = "...unrevealedOf(key, card.files, revealedKeys()).map((found) => found.path)"
        self.assertIn(blind, self.source)
        self.assertEqual(probed(self.source.replace(blind, "", 1))["partial"], {"seen": 2, "total": 3})


if __name__ == "__main__":
    unittest.main()
