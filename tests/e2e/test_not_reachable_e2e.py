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
from kvb_orchestrator import wakegap

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-278-not-reachable-shots")))
BANNER = """(async () => {@HELPERS@
  const banner = () => document.getElementById("not-reachable");
  const shown = await until(() => banner() && !banner().hidden, 8000);
  const box = banner() ? banner().getBoundingClientRect() : null;
  return {shown: Boolean(shown), text: text(banner()), inside: Boolean(box && box.left >= 0 && box.right <= innerWidth + 1),
          wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
GONE = """(async () => {@HELPERS@
  await sleep(2500);
  const banner = document.getElementById("not-reachable");
  return {hidden: Boolean(banner && banner.hidden)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestNotReachable(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def wake(self, entry: dict) -> None:
        (self.httpd.hub.council / wakegap.WAKE_FILE).write_text(json.dumps({"entries": [entry]}), encoding="utf-8")

    def steps(self, probe: str, tag: str) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        return [{"width": width, "height": height, "url": f"{local}?{width}-{tag}#home", "wait": 1200, "probe": probe.replace("@HELPERS@", base.HELPERS),
                 "shot": str(OUT / f"chromium-{width}-{tag}.png")} for width, height in base.WIDTHS]

    def test_chromium_names_the_agent_of_an_untaken_wake_entry_and_drops_it_once_taken(self):
        OUT.mkdir(parents=True, exist_ok=True)
        entry = {"to": "Store", "text": "✅ store-push-core-ci-roles-7 exit 0", "since": time.time() - wakegap.UNTAKEN - 30, "row": 1.0}
        self.wake(entry)
        shown = self.drive(self.steps(BANNER, "untaken"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-untaken.json").write_text(json.dumps(shown, indent=1), encoding="utf-8")
        self.assertEqual([error for error in shown["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, shown["results"], strict=True):
            with self.subTest(width=width, entry="untaken"):
                self.assertTrue(found["shown"], found)
                self.assertTrue(found["text"].startswith("not reachable: Store · ✅ store-push-core-ci-roles-7"), found)
                self.assertEqual((found["inside"], found["wide"]), (True, False), found)
        self.wake({**entry, "taken": time.time(), "by": "s2", "tries": 1})
        gone = self.drive(self.steps(GONE, "taken"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        for (width, _), found in zip(base.WIDTHS, gone["results"], strict=True):
            with self.subTest(width=width, entry="taken"):
                self.assertTrue(found["hidden"], found)


if __name__ == "__main__":
    unittest.main()
