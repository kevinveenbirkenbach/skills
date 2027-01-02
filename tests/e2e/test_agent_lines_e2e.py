from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator.agentsettings import LINES_ROUTE
from test_hub_agent_lines import LinesCase, row

OUT = shots("hub-501-shots")
WIDTHS = ((1440, 900), (1280, 800), (390, 844))
PHONE = 720
THEMES = ("light", "dark")
TABLE, DAYS = "rules/agents", "resources/daily"
PRESS = (HERE.parent / "fixtures" / "agentlines" / "press.js").read_text(encoding="utf-8")
USER_FILE = {"file": "/home/ada/.claude/settings.json", "value": "250000", "read": True}


@needs_chromium
class TestAgentLines(LinesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    counted = 0

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.named("s-ada", "Ada")
        self.claim("s-ada", "Ada")

    def walked(self, *steps: dict) -> list[dict]:
        """Args:
            steps: the steps of one visit, each {probe} the name of what press.js waits for, with the driver's own keys.
        """
        self.counted += 100
        width, height = WIDTHS[0]
        plan = [{"width": width, "height": height, "url": None, "shot": str(OUT / f"chromium-{width}-{self._testMethodName}-{self.counted + at}.png"), **step, "probe": PRESS.replace("PAGE_HELPERS;", base.HELPERS).replace("@WHAT@", step["probe"])} for at, step in enumerate(steps)]
        data = self.drive(plan, {**self.authenticator(), "signCount": self.counted})
        self.assertEqual(data["errors"], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
        return data["results"]

    def looked(self, name: str, view: str) -> list[dict]:
        """Args:
            name: look or days, also the name of the pictures.
            view: the page, opened in every window of WIDTHS and in both themes.
        """
        found = []
        for theme in THEMES:
            settings = self.httpd.hub.settings
            settings.put({**settings.get(), "theme": theme}, settings.get())
            found += self.walked(*({"width": width, "height": height, "url": self.page(view, f"{theme}-{width}"), "probe": name, "shot": str(OUT / f"chromium-{width}-{theme}-{name}.png")} for width, height in WIDTHS))
        return found

    def page(self, view: str, visit: str) -> str:
        return f"http://localhost:{self.port}/?{visit}#{view}"

    def test_the_keyboard_alone_sets_a_size_in_the_dialog_and_the_table_goes_back_to_the_default(self):
        self.measured(row(self.today, "s-ada", cost=4.5, pauses=2, paused=100), anywhere={"compact": USER_FILE, "effort": None})
        *_, moved, signed = self.walked(
            {"url": self.page(DAYS, "dialog"), "probe": "days"},
            {"tabTo": '[data-agent-open="Ada"]', "keys": ["Enter"], "probe": "opened"},
            {"tabTo": '.agent-tab[data-tab="settings"]', "keys": ["Enter"], "probe": "pane"},
            {"tabTo": '.agent-line input[type="range"]', "keys": ["End", "ArrowLeft"], "probe": "pane"},
            {"tabTo": "[data-line-sign]", "keys": ["Enter"], "probe": "signed"},
        )
        self.assertEqual((moved["size"], signed["size"], signed["held"]), ("990,000 tokens", "990,000 tokens", True))
        self.assertIn("$4.50, 2 pauses of 50 s", signed["cost"])
        self.assertIn("/home/ada/.claude/settings.json", signed["beaten"][0])
        self.assertEqual(self.run_line()["status"], "done")
        self.assertEqual(self.read(LINES_ROUTE)["lines"]["agent"], {"Ada": {"compact": 990000}})
        shown, back = self.walked({"url": self.page(TABLE, "back"), "probe": "row"}, {"tabTo": 'tr[data-line="agent Ada"] .line-back', "keys": ["Enter"], "probe": "agreed"})
        self.assertEqual((shown["size"], back["size"]), ("990,000 tokens", "default: Claude Code chooses"))
        self.assertEqual(self.run_line()["status"], "done")
        self.assertEqual(self.read(LINES_ROUTE)["lines"]["agent"], {})

    def test_the_dialog_stays_in_each_window_when_the_settings_make_it_higher(self):
        self.measured(row(self.today, "s-ada", cost=4.5), anywhere={"compact": USER_FILE, "effort": None})
        for width, height in WIDTHS:
            size = {"width": width, "height": height}
            *_, pane = self.walked({**size, "url": self.page(DAYS, f"high-{width}"), "probe": "days"}, {**size, "tabTo": '[data-agent-open="Ada"]', "keys": ["Enter"], "probe": "opened"},
                                   {**size, "tabTo": '.agent-tab[data-tab="settings"]', "keys": ["Enter"], "probe": "pane"})
            self.assertTrue(pane["inside"], width)

    def test_the_table_fits_each_window_and_names_the_file_that_beats_it(self):
        self.measured(row(self.today, "s-ada"), anywhere={"compact": USER_FILE, "effort": None})
        opened = self.looked("look", TABLE)
        for found in opened:
            self.assertIn("/home/ada/.claude/settings.json sets 250,000 tokens", found["beaten"][0])
            self.assertFalse(found["wide"])
        for (width, _), found in zip(WIDTHS * len(THEMES), opened, strict=True):
            if width > PHONE:
                self.assertNotIn(False, found["fits"])

    def test_the_daily_page_shows_the_measurement_in_each_window(self):
        self.measured(row(self.today, "s-ada", cost=4.5))
        for found in self.looked("days", DAYS):
            self.assertEqual(found["rows"][0][:2], [self.today, "Ada"])
            self.assertIn("$4.50", " ".join(found["rows"][0]))
            self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
