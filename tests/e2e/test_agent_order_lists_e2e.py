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
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "agent-order-shots")))
LISTS = """(async () => {@HELPERS@@HOME@
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "agents/order", w: 6, h: 4}, {kind: "panel", id: "agents/hierarchy", w: 12, h: 6}]);
  await go("agents/hierarchy");
  const unit = await until(() => document.querySelector('#main .org-unit[data-node="dimension:identity"]'), 8000);
  if (!unit) {
    return {error: text(document.getElementById("main"))};
  }
  const offices = all(".org-positions .org-box", unit).map((node) => node.dataset.office);
  const hint = (node) => node.getAttribute("data-tip") || node.getAttribute("title") || node.getAttribute("data-full-title");
  const tips = all(".org-positions .org-holder", unit).map(hint);
  await go("home");
  const widget = await until(() => document.querySelector('#main .home-tile[data-pin="panel:agents/order"] .home-order'), 8000);
  if (!widget) {
    return {error: text(document.getElementById("main"))};
  }
  const pinned = await until(() => document.querySelector('#main .home-tile[data-pin="panel:agents/hierarchy"] .org-unit[data-node="dimension:identity"]'), 8000);
  return {
    offices, tips,
    widget: all("li", widget).map((item) => item.dataset.name),
    widgetTips: all("li .agent-link", widget).map((link) => link.getAttribute("data-tip")),
    widgetTitles: all("li .agent-link", widget).filter((link) => link.hasAttribute("title")).length,
    digits: /[0-9]/.test(text(widget)),
    pinned: pinned ? all(".org-positions .org-box", pinned).map((node) => node.dataset.office) : null,
  };
})()""".replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentOrderListsE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()

        def held(office: str, session: str, name: str) -> dict:
            return {"office": office, "session": session, "runtime": "claude", "name": name, "since": iso(now - 7200), "beat": now - 30, "work": "line"}

        self.write_council({
            "chair/claim.json": held("chair", "s1", "Chair"),
            "identity/ldap/claim.json": held("identity/ldap", "s2", "Alpha"),
            "identity/oidc/claim.json": held("identity/oidc", "s3", "Beta"),
            "rasci.json": {
                "work/a1": {"title": "A one", "status": "running", "worker": "Alpha", "prio": 1},
                "work/a2": {"title": "A two", "status": "running", "worker": "Alpha (session 1234abcd)", "prio": 2},
                "work/a3": {"title": "A three", "status": "queued", "worker": "Alpha session", "prio": 3},
                "work/b1": {"title": "B one", "status": "queued", "worker": "Beta", "prio": 9},
                "work/h1": {"title": "Helper", "status": "running", "worker": "subagent general-purpose (opus) x2"},
            },
        })
        self.base = f"http://{self.host}/"

    def run_lists(self, name: str) -> dict:
        data = self.drive([{"width": 1366, "height": 900, "url": f"{self.base}?{name}#stream", "wait": 1200, "probe": LISTS, "shot": str(OUT / f"chromium-{name}.png")}], None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_hierarchy_and_home_widget_follow_the_stored_order_with_the_rank_only_in_tooltips(self):
        self.write_council({"agent-order.json": {"agents": ["Beta", "Alpha"], "set": "2026-12-07T21:00:00+00:00"}})
        found = self.run_lists("stored")
        self.assertEqual(found["offices"], ["identity/oidc", "identity/ldap"])
        self.assertEqual(found["pinned"], ["identity/oidc", "identity/ldap"])
        self.assertEqual(found["tips"], ["Open Beta · Priority 1 of 4", "Open Alpha · Priority 2 of 4"])
        self.assertEqual(found["widget"], ["Beta", "Alpha", "Chair", "Unassigned"])
        self.assertEqual(found["widgetTips"][:2], ["Open Beta · Priority 1 of 4", "Open Alpha · Priority 2 of 4"])
        self.assertEqual((found["widgetTitles"], found["digits"]), (0, False))

    def test_without_a_stored_order_the_lower_pin_leads(self):
        found = self.run_lists("unstored")
        self.assertEqual(found["offices"], ["identity/ldap", "identity/oidc"])
        self.assertEqual(found["widget"], ["Alpha", "Beta", "Chair", "Unassigned"])


if __name__ == "__main__":
    unittest.main()
