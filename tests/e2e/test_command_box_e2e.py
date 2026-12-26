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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-232-shots")))
ASKS = (
    "gh api graphql -f query='query { rateLimit { remaining } }' --jq '.data.rateLimit.remaining' --paginate --slurp --hostname github.com",
    "gh api graphql -f query='query { viewer { name } }' --jq '.data.viewer.name' --paginate --slurp --hostname github.com",
    "gh pr list --repo infinito-nexus/core --state open --limit 200 --json number,title,headRefName,author,labels,updatedAt",
    "gh api graphql -f query='query { viewer { login } }' --jq '.data.viewer.login' --paginate --slurp --hostname github.com",
)
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector(".match-command-box [data-allow-similar]"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const box = card().querySelector(".match-command-box");
  const head = box.querySelector(".match-command-head");
  const wand = head.querySelector("[data-allow-similar]");
  const [outer, corner] = [box.getBoundingClientRect(), wand.getBoundingClientRect()];
  const body = box.parentElement;
  const after = [...body.children].slice([...body.children].indexOf(box), [...body.children].indexOf(box) + 3).map((node) => node.className || node.tagName);
  const divider = box.nextElementSibling;
  const found = {
    label: text(head.querySelector(".match-command-label")), aria: box.getAttribute("aria-label"), title: wand.title, wandText: text(wand),
    corner: corner.right <= outer.right + 1 && corner.right >= outer.right - 40 && corner.top <= outer.top + 24,
    textButtons: all("button", card()).filter((node) => /Allow like this/.test(text(node))).length,
    after, between: divider.tagName === "HR" && divider.getBoundingClientRect().top >= outer.bottom - 1 && divider.nextElementSibling.getBoundingClientRect().top >= divider.getBoundingClientRect().bottom - 1,
  };
  wand.click();
  if (!(await until(() => document.querySelector("#sheet .allow-form"), 6000))) {
    return {...found, error: "no wizard"};
  }
  await until(() => all("#sheet .allow-line").length, 4000);
  await sleep(400);
  const sheetBox = document.querySelector("#sheet .sheet-box").getBoundingClientRect();
  found.lines = all("#sheet .allow-line").map((line) => {
    const [mark, chip] = [line.querySelector(".allow-mark"), line.querySelector(".cmd-chip")];
    const [m, c, l] = [mark.getBoundingClientRect(), chip.getBoundingClientRect(), line.getBoundingClientRect()];
    const lineHeight = parseFloat(getComputedStyle(chip).lineHeight) || c.height;
    return {mark: text(mark), sameLine: Math.abs((m.top + m.bottom) / 2 - (c.top + c.bottom) / 2) < 4, oneLine: c.height < lineHeight * 1.6, inside: l.left >= sheetBox.left - 1 && l.right <= sheetBox.right + 1 && c.right <= sheetBox.right + 1};
  });
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCommandBox(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_shows_the_command_box_with_the_wand_the_divider_and_one_line_wizard_examples(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        for command in ASKS:
            self.create_ask({**ASK, "command": command, "timeout": 3600})
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?box{width}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-command-box.png")}
                 for width, height in ((1366, 900), (390, 844))]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-command-box.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(((1366, 900), (390, 844)), data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["label"], found["aria"], found["title"], found["wandText"], found["corner"], found["textButtons"]), ("Command", "Command", "Allow like this", "", True, 0), found)
                self.assertEqual(found["after"][:2], ["match-command-box", "match-command-divider"], found)
                self.assertTrue(found["between"], found)
                self.assertTrue(found["lines"], found)
                self.assertTrue(all(line["mark"] in ("✅", "❌") and line["sameLine"] and line["oneLine"] and line["inside"] for line in found["lines"]), found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
