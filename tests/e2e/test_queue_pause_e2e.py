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

import _probe_files as probe_files
import hub_e2e_kit as base
import queue_kit
import test_harbour_steer_e2e as steer
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from hub_support import REPO_ROOT
from queue_fake import LEARNED
from test_hub_queue_controls import QUEUE

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-322-shots")))
OPEN = """
  const tab = () => document.querySelector("#main .queue-tab");
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  await screenShown(8000);
  await queuePage();
  await rest();
  const button = await until(() => tab() && tab().querySelector("[data-pause]"), 8000);
  if (!button) {
    return {error: text(document.getElementById("main"))};
  }
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
"""
MENU = """(async () => {@HELPERS@@OPEN@
  tab().querySelector("[data-pause-menu]").click();
  const menu = await until(() => tab().querySelector(".queue-pause-menu"), 4000);
  if (!menu) {
    return {error: "no pause menu"};
  }
  return {
    pause: button.dataset.pause, label: button.getAttribute("aria-label"), glyphOnly: !text(button).trim(),
    who: all("[data-pause-who]", menu).filter((node) => node.checked).map((node) => node.dataset.pauseWho),
    switches: all("[data-pause-switch]", menu).map((node) => [node.dataset.pauseSwitch, node.checked]),
    hours: menu.querySelector("[data-pause-hours]").value,
    belowDivider: Boolean(menu.querySelector("hr ~ [data-pause-for]")) && Boolean(menu.querySelector("hr ~ label [data-pause-hours]")),
    outside: all("[data-pause-for], [data-pause-hours]", tab()).filter((node) => !node.closest(".queue-pause-menu")).length,
    mark: Boolean(tab().querySelector(".queue-paused")),
    wide: wide(),
  };
})()"""
SIGN = """(async () => {@HELPERS@@OPEN@
  button.click();
  await until(() => signs.length, 8000);
  await rest();
  return {signs};
})()"""
SWITCH = """(async () => {@HELPERS@@OPEN@
  tab().querySelector("[data-pause-menu]").click();
  const light = await until(() => tab().querySelector('[data-pause-switch="light"]'), 4000);
  light.click();
  const apply = await until(() => tab().querySelector("[data-pause-apply]"), 4000);
  apply.click();
  await until(() => signs.length, 8000);
  await rest();
  return {signs};
})()"""
PAUSED = """(async () => {@HELPERS@@OPEN@@HOME@
  const head = await until(() => tab().querySelector(".queue-head-strip .queue-paused"), 8000);
  const row = head ? {text: text(head), label: head.getAttribute("aria-label"), resume: tab().querySelector("[data-pause]").dataset.pause} : null;
  (await until(() => tab().querySelector('button[data-mode="clock"]'), 4000)).click();
  const clockMark = await until(() => tab().querySelector(".queue-clock-centre .queue-paused"), 8000);
  const clock = clockMark ? text(clockMark) : null;
  (await until(() => tab().querySelector('button[data-mode="row"]'), 4000)).click();
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "stream/queue", w: 12, h: 3}]);
  await go("home");
  const homeMark = await until(() => document.querySelector('#main .home-tile[data-pin="panel:stream/queue"] .queue-paused'), 8000);
  return {row, clock, home: homeMark ? text(homeMark) : null};
})()"""


def probe(source: str) -> str:
    return source.replace("@OPEN@", OPEN).replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueuePause(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.now = time.time()
        self.script = queue_kit.install(self, self.now)
        self.page_url = f"http://localhost:{self.port}/"

    def learn(self, **extra: object) -> None:
        (self.script.parent / "learned.json").write_text(json.dumps({**LEARNED, **extra}), encoding="utf-8")
        self.httpd.hub.queue_order.stale()

    def step(self, name: str, source: str, width: int = 1366, height: int = 768) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{name}-{width}#rules", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-queue-pause-{name}.png")}

    def test_the_pause_button_is_one_glyph_and_its_menu_holds_the_defaults_and_pause_for_below_a_divider_at_every_width(self):
        steps = [self.step("menu", MENU, width, height) for width, height in base.WIDTHS]
        for (width, _), found in zip(base.WIDTHS, self.drive(steps, None)["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["pause"], found["label"], found["glyphOnly"]), ("pause", "Pause", True))
                self.assertEqual(found["who"], ["1"])
                self.assertEqual(found["switches"], [["start_now", False], ["light", False], ["card_rows", False]])
                self.assertEqual((found["hours"], found["belowDivider"], found["outside"]), ("", True, 0))
                self.assertFalse(found["mark"])
                self.assertFalse(found["wide"])

    def test_one_click_signs_a_pause_without_an_end_once(self):
        found = self.drive([self.step("sign", SIGN)], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["signs"], [[{"kind": "queue", "argv": ["pause"]}]])
        self.assertEqual([job["argv"] for job in queue_kit.queue_jobs(self)], [["pause"]])

    def test_a_switch_change_in_the_menu_signs_once(self):
        found = self.drive([self.step("switch", SWITCH)], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["signs"], [[{"kind": "queue", "argv": ["config", "set", "pause.light", "1"]}]])

    def test_a_paused_queue_shows_the_mark_in_row_clock_and_home_and_resume_in_place_of_pause(self):
        self.learn(paused={"since": self.now - 600, "by": "Operator", "until": self.now + 3600})
        found = self.drive([self.step("paused", PAUSED)], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertRegex(found["row"]["text"], r"^⏸ 1[01] min · until \d\d:\d\d$")
        self.assertIn("Paused by Operator since", found["row"]["label"])
        self.assertEqual(found["row"]["resume"], "resume")
        self.assertEqual((found["clock"], found["home"]), (found["row"]["text"], found["row"]["text"]))


class TestQueuePauseApplied(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    step = TestQueuePause.step
    run_queue = steer.TestHarbourQueueTwins.run_queue

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.page_url = f"http://localhost:{self.port}/"
        self.home = self.outside / "home"
        config = self.home / ".claude" / "agents-council" / "config.json"
        config.parent.mkdir(parents=True)
        shutil.copyfile(REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json", config)
        self.write_council({"queue.json": {"seq": 0, "entries": []}})
        order = self.httpd.hub.queue_order
        order.script, order.home = QUEUE, self.home

    def test_a_mode_and_a_switch_changed_in_the_menu_show_on_reload_once_the_runner_applied_them(self):
        before = self.drive([self.step("fresh", MENU)], None)["results"][0]
        self.assertEqual((before.get("who"), dict(before.get("switches", []))), (["1"], {"start_now": False, "light": False, "card_rows": False}), before)
        source = probe_files.source("queue_pause_mode")
        applied = f"(async () => {{{base.HELPERS}return ({source})({json.dumps({'who': 2, 'turned': 'light'})}, {{queuePage, rest, screenShown, until}});}})()"
        found = self.drive([self.step("mode", applied)], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["signs"], [[{"kind": "queue", "argv": ["config", "set", "pause.who", "2"]}, {"kind": "queue", "argv": ["config", "set", "pause.light", "1"]}]])
        self.run_queue()
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed()], ["done"] * 2)
        self.httpd.hub.queue_order.stale()
        after = self.drive([self.step("reload", MENU)], None)["results"][0]
        self.assertEqual((after.get("who"), dict(after.get("switches", []))), (["2"], {"start_now": False, "light": True, "card_rows": False}), after)


if __name__ == "__main__":
    unittest.main()
