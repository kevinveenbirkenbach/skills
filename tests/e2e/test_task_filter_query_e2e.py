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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-task-filter-shots")))
ROWS = {
    "work/alpha": {"roles": {"Main": "RA"}, "status": "queued", "title": "jellyfin upgrade", "worker": "Main"},
    "work/beta": {"roles": {"Stage": "RA"}, "status": "running", "title": "jellyfin docs", "worker": "Stage"},
    "work/gamma": {"roles": {"Store": "RA"}, "status": "done", "title": "jellyfin done", "worker": "Store"},
    "work/delta": {"roles": {"Main": "RA"}, "status": "queued", "title": "other", "worker": "Main"},
}
SAVED = {"name": "Seeded", "q": "agent:Store"}
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const search = () => document.querySelector("#page-tools .task-bar input[type=search]");
  let field = await until(search, 8000);
  const items = () => all("#main .task-list > li").map((li) => li.dataset.task).sort();
  const linked = await until(() => items().length === 2 && items(), 8000);
  const type = async (value) => {
    field = search();
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
  };
  await type("agent:Main,Stage status:open -kind:queue jellyfin");
  const complex = items();
  const chips = all("#page-tools .task-query .query-chip").map((chip) => [text(chip.querySelector(".query-chip-word")), chip.dataset.error]);
  const url = decodeURIComponent(location.hash);
  await type("jellyfin wrong:x -kind:queue");
  const malformed = {rows: items(), error: all("#page-tools .query-chip[data-error=true]").map((chip) => text(chip.querySelector(".query-chip-word")))};
  await type("");
  let panel = await openTaskMenu("task-filter", "agent");
  await rest();
  const pane = (cat) => panel.querySelector(`.funnel-pane[data-cat="${cat}"]:not([data-idle])`);
  pane("agent").querySelector(".agent-life-all").click();
  await rest();
  panel = await openTaskMenu("task-filter", "agent");
  field = await until(search, 8000);
  await until(() => pane("agent") && pane("agent").querySelector('input[data-pick="agent:Main"]'), 8000);
  const tick = async (value) => {
    pane("agent").querySelector(`input[data-pick="agent:${value}"]`).click();
    await rest();
  };
  await tick("Main");
  await tick("Stage");
  const ticked = {field: search().value, rows: items(), open: panel.open && Boolean(pane("agent"))};
  await type("status:open");
  const unticked = all('input[data-pick^="agent:"]:checked', pane("agent")).map((box) => box.dataset.pick);
  await openTaskMenu("task-filter", "bookmarks");
  await rest();
  window.prompt = () => "Open work";
  document.getElementById("task-bookmark").click();
  await until(() => (window.__saved = all("[data-bookmark]", pane("bookmarks")).map((row) => row.dataset.bookmark)).includes("Open work"), 8000);
  const saved = window.__saved;
  await type("");
  await openTaskMenu("task-filter", "bookmarks");
  await rest();
  pane("bookmarks").querySelector('[data-bookmark="Seeded"] .task-bookmark-apply').click();
  await rest();
  return {linked, complex, chips, url, malformed, ticked, unticked, saved, applied: {field: search().value, rows: items(), url: decodeURIComponent(location.hash)}, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTaskFilterQuery(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.council.mkdir(exist_ok=True)
        (self.council / "rasci.json").write_text(json.dumps(ROWS), encoding="utf-8")
        payload = {**self.snapshot()["settings"], "bookmarks": [SAVED], "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, width: int, height: int) -> dict:
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-filter#tasks/list?q=agent:Main", "probe": probe, "shot": str(OUT / f"chromium-{width}-task-filter.png")}

    def test_a_query_link_ticked_agents_and_bookmarks_filter_the_tasks(self):
        data = self.drive([self.step(width, height) for width, height in base.WIDTHS], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["linked"], ["work/alpha", "work/delta"])
                self.assertEqual(found["complex"], ["work/alpha", "work/beta"])
                self.assertEqual([word for word, _ in found["chips"]], ["agent:Main,Stage", "status:open", "-kind:queue", "jellyfin"])
                self.assertIn("?q=agent:Main,Stage status:open -kind:queue jellyfin", found["url"])
                self.assertEqual(found["malformed"], {"rows": ["work/alpha", "work/beta", "work/gamma"], "error": ["wrong:x"]})
                self.assertEqual(found["ticked"], {"field": "agent:Main,Stage", "rows": ["work/alpha", "work/beta", "work/delta"], "open": True})
                self.assertEqual(found["unticked"], [])
                self.assertIn("Open work", found["saved"])
                self.assertEqual(found["applied"]["field"], SAVED["q"])
                self.assertEqual(found["applied"]["rows"], ["work/gamma"])
                self.assertIn(f"?q={SAVED['q']}", found["applied"]["url"])
                self.assertFalse(found["wide"])
        names = [entry["name"] for entry in self.snapshot()["settings"]["bookmarks"]]
        self.assertEqual(names[0], SAVED["name"])
        self.assertIn("Open work", names)


if __name__ == "__main__":
    unittest.main()
