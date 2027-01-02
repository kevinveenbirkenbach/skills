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
import test_radio_receipts_e2e as rr
from kvb_orchestrator.presence import SNAPSHOT

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-175-agent-card-shots")))
OPEN = """
  await screenShown(8000);
  location.hash = "#stream";
  await streamShowsAll();
  const link = await until(() => [...document.querySelectorAll("#main .entry button.agent-link")].find((node) => node.getClientRects().length), 10000);
  if (!link) {
    return {error: "no agent link"};
  }
  link.click();
  const box = await until(() => document.getElementById("popup").open && document.querySelector("#popup .agent-body"), 4000);
  if (!box) {
    return {error: "no agent card"};
  }
  const popup = box.closest(".popup-box");
  const agent = popup.querySelector(".agent-outputs").dataset.agent;
  const switches = [...popup.querySelectorAll(".agent-outputs [data-switch]")].map((node) => node.dataset.switch);
  const switchOf = (what) => popup.querySelector(`.agent-outputs [data-switch="${what}"]`);
  const pressedOf = () => switches.map((what) => (switchOf(what) ? switchOf(what).getAttribute("aria-pressed") : null));
"""
RELOADED = """(async () => {@HELPERS@@OPEN@
  return {agent, switches, pressed: pressedOf()};
})()"""
PROBE = """(async () => {@HELPERS@@OPEN@
  const classesOf = (selector) => [...popup.querySelectorAll(selector)].map((node) => node.className);
  const chips = {band: classesOf(".agent-band > *"), name: classesOf(".agent-name-row > *")};
  const before = pressedOf();
  for (const [index, what] of switches.entries()) {
    switchOf(what).click();
    await until(() => pressedOf()[index] !== before[index], 6000);
  }
  const flipped = pressedOf();
  const tabs = [...box.querySelectorAll(".agent-tab")].map((node) => [node.dataset.tab, node.getAttribute("aria-selected")]);
  const gapOf = (selector) => {
    const scrollbar = box.getBoundingClientRect().left + box.clientLeft + box.clientWidth;
    const rights = [...box.querySelectorAll(selector)].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect().right);
    return rights.length ? Math.round(scrollbar - Math.max(...rights)) : null;
  };
  const taskGap = gapOf('.agent-pane[data-pane="tasks"] > *');
  box.querySelector('.agent-tab[data-tab="history"]').click();
  await rest();
  const panes = Object.fromEntries([...box.querySelectorAll(".agent-pane")].map((node) => [node.dataset.pane, !node.hidden]));
  const gutter = getComputedStyle(box).scrollbarGutter;
  const gap = gapOf(".agent-pane:not([hidden]) .bubble");
  const toggle = popup.querySelector(".agent-foot > .to-one");
  const field = popup.querySelector(".popup-form textarea");
  const look = getComputedStyle(toggle);
  const inset = Math.round(toggle.getBoundingClientRect().left - field.getBoundingClientRect().left);
  const boxless = look.borderTopWidth === "0px" && look.backgroundColor === "rgba(0, 0, 0, 0)";
  const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  const scrolls = box.scrollHeight > box.clientHeight;
  const frame = popup.getBoundingClientRect();
  const inside = (node) => { const rect = node.getBoundingClientRect(); return rect.top >= frame.top - 1 && rect.bottom <= frame.bottom + 1; };
  box.scrollTop = 0;
  await rest();
  const fixed = [popup.querySelector(".popup-head"), popup.querySelector(".popup-form")].every(inside);
  const stored = localStorage.getItem("kvb-orchestrator.agent-tab");
  return {agent, chips, switches, before, flipped, tabs, panes, gutter, taskGap, gap, inset, boxless, atBottom, scrolls, fixed, stored, popupScroll: popup.scrollTop,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentCard(base.OrchestratorE2ECase):
    mark = rr.TestRadioReceipts.mark
    sight = rr.TestRadioReceipts.sight

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        payload = {"written": time.time(), "sessions": {"s1": {"name": "Skills session", "running": True}, "s2": {"name": "Stage", "running": True}}}
        written = self.state / f".{SNAPSHOT}.e2e"
        written.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(written, self.state / SNAPSHOT)
        self.mark("s2", time.time())
        self.sight()
        now = time.time()
        rows = [{"ts": now - 600 + number, "from": "Stage", "to": ["Skills"], "text": f"stage line {number} about the keys", "class": "post", "v": 2} for number in range(40)]
        with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl(rows))

    def test_the_head_stays_while_tasks_and_history_switch_in_one_scrolling_body(self):
        for width, height in ((1920, 1080), (1366, 900), (390, 844)):
            with self.subTest(width=width):
                steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-{name}#stream",
                          "probe": script.replace("@OPEN@", OPEN).replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-agent-{name}.png")}
                         for name, script in (("card", PROBE), ("reloaded", RELOADED))]
                found, reloaded = self.drive(steps, self.authenticator())["results"]
                self.assertNotIn("error", found, found)
                self.assertNotIn("error", reloaded, reloaded)
                self.assertEqual(found["chips"], {"band": ["agent-settings agent-outputs", "btn small ghost icon-only"], "name": ["panel-title", "menu agent-night"]}, found)
                self.assertEqual(found["switches"], ["sound", "aloud", "bubbles"], found)
                self.assertEqual([now == was for now, was in zip(found["flipped"], found["before"], strict=True)], [False] * 3, found)
                self.assertEqual((reloaded["agent"], reloaded["switches"], reloaded["pressed"]), (found["agent"], found["switches"], found["flipped"]), reloaded)
                self.assertEqual(found["gutter"], "stable", found)
                self.assertGreaterEqual(found["taskGap"], 8, found)
                self.assertGreaterEqual(found["gap"], 8, found)
                self.assertLessEqual(abs(found["inset"]), 3, found)
                self.assertTrue(found["boxless"], found)
                self.assertEqual([tab for tab, _ in found["tabs"]], ["tasks", "history", "settings"], found)
                self.assertEqual(found["panes"], {"tasks": False, "history": True, "settings": False}, found)
                self.assertTrue(found["scrolls"], found)
                self.assertTrue(found["atBottom"], found)
                self.assertTrue(found["fixed"], found)
                self.assertEqual(found["stored"], '"history"', found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
