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
from kvb_orchestrator import github

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-board-flow-shots")))
NOW = "2026-11-29T10:00:00Z"
ROWS = {"work/alpha": {"roles": {"Main": "RA"}, "status": "running", "title": "agent work", "worker": "Main"}}
REPO = "o/r"
NO_DRAFT = ["open", "review", "changes", "queued", "running", "ready", "done"]


def item(kind: str, number: int, fields: dict) -> dict:
    """Args:
        kind: pr or issue.
        number: its number in REPO.
        fields: the fields that set its board column.

    Returns:
        A github.json item as client/github.py writes it.
    """
    shared = {"kind": kind, "repo": REPO, "number": number, "url": f"https://github.com/{REPO}/{'pull' if kind == 'pr' else 'issues'}/{number}", "title": f"{kind} {number}", "author": "dev",
              "labels": [], "created": f"2026-11-2{number % 9}T08:00:00Z", "updated": NOW, "infinito": False, "sources": ["open_prs" if kind == "pr" else "admin_issues"], "waits": []}
    extra = {"draft": False, "review_decision": "", "reviewers": [], "checks": "SUCCESS", "base": "main", "head": f"feature/{number}", "files": 0, "paths": [], "pushed": NOW, "sha": "a" * 40, "closes": []} if kind == "pr" else {"assignees": [], "prs": []}
    return {**shared, **extra, **fields}


SAMPLE = {
    "version": github.VERSION, "t": 1, "checked": 1, "viewer": "operator", "error": "", "skipped": "", "rate": {},
    "prs": [
        item("pr", 1, {"draft": True}),
        item("pr", 2, {"review_decision": "CHANGES_REQUESTED"}),
        item("pr", 3, {"state": "MERGED"}),
        item("pr", 4, {"closes": [{"repo": REPO, "number": 5, "url": f"https://github.com/{REPO}/issues/5"}]}),
    ],
    "issues": [item("issue", 5, {"prs": [{"repo": REPO, "number": 4, "url": f"https://github.com/{REPO}/pull/4"}]})],
}
PROBE = """(async () => {@HELPERS@
  await unfiltered();
  const board = () => document.querySelector("#main .kanban");
  if (!(await untilPaged(() => board() && all("#main .gh-board-card").length > 0, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const columns = () => all("#main .kanban-head .task-column").map((node) => node.dataset.column);
  const preset = async (id, shown) => {
    document.querySelector("#kanban-columns > summary").click();
    await sleep(150);
    document.querySelector(`#kanban-columns [data-preset="${id}"]`).click();
    return until(() => columns().join() === shown, 15000);
  };
  const lanesTo = async (mode) => {
    const pick = document.getElementById("kanban-lanes");
    pick.value = mode;
    pick.dispatchEvent(new Event("change", {bubbles: true}));
    return until(() => board() && board().dataset.lanes === mode, 15000);
  };
  const every = "waits,open,draft,review,changes,queued,running,ready,done";
  if (columns().join() !== every) {
    await preset("all", every);
  }
  if (board().dataset.lanes !== "priority") {
    await lanesTo("priority");
  }
  const seen = Object.assign({}, ...(await boardPages(() => Object.fromEntries([...all("#main .kanban-card[data-github]").map((node) => [node.dataset.github, node.dataset.column]),
    ...all('#main .kanban-card[data-task="work/alpha"]').map((node) => ["work/alpha", node.dataset.column])]))));
  const placed = {draft: seen["o/r#1"] || "", changes: seen["o/r#2"] || "", merged: seen["o/r#3"] || "", issue: seen["o/r#5"] || "", task: seen["work/alpha"]};
  const lanesShown = async () => [...new Set((await boardPages(() => all("#main .kanban-lane").map((lane) => lane.dataset.lane))).flat())];
  await preset("prs", "waits,draft,review,changes,queued,ready,done");
  const prs = columns();
  await preset("all", every);
  document.querySelector("#kanban-columns > summary").click();
  await sleep(150);
  document.querySelector('#kanban-columns input[data-pick="column:draft"]').click();
  const count = () => document.querySelector('#page-hidden .hidden-eye[data-page="tasks"] #kanban-hidden');
  const drafted = () => Boolean(document.querySelector('#main .kanban-card[data-github="o/r#1"]'));
  const draftedPaged = async () => (await boardPages(drafted)).some(Boolean);
  await until(() => count() && !count().hidden, 15000);
  const hidden = text(count());
  const drawnBefore = await draftedPaged();
  count().click();
  await until(() => columns().join() === "draft", 4000);
  const only = {columns: columns(), pressed: count().getAttribute("aria-pressed"), drawn: await draftedPaged()};
  count().click();
  await until(() => columns().join() !== "draft", 4000);
  const back = {drawn: await draftedPaged(), pressed: count().getAttribute("aria-pressed")};
  document.querySelector('#page-hidden .hidden-eye[data-page="tasks"] .hidden-eye-reset').click();
  await untilAsync(draftedPaged, 4000);
  const drawnAfter = await draftedPaged();
  const eyeAfter = document.querySelector('#page-hidden .hidden-eye[data-page="tasks"]').dataset.state;
  await lanesTo("repo");
  const repoLanes = await lanesShown();
  await lanesTo("none");
  const oneLane = (await lanesShown()).length;
  return {placed, prs, hidden, drawnBefore, only, back, drawnAfter, eyeAfter, repoLanes, oneLane, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
RELOADED = """(async () => {@HELPERS@
  if (!(await until(() => document.querySelector("#main .kanban-head"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {columns: all("#main .kanban-head .task-column").map((node) => node.dataset.column), lanes: document.querySelector("#main .kanban").dataset.lanes};
})()"""
VIEWS = """(async () => {@HELPERS@
  const go = async (view, ready) => {
    location.hash = `#tasks/${view}`;
    return until(ready, 8000);
  };
  await go("list", () => all("#main .gh-row").length === 5);
  const ages = all("#main .gh-row").map((row) => row.dataset.github);
  await go("gantt", () => all("#main .gh-timeline .gh-bar").length > 0);
  const bars = all("#main .gh-timeline .gh-bar").filter((bar) => bar.dataset.github).map((bar) => [bar.dataset.github, bar.dataset.column]);
  await go("graph", () => all("#main .dep-edge[data-from]").length > 0);
  const edges = all("#main .dep-edge[data-from]").map((edge) => [edge.dataset.from, edge.dataset.to, edge.dataset.kind]);
  await go("repos", () => document.querySelector('#main .matrix-cell[data-column="review"]'));
  const cell = document.querySelector('#main .matrix-cell[data-repo="o/r"][data-column="review"]');
  const count = text(cell);
  cell.click();
  await until(() => document.querySelector("#main .kanban-only"), 8000);
  const filtered = {hash: decodeURIComponent(location.hash), columns: all("#main .kanban-head .task-column").map((node) => node.dataset.column), cards: (await boardPages(() => all("#main .gh-board-card").map((card) => card.dataset.github))).flat()};
  await unfiltered();
  return {ages, bars, edges, count, filtered, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBoardFlow(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.council.mkdir(exist_ok=True)
        (self.council / "rasci.json").write_text(json.dumps(ROWS), encoding="utf-8")
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        (folder / github.GITHUB_FILE).write_text(json.dumps(SAMPLE), encoding="utf-8")
        payload = {**self.snapshot()["settings"], "board": {"columns": ["open", "draft", "review", "changes", "queued", "running", "ready", "done"], "lanes": "priority"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)

    def steps(self) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in base.WIDTHS:
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "wait": 1500, "probe": probe(PROBE), "shot": str(OUT / f"chromium-{width}-board.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}-again#tasks/board", "wait": 1500, "probe": probe(RELOADED), "shot": str(OUT / f"chromium-{width}-reloaded.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}-views#tasks/list", "wait": 1500, "probe": probe(VIEWS), "shot": str(OUT / f"chromium-{width}-views.png")})
        return steps

    def test_presets_a_hidden_column_lanes_and_views_show_tasks_prs_and_issues_at_three_widths(self):
        data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-board-flow.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            board, reloaded, views = next(results), next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", board, board)
                self.assertEqual(board["placed"], {"draft": "draft", "changes": "changes", "merged": "done", "issue": "running", "task": "running"})
                self.assertEqual(board["prs"], ["waits", "draft", "review", "changes", "queued", "ready", "done"])
                self.assertEqual(board["hidden"], "1")
                self.assertEqual(board["only"], {"columns": ["draft"], "pressed": "true", "drawn": True})
                self.assertEqual(board["back"], {"drawn": False, "pressed": "false"})
                self.assertEqual((board["drawnBefore"], board["drawnAfter"], board["eyeAfter"]), (False, True, "none"))
                self.assertEqual(board["repoLanes"], [REPO, "-"])
                self.assertEqual(board["oneLane"], 1)
                self.assertFalse(board["wide"], board)
                self.assertEqual(reloaded, {"columns": ["waits", *NO_DRAFT], "lanes": "none"})
                self.assertNotIn("error", views, views)
                self.assertEqual(views["ages"], ["o/r#5", "o/r#4", "o/r#3", "o/r#2", "o/r#1"])
                self.assertIn(["o/r#1", "draft"], views["bars"])
                self.assertIn(["o/r#4", "o/r#5", "closes"], views["edges"])
                self.assertEqual(views["count"], "1")
                self.assertIn("repo:o/r", views["filtered"]["hash"])
                self.assertEqual((views["filtered"]["columns"], views["filtered"]["cards"]), (["review"], ["o/r#4"]))
                self.assertFalse(views["wide"], views)
        self.assertEqual(self.snapshot()["settings"]["board"], {"columns": NO_DRAFT, "lanes": "none"})


if __name__ == "__main__":
    unittest.main()
