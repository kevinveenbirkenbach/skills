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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-133-pr-links-shots")))
COMMAND = "gh pr merge 108 --repo infinito-nexus/gui --disable-auto"
URL = "https://github.com/infinito-nexus/gui/pull/108"
PROBE = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-card.front[data-kind='command']");
  if (!(await e2eWaits.until(front, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const card = front();
  const links = [...card.querySelectorAll(".match-head .states a.match-pr-link")];
  const head = card.querySelector(".match-head").getBoundingClientRect();
  return {
    links: links.map((link) => ({href: link.getAttribute("href"), target: link.getAttribute("target"), rel: link.getAttribute("rel"), name: link.getAttribute("aria-label"), words: text(link)})),
    inside: links.every((link) => {
      const box = link.getBoundingClientRect();
      return box.width > 0 && box.left >= head.left - 1 && box.right <= head.right + 1;
    }),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchPrLinks(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        row = {"title": COMMAND, "workdir": work.name, "description": "merge the gui PR", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/merge-gui": row}})

    def test_chromium_shows_one_pr_link_chip_on_a_gh_pr_merge_card_at_every_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?pr-{width}#tasks/match", "probe": PROBE.replace("@HELPERS@", base.HELPERS),
                  "shot": str(OUT / f"chromium-pr-links-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-pr-links.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(base.WIDTHS), data)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["links"], [{"href": URL, "target": "_blank", "rel": "noopener noreferrer", "name": "Pull request infinito-nexus/gui#108", "words": "infinito-nexus/gui#108"}], found)
                self.assertTrue(found["inside"], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
