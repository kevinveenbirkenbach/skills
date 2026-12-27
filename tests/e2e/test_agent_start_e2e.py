from __future__ import annotations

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
from kvb_orchestrator.jobs import AGENT_JOB
from kvb_orchestrator.signed import agentstart
from test_hub_harbour_steer_routes import scanned

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-324-shots")))
TASK = "skills/hub-324"
CARD = """
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  const shown = await untilPaged(() => card(@TASK@), 8000);
  if (!shown) {
    return {error: text(document.getElementById("main"))};
  }
  const menuOf = async (node) => {
    const menu = node.querySelector("details.kanban-menu");
    if (!menu) {
      return null;
    }
    menu.querySelector("summary").click();
    await until(() => menu.open, 2000);
    return menu;
  };
"""
OPEN = """(async () => {@HELPERS@@CARD@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    const response = await send(path, init);
    if (String(path).startsWith("/api/agent-start")) {
      posted.push({path: String(path), status: response.status, body: JSON.parse(init.body)});
    }
    return response;
  };
  window.agentStartPosts = posted;
  const command = card("operator/push");
  const startIn = async (node) => {
    const menu = await menuOf(node);
    if (!menu) {
      return false;
    }
    const found = Boolean(menu.querySelector("[data-agent-start]"));
    menu.open = false;
    return found;
  };
  const commandEntry = command ? await startIn(command) : null;
  const ended = card("skills/done");
  const endedEntry = ended ? await startIn(ended) : null;
  const menu = await menuOf(shown);
  const entry = menu ? menu.querySelector(`[data-agent-start="${CSS.escape(@TASK@)}"]`) : null;
  if (!entry) {
    return {error: "no Start agent in the card menu"};
  }
  entry.click();
  const prompt = await until(() => document.querySelector("#sheet:not([hidden]) [data-agent-prompt]"), 8000);
  if (!prompt) {
    return {error: "no start dialog with the prompt"};
  }
  const facts = Object.fromEntries(all("#sheet [data-fact]").map((node) => [node.dataset.fact, text(node)]));
  const send_ = document.querySelector("#sheet [data-agent-start-send]");
  return {commandEntry, endedEntry, facts, prompt: prompt.textContent, disabled: send_.disabled, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
SEND = """(async () => {@HELPERS@
  document.querySelector("#sheet [data-agent-start-send]").click();
  const started = await until(() => (window.agentStartPosts || []).find((one) => one.path === "/api/agent-start"), 15000);
  return {posts: (window.agentStartPosts || []).map((one) => ({path: one.path, status: one.status, keys: Object.keys(one.body).sort()})), started: Boolean(started)};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD).replace("@TASK@", f'"{TASK}"')


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentStart(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_tree()
        scanned(self)
        self.worktree = f"{root}/worktrees/github.com/me/demo/feature"
        register = {
            TASK: {"title": "Start an agent", "objective": "Put work in motion", "status": "running", "branch": "feature", "workdir": self.worktree, "key_results": [{"text": "the item is signed", "met": False}]},
            "skills/done": {"title": "Ended", "status": "done", "branch": "feature", "workdir": self.worktree},
            "operator/push": {"title": "git push", "workdir": "/repo", "status": "queued"},
        }
        self.write_council({"rasci.json": register})
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, name: str, source: str, width: int, height: int) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{name}-{width}#tasks/board", "wait": 1200, "probe": probe(source), "shot": str(OUT / f"chromium-{width}-agent-start-{name}.png")}

    def test_start_agent_shows_everything_the_passkey_signs_then_queues_exactly_that_item_with_one_passkey(self):
        steps = [self.step("dialog", OPEN, 1366, 768), {"width": 1366, "height": 768, "wait": 300, "probe": probe(SEND), "shot": str(OUT / "chromium-1366-agent-start-sent.png")}]
        opened, sent = self.drive(steps, self.authenticator())["results"]
        self.assertNotIn("error", opened, opened)
        self.assertIn(opened["commandEntry"], (False, None))
        self.assertIn(opened["endedEntry"], (False, None))
        self.assertEqual(opened["disabled"], False)
        self.assertEqual((opened["facts"]["Task"], opened["facts"]["Agent"], opened["facts"]["Worktree"], opened["facts"]["Runtime"]), (TASK, f"Hub {TASK}", self.worktree, "claude"))
        self.assertEqual((opened["facts"]["Wall clock"], opened["facts"]["Memory"]), ("2 h", "4 GiB"))
        self.assertIn("Token budget", opened["facts"])
        self.assertFalse(opened["wide"])
        self.assertTrue(sent["started"], sent)
        self.assertEqual([(one["path"], one["status"]) for one in sent["posts"]], [("/api/agent-start/preview", 200), ("/api/agent-start/sign", 200), ("/api/agent-start", 200)])
        (job,) = [job for job in self.httpd.hub.jobs.listed() if job.get("kind") == AGENT_JOB]
        self.assertEqual(job["prompt"], opened["prompt"])
        self.assertEqual(job["item"]["limits"], agentstart.LIMITS)

    def test_the_dialog_fits_at_390_px(self):
        found = self.drive([self.step("narrow", OPEN, 390, 844)], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
