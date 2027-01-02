"""The second hottest core of requirement 554 on the machine panel, by mouse and by keyboard."""

from __future__ import annotations

import time
import unittest

import queue_kit
import test_machine_panel_e2e as panel

WIDTHS = ((390, 844), (1280, 900))
FIELDS = {"light.upper.second": 98, "light.lower.second": 93}
UPPER, LOWER = FIELDS
CUT = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const grid = document.querySelector("#main .mach-grid");
  grid.scrollIntoView({block: "center"});
  await rest();
  const box = (node) => node.getBoundingClientRect();
  const center = (path) => [Math.round(box(field(path)).left + box(field(path)).width / 3), Math.round(box(field(path)).top + box(field(path)).height / 2)];
  const ruler = document.createElement("canvas").getContext("2d");
  const room = (node) => {
    const style = getComputedStyle(node);
    ruler.font = style.font;
    return node.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) - ruler.measureText("105").width;
  };
  return {cut: [...grid.querySelectorAll(".mach-cell")].filter((cell) => cell.scrollWidth > cell.clientWidth).map(text),
    narrow: [...grid.querySelectorAll("input")].filter((node) => room(node) < 0).map((node) => node.dataset.path),
    wide: document.documentElement.scrollWidth > innerWidth + 1, scroll: [scrollX, scrollY], at: [center("@UPPER@"), center("@LOWER@")],
    values: [field("@UPPER@").value, field("@LOWER@").value]};
})()"""
STAGED = """(async () => {@HELPERS@@KIT@
  return {values: [field("@UPPER@").value, field("@LOWER@").value], staged: !document.querySelector("#main .mach-save").hidden};
})()"""
CLICKED = """(async () => {@HELPERS@
  document.querySelector("#main .mach-save").click();
  return true;
})()"""
SAVED = """(async () => {@HELPERS@
  return Boolean(await until(() => document.querySelector("#main .mach-save").hidden, 15000));
})()"""


class TestSecondCore(panel.PanelCase):
    def on_panel(self, size: tuple[int, int], name: str, source: str, **inputs: object) -> dict:
        place = {} if inputs else {"until": panel.READY}
        found = {**self.step(*size, name, source.replace("@UPPER@", UPPER).replace("@LOWER@", LOWER), panel.CONTROLS), **place, **inputs}
        return {key: value for key, value in found.items() if key != "url" or not inputs}

    def fed(self) -> None:
        script = queue_kit.install(self, time.time())
        self.learned(script, panel.STEPS)
        self.write_council({"limits.json": panel.LIMITS})

    def saves(self, steps: list[dict]) -> None:
        """Args:
            steps: what opens the panel, types both FIELDS and presses Save, the last but two of them returning STAGED.
        """
        results = self.drive(steps, self.authenticator(), init=panel.INIT)["results"]
        self.assertEqual(results[-3:], [{"values": [str(value) for value in FIELDS.values()], "staged": True}, True, True], results)
        words = [part for path, value in FIELDS.items() for part in (f"load_limits.thermal.{path}", str(value))]
        self.assertEqual([job["argv"] for job in queue_kit.queue_jobs(self)], [["config", "set", *words]])

    def test_the_fields_of_the_second_core_fit_a_narrow_and_a_wide_window(self):
        self.fed()
        steps = [self.on_panel(size, f"second-{size[0]}", CUT) for size in WIDTHS]
        for (width, _), found in zip(WIDTHS, self.drive(steps, None, init=panel.INIT)["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["cut"], found["narrow"], found["wide"]), ([], [], False))
                self.assertEqual(found["values"], [str(panel.STEPS["light"][side]["second"]) for side in ("upper", "lower")])

    def test_a_click_on_each_field_changes_it_and_one_passkey_saves_both_in_a_narrow_window(self):
        self.fed()
        size = WIDTHS[0]
        look = self.on_panel(size, "second-look", CUT)
        places = self.drive([look], None, init=panel.INIT)["results"][0]["at"]
        typed = [step for place, value in zip(places, FIELDS.values(), strict=True)
                 for step in (self.on_panel(size, "second-click", "true", drag=[place, place]), self.on_panel(size, "second-typed", STAGED, keys=["End", "Shift+Home"], type=str(value)))]
        self.saves([look, *typed, self.on_panel(size, "second-clicked", CLICKED, wait=0), self.on_panel(size, "second-saved", SAVED, wait=0)])

    def test_tab_and_the_keyboard_alone_change_and_save_both_in_a_wide_window(self):
        self.fed()
        size = WIDTHS[1]
        typed = [self.on_panel(size, "second-key", STAGED, tabTo=f'[data-control="thermal"] input[data-path="{path}"]', keys=["End", "Shift+Home"], type=str(value)) for path, value in FIELDS.items()]
        self.saves([self.on_panel(size, "second-open", "true"), *typed, self.on_panel(size, "second-enter", "true", tabTo="#main .mach-save", keys=["Enter"]),
                    self.on_panel(size, "second-kept", SAVED, wait=0)])


if __name__ == "__main__":
    unittest.main()
