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
import test_sso_login_e2e as sso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-238-shots")))
INIT = """() => {
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
}"""
LOADED = """(async () => {@HELPERS@
  const tabs = await until(() => (document.querySelectorAll("#tabs button").length ? document.getElementById("tabs") : null), 15000);
  await rest();
  const scripts = all("script").filter((node) => !node.type || node.type === "text/javascript");
  const sheets = [...document.styleSheets].map((sheet) => sheet.href ? new URL(sheet.href).pathname : null);
  const island = (id) => document.getElementById(id).textContent;
  let state = null;
  try {
    state = JSON.parse(island("state"));
  } catch (error) {
    state = String(error);
  }
  return {
    started: Boolean(tabs),
    scripts: scripts.map((node) => [new URL(node.src, location.href).pathname, Boolean(node.nonce)]),
    sheets: sheets.filter(Boolean),
    spacing: getComputedStyle(document.documentElement).getPropertyValue("--sp-1").trim(),
    styles: all("style").length,
    stateKeys: state && typeof state === "object" ? Object.keys(state).includes("badges") : state,
    view: island("view") !== "null",
    violations: window.e2eViolations,
  };
})()"""


def checked(case: unittest.TestCase, data: dict) -> dict:
    """Returns:
        The probe's one result, after asserting the page started from one
        nonced script and one stylesheet under /static/, applied its styles,
        holds its state and logged no CSP violation or page error.
    """
    case.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
    [found] = data["results"]
    case.assertTrue(found["started"], found)
    case.assertEqual(len(found["scripts"]), 1, found)
    case.assertRegex(found["scripts"][0][0], r"^/static/app\.[0-9a-f]{12}\.js$")
    case.assertTrue(found["scripts"][0][1], found)
    case.assertEqual(len(found["sheets"]), 1, found)
    case.assertRegex(found["sheets"][0], r"^/static/app\.[0-9a-f]{12}\.css$")
    case.assertEqual(found["spacing"], "4px")
    case.assertEqual((found["stateKeys"], found["view"]), (True, True), found)
    case.assertEqual(found["violations"], [])
    return found


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStaticBundles(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def test_chromium_runs_the_page_from_its_bundles_under_the_unchanged_csp(self):
        steps = [{"width": 1366, "height": 768, "url": self.base, "probe": LOADED.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-bundles.png")}]
        data = self.drive(steps, None, init=INIT)
        (OUT / "chromium-bundles.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        checked(self, data)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStaticBundlesSso(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        sso.enforce_sso(self)

    def test_chromium_signed_in_fills_the_state_and_view_through_the_api_and_starts(self):
        steps = [{"width": 1366, "height": 768, "url": self.local, "until": ["the tabs of the hub after the sign-in", "document.querySelector('#tabs button')"], "probe": LOADED.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-bundles-sso.png")}]
        data = self.drive(steps, None, init=INIT)
        (OUT / "chromium-bundles-sso.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        checked(self, data)


if __name__ == "__main__":
    unittest.main()
