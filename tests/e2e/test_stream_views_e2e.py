from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

VIEWS = ["All", "For you", "Radio", "Work", "Transcripts", "Audit"]
PROBE = """(async () => {@HELPERS@
  if (!(await screenShown(8000))) {
    return {error: "no screen"};
  }
  const group = () => document.querySelector('.tab-group[data-flyout="stream"]');
  const flyout = () => document.getElementById("flyout-stream");
  const pressed = async () => {
    group().dispatchEvent(new PointerEvent("pointerenter", {pointerType: "mouse"}));
    await until(() => !flyout().hidden, 2000);
    const found = flyoutViews("stream").filter((button) => button.getAttribute("aria-current") === "page").map(name);
    group().dispatchEvent(new PointerEvent("pointerleave", {pointerType: "mouse"}));
    await until(() => flyout().hidden, 2000);
    return found;
  };
  const current = () => all("#tabs > .tab-group > .tab-button[aria-current=page]").map(name);
  await until(() => flyoutViews("stream").length, 8000);
  const opened = {hash: location.hash, views: flyoutViews("stream").map(name), pressed: await pressed()};
  const nav = {buttons: all("#tabs > .tab-group > .tab-button").map(name), audit: Boolean(document.getElementById("tab-audit")), current: current()};
  await pickView("stream", "audit");
  const rows = await until(() => (all("#main .audit-list .audit-row").length ? all("#main .audit-list .audit-row") : null), 10000);
  const audit = {hash: location.hash, rows: (rows || []).length, pressed: await pressed(), views: flyoutViews("stream").map(name), current: current()};
  await pickView("stream", "all");
  await until(() => location.hash === "#stream" && document.querySelector('#main [data-panel="stream"]'), 6000);
  return {opened, nav, audit, back: {hash: location.hash, pressed: await pressed()}, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStreamViews(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        options = [{"label": "Merge now", "description": ""}, {"label": "Wait", "description": ""}]
        scores = {"Merge now": {"fix": {"value": 90, "reason": "tests"}}}
        result = self.tool("decision_request", {"question": "First?", "options": options, "agent": "Skills session", "recommended": "Merge now", "scores": scores})
        self.assertFalse(result["isError"], result)

    def test_chromium_stream_opens_on_all_audit_is_a_view_with_rows_and_the_navigation_has_no_audit_button(self):
        steps = [
            {"width": width, "height": height, "url": f"http://localhost:{self.port}/?views{width}#stream", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": self.shot(f"chromium-{width}-stream-views")}
            for width, height in ((1366, 768), (390, 844))
        ]
        data = self.drive(steps, None)
        (base.OUT / "chromium-stream-views.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for found in data["results"]:
            with self.subTest(found=str(found)[:120]):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["opened"], {"hash": "#stream", "views": VIEWS, "pressed": ["All"]})
                self.assertNotIn("Audit", found["nav"]["buttons"])
                self.assertFalse(found["nav"]["audit"])
                self.assertEqual(found["nav"]["current"], ["Stream"])
                self.assertEqual((found["audit"]["hash"], found["audit"]["views"], found["audit"]["pressed"], found["audit"]["current"]), ("#stream/audit", VIEWS, ["Audit"], ["Stream"]))
                self.assertGreater(found["audit"]["rows"], 0, found)
                self.assertEqual(found["back"], {"hash": "#stream", "pressed": ["All"]})
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
