from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

MODULE = HUB / "templates" / "matchrisk.js"
PROBE = r"""
const risk = require(process.argv[1]);
const cards = {plain: {kind: "command", root: false}, sudo: {kind: "command", root: true}, bind: {kind: "bind"}, both: {kind: "bind", root: true}, text: {kind: "command", root: "true"}, none: null};
const out = {risks: Object.fromEntries(Object.entries(cards).map(([name, card]) => [name, risk.riskOf(card)]))};
out.labels = ["bind", "sudo", ""].map(risk.labelOf);
risk.arm("a");
out.spent = [risk.consume("a"), risk.consume("a"), risk.consume("b")];
out.hold = risk.HOLD_MS;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchRisk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(MODULE)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_card_is_sudo_only_for_the_flag_true_and_red_wins_over_a_bind(self):
        self.assertEqual(self.data["risks"], {"plain": "", "sudo": "sudo", "bind": "bind", "both": "sudo", "text": "", "none": ""})

    def test_the_head_labels_are_signing_and_runs_as_root(self):
        self.assertEqual(self.data["labels"], ["🔐 Signing", "⚠ sudo: runs as root", ""])

    def test_a_completed_hold_arms_one_accept_of_that_card_only(self):
        self.assertEqual(self.data["spent"], [True, False, False])

    def test_the_hold_lasts_one_second(self):
        self.assertEqual(self.data["hold"], 1000)


if __name__ == "__main__":
    unittest.main()
