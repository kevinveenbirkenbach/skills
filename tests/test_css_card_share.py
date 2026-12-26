from __future__ import annotations

import re
import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
PAINTED = re.compile(r"(?:^|[;{\s])(?:background(?:-color)?|color|fill|stroke|border(?:-[a-z]+)*|outline(?:-color)?)\s*:\s*var\(--card\)")


def painted_with_share(text: str) -> list[str]:
    """Args:
        text: one stylesheet.

    Returns:
        Every declaration that paints with --card, which holds the glass card's share in percent, not a colour.
    """
    return [match.group(0).strip(" ;{") for match in PAINTED.finditer(text)]


class TestCardShareIsNoColour(unittest.TestCase):
    def test_no_stylesheet_paints_with_the_card_share(self):
        found = {path.name: painted_with_share(path.read_text(encoding="utf-8")) for path in sorted(TEMPLATES.glob("*.css"))}
        self.assertEqual({name: hits for name, hits in found.items() if hits}, {})

    def test_negative_control_a_background_of_the_card_share_is_found(self):
        self.assertEqual(painted_with_share(".x { padding: 4px; background: var(--card); }"), ["background: var(--card)"])

    def test_the_share_inside_color_mix_is_no_finding(self):
        self.assertEqual(painted_with_share(":root { --glass-card: color-mix(in srgb, var(--panel) var(--card), transparent); }"), [])


if __name__ == "__main__":
    unittest.main()
