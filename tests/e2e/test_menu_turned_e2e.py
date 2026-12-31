from __future__ import annotations

import unittest

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium

OPENED = f"""(async () => {{{base.HELPERS}
  const menu = await until(() => document.querySelector("#dock-filter details#task-filter.menu"), 8000);
  menu.open = true;
  await until(() => menu.querySelector(":scope > .menu-box.end").dataset.side, 2000);
  await rest();
  return {{open: menu.open, left: menu.querySelector(":scope > .menu-box.end").style.left}};
}})()"""
TURNED = f"""(async () => {{{base.HELPERS}
  const menu = document.querySelector("#dock-filter details#task-filter.menu");
  const box = menu.querySelector(":scope > .menu-box.end");
  await rest();
  const held = Object.fromEntries(["left", "top", "maxWidth", "maxHeight"].map((key) => [key, box.style[key]]));
  menu.open = false;
  await rest();
  menu.open = true;
  await rest();
  return {{held, fresh: Object.fromEntries(Object.keys(held).map((key) => [key, box.style[key]]))}};
}})()"""


@needs_chromium
class TestMenuTurned(base.OrchestratorE2ECase):
    def test_a_menu_that_is_open_while_the_window_turns_gets_the_place_a_fresh_one_gets(self):
        opened, turned = self.drive([{"width": 1500, "height": 900, "url": f"{self.base}?turned#stream", "probe": OPENED}, {"width": 760, "height": 1200, "probe": TURNED}], None)["results"]
        self.assertEqual((opened["open"], opened["left"].endswith("px")), (True, True), opened)
        self.assertNotEqual(turned["held"]["left"], opened["left"])
        self.assertEqual(turned["held"], turned["fresh"])


if __name__ == "__main__":
    unittest.main()
