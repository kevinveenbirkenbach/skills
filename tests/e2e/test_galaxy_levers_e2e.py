from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import harbour_steer
from kvb_orchestrator.register import REGISTER, read_register
from test_circles_channels_e2e import HANDS, SIZES, done
from test_harbour_steer_e2e import REPO, SteerCase

OUT = shots("hub-399-shots")
LOOK = (HERE / "galaxy_hands.js").read_text(encoding="utf-8")
SUN = "github.com/me"
SPY = (HERE / "galaxy_spy.js").read_text(encoding="utf-8")


def looked(what: str, **given: object) -> str:
    return LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("ASKED_HERE", json.dumps([what, given]))


def spot(name: str) -> str:
    return f'.galaxy-spot[data-id="{name}"]'


@needs_chromium
class TestGalaxyLevers(SteerCase):
    lens = None
    counted = 0

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def walked(self, size: tuple[int, int], hand: str, steps: list[dict]) -> list[dict]:
        self.counted += 100
        first = {"url": f"{self.page_url}?{self.counted}#harbour/galaxy", "probe": looked("ready", id=SUN, hand=hand)}
        data = self.drive([{"width": size[0], "height": size[1], **step} for step in (first, *steps)], {**self.authenticator(), "signCount": self.counted}, init=SPY)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = [value for value in data["results"] if value is not None]
        for value in found:
            self.assertNotIn("error", value, value)
            self.assertFalse(value["wide"], value)
        self.assertEqual(found[0]["ready"], "true")
        return found[1:]

    def chosen(self, hand: str, name: str, label: str) -> list[dict]:
        """Returns:
            The steps that open the menu of a body and run one entry of it
            by that hand.
        """
        opened = {"menu": spot(name)} if hand == "mouse" else {"tabTo": spot(name), "keys": ["ContextMenu"]}
        listed = {**opened, "probe": looked("menu", label=label)}
        return [listed, {"click": "[data-e2e-pick]"}] if hand == "mouse" else [listed, {"keys": [*label.split()[-1], "Enter"]}]

    def shot(self, name: str, size: tuple[int, int], hand: str) -> dict:
        return {"shot": str(OUT / f"chromium-{size[0]}-{name}-{hand}.png")}

    def planet_made(self, size: tuple[int, int]) -> None:
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                (self.council / REGISTER).unlink(missing_ok=True)
                name = f"{SUN}/{hand}-{size[0]}"
                menu, start, bad, twin, good, added, made = self.walked(size, hand, [
                    *self.chosen(hand, SUN, "New planet"), {"probe": looked("form")},
                    {"keys": ["End"], "type": "Loud", "probe": looked("form", clear=True), **self.shot("bad-name", size, hand)},
                    {"type": REPO, "probe": looked("form", clear=True)}, {"type": name, "probe": looked("form")},
                    {**done(hand, ".harbour-new-pier button[type=submit]"), "probe": looked("added")},
                    {**done(hand, spot(SUN)), "probe": looked("spot", id=name, hand=hand), **self.shot("new-planet", size, hand)},
                ])
                self.assertIn("New planet", menu["labels"])
                self.assertEqual((start["value"], start["refused"]), (f"{SUN}/", True))
                self.assertEqual((bad["refused"], twin["refused"], good["refused"]), (True, True, False))
                self.assertIn("small letters", bad["why"])
                self.assertIn("stands already", twin["why"])
                self.assertEqual(good["why"], "")
                self.assertIn("operator row added", added["toast"])
                self.assertEqual(made["label"], f"Planet {name.rsplit('/', 1)[1]} · under construction")
                self.assertEqual(made["drawn"], ["body", "crane"])
                self.assertEqual([row["title"] for row in read_register(self.council / REGISTER).values()], [harbour_steer.command_of(name)])

    def test_a_right_click_on_a_sun_creates_a_planet_that_stands_as_a_construction_site_on_a_phone(self):
        self.planet_made(SIZES[0])

    def test_a_right_click_on_a_sun_creates_a_planet_that_stands_as_a_construction_site_on_a_desktop(self):
        self.planet_made(SIZES[1])

    def agent_offered(self, size: tuple[int, int]) -> None:
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                inside, menu, sheet = self.walked(size, hand, [{**done(hand, spot(SUN)), "probe": looked("spot", id=REPO, hand=hand)}, *self.chosen(hand, REPO, "Start an agent"), {"probe": looked("sheet"), **self.shot("agent", size, hand)}])
                self.assertTrue(inside["label"].startswith("Planet demo"), inside)
                self.assertIn("Start an agent", menu["labels"])
                self.assertEqual(sheet["title"], "New workbench")

    def test_a_right_click_on_a_planet_opens_the_dialog_that_starts_an_agent_there_on_a_phone(self):
        self.agent_offered(SIZES[0])

    def test_a_right_click_on_a_planet_opens_the_dialog_that_starts_an_agent_there_on_a_desktop(self):
        self.agent_offered(SIZES[1])

    def plot_shown(self, size: tuple[int, int]) -> None:
        name = f"{SUN}/broken-dock"
        task = harbour_steer.OPERATOR + harbour_steer.row_slug(name)
        row = {"title": harbour_steer.command_of(name), "status": "stopped", "workdir": harbour_steer.ROW_DIR, "updated": "2026-12-31T00:00:00+00:00", "failed": {"why": "exit 1", "where": "logs/pier.log"}}
        (self.council / REGISTER).write_text(json.dumps({task: row}), encoding="utf-8")
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                inside, menu, sheet = self.walked(size, hand, [{**done(hand, spot(SUN)), "probe": looked("spot", id=name, hand=hand), **self.shot("plot", size, hand)}, *self.chosen(hand, name, "Open its operator row"), {"probe": looked("sheet"), **self.shot("row", size, hand)}])
                self.assertEqual(inside["label"], "Plot broken-dock · creation failed: exit 1; output: logs/pier.log")
                self.assertEqual(inside["drawn"], ["plot", "plank", "plank"])
                self.assertEqual(menu["labels"], ["Open its operator row"])
                self.assertIn(harbour_steer.command_of(name), sheet["body"])

    def test_a_creation_that_failed_stays_as_a_plot_whose_row_opens_on_a_phone(self):
        self.plot_shown(SIZES[0])

    def test_a_creation_that_failed_stays_as_a_plot_whose_row_opens_on_a_desktop(self):
        self.plot_shown(SIZES[1])


if __name__ == "__main__":
    base.unittest.main()
