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
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-283-agent-modes-shots")))
WIDTHS = ((1366, 768), (390, 844))
AGENTS = (("g1", "Guarded", "guarded", "blocked"), ("p1", "Partly", "partly guarded", "writable"), ("f1", "Free", "free", "writable"))
STAGES = (("green", 1), ("orange", 2), ("red", 3))
RING_ISOLATIONS = {"guarded": ("sandbox", "sandbox (bubblewrap)"), "partly guarded": ("partly", "partly guarded, one free path reaches the host"), "free": ("none", "none")}
READ = """(async () => {@HELPERS@
  const mark = () => document.getElementById("agent-mode");
  const want = @WANT@;
  const rows = () => all("#main .order-list li[data-name]").filter((row) => row.querySelector('.priority-face .avatar-rings:not([data-isolation="unknown"])'));
  await until(() => mark() && mark().dataset.tone === want.worst && rows().length >= want.badges, 8000);
  const box = mark() && mark().getClientRects().length ? mark().getBoundingClientRect() : null;
  const badges = Object.fromEntries(rows().map((row) => {
    const button = row.querySelector(".priority-face");
    const ring = button.querySelector(".avatar-rings");
    return [row.dataset.name, {isolation: ring.dataset.isolation, tip: button.dataset.tip || "", native: button.hasAttribute("title") || ring.hasAttribute("title"),
      color: getComputedStyle(ring).getPropertyValue("--ring-isolation").trim()}];
  }));
  return {tone: mark() ? mark().dataset.tone : null, shown: Boolean(box) && !mark().hidden, inside: Boolean(box && box.left >= 0 && box.right <= innerWidth + 1 && box.top >= 0),
          tip: mark() ? mark().dataset.tip || "" : "", native: Boolean(mark() && mark().hasAttribute("title")), color: mark() ? getComputedStyle(mark()).color : null,
          badges, shields: all("#main .mode-badge").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentModes(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def stage(self, count: int) -> None:
        now = time.time()
        live = AGENTS[:count]
        sessions = {sid: {"name": f"{name} session", "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True} for sid, name, _, _ in live}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        tasks = {f"work/{name.lower()}": {"title": f"{name} line", "status": "running", "worker": name, "roles": {name: "RA"}} for _, name, _, _ in live}
        self.write_council({"rasci.json": tasks})
        for sid, _, mode, probe in live:
            status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": sid, "mode": {"mode": mode, "probe": probe}}, self.local())
            self.assertEqual(status, 200, body)

    def steps(self, worst: str, badges: int) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        probe = READ.replace("@HELPERS@", base.HELPERS).replace("@WANT@", json.dumps({"worst": worst, "badges": badges}))
        return [{"width": width, "height": height, "url": f"{local}?{width}-{worst}#agents/hierarchy", "wait": 1200, "probe": probe,
                 "shot": str(OUT / f"chromium-{width}-{worst}.png")} for width, height in WIDTHS]

    def test_chromium_shows_each_badge_and_the_worst_case_symbol_in_green_orange_and_red(self):
        OUT.mkdir(parents=True, exist_ok=True)
        colours = {}
        rings = {}
        for worst, count in STAGES:
            self.stage(count)
            shown = self.drive(self.steps(worst, count), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
            (OUT / f"chromium-{worst}.json").write_text(json.dumps(shown, indent=1), encoding="utf-8")
            self.assertEqual([error for error in shown["errors"] if "/favicon.ico" not in error], [])
            for (width, _), found in zip(WIDTHS, shown["results"], strict=True):
                with self.subTest(width=width, worst=worst):
                    self.assertEqual((found["tone"], found["shown"], found["inside"], found["native"], found["wide"]), (worst, True, True, False, False), found)
                    self.assertEqual(set(found["badges"]), {name for _, name, _, _ in AGENTS[:count]}, found)
                    self.assertEqual(found["shields"], 0, found)
                    for _, name, mode, probe in AGENTS[:count]:
                        ring = found["badges"][name]
                        isolation, words = RING_ISOLATIONS[mode]
                        self.assertEqual((ring["isolation"], ring["native"]), (isolation, False), ring)
                        self.assertIn(f"Isolation: {words}", ring["tip"])
                        self.assertIn(f"probe {probe}", ring["tip"])
                        rings.setdefault(isolation, set()).add(ring["color"])
                    colours.setdefault(found["tone"], set()).add(found["color"])
        self.assertEqual(set(colours), {"green", "orange", "red"})
        self.assertEqual(len({colour for shades in colours.values() for colour in shades}), 3, colours)
        self.assertEqual(set(rings), {"sandbox", "partly", "none"})
        self.assertEqual(rings["partly"], rings["none"])
        self.assertEqual(len({colour for shades in rings.values() for colour in shades}), 2, rings)


if __name__ == "__main__":
    unittest.main()
