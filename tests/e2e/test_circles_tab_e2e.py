from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from test_hub_circles import CORE, STORE, CirclesCase, head

OUT = shots("hub-451-shots")
PHONE = 720
PRESS = (HERE.parent / "fixtures" / "circles" / "press.js").read_text(encoding="utf-8")


@needs_chromium
class TestCirclesTab(CirclesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    counted = 0

    def pressed(self, name: str, what: str, sizes: list[tuple[int, int]]) -> list[dict]:
        """Args:
            name: the name of the pictures.
            what: join, release or nothing: what the operator does on the page.
            sizes: the windows it is done in.
        """
        probe = PRESS.replace("PAGE_HELPERS;", base.HELPERS).replace("@WHAT@", what)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}-{width}#rules/circles", "probe": probe, "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in sizes]
        self.counted += 100
        data = self.drive(steps, {**self.authenticator(), "signCount": self.counted})
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def test_the_operator_moves_an_agent_into_a_circle_and_releases_a_note(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.signed_and_run(CORE, STORE)
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core", evidence="run 12", by="Ada"))
        for agent in ("Ada", "Bo"):
            self.script("hand.py", "used", str(self.home / note), "--agent", agent)
        self.pressed("joined", "join", base.WIDTHS[:1])
        self.assertEqual(self.run_notes_runner(*self.flags())["status"], "done")
        self.assertEqual({row["id"]: row["agents"] for row in self.view()["circles"]}, {"core": ["Ada", "Cy"], "store": ["Bo"]})
        (before,) = self.pressed("released", "release", base.WIDTHS[:1])
        self.assertIn("used by Ada (Core) and Bo (Store)", before["climb"][0])
        self.assertEqual(self.run_notes_runner(*self.flags())["status"], "done")
        self.assertEqual([(row["note"], row["level"]) for row in self.view()["released"]], [(note, "all")])
        opened = self.pressed("circles", "nothing", base.WIDTHS)
        for found in opened:
            self.assertEqual((found["members"], found["released"], found["wide"]), (["Ada", "Cy", "Bo"], 1, False))
        fits = dict.fromkeys(("Notes that could climb", "Released", "Circles", "Order of the circles", "Channels", "Mirrored groups", "Messages and answers", "Core", "Store", "Tasks in OpenProject"), True)
        self.assertEqual([found["fits"] for (width, _), found in zip(base.WIDTHS, opened, strict=True) if width > PHONE], [fits, fits])


if __name__ == "__main__":
    unittest.main()
