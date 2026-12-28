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
from github_support import ALL_ON, Recorded, sampler, write_settings
from hub_case import HubCase
from kvb_orchestrator import github

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-github-inbox-shots")))
NOW = 1_800_000_000
PRS = ["kevinveenbirkenbach/skills#55", "kevinveenbirkenbach/infinito-nexus-core#7", "infinito-nexus/core#101"]
TASKS = """(async () => {@HELPERS@
  const rows = () => all("#main .gh-row").map((row) => row.dataset.github);
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  await screenShown(8000);
  await unfiltered();
  if (!(await until(() => rows().length === 6, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const before = rows();
  await openTaskMenu("task-filter", "from");
  await rest();
  document.querySelector('#task-filter .funnel-pane input[data-pick="from:prs"]').click();
  await until(() => rows().length === 3, 4000);
  await rest();
  const prs = rows();
  const field = document.querySelector('#page-tools .task-toolbar input[type="search"]').value;
  const chips = all("#page-tools .query-chip").map(text);
  const core = document.querySelector('#main .gh-row[data-github="infinito-nexus/core#101"]');
  const links = all("a", core).map((link) => [link.dataset.link || "title", link.getAttribute("href"), link.target, link.rel]);
  const skills = all("a.gh-link", document.querySelector('#main .gh-row[data-github="kevinveenbirkenbach/skills#55"]')).map((link) => link.dataset.link);
  const inside = all("#main .gh-row").every((row) => row.getBoundingClientRect().right <= innerWidth + 1);
  const hash = location.hash;
  await unfiltered();
  await rest();
  return {before, prs, field, chips, links, skills, inside, wide: wide(), hash};
})()"""
HOME = """(async () => {@HELPERS@
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "resources-github", w: 6, h: 3}]);
  location.hash = "#home";
  if (!(await until(() => document.querySelector("#main .home-tile .gh-summary .gh-stat"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const stats = all("#main .gh-stat").map((cell) => [cell.dataset.stat, text(cell.querySelector("strong"))]);
  const sampled = text(document.querySelector("#main .gh-sampled"));
  document.querySelector('#main .gh-stat[data-stat="issues"]').click();
  await until(() => location.hash.startsWith("#tasks/list"), 4000);
  await until(() => all("#main .gh-row").length === 3, 4000);
  await rest();
  const found = {stats, sampled, hash: location.hash, rows: all("#main .gh-row").map((row) => row.dataset.kind), wide: document.documentElement.scrollWidth > innerWidth + 1};
  await unfiltered();
  await rest();
  return found;
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestGithubInbox(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "settings.json"
            write_settings(config, ALL_ON)
            sampler.sample(folder, config, Recorded(0, ""), NOW)
        hub = self.httpd.hub
        saved = hub.settings.get()
        hub.settings.put({**saved, "github": {**saved["github"], "mig": "https://mig.example"}}, saved)

    def steps(self) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in base.WIDTHS:
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/list", "probe": probe(TASKS), "shot": str(OUT / f"chromium-{width}-tasks.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}-home#tasks/list", "probe": probe(HOME), "shot": str(OUT / f"chromium-{width}-home.png")})
        return steps

    def test_chromium_filters_the_tasks_list_by_source_and_opens_an_items_links_at_three_widths(self):
        data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-github-inbox.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            tasks, home = next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", tasks, tasks)
                self.assertEqual(len(tasks["before"]), 6, tasks)
                self.assertEqual(tasks["prs"], PRS, tasks)
                self.assertEqual((tasks["field"], tasks["chips"]), ("from:prs", ["from:prs"]), tasks)
                self.assertIn("q=from:prs", tasks["hash"])
                self.assertIn(["github", "https://github.com/infinito-nexus/core/pull/101", "_blank", "noopener noreferrer"], tasks["links"])
                self.assertIn(["mig", "https://mig.example/updates?ref=update%2Fmastodon-pin", "_blank", "noopener noreferrer"], tasks["links"])
                self.assertEqual(tasks["skills"], ["github"], tasks)
                self.assertEqual((tasks["inside"], tasks["wide"]), (True, False), tasks)
                self.assertNotIn("error", home, home)
                self.assertEqual([key for key, _ in home["stats"]], ["prs", "issues", "waiting", "oldest"], home)
                self.assertEqual([value for _, value in home["stats"][:3]], ["3", "3", "4"], home)
                self.assertTrue(home["sampled"].startswith("Sampled"), home)
                self.assertTrue(home["hash"].startswith("#tasks/list?q=from:issues"), home)
                self.assertEqual((home["rows"], home["wide"]), (["issue"] * 3, False), home)


if __name__ == "__main__":
    unittest.main()
