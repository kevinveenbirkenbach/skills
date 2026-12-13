"""Validate the kvb-skill-tune skill text and its persistence targets."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-skill-tune" / "SKILL.md"


class TestAutotuneSkill(unittest.TestCase):

    def test_skill_has_no_own_reminder_hook(self):
        self.assertFalse((SKILL.parent / "hooks").exists())


if __name__ == "__main__":
    unittest.main()
