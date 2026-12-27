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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-276-leaks-shots")))
WIDTHS = ((1366, 768), (390, 844))
JOB, CARD = "a1" * 8, "b2" * 8
TAB = """(async () => {@HELPERS@
  await screenShown(8000);
  const tab = document.getElementById("tab-leaks");
  const rows = () => all("#main .leaks-table tbody tr.leak-row");
  if (!tab || !(await until(() => rows().length === 3, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const key = tab.querySelector("svg.bi");
  const badge = tab.querySelector(".badge");
  const moving = getComputedStyle(key).animationName;
  const red = getComputedStyle(tab).color;
  document.documentElement.classList.add("calm");
  await sleep(100);
  const calm = [getComputedStyle(key).animationName, getComputedStyle(tab).color];
  document.documentElement.classList.remove("calm");
  return {
    icon: key.querySelector("use").getAttribute("href"), alert: tab.classList.contains("leak-alert"), moving, red, calm,
    badge: [!badge.hidden, text(badge)],
    rows: rows().map((row) => [row.dataset.status, ...all("td", row).slice(0, 6).map(text)]),
    links: all("#main .leaks-table a.leak-proof").map((link) => [link.dataset.proof, link.dataset.ref, link.getAttribute("href")]),
    close: all("#main .leaks-table [data-leak-close]").length,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
CLOSED = """(async () => {@HELPERS@
  await screenShown(8000);
  const tab = document.getElementById("tab-leaks");
  if (!tab || !(await until(() => all("#main .leaks-table tbody tr.leak-row").length === 3, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const badge = tab.querySelector(".badge");
  return {alert: tab.classList.contains("leak-alert"), moving: getComputedStyle(tab.querySelector("svg.bi")).animationName, badge: [badge.hidden, text(badge)], wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS)


def leak(name: str, status: str, closed: dict) -> dict:
    return {"name": name, "class": "general", "owner": "PKGMGR", "where": f"transcript of {name}", "when": "2026-12-07T08:35", "script": "rotate.sh", "status": status, "job": None, "decision": None, "closed": None, **closed}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestLeakedCredentials(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        ledger = self.httpd.hub.leaks
        self.open_id = ledger.add(leak("gh token", "open", {}))["id"]
        ledger.add(leak("openbao root", "rotated", {"job": JOB, "closed": "2026-12-07T10:00:00Z"}))
        ledger.add(leak("example key", "not-needed", {"decision": CARD, "closed": "2026-12-07T10:05:00Z"}))
        self.page_url = f"http://localhost:{self.port}/"

    def run_steps(self, name: str, source: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#leaks", "wait": 1500, "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            self.assertFalse(result["wide"], result)
        return data["results"]

    def test_one_open_leak_pulses_red_with_badge_one_calm_stops_it_and_closed_rows_link_their_proof(self):
        for found in self.run_steps("open", TAB):
            self.assertEqual(found["icon"], "#bi-key")
            self.assertTrue(found["alert"])
            self.assertNotEqual(found["moving"], "none")
            self.assertEqual(found["calm"], ["none", found["red"]])
            self.assertEqual(found["badge"], [True, "1"])
            self.assertEqual(found["rows"][0][:2], ["open", "gh token"])
            self.assertEqual(sorted(row[:2] for row in found["rows"][1:]), [["not-needed", "example key"], ["rotated", "openbao root"]])
            self.assertEqual(found["rows"][0][1:7], ["gh token", "general", "PKGMGR", "transcript of gh token", "2026-12-07T08:35", "Open"])
            self.assertEqual(sorted(found["links"]), [["decision", CARD, "#stream/audit"], ["job", JOB, "#tasks/operator"]])
            self.assertEqual(found["close"], 1)

    def test_with_every_leak_closed_the_key_is_neutral_without_a_badge(self):
        self.httpd.hub.leaks.change(self.open_id, {"status": "rotated", "job": JOB})
        for found in self.run_steps("closed", CLOSED):
            self.assertFalse(found["alert"])
            self.assertEqual(found["moving"], "none")
            self.assertEqual(found["badge"], [True, ""])


if __name__ == "__main__":
    unittest.main()
