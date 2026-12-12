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
from kvb_orchestrator.hookhealth import HOOK_SILENCE
from kvb_orchestrator.listenbeat import LISTENERS_SCRIPT
from kvb_orchestrator.presence import BUSY, IDLE
from kvb_orchestrator.skill_scripts import script_module

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-281-hooks-present-shots")))
SHOWN = """(async () => {@HELPERS@
  const banner = (id) => document.getElementById(id);
  const shown = await until(() => ["hooks-down", "radio-deaf"].every((id) => banner(id) && !banner(id).hidden), 8000);
  const inside = (id) => {
    const box = banner(id) ? banner(id).getBoundingClientRect() : null;
    return Boolean(box && box.left >= 0 && box.right <= innerWidth + 1);
  };
  return {shown: Boolean(shown), hooks: text(banner("hooks-down")), deaf: text(banner("radio-deaf")),
          hands: ["hooks-down", "radio-deaf"].map((id) => Boolean(banner(id) && banner(id).querySelector(".hand-menu"))),
          inside: inside("hooks-down") && inside("radio-deaf"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
GONE = """(async () => {@HELPERS@
  await sleep(2500);
  const hidden = (id) => Boolean(document.getElementById(id) && document.getElementById(id).hidden);
  return {hooks: hidden("hooks-down"), deaf: hidden("radio-deaf")};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHooksPresent(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def steps(self, probe: str, tag: str) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        return [{"width": width, "height": height, "url": f"{local}?{width}-{tag}#home", "wait": 1200, "probe": probe.replace("@HELPERS@", base.HELPERS),
                 "shot": str(OUT / f"chromium-{width}-{tag}.png")} for width, height in base.WIDTHS]

    def test_chromium_names_the_unhooked_and_the_deaf_agent_and_clears_both(self):
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        long_ago = int((now - 3 * HOOK_SILENCE) * 1000)
        sessions = {"s1": {"name": "Store session", "status": BUSY, "statusUpdatedAt": long_ago, "running": True},
                    "s2": {"name": "Stage 2.0", "status": IDLE, "statusUpdatedAt": long_ago, "running": True}}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        self.httpd.hub.hook_seen.since = now - 3 * HOOK_SILENCE
        listeners = script_module(self.scripts.skills / LISTENERS_SCRIPT)
        pidfile = self.council / listeners.FOLDER / "s2.pid"
        pidfile.parent.mkdir(parents=True)
        pidfile.write_text("4242", encoding="utf-8")
        stopped = now - listeners.DEAF_SECONDS - 30
        os.utime(pidfile, (stopped, stopped))
        shown = self.drive(self.steps(SHOWN, "flagged"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-flagged.json").write_text(json.dumps(shown, indent=1), encoding="utf-8")
        self.assertEqual([error for error in shown["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, shown["results"], strict=True):
            with self.subTest(width=width, state="flagged"):
                self.assertTrue(found["shown"], found)
                self.assertTrue(found["hooks"].startswith("hooks not loaded in Store"), found)
                self.assertTrue(found["deaf"].startswith("radio deaf: Stage 2.0"), found)
                self.assertEqual((found["hands"], found["inside"], found["wide"]), ([True, True], True, False), found)
        self.assertEqual(self.post_json("/api/asks/ran", {"event": "Stop", "session": "s1"}, self.local())[0], 200)
        os.utime(pidfile)
        gone = self.drive(self.steps(GONE, "cleared"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        for (width, _), found in zip(base.WIDTHS, gone["results"], strict=True):
            with self.subTest(width=width, state="cleared"):
                self.assertEqual(found, {"hooks": True, "deaf": True}, found)


if __name__ == "__main__":
    unittest.main()
