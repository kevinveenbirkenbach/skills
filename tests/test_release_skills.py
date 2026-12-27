from __future__ import annotations

import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
RELEASE = ["kvb-release", "kvb-release-article", "kvb-release-changelog", "kvb-release-post"]
CUT = "kvb-release-cut"


class TestReleaseSkills(unittest.TestCase):
    def test_the_release_skills_are_the_four_methods_and_the_cut(self):
        self.assertEqual(sorted(path.parent.name for path in SKILLS.glob("kvb-release*/SKILL.md")), sorted([*RELEASE, CUT]))


if __name__ == "__main__":
    unittest.main()
