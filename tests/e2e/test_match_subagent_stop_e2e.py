"""Requirement 187 in Chromium: a subagent's call that Claude denied after the hook stopped waiting shows IN CLAUDE in
Match until that subagent stops; its SubagentStop closes the card within 5 s, and a sibling subagent's card stays."""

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
from hub_support import ASK, signing

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-187-subagent-stop-shots")))
AGO = 690
CLOSE_MS = 5000
CLOSER = "b" * 43
FLOW = """(async () => {@HELPERS@
  const count = () => all("#page-tools .match-bar .muted").map(text).find((words) => /^[0-9]+ cards? waits?$/.test(words)) || "";
  const card = () => document.querySelector("#main .match-card.front");
  const stamps = async () => {
    const found = {};
    for (const id of ["@MINE@", "@SIBLING@"]) {
      const dot = document.querySelector(`#main .match-deck-dot[data-card="${id}"]`);
      if (card() && card().dataset.card !== id && dot) {
        dot.click();
        await until(() => card() && card().dataset.card === id, 3000);
      }
      const stamp = card() && card().dataset.card === id ? card().querySelector(".match-stamp") : null;
      found[id] = stamp ? text(stamp) : null;
    }
    return found;
  };
  if (!(await until(() => count() === "2 cards wait", 8000))) {
    return {error: `deck shows ${count() || text(document.getElementById("main")).slice(0, 300)}`};
  }
  await until(() => card() && card().querySelector(".match-stamp") && document.querySelectorAll("#main .match-deck-dot[data-card]").length === 2, 5000);
  const before = await stamps();
  const report = (body) => fetch("/api/asks/ran", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify(body)}).then((response) => response.status);
  const asked = [];
  const send = window.fetch;
  window.fetch = (input, init) => {
    asked.push(new URL(String(input && input.url ? input.url : input), location.href).pathname);
    return send(input, init);
  };
  const status = await report({event: "SubagentStop", session: "s1", agent_id: "a1", closer: "@CLOSER@"});
  const answered = asked.length;
  const closed = await until(() => count() === "1 card waits", @CLOSE_MS@ + 1000);
  const read = asked.indexOf("/api/match");
  const looks = read < 0 ? null : asked.slice(answered, Math.max(read, answered)).filter((path) => path === "/api/match/closed").length;
  await until(() => card() && card().dataset.card === "@SIBLING@" && card().querySelector(".match-stamp"), 3000);
  const response = await fetch("/api/match", {cache: "no-store"});
  const cards = (await response.json()).cards.map((one) => one.id);
  return {before, status, closed: Boolean(closed), looks, front: card() ? card().dataset.card : null, stamp: card() && card().querySelector(".match-stamp") ? text(card().querySelector(".match-stamp")) : null, cards,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchSubagentStop(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        saved = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**saved, "match": {"refresh": 60}}, saved)
        made = {}
        for agent_id, command in (("a1", "make lint"), ("a2", "make docs")):
            made[agent_id] = self.create_ask({**ASK, "command": command, "call_key": signing.call_key("Bash", {"command": command}), "bound": True, "closer": CLOSER, "agent": "general-purpose", "agent_id": agent_id, "timeout": 600})
            self.httpd.hub.asks.change(made[agent_id], {"expires": time.time() - AGO})
        self.mine, self.sibling = made["a1"], made["a2"]

    def test_chromium_a_subagent_stop_closes_its_denied_in_claude_card_and_leaves_the_siblings(self):
        OUT.mkdir(parents=True, exist_ok=True)
        mine, sibling = f"ask:{self.mine}", f"ask:{self.sibling}"
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@MINE@", mine).replace("@SIBLING@", sibling).replace("@CLOSER@", CLOSER).replace("@CLOSE_MS@", str(CLOSE_MS))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?187#tasks/match", "probe": flow, "shot": str(OUT / "chromium-1366-subagent-stop.png")}
        data = self.drive([step], None)
        (OUT / "chromium-subagent-stop.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {mine: "IN CLAUDE", sibling: "IN CLAUDE"}, found)
        self.assertEqual(found["status"], 200, found)
        self.assertTrue(found["closed"], found)
        self.assertIn(found["looks"], (0, 1, 2), found)
        self.assertEqual((found["front"], found["stamp"]), (sibling, "IN CLAUDE"), found)
        self.assertNotIn(mine, found["cards"], found)
        self.assertIn(sibling, found["cards"], found)
        self.assertFalse(found["wide"], found)
        self.assertNotEqual(self.httpd.hub.asks.get(self.mine)["status"], "pending")
        self.assertEqual(self.httpd.hub.asks.get(self.sibling)["status"], "pending")


if __name__ == "__main__":
    unittest.main()
