from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const rules = JSON.parse(process.argv[1]);
const tracks = (value) => value.split(/\s+(?![^(]*\))/).filter(Boolean);
const lastTrack = (value) => tracks(value).pop();
const out = {};
const facts = rules.find(([selector]) => selector.includes(".match-facts:empty") && selector.includes(":has("));
out.factsColumn = facts ? lastTrack(facts[1]["grid-template-columns"] || "") : null;
const pane = rules.find(([selector]) => selector.startsWith(".choice:has(") && selector.includes('.choice-preview[data-empty="true"]'));
out.paneColumn = pane ? lastTrack(pane[1]["grid-template-columns"] || "") : null;
out.paneGap = pane ? pane[1]["column-gap"] || null : null;
const base = rules.find(([selector]) => selector === ".choice");
out.transition = base ? base[1].transition || "" : "";
const calm = rules.find(([selector]) => selector.startsWith("@media (prefers-reduced-motion: reduce)") && selector.endsWith(".choice"));
out.calm = calm ? calm[1].transition || "" : null;
console.log(JSON.stringify(out));
"""


def rules_of(*names):
    found = []
    for name in names:
        css = (TEMPLATES / name).read_text(encoding="utf-8")
        for context, selector, body in re.findall(r"((?:@[^{}]+\{\s*(?:/\*[^*]*\*/\s*)?)?)([^{}@/]+)\{([^{}]*)\}", css):
            declarations = {}
            for part in body.split(";"):
                if ":" in part:
                    key, value = part.split(":", 1)
                    declarations[key.strip()] = value.strip()
            found.append([(context.split("{")[0].strip() + " " + selector.strip()).strip(), declarations])
    return found


class TestMatchFullWidth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, json.dumps(rules_of("style-base.css", "style-match.css"))], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_an_empty_facts_column_of_a_full_size_card_collapses_to_nothing(self):
        self.assertIn(self.data["factsColumn"], ("0", "0px"))

    def test_a_collapsed_facts_column_leaves_no_border_or_padding_behind(self):
        rules = dict(rules_of("style-match.css"))
        empty = next(body for selector, body in rules.items() if selector.endswith(".match-facts:empty") and ":has(" not in selector)
        self.assertEqual((empty.get("padding"), empty.get("border"), empty.get("max-height")), ("0", "0", "0"))

    def test_an_empty_preview_pane_gives_the_options_the_whole_row(self):
        self.assertEqual(self.data["paneColumn"], "minmax(0, 0fr)")
        self.assertEqual(self.data["paneGap"], "0")

    def test_the_widening_eases_like_the_preview_pane_and_stops_under_reduced_motion(self):
        self.assertIn("grid-template-columns .24s", self.data["transition"])
        self.assertEqual(self.data["calm"], "none")


if __name__ == "__main__":
    unittest.main()
