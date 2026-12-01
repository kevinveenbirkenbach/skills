"""Exercise requirements 145 and 146 in Chromium at 1920 and 390: work packages on the merged board in their mapped columns, a collector card, the switcher, a tick and Show members in the board funnel, op.<field>: filters and the OpenProject Gantt."""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import github, openproject
from openproject_support import Stub, client, keyring, write_config

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-openproject-board-shots"))
NOW = "2026-11-29T10:00:00Z"
SAMPLED = 1_795_000_000
ROWS = {"work/alpha": {"roles": {"Main": "RA"}, "status": "running", "title": "agent work", "worker": "Main"}}
REPO = "o/r"
WIDTHS = [size for size in base.WIDTHS if size[0] in (1920, 390)]


def pr(number: int, fields: dict) -> dict:
    """Returns:
        A github.json PR of REPO as client/github.py writes it, fields on top.
    """
    return {"kind": "pr", "repo": REPO, "number": number, "url": f"https://github.com/{REPO}/pull/{number}", "title": f"pr {number}", "author": "dev", "labels": [], "created": "2026-11-27T08:00:00Z",
            "updated": NOW, "infinito": False, "sources": ["open_prs"], "waits": [], "draft": False, "review_decision": "", "reviewers": [], "checks": "SUCCESS", "base": "main", "head": f"feature/{number}",
            "files": 0, "paths": [], "pushed": NOW, "sha": "a" * 40, "closes": [], **fields}


SAMPLE = {
    "version": github.VERSION, "t": 1, "checked": 1, "viewer": "operator", "error": "", "skipped": "", "rate": {},
    "prs": [pr(4, {"title": "Fix OP#124 docs", "draft": True}), pr(6, {"title": "Unrelated"})], "issues": [],
}
PROBE = """(async () => {@HELPERS@
  const board = () => document.querySelector("#main .kanban");
  await screenShown(8000);
  await unfiltered();
  if (!(await until(() => board() && all("#main .source-card").length > 0, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const cards = () => all("#main .kanban-card").map((card) => [card.dataset.source || (card.dataset.github ? "github" : "agent"), card.dataset.sourceTask || card.dataset.github || card.dataset.task, card.dataset.column]);
  const merged = cards();
  const collector = document.querySelector('#main .collector-card[data-source-task="OP#124"]');
  const chips = collector ? all(".collector-member", collector).map((chip) => [chip.dataset.member, chip.dataset.column]) : null;
  const switchTo = async (value, ready) => {
    const pick = document.getElementById("board-switch");
    pick.value = value;
    pick.dispatchEvent(new Event("change", {bubbles: true}));
    return until(ready, 8000);
  };
  await switchTo("github", () => !document.querySelector("#main .source-card"));
  const githubOnly = cards();
  await switchTo("op:board:4", () => all("#main .kanban-card").length && all("#main .kanban-card").every((card) => card.dataset.source === "openproject"));
  const boardOnly = cards();
  await switchTo("merged", () => document.querySelector("#main .collector-card"));
  const funnel = () => document.querySelector('#main details.funnel[data-funnel="tasks/board"]');
  const flip = async (id, ready) => {
    if (!funnel()) {
      return false;
    }
    funnel().querySelector("summary").click();
    await sleep(150);
    const item = document.querySelector(`[data-funnel-widget="tasks/board"][data-funnel-item="${id}"]`);
    if (!item) {
      return false;
    }
    item.click();
    return until(ready, 8000);
  };
  await flip("board:op:board:4", () => !document.querySelector('#main [data-source-task="OP#300"]'));
  const unticked = cards();
  await flip("board:op:board:4", () => document.querySelector('#main [data-source-task="OP#300"]'));
  await flip("members", () => document.querySelector('#main .gh-board-card[data-github="o/r#4"]'));
  const members = cards();
  await flip("members", () => !document.querySelector('#main .gh-board-card[data-github="o/r#4"]'));
  const search = document.querySelector('#main input[type="search"]');
  search.value = "op.status:new";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  await until(() => !document.querySelector('#main [data-source-task="OP#123"]'), 8000);
  const filtered = cards().filter(([source]) => source === "openproject").map(([, task]) => task);
  await openTaskMenu("task-filter", "status");
  const subs = all("#task-filter .funnel-cat").map((tab) => tab.dataset.cat).filter((key) => key.startsWith("op."));
  await openTaskMenu("task-filter", "op.risk_level");
  const riskPicks = all("#task-filter .funnel-pane:not([data-idle]) input[data-pick]").map((box) => box.dataset.pick);
  await unfiltered();
  return {merged, chips, githubOnly, boardOnly, unticked, members, filtered, subs, riskPicks, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
GANTT = """(async () => {@HELPERS@
  if (!(await until(() => all("#main .op-gantt [data-op]").length > 0, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {bars: [...new Set(all("#main .op-gantt .gh-bar").map((bar) => bar.dataset.op))].sort(), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestOpenProjectBoard(HubCase):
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
        op_folder = self.kept / openproject.OPENPROJECT
        op_folder.mkdir(parents=True, exist_ok=True)
        client.sample(op_folder, write_config(self.kept / "op-host.json", [1, 2], [4]), keyring, Stub(), SAMPLED)
        payload = {**self.snapshot()["settings"], "board": {"columns": ["open", "draft", "review", "changes", "queued", "running", "ready", "done"], "lanes": "none"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)

    def steps(self) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in WIDTHS:
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "wait": 1500, "probe": probe(PROBE), "shot": str(OUT / f"chromium-{width}-op-board.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}-gantt#tasks/gantt", "wait": 1500, "probe": probe(GANTT), "shot": str(OUT / f"chromium-{width}-op-gantt.png")})
        return steps

    def test_merged_board_switcher_ticks_collector_filters_and_gantt_at_1920_and_390(self):
        data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-openproject-board.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            board, gantt = next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", board, board)
                merged = {task: (source, column) for source, task, column in board["merged"]}
                self.assertEqual(merged["work/alpha"], ("agent", "running"))
                self.assertEqual((merged["OP#123"], merged["OP#125"], merged["OP#201"]), (("openproject", "running"), ("openproject", "done"), ("openproject", "queued")))
                self.assertEqual(merged["OP-version#5"][0], "gantt")
                self.assertEqual(merged["OP#124"], ("openproject", "draft"))
                self.assertNotIn("o/r#4", merged)
                self.assertEqual(board["chips"], [["o/r#4", "draft"]])
                self.assertEqual({source for source, _, _ in board["githubOnly"]}, {"github"})
                self.assertEqual(sorted(task for _, task, _ in board["boardOnly"]), ["OP#124", "OP#300"])
                self.assertNotIn("OP#300", [task for _, task, _ in board["unticked"]])
                self.assertIn("OP#123", [task for _, task, _ in board["unticked"]])
                self.assertIn("o/r#4", [task for _, task, _ in board["members"]])
                self.assertEqual(sorted(board["filtered"]), ["OP#124", "OP#300"])
                self.assertIn("op.risk_level", board["subs"])
                self.assertEqual(board["riskPicks"][1:], ["op.risk_level:Critical", "op.risk_level:High", "op.risk_level:Low"])
                self.assertFalse(board["wide"], board)
                self.assertNotIn("error", gantt, gantt)
                self.assertIn("OP#123", gantt["bars"])
                self.assertIn("OP-version#5", gantt["bars"])
                self.assertFalse(gantt["wide"], gantt)


if __name__ == "__main__":
    unittest.main()
