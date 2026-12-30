from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from test_hub_notes import NOTE, NotesCase

OUT = shots("hub-452-shots")
OPEN = """(async () => {@HELPERS@
  const panel = () => document.querySelector("#main .notes-panel");
  if (!(await until(() => panel() && panel().querySelector("[data-open-note]"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const target = panel().querySelector("[data-no-target]");
  panel().querySelector("[data-open-note]").click();
  await until(() => panel().querySelector(".note-changes"), 8000);
  const seen = {agents: (await pagedAll(() => all("[data-version]", panel()).map((row) => [row.dataset.version, text(row.cells[1])]))).map(([, agent]) => agent), changes: text(panel().querySelector(".note-changes")), target: target ? text(target) : ""};
  const back = panel().querySelector("[data-note-back]");
  if (@PRESS@) {
    back.click();
    if (!(await until(() => all("#toasts .toast").some((box) => text(box).includes("its console says how it ended")), 15000))) {
      return {error: `the hub took no change: ${all("#toasts .toast").map(text).join(" ")}`};
    }
  }
  const ways = await pagedAll(() => all("[data-note-back]", panel()).map((node) => node.dataset.noteBack));
  return {...seen, ways: ways.length, wide: document.documentElement.scrollWidth > window.innerWidth};
})()"""


@needs_chromium
class TestNotesTab(NotesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def open_notes(self, press: bool, name: str) -> list[dict]:
        probe = OPEN.replace("@HELPERS@", base.HELPERS).replace("@PRESS@", "true" if press else "false")
        sizes = base.WIDTHS[:1] if press else base.WIDTHS
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}-{width}#rules/notes", "probe": probe, "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in sizes]
        data = self.drive(steps, self.authenticator())
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def test_the_operator_brings_a_note_back_with_the_passkey_and_sees_it_as_the_newest_version(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.write("The train leaves at seven.\n")
        self.write("The train leaves at nine.\n")
        before = self.open_notes(True, "wrong-note")[0]
        self.assertEqual(before["agents"], ["unknown", "as found"])
        self.assertIn("+The train leaves at nine.", before["changes"])
        self.assertEqual(before["target"], "No target is set: only the history on this laptop runs.")
        self.assertEqual(self.run_notes_runner(*self.flags())["status"], "done")
        self.assertEqual((self.home / NOTE).read_text(encoding="utf-8"), "The train leaves at seven.\n")
        for after in self.open_notes(False, "note-back"):
            self.assertEqual(after["agents"], ["brought back", "unknown", "as found"])
            self.assertIn("+The train leaves at seven.", after["changes"])
            self.assertEqual((after["ways"], after["wide"]), (2, False))


if __name__ == "__main__":
    unittest.main()
