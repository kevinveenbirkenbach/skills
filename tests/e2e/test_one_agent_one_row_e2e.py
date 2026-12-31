from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import REPO_ROOT, iso
from kvb_orchestrator import names, skill_scripts

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-379-one-agent-one-row-shots")))
ROWS = """(async () => {@HELPERS@
  await screenShown(8000);
  await until(() => document.querySelector("#main .task-list > li"), 6000);
  await rest();
  return {rows: all("#main .task-list > li").map((li) => li.dataset.task).sort()};
})()"""
FILTER = """(async () => {@HELPERS@
  await screenShown(8000);
  await unfiltered();
  await rest();
  let panel = await openTaskMenu("task-filter", "agent");
  await rest();
  const pane = () => panel && panel.querySelector('.funnel-pane[data-cat="agent"]:not([data-idle])');
  if (!pane()) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  pane().querySelector(".agent-life-all").click();
  await rest();
  panel = await openTaskMenu("task-filter", "agent");
  await until(() => pane() && pane().querySelector('input[data-pick^="agent:"]:not([data-pick="agent:me"])'), 8000);
  return {picks: all('input[data-pick^="agent:"]', pane()).map((box) => box.dataset.pick).filter((pick) => !["agent:me", "agent:*"].includes(pick))};
})()"""
BOARD = """(async () => {@HELPERS@
  await screenShown(8000);
  await unfiltered();
  await untilPaged(() => document.querySelector("#main .kanban-card"), 8000);
  const owners = (await boardPages(() => all("#main .kanban-card").map((node) => {
    const face = node.querySelector(":scope > .kanban-owner");
    return [node.dataset.task, face ? face.dataset.owner : null];
  }))).flat();
  return {owners: Object.fromEntries(owners)};
})()"""
ORDER = """(async () => {@HELPERS@
  await screenShown(8000);
  if (!(await until(() => document.querySelector("#agent-order .order-list li[data-name]"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const rings = (row) => {
    const box = row.querySelector(".avatar-rings");
    return box ? [box.dataset.priority, box.dataset.isolation] : null;
  };
  const rows = all("#agent-order .order-list li[data-name]");
  return {names: rows.map((node) => node.dataset.name), rings: Object.fromEntries(rows.map((node) => [node.dataset.name, rings(node)]))};
})()"""

HEAD = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector('#main .match-card[data-card^="operator:operator/ship"]'), 10000);
  await until(() => card.querySelector(".agent-bound"), 8000);
  await rest();
  const bound = card.querySelector(".agent-bound");
  const [frame, box] = [card, bound].map((node) => node.getBoundingClientRect());
  const seen = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  return {text: text(bound), whole: box.left >= frame.left && box.right <= frame.right && bound.scrollWidth <= bound.offsetWidth + 1, seen: Boolean(seen) && bound.parentElement.contains(seen)};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestOneAgentOneRow(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.now = time.time()
        self.write_council({
            "work/a/claim.json": self.claim_of("work/a", "s-a", "Old"),
            "work/b/claim.json": self.claim_of("work/b", "s-b", "Beta"),
            "rasci.json": {
                "work/a": {"title": "first", "status": "running", "worker": "Old", "roles": {"Old": "RA"}},
                "work/b": {"title": "second", "status": "running", "worker": "Beta", "roles": {"Beta": "RA"}},
            },
            "agent-order.json": {"agents": ["Old", "Beta"]},
        })
        self.snapshot()
        self.running("Old")
        status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": "s-a", "mode": {"mode": "guarded", "probe": "blocked", "isolation": "sandbox"}}, self.local())
        self.assertEqual(status, 200, body)
        self.page_url = f"http://localhost:{self.port}/"

    def claim_of(self, office: str, session: str, name: str) -> dict:
        return {"office": office, "session": session, "runtime": "claude", "name": name, "since": iso(self.now - 600), "beat": self.now, "work": "x"}

    def running(self, name: str) -> None:
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": self.now, "sessions": {"s-a": {"name": name, "status": "busy", "statusUpdatedAt": int(self.now * 1000), "running": True}}}), encoding="utf-8")

    def rename(self, name: str) -> None:
        self.running(name)
        folder = self.projects / "-repo" / "s-a"
        folder.mkdir(parents=True, exist_ok=True)
        title = folder / "custom-title.json"
        title.write_text(json.dumps({"customTitle": name}), encoding="utf-8")
        os.utime(title, (self.now - 60, self.now - 60))
        with mock.patch.object(names, "TITLE_SCAN", 0):
            self.snapshot()

    def take_over(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.scripts.run = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=Path(home.name)).run
        self.httpd.hub.pin_names(time.time())
        register = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        register["work/c"] = {"title": "third", "status": "running", "worker": "Old", "roles": {"Old": "RA"}}
        self.write_council({"work/c/claim.json": {**self.claim_of("work/c", "s-c", "Old"), "since": iso(time.time())}, "rasci.json": register})
        self.snapshot()

    def read(self, browser: str, driver: str, binary: str, case: str) -> list[dict]:
        views = (("new", "tasks/list?q=agent:New", ROWS), ("old", "tasks/list?q=agent:Old", ROWS), ("filter", "tasks/list", FILTER), ("board", "tasks/board", BOARD), ("order", "agents/hierarchy", ORDER))
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}?{case}-{name}#{view}", "probe": probe(source), "shot": str(OUT / f"{browser}-{case}-{name}.png")}
                 for name, view, source in views]
        data = self.drive(steps, None, driver, binary)
        (OUT / f"{browser}-{case}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def check_renamed(self, browser: str, driver: str, binary: str) -> None:
        self.rename("New")
        new, old, picks, board, order = self.read(browser, driver, binary, "renamed")
        self.assertEqual((new["rows"], old["rows"]), (["work/a"], []))
        self.assertEqual(sorted(picks["picks"]), ["agent:Beta", "agent:New"])
        self.assertEqual(board["owners"], {"work/a": "New", "work/b": "Beta"})
        self.assertEqual(order["names"], ["New", "Beta"])
        self.check_rings(order["rings"])

    def check_taken(self, browser: str, driver: str, binary: str) -> None:
        self.rename("New")
        self.take_over()
        new, old, picks, board, order = self.read(browser, driver, binary, "taken")
        self.assertEqual((new["rows"], old["rows"]), (["work/a"], ["work/c"]))
        self.assertEqual(sorted(picks["picks"]), ["agent:Beta", "agent:New", "agent:Old"])
        self.assertEqual(board["owners"], {"work/a": "New", "work/b": "Beta", "work/c": "Old"})
        self.assertEqual(order["names"][:2], ["New", "Beta"])
        self.assertEqual(sorted(order["names"]), ["Beta", "New", "Old"])
        self.check_rings(order["rings"])

    def check_rings(self, rings: dict[str, list[str]]) -> None:
        self.assertEqual(rings, {name: ["normal", "sandbox" if name == "New" else "unknown"] for name in rings})

    def test_chromium_the_longest_title_a_card_shows_leaves_the_bound_name_in_sight(self):
        self.write_council({"rasci.json": {"operator/ship": {"title": "make ship", "workdir": "/repo", "description": "Ship it.", "check": "manual", "status": "queued", "roles": {"Old": "A"}}}})
        self.rename("Main-figures-hats-skills")
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?bound-{width}#tasks/match", "probe": probe(HEAD), "shot": str(OUT / f"chromium-bound-{width}.png")} for width, height in base.WIDTHS]
        self.assertEqual(self.drive(steps, None)["results"], [{"text": "(Old)", "whole": True, "seen": True}] * len(steps))

    def test_chromium_a_renamed_session_shows_once_under_its_new_name_with_its_tasks_and_place(self):
        self.check_renamed("chromium", "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))

    def test_firefox_a_renamed_session_shows_once_under_its_new_name_with_its_tasks_and_place(self):
        self.check_renamed("firefox", "bidi.mjs", os.environ.get("FIREFOX", "firefox"))

    def test_chromium_a_later_holder_of_the_old_name_keeps_its_own_task_apart(self):
        self.check_taken("chromium", "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))

    def test_firefox_a_later_holder_of_the_old_name_keeps_its_own_task_apart(self):
        self.check_taken("firefox", "bidi.mjs", os.environ.get("FIREFOX", "firefox"))


if __name__ == "__main__":
    unittest.main()
