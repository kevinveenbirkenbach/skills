from __future__ import annotations

import re
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
FORBIDDEN = re.compile(r"^(outline.*|transform|scale|rotate|translate|border|border-.*width)$")
OLD_UI = """
.is-working { --beat: var(--ok); animation: lub-dub 1.2s ease-in-out infinite; }
@keyframes lub-dub {
  0%, 42%, 100% { transform: scale(1); box-shadow: 0 0 0 0 transparent; }
  10% { transform: scale(1.025); box-shadow: 0 0 10px 2px var(--beat); }
}
@keyframes lub-dub-glow {
  0%, 42%, 100% { box-shadow: 0 0 4px 0 var(--beat); }
  10%, 30% { box-shadow: 0 0 12px 3px var(--beat); }
}
:where(.calm) { .is-working { animation-name: lub-dub-glow; animation-duration: 1.2s !important; } }
"""
OLD_QUEUE = """
.queue-card.is-working { border-color: var(--ok); animation-name: queue-pulse; }
@keyframes queue-pulse {
  0%, 42%, 100% { box-shadow: inset 0 0 4px 1px var(--beat); }
  10%, 30% { box-shadow: inset 0 0 12px 2px var(--beat); }
}
"""


def stylesheets() -> dict[str, str]:
    """Returns:
        Every stylesheet under orchestrator/templates by relative path.
    """
    return {str(path.relative_to(TEMPLATES)): path.read_text(encoding="utf-8") for path in sorted(TEMPLATES.rglob("*.css"))}


def keyframes(css: str) -> dict[str, dict[str, str]]:
    """Args:
        css: a stylesheet.

    Returns:
        Per @keyframes name every property its steps set, joined with ' | ' when several steps set it.
    """
    found: dict[str, dict[str, str]] = {}
    for start in re.finditer(r"@keyframes\s+([\w-]+)\s*\{", css):
        depth, at = 1, start.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[at], 0)
            at += 1
        props: dict[str, str] = {}
        for decls in re.findall(r"\{([^{}]*)\}", css[start.end():at - 1]):
            for decl in decls.split(";"):
                if ":" in decl:
                    key, value = decl.split(":", 1)
                    props[key.strip()] = f"{props[key.strip()]} | {value.strip()}" if key.strip() in props else value.strip()
        found[start.group(1)] = props
    return found


def working_animations(css: str) -> set[str]:
    """Args:
        css: a stylesheet.

    Returns:
        The @keyframes names any rule whose selector names .is-working applies, nested rules included.
    """
    frames = set(keyframes(css))
    names: set[str] = set()
    for selector, block in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if "is-working" not in selector or "is-arriving" in selector or selector.strip().startswith("@keyframes"):
            continue
        for decl in block.split(";"):
            if decl.strip().startswith("animation"):
                names |= {word for word in re.findall(r"[\w-]+", decl.split(":", 1)[1]) if word in frames}
    return names


def spills(frames: dict[str, str]) -> list[str]:
    """Args:
        frames: the properties one @keyframes sets, from keyframes().

    Returns:
        What lets it move or outgrow its card: an outline, transform, scale, border or any box-shadow that is not inset.
    """
    found = [key for key in frames if FORBIDDEN.search(key)]
    for value in frames.get("box-shadow", "").split(" | "):
        for shadow in re.split(r",(?![^(]*\))", value):
            if shadow.strip() and not shadow.strip().startswith("inset") and shadow.strip() not in ("none",):
                found.append(f"box-shadow: {shadow.strip()}")
    return found


def violations(css: str) -> list[str]:
    """Args:
        css: the stylesheets joined.

    Returns:
        Every working animation that spills, as 'name: what'.
    """
    frames = keyframes(css)
    return [f"{name}: {what}" for name in sorted(working_animations(css)) for what in spills(frames[name])]


class TestInwardPulse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheets = stylesheets()
        cls.css = "\n".join(cls.sheets.values())

    def test_no_template_names_queue_pulse(self):
        found = [str(path.relative_to(TEMPLATES)) for path in TEMPLATES.rglob("*") if path.is_file() and "queue-pulse" in path.read_text(encoding="utf-8", errors="ignore")]
        self.assertEqual(found, [])

    def test_every_box_shadow_in_lub_dub_glow_is_inset(self):
        shadows = keyframes(self.css)["lub-dub-glow"]["box-shadow"].split(" | ")
        self.assertGreaterEqual(len(shadows), 2)
        self.assertTrue(all(shadow.startswith("inset ") for shadow in shadows), shadows)

    def test_lub_dub_glow_is_the_only_working_pulse(self):
        self.assertEqual(working_animations(self.css), {"lub-dub-glow"})
        self.assertNotIn("lub-dub", keyframes(self.css))

    def test_no_keyframes_applied_to_a_working_card_outline_move_or_outgrow_it(self):
        self.assertEqual(violations(self.css), [])

    def test_the_queue_arrival_pulse_is_the_shared_one(self):
        self.assertIn("lub-dub-glow", re.search(r"^\.queue-card\.is-working\.is-arriving \{([^}]*)\}", self.sheets["style-firewall.css"], re.MULTILINE).group(1))

    def test_negative_control_the_old_css_is_caught(self):
        self.assertEqual(violations(OLD_UI + OLD_QUEUE), [
            "lub-dub: transform", "lub-dub: box-shadow: 0 0 0 0 transparent", "lub-dub: box-shadow: 0 0 10px 2px var(--beat)",
            "lub-dub-glow: box-shadow: 0 0 4px 0 var(--beat)", "lub-dub-glow: box-shadow: 0 0 12px 3px var(--beat)",
        ])

    def test_negative_control_the_old_glow_spilled_and_the_old_queue_name_is_found(self):
        self.assertEqual(spills(keyframes(OLD_UI)["lub-dub-glow"]), ["box-shadow: 0 0 4px 0 var(--beat)", "box-shadow: 0 0 12px 3px var(--beat)"])
        self.assertEqual(working_animations(OLD_UI + OLD_QUEUE), {"lub-dub", "lub-dub-glow", "queue-pulse"})


if __name__ == "__main__":
    unittest.main()
