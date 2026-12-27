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
from github_support import FIXTURES
from hub_case import HubCase
from kvb_orchestrator import github

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-github-labels-shots")))
WIDTHS = ((1920, 1080), (390, 844))
FRONT = "gh:infinito-nexus/core#301"
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
CARD = """(async () => {@HELPERS@
  const front = () => document.querySelector('#main .match-card.front[data-card="gh:infinito-nexus/core#301"]');
  if (!(await until(front, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const asked = [];
  window.confirm = (question) => { asked.push(question); return false; };
  const chips = all(".gh-label", front()).map((chip) => ({text: text(chip), blocking: chip.dataset.blocking, ink: chip.dataset.ink || "", label: getComputedStyle(chip).getPropertyValue("--label").trim(),
    background: getComputedStyle(chip).backgroundColor}));
  const threads = all(".gh-threads", front()).map(text);
  document.querySelector("#main .gh-merge").click();
  await until(() => asked.length, 4000);
  const told = Boolean(await until(() => text(document.body).includes("Merge: not sent"), 4000));
  return {chips, threads, asked, told, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
LIST = """(async () => {@HELPERS@
  const row = () => document.querySelector('#main .gh-row[data-github="infinito-nexus/core#301"]');
  if (!(await until(row, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {chips: all(".gh-label", row()).map(text), threads: all(".gh-threads", row()).map(text), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestGithubLabels(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        data = json.loads((FIXTURES / "match.json").read_text(encoding="utf-8"))
        front = next(item for item in data["prs"] if item["number"] == 301)
        front.update({"labels": ["blocked", "docs"], "label_colors": {"blocked": "d73a4a", "docs": "fef2c0"}, "open_threads": 2, "sha": HEAD, "checks": "SUCCESS", "draft": False})
        (folder / github.GITHUB_FILE).write_text(json.dumps(data), encoding="utf-8")

    def test_chromium_shows_label_and_thread_chips_and_merge_asks_first_naming_both_at_1920_and_390(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in WIDTHS:
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500, "probe": probe(CARD), "shot": str(OUT / f"chromium-{width}-card.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/list", "wait": 1200, "probe": probe(LIST), "shot": str(OUT / f"chromium-{width}-list.png")})
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-github-labels.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            card, listed = next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", card, card)
                self.assertEqual([(chip["text"], chip["blocking"], chip["ink"]) for chip in card["chips"]], [("blocked", "true", "light"), ("docs", "false", "dark")], card)
                self.assertEqual(card["chips"][1]["label"], "#fef2c0", card)
                self.assertEqual(card["chips"][1]["background"], "rgb(254, 242, 192)", card)
                self.assertNotEqual(card["chips"][0]["background"], "rgb(215, 58, 74)", card)
                self.assertEqual(card["threads"], ["2 open threads"], card)
                self.assertEqual(len(card["asked"]), 1, card)
                self.assertIn("blocked", card["asked"][0])
                self.assertIn("2 open threads", card["asked"][0])
                self.assertTrue(card["told"], card)
                self.assertFalse(card["wide"], card)
                self.assertEqual((listed["chips"], listed["threads"]), (["blocked", "docs"], ["2 open threads"]), listed)
                self.assertFalse(listed["wide"], listed)


if __name__ == "__main__":
    unittest.main()
