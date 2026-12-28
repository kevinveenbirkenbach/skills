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
from kvb_orchestrator import skill_scripts, tasking

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-323-shots")))
REGISTER = {
    "work/a": {"title": "Alpha", "status": "queued", "worker": "Stage"},
    "operator/push": {"title": "git push", "workdir": "/repo", "status": "queued"},
}
CARD = """
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  const shown = await untilPaged(() => card("work/a"), 8000);
  if (!shown) {
    return {error: text(document.getElementById("main"))};
  }
"""
ASSIGN = """(async () => {@HELPERS@@CARD@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/tasks"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => ({kind: item.kind, id: item.id, argv: item.argv}))]);
    }
    return send(path, init);
  };
  const menu = shown.querySelector("details.kanban-menu");
  menu.querySelector("summary").click();
  const pick = await until(() => menu.querySelector('select[data-assign="work/a"]'), 4000);
  if (!pick) {
    return {error: "no Assign to… in the card menu"};
  }
  const options = all("option", pick).filter((node) => !node.disabled).map((node) => node.value);
  const command = card("operator/push");
  const commandPick = command ? Boolean(command.querySelector("select[data-assign]")) : null;
  pick.value = "Docs";
  pick.dispatchEvent(new Event("change", {bubbles: true}));
  await until(() => posted.some(([path]) => path === "/api/tasks"), 15000);
  await rest();
  return {options, commandPick, posted, laneModes: Kanban.LANE_MODES.map(([id]) => id), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
OWNER = """(async () => {@HELPERS@@CARD@
  return {owner: shown.querySelector(".kanban-owner").dataset.owner};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAssignTask(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_council({"rasci.json": REGISTER, "agent-order.json": {"agents": ["Stage", "Docs"]}})
        self.claim("s1", "Stage")
        self.claim("s2", "Docs")
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, name: str, source: str, width: int, height: int) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{name}-{width}#tasks/board", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-assign-{name}.png")}

    def test_the_card_menu_assigns_with_one_passkey_and_the_card_shows_the_new_worker_after_the_runner(self):
        found = self.drive([self.step("menu", ASSIGN, 1366, 768)], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["options"], ["Docs"])
        self.assertIn(found["commandPick"], (False, None))
        item = [{"kind": "task", "id": "work/a", "argv": ["set", "work/a", "--worker", "Docs"]}]
        self.assertEqual(found["posted"], [["/api/sign", item], ["/api/tasks", item]])
        self.assertNotIn("agent", found["laneModes"])
        self.assertFalse(found["wide"])
        self.run_runner()
        self.assertEqual(json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))["work/a"]["worker"], "Docs")
        told = f"{tasking.TOLD}: rasci.py set work/a --worker Docs"
        self.assertEqual([(script, argv[0], argv[-1]) for script, argv in self.scripts.calls], [(skill_scripts.RADIO, "post", told)] * 2)
        self.assertEqual(self.scripts.calls[1][1][2], "Docs")
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                shown = self.drive([self.step("owner", OWNER, width, height)], None)["results"][0]
                self.assertEqual(shown, {"owner": "Docs"})


if __name__ == "__main__":
    unittest.main()
