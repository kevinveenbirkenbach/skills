from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-261-shots")))
COMMAND = "ls -la notes.txt | head -n 5"
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector("[data-allow-similar]"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  card().querySelector("[data-allow-similar]").click();
  const form = await until(() => document.querySelector("#sheet .allow-form"), 6000);
  if (!form) {
    return {error: "no wizard"};
  }
  await until(() => document.querySelector('#sheet .allow-tab[data-tab="narrow"]'), 6000);
  await sleep(400);
  const chips = () => all("#sheet .allow-chip");
  document.querySelector("#sheet .allow-adjust").open = true;
  await sleep(100);
  const menu = (index) => {
    chips()[index].click();
    const offered = all(".allow-class", chips()[index].parentElement).map((node) => node.dataset.class);
    chips()[index].click();
    return offered;
  };
  const sheetBox = document.querySelector("#sheet .sheet-box").getBoundingClientRect();
  return {
    narrow: document.querySelector('#sheet .allow-tab[data-tab="narrow"]').title,
    or: all("#sheet .allow-sentence-line .allow-or").map(text),
    words: chips().map((chip) => chip.getAttribute("aria-label").replace(/^Word /, "")),
    menus: {option: menu(1), file: menu(2)},
    spills: all("#sheet .allow-form *").filter((node) => {
      const box = node.getBoundingClientRect();
      return box.width > 0 && (box.left < sheetBox.left - 1 || box.right > sheetBox.right + 1);
    }).map((node) => node.className || node.tagName).slice(0, 5),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAllowChainWords(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_shows_or_between_the_commands_the_chained_narrow_text_and_no_word_class_for_an_option(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.create_ask({**ASK, "command": COMMAND, "timeout": 3600})
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?chain{width}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-allow-chain.png")} for width, height in ((1366, 900), (390, 844))]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-allow-chain.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(((1366, 900), (390, 844)), data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["narrow"].startswith("Each of these commands, word for word, alone or chained in any order"), found)
                self.assertEqual(found["or"], ["or"], found)
                self.assertEqual(found["words"], ["ls", "-la", "notes.txt", "head", "-n", "5"], found)
                self.assertEqual(found["menus"], {"option": ["literal"], "file": ["literal", "word"]}, found)
                self.assertEqual((found["spills"], found["wide"]), ([], False), found)


if __name__ == "__main__":
    unittest.main()
