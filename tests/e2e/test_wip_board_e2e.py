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
from kvb_orchestrator import wiplimit

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-329-shots")))
ROWS = {"work/alpha": {"roles": {"Main": "RA"}, "status": "running", "title": "agent work", "worker": "Main"}}
LEDGERS = {"sfull0001": [{"units": 1.0, "family": "opus"}] * 4, "shalf0002": [{"units": 0.5, "family": "sonnet"}]}
PROBE = """(async () => {@HELPERS@
  await unfiltered();
  await rest();
  const hub = () => document.querySelector('#page-tools .task-status [data-wip="hub"]');
  const cards = () => all("#main .kanban-card [data-wip]");
  if (!(await untilPaged(() => hub() && cards().length === 2, 20000))) {
    return {error: text(document.getElementById("main"))};
  }
  const sessions = cards().map((node) => [node.dataset.wip, text(node), node.dataset.wipFull, Boolean(node.querySelector('use[href="#bi-cone-striped"]'))]);
  return {hub: [text(hub()), hub().dataset.wipFull], sessions: sessions.sort(), head: all("#main .kanban-head [data-wip]").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()""".replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWipBoard(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.council.mkdir(exist_ok=True)
        (self.council / "rasci.json").write_text(json.dumps(ROWS), encoding="utf-8")
        folder = self.council / wiplimit.LEDGERS
        folder.mkdir(exist_ok=True)
        for session, rows in LEDGERS.items():
            (folder / f"{session}.json").write_text(json.dumps({"live": rows, "stopped": []}), encoding="utf-8")
        payload = {**self.snapshot()["settings"], "board": {"columns": ["open", "queued", "running", "done"], "lanes": "none"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)

    def test_chromium_shows_n_of_limit_on_the_card_of_each_session_the_hub_sum_in_the_bar_and_the_wip_mark_at_the_limit(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "probe": PROBE, "shot": str(OUT / f"chromium-{width}-wip.png")}
                 for width, height in base.WIDTHS]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-wip-board.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["hub"], ["WIP 4.5 of 12", "false"])
                self.assertEqual(found["sessions"], [["sfull0001", "4· 4 of 4", "true", True], ["shalf0002", "1· 0.5 of 4", "false", False]])
                self.assertEqual(found["head"], 0, "the marks of the sessions left the head")
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
