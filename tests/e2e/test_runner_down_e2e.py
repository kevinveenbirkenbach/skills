"""Exercise requirement 157 in a browser: a red banner while jobs wait and the runner stopped polling."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import running

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-157-runner-down-shots"))
BANNER = """(async () => {@HELPERS@
  const banner = () => document.getElementById("runner-down");
  const shown = await until(() => banner() && !banner().hidden, 8000);
  const box = banner() ? banner().getBoundingClientRect() : null;
  return {shown: Boolean(shown), text: text(banner()), red: banner() ? getComputedStyle(banner()).backgroundColor : null,
          inside: Boolean(box && box.left >= 0 && box.right <= innerWidth + 1), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
FRESH = """(async () => {@HELPERS@
  await sleep(2500);
  const banner = document.getElementById("runner-down");
  return {hidden: Boolean(banner && banner.hidden)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRunnerDown(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        fields = {"task": "operator/push", "command": "true", "directory": "/", "sha256": "", "status": "queued", "proof": None}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})

    def steps(self, probe: str, tag: str) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        return [{"width": width, "height": height, "url": f"{local}?{width}-{tag}#home", "wait": 1200, "probe": probe.replace("@HELPERS@", base.HELPERS),
                 "shot": str(OUT / f"chromium-{width}-{tag}.png")} for width, height in base.WIDTHS]

    def test_chromium_shows_the_banner_for_a_stale_runner_and_hides_it_for_a_fresh_one(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.httpd.hub.runner_seen.at = time.time() - running.RUNNER_STALE - 30
        stale = self.drive(self.steps(BANNER, "stale"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-stale.json").write_text(json.dumps(stale, indent=1), encoding="utf-8")
        self.assertEqual([error for error in stale["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, stale["results"], strict=True):
            with self.subTest(width=width, runner="stale"):
                self.assertTrue(found["shown"], found)
                self.assertTrue(found["text"].startswith("Runner down: queued jobs wait"), found)
                self.assertEqual((found["inside"], found["wide"]), (True, False), found)
        self.httpd.hub.runner_seen.at = time.time() + 3600
        fresh = self.drive(self.steps(FRESH, "fresh"), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        for (width, _), found in zip(base.WIDTHS, fresh["results"], strict=True):
            with self.subTest(width=width, runner="fresh"):
                self.assertTrue(found["hidden"], found)


if __name__ == "__main__":
    unittest.main()
