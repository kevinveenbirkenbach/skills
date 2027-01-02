from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from test_hub_agent_start import TASK, StartCase

OUT = shots("hub-324-shots")
NAME = f"Hub {TASK}"
OTHER = "Store"
FACES = """(async () => {@HELPERS@
  const named = (who) => all("#main .agent-link, #main .agent-face").find((node) => (node.getAttribute("aria-label") || node.title || "").startsWith(`Open ${who}`));
  const agent = await untilPaged(() => named(@NAME@), 8000);
  if (!agent) {
    return {error: text(document.getElementById("main"))};
  }
  const other = await untilPaged(() => named(@OTHER@), 8000);
  const shown = await untilPaged(() => named(@NAME@), 8000);
  const mark = shown.querySelector(".avatar");
  const words = (node) => node.getAttribute("aria-label") || node.title;
  const box = mark.getBoundingClientRect();
  return {words: words(shown), marked: mark.hasAttribute("data-from-hub"), drawn: getComputedStyle(mark, "::after").width, point: [Math.round(box.x + box.width / 2), Math.round(box.y + box.height / 2)],
    other: other ? words(other) : null, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
OPENED = """(async () => {@HELPERS@
  const panel = await until(() => all("[role=dialog], #sheet:not([hidden]), .popup:not([hidden])").find((node) => (node.textContent || "").includes(@NAME@)), 8000);
  return {opened: Boolean(panel)};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@NAME@", f'"{NAME}"').replace("@OTHER@", f'"{OTHER}"')


@needs_chromium
class TestAgentOrigin(StartCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.tasks[TASK]["worker"] = NAME
        self.add_task("store/shop", worker=OTHER)
        self.claim(self.started())

    def plan(self, width: int, height: int, way: str, *more: dict) -> list[dict]:
        url = f"http://localhost:{self.port}/?origin-{width}-{way}#tasks/board"
        size = {"width": width, "height": height}
        return self.drive([{**size, "url": url, "probe": probe(FACES)}, *({**size, **step} for step in more)], None)["results"]

    def test_the_agent_of_a_start_wears_the_mark_and_opens_by_mouse_and_by_key(self):
        for width, height in ((390, 844), (1920, 1080)):
            with self.subTest(width=width):
                [seen] = self.plan(width, height, "seen")
                self.assertNotIn("error", seen, seen)
                self.assertEqual((seen["words"], seen["marked"], seen["other"], seen["wide"]), (f"Open {NAME} · started from the hub", True, f"Open {OTHER}", False))
                self.assertNotIn(seen["drawn"], ("auto", "0px"))
            for way, act in (("mouse", {"drag": [seen["point"], seen["point"]]}), ("key", {"tabTo": f'[aria-label^="Open {NAME}"]', "keys": ["Enter"]})):
                with self.subTest(width=width, way=way):
                    found = self.plan(width, height, way, {**act, "probe": probe(OPENED), "shot": str(OUT / f"chromium-{width}-agent-origin-{way}.png")})
                    self.assertTrue(found[1]["opened"])


if __name__ == "__main__":
    unittest.main()
