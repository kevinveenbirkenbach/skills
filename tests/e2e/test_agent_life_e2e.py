from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-262-agent-life-shots")))
WIDTHS = ((1366, 768), (390, 844))
DAY = 86400
HOURS_48 = str(48 * 3600)
WEEK = """
  const week = async () => {
    const span = () => (document.getElementById("rates").dataset.window || "").split(" · ")[0];
    await until(() => span(), 8000);
    const here = location.hash;
    const onMatch = here.startsWith("#tasks/match");
    if (onMatch) {
      location.hash = "#home";
      await screenShown(8000);
    }
    for (let step = 0; step < 4 && span() !== "7 d"; step += 1) {
      const before = span();
      document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "p", bubbles: true, cancelable: true}));
      await e2eWaits.until(() => span() !== before, 8000);
    }
    if (onMatch) {
      location.hash = here;
      await screenShown(8000);
    }
    await rest();
    return span() === "7 d";
  };
  const lines = () => all(".agent-life-line").length;
  const silent = async () => ((await openAgents()) ? {line: text(document.querySelector("#task-filter .agent-life-silent label")), badge: text(document.querySelector("#task-filter > summary .funnel-count")), lines: lines()} : null);
  const openAgents = async () => {
    const summary = await until(() => document.querySelector("#task-filter summary"), 8000);
    if (!summary) {
      return false;
    }
    if (!summary.parentElement.open) {
      summary.click();
    }
    const tab = await until(() => document.querySelector('#task-filter .funnel-cat[data-cat="agent"]'), 4000);
    if (tab) {
      tab.click();
    }
    return Boolean(await until(() => document.querySelector("#task-filter .agent-life"), 4000));
  };
  const listed = (name) => Boolean(document.querySelector(`#task-filter [data-pick="agent:${name}"]`));
"""
MATCH = """(async () => {@HELPERS@@WEEK@
  await screenShown(8000);
  const widened = await week();
  if (!(await openAgents())) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const follow = text(document.querySelector('#task-filter [data-life-pick="follow"]'));
  document.querySelector('#task-filter [data-life-pick="@HOURS@"]').click();
  await openAgents();
  const picked = document.querySelector('#task-filter [data-life-pick="@HOURS@"]').getAttribute("aria-pressed");
  const before = {sub: listed("subagent-explore"), stale: listed("Stale"), fresh: listed("Fresh")};
  document.querySelector('#task-filter [data-life-pick="subagents"]').click();
  await openAgents();
  const opened = {sub: listed("subagent-explore")};
  document.querySelector('#task-filter [data-life-pick="subagents"]').click();
  await rest();
  const life = await silent();
  const inDeck = () => document.getElementById("main").textContent.includes("stale-row");
  for (let step = 0; step < 3 && !inDeck(); step += 1) {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "q", bubbles: true, cancelable: true}));
    await rest();
  }
  return {widened, follow, picked, before, opened, life, stale: inDeck(), stored: localStorage.getItem("kvb-orchestrator.agent-life"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
HIERARCHY = """(async () => {@HELPERS@@WEEK@
  await screenShown(8000);
  const widened = await week();
  const box = await until(() => document.querySelector("#agent-order .order-list"), 15000);
  if (!box) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const names = all("#agent-order li[data-name]").map((node) => node.dataset.name);
  const org = text(document.querySelector("#main .organigram")).includes("Stale");
  const wide = document.documentElement.scrollWidth > innerWidth + 1;
  return {widened, names, life: await silent(), org, wide};
})()"""
AGENTS = """(async () => {@HELPERS@@WEEK@
  await screenShown(8000);
  const widened = await week();
  if (!(await until(() => document.querySelector("#main svg .node[data-pick]"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const stage = text(document.querySelector("#main .stage")) || "";
  const wide = document.documentElement.scrollWidth > innerWidth + 1;
  return {widened, life: await silent(), stale: stage.includes("Stale") || Boolean(document.querySelector('#main svg .node[data-pick="s-stale"]')), wide};
})()"""
STREAM = """(async () => {@HELPERS@@WEEK@
  await screenShown(8000);
  const widened = await week();
  await streamShowsAll();
  if (!(await untilPaged(() => document.getElementById("main").textContent.includes("fresh-ping"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const stale = (await pagedAll(() => (document.getElementById("main").textContent.includes("stale-ping") ? ["stale-ping"] : []))).length > 0;
  const wide = document.documentElement.scrollWidth > innerWidth + 1;
  return {widened, life: await silent(), stale, wide};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@WEEK@", WEEK).replace("@HOURS@", HOURS_48)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentLife(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        claim = {"runtime": "claude", "since": iso(now - 5 * DAY), "work": "x"}
        row = {"workdir": str(self.outside), "description": "run it", "check": "manual", "status": "queued"}
        self.write_council({
            "work/fresh/claim.json": {**claim, "office": "work/fresh", "session": "s-fresh", "name": "Fresh", "beat": now - 600},
            "work/stale/claim.json": {**claim, "office": "work/stale", "session": "s-stale", "name": "Stale", "beat": now - 3 * DAY},
            "news.jsonl": self.jsonl([{"ts": now - 3 * DAY - 60, "from": "Stale", "to": [], "text": "stale-ping"}, {"ts": now - 600, "from": "Fresh", "to": [], "text": "fresh-ping"}]),
            "rasci.json": {
                "operator/fresh-row": {**row, "title": "echo fresh-row", "roles": {"Fresh": "A", "Operator": "R"}},
                "operator/stale-row": {**row, "title": "echo stale-row", "roles": {"Stale": "A", "Operator": "R"}},
                "work/sub": {"title": "explore", "status": "running", "worker": "subagent-explore", "roles": {"Fresh": "A"}},
            },
        })
        self.page_url = f"http://localhost:{self.port}/"

    def test_48_h_hides_the_silent_agent_but_not_its_card_and_the_subagent_folds_into_its_parent(self):
        views = (("match", "tasks/match", MATCH), ("hierarchy", "agents/hierarchy", HIERARCHY), ("agents", "agents", AGENTS), ("stream", "stream", STREAM))
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#{view}", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")}
                 for width, height in WIDTHS for name, view, source in views]
        data = self.drive(steps, None)
        (OUT / "chromium-agent-life.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            match, hierarchy, agents, stream = next(results), next(results), next(results), next(results)
            with self.subTest(width=width):
                for found in (match, hierarchy, agents, stream):
                    self.assertNotIn("error", found, found)
                    self.assertTrue(found["widened"], found)
                    self.assertFalse(found["wide"], found)
                self.assertEqual(match["follow"], "Follow time window (7 d)")
                self.assertEqual(match["picked"], "true")
                self.assertEqual(match["before"], {"sub": False, "stale": False, "fresh": True})
                self.assertEqual(match["opened"], {"sub": True})
                for found in (match, hierarchy, agents, stream):
                    self.assertEqual(found["life"], {"line": "Silent > 2 d: 1 hidden", "badge": "1", "lines": 0}, found)
                self.assertTrue(match["stale"], "a quiet agent waits for the operator, so its card stays")
                self.assertEqual(json.loads(match["stored"]), {"follow": False, "span": 48 * 3600, "subagents": False})
                self.assertIn("Fresh", hierarchy["names"])
                self.assertNotIn("Stale", hierarchy["names"])
                self.assertFalse(hierarchy["org"])
                self.assertFalse(agents["stale"])
                self.assertFalse(stream["stale"])


if __name__ == "__main__":
    unittest.main()
