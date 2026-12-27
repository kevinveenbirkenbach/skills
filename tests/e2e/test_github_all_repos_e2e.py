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
from github_fake import MEMBERS, OWNERS, FakeGitHub, world
from github_support import sampler
from hub_case import HubCase
from kvb_orchestrator import github
from test_github_all_repos import changed_world

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-github-all-repos-shots")))
NOW = 1_800_000_000
STREAM = """(async () => {@HELPERS@
  await streamShowsAll();
  await rowView("cards");
  for (let step = 0; step < 4 && !(document.getElementById("rates").dataset.window || "").startsWith("all"); step += 1) {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "p", bubbles: true, cancelable: true}));
    await sleep(600);
  }
  const events = () => all("#main .entry.k-github").map((row) => row.querySelector("a.gh-event-link").textContent);
  const search = document.querySelector('#page-tools input[type="search"]');
  search.value = "kind:github";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  await until(() => events().length, 10000);
  await sleep(600);
  const before = (await pagedAll(events)).sort();
  if (before.length !== 4) {
    return {error: text(document.getElementById("main"))};
  }
  const links = await pagedAll(() => all("#main .entry.k-github a.gh-event-link").map((link) => [link.getAttribute("href"), link.target, link.rel]));
  const owner = () => (Funnel.open() ? document.querySelector('#dock-filter details.funnel [data-funnel-item="owner:acme"]') : null);
  if (!(await until(owner, 8000))) {
    return {error: "no owner acme in the bottom bar filter"};
  }
  owner().click();
  await until(() => events().length && !events().some((one) => one.startsWith("acme/")), 10000);
  const pressed = owner().getAttribute("aria-pressed");
  document.querySelector("#dock-filter details.funnel").open = false;
  await sleep(600);
  const after = (await pagedAll(events)).sort();
  location.hash = "#tasks/list";
  await until(() => all("#main .gh-row").length > 0, 8000);
  const rows = all("#main .gh-row").map((row) => row.dataset.github).sort();
  const listed = owner() ? owner().getAttribute("aria-pressed") : null;
  owner().click();
  const restored = await until(() => all("#main .gh-row").some((row) => row.dataset.github.startsWith("acme/")), 8000);
  const back = {listed, pressed: owner() ? owner().getAttribute("aria-pressed") : null, hidden: GitHubInbox.hiddenNow(), rows: all("#main .gh-row").map((row) => row.dataset.github).sort()};
  document.querySelector("#dock-filter details.funnel").open = false;
  const stored = async () => JSON.stringify((((await (await fetch("/api/view", {cache: "no-store"})).json()).funnel || {}).widgets || {}).github || null);
  for (const end = Date.now() + 8000; Date.now() < end && (await stored()).includes("owner:acme");) {
    await sleep(200);
  }
  return {before, links, after, rows, pressed, back, restored: Boolean(restored), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestGithubAllRepos(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        sources = self.kept.parent / "github-sources.json"
        sources.write_text(json.dumps({**sampler.github_sources.HOST_DEFAULTS, "owners": OWNERS, "open_prs": True}), encoding="utf-8")
        sampler.sample(folder, sources, FakeGitHub(world(), MEMBERS), NOW)
        sampler.sample(folder, sources, FakeGitHub(changed_world(), MEMBERS), NOW + sampler.FULL_SECONDS)

    def test_chromium_hides_an_owner_and_the_stream_shows_the_seeded_github_events_at_three_widths(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": width, "height": height, "url": f"{local}?{width}#stream", "wait": 1200, "probe": STREAM.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-stream.png")}
            for width, height in base.WIDTHS
        ]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-github-all-repos.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for (width, _), result in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", result, result)
                self.assertEqual(result["before"], ["acme/widget#5", "acme/widget#6", "guild/shared#9", "infinito-nexus/core#200"], result)
                self.assertTrue(all(href.startswith("https://github.com/") and target == "_blank" and rel == "noopener noreferrer" for href, target, rel in result["links"]), result)
                self.assertEqual(result["after"], ["guild/shared#9", "infinito-nexus/core#200"], result)
                self.assertFalse([row for row in result["rows"] if row.startswith("acme/")], result)
                self.assertEqual((result["pressed"], result["restored"]), ("false", True), result)
                self.assertFalse(result["wide"], result)


if __name__ == "__main__":
    unittest.main()
