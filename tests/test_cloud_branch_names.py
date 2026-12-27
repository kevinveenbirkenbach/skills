"""The three places that judge the branch of a cloud agent agree with each other and with the lock."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "cloud" / "agent"), str(ROOT / "skills" / "kvb-org-parallel" / "scripts"), str(ROOT / "skills" / "kvb-org-route" / "scripts")]

import cloud_round
import cloudlanes
import package_norm
import place
import rulesets
import words

JUDGES = {"the cloud tool": words.BRANCH, "the route": place.BRANCH, "the start": cloud_round.FIELDS["branch"]}
LISTED = json.loads((ROOT / "skills" / "kvb-org-parallel" / "cloud-repositories.json").read_text(encoding="utf-8"))


class BranchNamesTest(unittest.TestCase):
    def test_no_agent_works_on_a_name_the_lock_leaves_out_for_robots(self) -> None:
        for pattern in sorted({pattern for entry in LISTED["repositories"] for pattern in rulesets.free(entry)}):
            name = pattern.removeprefix("refs/heads/").replace("*", "7")
            name = f"{name}x" if name.endswith("/") else name
            for judge, branch in JUDGES.items():
                with self.subTest(name=name, judge=judge):
                    self.assertIsNone(branch.fullmatch(name))

    def test_every_judge_says_the_same_of_a_name(self) -> None:
        for name, fits in {"feature/vpn-proof": True, "chore/lifecycle": True, "agent/a/b.c": True, "feature/VPN-proof": False, "cloud/x": False, "fix/x.lock": False, "fix/x.lock/y": False, "fix/x.locked": True, "main": False}.items():
            for judge, branch in JUDGES.items():
                with self.subTest(name=name, judge=judge):
                    self.assertEqual(branch.fullmatch(name) is not None, fits)

    def test_a_brief_names_its_whole_branch_or_none(self) -> None:
        for line, branch in {"Branch: feature/vpn-proof.": "feature/vpn-proof", "branch `fix/a_b` from main": "fix/a_b", "Branch: feature/VPN-proof": "", "Branch: feature/vpn-Proof": "", "Branch: update/flake": ""}.items():
            with self.subTest(line=line):
                self.assertEqual(cloudlanes.matched(cloudlanes.NAMED, line), branch)

    def test_a_topic_starts_only_when_the_cloud_tool_takes_it(self) -> None:
        for topic, fits in {"vpn-proof": True, "x" * 61: True, "VPN-proof": False, "a.b": False, "a_b": False, "-x": False, "x" * 62: False}.items():
            with self.subTest(topic=topic):
                self.assertEqual([cloud_round.FIELDS["topic"].fullmatch(topic) is not None, words.TOPIC.fullmatch(topic) is not None, package_norm.FIELDS["topic"](topic)], [fits] * 3)


if __name__ == "__main__":
    unittest.main()
