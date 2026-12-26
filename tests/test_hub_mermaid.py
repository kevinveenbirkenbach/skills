from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import exchange

FOLDER = HUB / "vendor" / "mermaid"
FILEMODE = HUB / "templates" / "filemode.js"
PROBE = """
const F = require(process.argv[1]);
const style = (selectorText, values) => ({type: 1, cssRules: [], selectorText, cssText: `${selectorText} { }`, style: {getPropertyValue: (name) => values[name] || ""}});
const failed = new Error("Parse error on line 2:\\nflowchart TD\\n    A -->\\n-----------^\\nExpecting 'NODE_STRING'");
console.log(JSON.stringify({
  dark: F.mermaidConfig("dark"), light: F.mermaidConfig("light"), unknown: F.mermaidConfig(""),
  kept: [
    style("#d1 .node rect", {}), style("#d1", {"font-size": "16px", position: "fixed"}), style("#d1 .a, .match-card", {}), style("#d1 ~ .match-card", {}),
    style(":root", {}), {...style("#d1 .a", {}), cssRules: [{}]}, {type: 7, name: "match-flip", cssRules: [{}, {}], cssText: "@keyframes match-flip {}"}, {type: 5, cssText: "@font-face {}"},
  ].map((rule) => F.confined("d1", rule)),
  errors: [failed, {str: "Lexical error"}, "plain", null, new Error("  ")].map(F.diagramError),
}));
"""


def pin_breaks(folder: Path) -> list[str]:
    """Args:
        folder: a vendor/mermaid folder holding PIN.json and the file it names.

    Returns:
        what breaks the pin: an empty list when the file's sha256 and version match PIN.json.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    data = (folder / pin["file"]).read_bytes()
    breaks = []
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        breaks.append("sha256")
    if f'version:"{pin["version"]}"'.encode() not in data:
        breaks.append("version")
    return breaks


class TestMermaidPin(unittest.TestCase):
    def test_the_vendored_file_matches_its_pinned_sha256_and_version(self):
        self.assertEqual(pin_breaks(FOLDER), [])

    def test_negative_control_a_changed_byte_fails_the_pin(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            shutil.copy(FOLDER / "PIN.json", copy / "PIN.json")
            data = bytearray((FOLDER / "mermaid.min.js").read_bytes())
            data[len(data) // 2] ^= 0x01
            (copy / "mermaid.min.js").write_bytes(bytes(data))
            self.assertEqual(pin_breaks(copy), ["sha256"])


class TestMermaidRoute(HubCase):
    def test_the_hub_serves_the_vendored_library_with_a_script_type(self):
        status, headers, body = self.get("/vendor/mermaid.min.js")
        self.assertEqual((status, headers["content-type"]), (200, "text/javascript; charset=utf-8"))
        self.assertEqual(headers["content-security-policy"], exchange.PLAIN_CSP)
        self.assertEqual(body, (FOLDER / "mermaid.min.js").read_bytes())

    def test_negative_control_the_pin_and_licence_are_not_served(self):
        for path in ("/vendor/PIN.json", "/vendor/mermaid", "/vendor/mermaid.js"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMermaidConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(FILEMODE)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_diagrams_render_strict_without_html_labels_in_the_hub_theme(self):
        for mode, theme in (("dark", "dark"), ("light", "default"), ("unknown", "default")):
            with self.subTest(mode=mode):
                config = self.data[mode]
                self.assertEqual((config["securityLevel"], config["theme"], config["startOnLoad"]), ("strict", theme, False))
                self.assertEqual((config["htmlLabels"], config["flowchart"]["htmlLabels"], config["suppressErrorRendering"]), (False, False, True))

    def test_of_a_diagram_style_only_rules_for_its_own_parts_stay(self):
        self.assertEqual(self.data["kept"], ["#d1 .node rect { }", "#d1 { font-size: 16px; }", "", "", "", "", "", ""])

    def test_a_parse_error_becomes_the_tooltip_and_an_empty_one_a_fallback(self):
        errors = self.data["errors"]
        self.assertTrue(errors[0].startswith("Parse error on line 2:"))
        self.assertEqual(errors[1:], ["Lexical error", "plain", "Diagram error", "Diagram error"])


if __name__ == "__main__":
    unittest.main()
