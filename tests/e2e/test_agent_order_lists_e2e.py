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
UNSAVED = HERE / "probes" / "home_order_unsaved.js"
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


WIDGET = """
  const widget = () => document.querySelector('#main .home-tile[data-pin="panel:agents/order"] .home-order');
  const names = (root) => (root ? all("ol.order-list > li", root).map((item) => item.dataset.name) : []);
  const rows = () => all("ol.order-list > li[draggable]", widget());
  const drag = (from, onto) => {
    const data = new DataTransfer();
    from.dispatchEvent(new DragEvent("dragstart", {bubbles: true, dataTransfer: data}));
    onto.dispatchEvent(new DragEvent("dragover", {bubbles: true, cancelable: true, dataTransfer: data}));
    onto.dispatchEvent(new DragEvent("drop", {bubbles: true, cancelable: true, dataTransfer: data}));
    from.dispatchEvent(new DragEvent("dragend", {bubbles: true, dataTransfer: data}));
  };
  const home = async () => {
    await ViewStore.update("home.pins", () => [{kind: "panel", id: "agents/order", w: 6, h: 4}]);
    await go("home");
    return until(() => widget() && rows().length > 1, 8000);
  };
"""
HOME_DRAG = """(async () => {@HELPERS@@HOME@@WIDGET@
  if (!(await home())) {
    return {error: "no widget rows"};
  }
  const before = names(widget());
  drag(rows()[0], rows()[1]);
  const save = Boolean(await until(() => widget().querySelector('[data-focus="order:save"]'), 4000));
  const moved = names(widget());
  const dashed = all("ol.order-list > li[data-moved]", widget()).map((item) => item.dataset.name);
  const reset = Boolean(widget().querySelector('[data-focus="order:reset"]'));
  rows()[1].querySelector('[data-focus^="name:"]').focus();
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowUp", altKey: true, bubbles: true, cancelable: true}));
  await rest();
  const keyed = names(widget());
  const keyedSave = Boolean(widget().querySelector('[data-focus="order:save"]'));
  drag(rows()[0], rows()[1]);
  (await until(() => widget().querySelector('[data-focus="order:save"]'), 4000)).click();
  const signed = async () => (await (await fetch("/api/state", {cache: "no-store"})).json()).agent_order;
  const saved = await e2eWaits.until(async () => {
    const order = await signed();
    return JSON.stringify(order.slice(0, 2)) === JSON.stringify(moved.slice(0, 2)) ? order : null;
  }, @PATIENCE@);
  await rest();
  await go("agents/hierarchy");
  await until(() => all("#agent-order .order-list > li").length > 1, 8000);
  const page = names(document.querySelector("#agent-order"));
  await home();
  drag(rows()[0], rows()[1]);
  await until(() => widget().querySelector('[data-focus="order:save"]'), 4000);
  return {before, save, moved, dashed, reset, keyed, keyedSave, saved, page, unsaved: names(widget())};
})()"""
HOME_RELOAD = """(async () => {@HELPERS@@HOME@@WIDGET@
  if (!(await home())) {
    return {error: "no widget rows"};
  }
  return {widget: names(widget()), save: Boolean(widget().querySelector('[data-focus="order:save"]'))};
})()"""


PATIENCE = 20000


def widget_probe(source: str, patience: int) -> str:
    """Args:
        patience: milliseconds the page is asked for the saved order.
    """
    return source.replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME).replace("@WIDGET@", WIDGET).replace("@PATIENCE@", str(patience))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentOrderListsE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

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
        self.base = f"http://localhost:{self.port}/"

    def run_lists(self, name: str) -> dict:
        data = self.drive([{"width": 1366, "height": 900, "url": f"{self.base}?{name}#stream", "probe": LISTS, "shot": str(OUT / f"chromium-{name}.png")}], None)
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
        self.assertEqual(found["widgetTips"][:2], ["Open Beta · rank 1 of 4 · drag or Alt+↑/↓ to move", "Open Alpha · rank 2 of 4 · drag or Alt+↑/↓ to move"])
        self.assertEqual((found["widgetTitles"], found["digits"]), (0, False))

    def dragged(self, name: str, patience: int) -> list[dict]:
        self.write_council({"agent-order.json": {"agents": ["Beta", "Alpha"], "set": "2026-12-07T21:00:00+00:00"}})
        steps = [{"width": 1366, "height": 900, "url": f"{self.base}?{name}#stream", "probe": widget_probe(HOME_DRAG, patience), "shot": str(OUT / f"chromium-home-{name}.png")},
                 {"width": 1366, "height": 900, "url": f"{self.base}?{name}-reload#stream", "probe": widget_probe(HOME_RELOAD, PATIENCE), "shot": str(OUT / f"chromium-home-{name}-reload.png")}]
        data = self.drive(steps, self.authenticator())
        (OUT / f"chromium-home-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return data["results"]

    def test_an_order_saved_two_seconds_late_is_waited_for(self):
        base.land_orders_late(self, 2)
        found = self.dragged("late", PATIENCE)[0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["saved"] or [])[:2], found["moved"][:2], found)

    def test_an_order_that_never_lands_is_reported_as_not_saved(self):
        found = self.dragged("never", 3000)[0]
        self.assertNotIn("error", found, found)
        self.assertIsNone(found["saved"], found)

    def test_a_drag_in_the_home_widget_saves_with_one_signature_and_the_agent_priority_page_shows_that_order(self):
        base.land_orders(self)
        found, reloaded = self.dragged("drag", PATIENCE)
        self.assertNotIn("error", found, found)
        before = found["before"]
        self.assertEqual(found["moved"], [before[1], before[0], *before[2:]], found)
        self.assertEqual((sorted(found["dashed"]), found["save"], found["reset"]), (sorted(before[:2]), True, True), found)
        self.assertEqual((found["keyed"], found["keyedSave"]), (before, False), found)
        self.assertEqual(found["saved"][:2], found["moved"][:2], found)
        self.assertEqual(found["page"], found["moved"], found)
        self.assertNotEqual(found["unsaved"], found["moved"], found)
        self.assertEqual((reloaded["widget"], reloaded["save"]), (found["moved"], False), reloaded)

    def test_an_order_not_saved_yet_shows_dashed_rows_in_the_home_widget(self):
        stored = {"agents": ["Beta", "Alpha"], "set": "2026-12-07T21:00:00+00:00"}
        self.write_council({"agent-order.json": stored})
        flow = f"(async () => {{{base.HELPERS}return ({UNSAVED.read_text(encoding='utf-8')})({{all, until}});}})()"
        step = {
            "width": 1366,
            "height": 900,
            "url": f"{self.base}?unsaved#stream",
            "probe": flow,
            "shot": str(OUT / "chromium-home-unsaved.png"),
        }
        (found,) = self.drive([step], None)["results"]
        self.assertNotIn("error", found, found)
        still = [[False, "solid"]] * len(found["saved"])
        self.assertEqual(found["saved"], still, found)
        self.assertEqual(found["unsaved"], [[True, "dashed"]] * 2 + still[2:], found)

    def test_without_a_stored_order_the_lower_pin_leads(self):
        found = self.run_lists("unstored")
        self.assertEqual(found["offices"], ["identity/ldap", "identity/oidc"])
        self.assertEqual(found["widget"], ["Alpha", "Beta", "Chair", "Unassigned"])


if __name__ == "__main__":
    unittest.main()
