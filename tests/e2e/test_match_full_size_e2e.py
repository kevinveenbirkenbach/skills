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
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_support import iso

OUT = Path(
    os.environ.get(
        "E2E_OUT", str(Path(tempfile.gettempdir()) / "match-full-size-shots")
    )
)
SIZES = ((1920, 1080), (1366, 768))
PHONE = (390, 844)
NARROW = 480
STORE_KEY = "kvb-orchestrator.match-full"
SLACK = 2
HEAD_MAX = 64
ROWS = 24
DECIDE = 20
SIDE = """
  const stack = () => document.querySelector("#main .match-stack");
  const full = () => (stack() ? stack().dataset.full : null);
  const shiftF = async () => {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "F", shiftKey: true, bubbles: true, cancelable: true}));
    await sleep(60);
  };
  const front = () => (card() ? card().dataset.card : null);
  const toggle = () => (card() ? card().querySelector(".match-full-toggle") : null);
  const rail = (selector) => document.querySelector(`#main .match-stack > ${selector}`);
  const box = (node) => {
    const found = node.getBoundingClientRect();
    return {left: found.left, right: found.right, top: found.top, bottom: found.bottom, width: found.width, height: found.height};
  };
  const shown = (node) => Boolean(node) && node.getClientRects().length > 0 && getComputedStyle(node).visibility !== "hidden";
  const flip = async (want) => {
    toggle().click();
    return until(() => full() === want && toggle() && card(), 4000);
  };
  const lines = (node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    return new Set([...range.getClientRects()].filter((part) => part.width > 0).map((part) => Math.round(part.top))).size;
  };
  const actName = (act) => ["accept", "later", "reject"].find((name) => act.classList.contains(`match-${name}`)) || act.className;
  const layout = () => {
    const head = card().querySelector(".match-head");
    const title = head.querySelector(".match-title");
    const left = rail(".match-deck-strip");
    const right = rail(".match-actions");
    const tokens = left ? all(".match-deck-token", left) : [];
    const current = tokens.find((token) => token.getAttribute("aria-current") === "true");
    const parts = [...head.children].filter(shown).map(box);
    return {
      full: full(), view: [innerWidth, innerHeight], nav: box(document.getElementById("head")).bottom, dock: box(document.getElementById("dock")).top,
      card: box(card()), left: left ? box(left) : null, right: right ? box(right) : null, dots: Boolean(left) && left.classList.contains("match-deck-dots"),
      tokens: tokens.map((token) => token.dataset.card).sort(), current: current ? current.dataset.card : null,
      largest: Boolean(current) && tokens.every((token) => token === current || box(token).width < box(current).width),
      acts: right ? all(".match-act", right).sort((a, b) => box(a).top - box(b).top).map(actName) : [],
      head: {
        height: box(head).height, row: parts.length > 0 && Math.max(...parts.map((part) => part.top)) < Math.min(...parts.map((part) => part.bottom)), lines: lines(title),
        agent: shown(head.querySelector(".match-name")), kind: shown(head.querySelector(".match-kind")), title: shown(title),
        fade: card().style.getPropertyValue("--agent-fade") !== "" && getComputedStyle(head, "::after").backgroundImage.includes("linear-gradient"),
        toggle: toggle() ? name(toggle()) : null,
        name: box(head.querySelector(".match-name")).width, named: head.querySelector(".match-who .agent-link").getAttribute("aria-label"),
        kindName: box(head.querySelector(".match-kind-name")).width, kindIcon: shown(head.querySelector(".match-kind > :first-child")),
        share: box(title).width / box(head).width, tip: title.getAttribute("data-full"), text: text(title),
      },
      wide: document.documentElement.scrollWidth > innerWidth + 1, tall: document.documentElement.scrollHeight > innerHeight + 1,
    };
  };
  const inView = () => {
    const [nav, dock] = [box(document.getElementById("head")).bottom, box(document.getElementById("dock")).top];
    const inside = (node) => {
      const found = box(node);
      return found.top >= nav - 1 && found.bottom <= dock + 1 && found.left >= -1 && found.right <= innerWidth + 1;
    };
    return {left: all(".match-deck-token", rail(".match-deck-strip")).every(inside), right: all(".match-act", rail(".match-actions")).every(inside)};
  };
"""
FULL_ON = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => front() === "@COMMIT@" && toggle(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(400);
  const before = {full: full(), toggle: name(toggle()), tip: toggle().getAttribute("title"), width: box(stack()).width};
  await flip("true");
  await sleep(600);
  return {before, after: layout()};
})()"""
SCROLL = """(async () => {@HELPERS@@CARD@@SIDE@
  const scroller = body();
  const before = {left: box(rail(".match-deck-strip")), right: box(rail(".match-actions"))};
  const room = scroller.scrollHeight - scroller.clientHeight;
  scroller.scrollTop = scroller.scrollHeight;
  scroller.dispatchEvent(new Event("scroll"));
  window.scrollTo(0, 5000);
  await sleep(500);
  return {room, scrolled: scroller.scrollTop, page: [scrollX, scrollY], before, after: {left: box(rail(".match-deck-strip")), right: box(rail(".match-actions"))}, inView: inView()};
})()"""
RELOADED = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => front() === "@COMMIT@" && full() === "true" && toggle(), 8000))) {
    return {error: [full(), front()]};
  }
  await sleep(600);
  return layout();
})()"""
KEYS = """(async () => {@HELPERS@@CARD@@SIDE@
  const steps = {};
  await pressKey("q");
  await until(() => front() === "@COMMAND@" && card(), 3000);
  steps.later = [front(), full()];
  await pressKey("w");
  await until(() => front() === "@COMMIT@" && card(), 3000);
  steps.before = [front(), full()];
  await sleep(400);
  body().scrollTop = 0;
  await pressKey("ArrowDown");
  steps.down = Boolean(await until(() => body().scrollTop > 0, 2000));
  await pressKey("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await sleep(600);
  const bar = rail(".match-actions.match-focus-bar");
  steps.file = [card().dataset.focus, full(), Boolean(bar) && Math.abs(box(bar).left - box(card()).right) <= 2, Boolean(card().querySelector(".match-focus-head .match-full-toggle"))];
  return steps;
})()"""
BACK = """(async () => {@HELPERS@@CARD@@SIDE@
  await pressKey("e");
  await until(() => card() && card().dataset.focus !== "true", 3000);
  await sleep(400);
  return [card().dataset.focus || "", full(), front()];
})()"""
FULL_OFF = """(async () => {@HELPERS@@CARD@@SIDE@
  await flip("false");
  await sleep(600);
  const [strip, acts] = [rail(".match-deck-strip"), rail(".match-actions")];
  return {full: full(), width: box(stack()).width, under: Boolean(strip && acts) && box(strip).top >= box(acts).bottom - 1, toggle: name(toggle()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
STAYS_OFF = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  await until(() => front() === "@COMMIT@" && toggle(), 8000);
  await sleep(400);
  return {full: full(), toggle: name(toggle())};
})()"""
SHIFT_F = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => front() === "@COMMIT@" && toggle(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(400);
  const before = full();
  await shiftF();
  await until(() => full() !== before && toggle(), 4000);
  await sleep(600);
  return {before, stored: localStorage.getItem("@KEY@"), layout: layout(), inView: inView()};
})()"""
RAIL = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => card() && toggle(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(400);
  await shiftF();
  await until(() => full() === "true" && rail(".match-deck-strip"), 4000);
  await sleep(400);
  let decided = 0;
  for (let step = 0; step < @DECIDE@; step += 1) {
    const id = front();
    await pressKey("d");
    if (!(await until(() => front() && front() !== id, 4000))) {
      break;
    }
    decided += 1;
    await sleep(200);
  }
  await sleep(800);
  const railStrip = rail(".match-deck-strip");
  const railNow = railStrip.querySelector('.match-deck-token[aria-current="true"]');
  const railInside = () => box(railNow).top >= box(railStrip).top - 1 && box(railNow).bottom <= box(railStrip).bottom + 1;
  const measured = {full: full(), decided, done: all(".match-deck-done", railStrip).length, overflow: railStrip.scrollHeight - railStrip.clientHeight, scrolled: railStrip.scrollTop, inside: railInside(), page: [scrollX, scrollY]};
  railStrip.scrollTop = 0;
  const without = railInside();
  railStrip.scrollTop = measured.scrolled;
  return {measured, without};
})()"""


def probe(template: str, **values: str) -> str:
    """Args:
        template: one of the probes above.
        values: the card ids its @NAME@ marks stand for.

    Returns:
        The probe with the shared helpers and the card ids filled in.
    """
    found = (
        template.replace("@HELPERS@", base.HELPERS)
        .replace("@CARD@", matched.CARD)
        .replace("@SIDE@", SIDE)
    )
    for key, value in values.items():
        found = found.replace(f"@{key}@", value)
    return found


@unittest.skipUnless(
    shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium"
)
class TestMatchFullSize(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    cards = matched.TestMatchReview.cards
    review = matched.TestMatchReview.review
    payload = matched.TestMatchReview.payload

    def setUp(self):
        super().setUp()
        self.cards()

    def card_ids(self) -> dict[str, str]:
        return {
            "COMMIT": f"review:{self.commit}",
            "COMMAND": "operator:operator/issue",
            "STALE": f"review:{self.stale}",
        }

    def steps(self) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        ids = self.card_ids()
        (big_width, big_height), (small_width, small_height) = SIZES
        big = {"width": big_width, "height": big_height}
        small = {"width": small_width, "height": small_height}
        phone = {"width": PHONE[0], "height": PHONE[1]}
        key = probe(SHIFT_F, **ids, KEY=STORE_KEY)
        return [
            {
                **big,
                "url": f"{self.base}?{big_width}-on#tasks/match",
                "wait": 1500,
                "probe": probe(FULL_ON, **ids),
                "shot": str(OUT / f"chromium-{big_width}-full.png"),
            },
            {
                **big,
                "url": None,
                "wait": 0,
                "probe": probe(SCROLL, **ids),
                "shot": str(OUT / f"chromium-{big_width}-full-scrolled.png"),
            },
            {
                **big,
                "url": f"{self.base}?{big_width}-reload#tasks/match",
                "wait": 1500,
                "probe": probe(RELOADED, **ids),
                "shot": None,
            },
            {
                **small,
                "url": f"{self.base}?{small_width}-on#tasks/match",
                "wait": 1500,
                "probe": probe(RELOADED, **ids),
                "shot": str(OUT / f"chromium-{small_width}-full.png"),
            },
            {
                **small,
                "url": None,
                "wait": 0,
                "probe": probe(SCROLL, **ids),
                "shot": None,
            },
            {
                **small,
                "url": None,
                "wait": 0,
                "probe": probe(KEYS, **ids),
                "shot": str(OUT / f"chromium-{small_width}-full-file-mode.png"),
            },
            {
                **small,
                "url": None,
                "wait": 0,
                "probe": probe(BACK, **ids),
                "shot": None,
            },
            {
                **small,
                "url": None,
                "wait": 0,
                "probe": probe(FULL_OFF, **ids),
                "shot": str(OUT / f"chromium-{small_width}-normal.png"),
            },
            {
                **small,
                "url": f"{self.base}?{small_width}-off#tasks/match",
                "wait": 1500,
                "probe": probe(STAYS_OFF, **ids),
                "shot": None,
            },
            {
                **small,
                "url": None,
                "wait": 0,
                "probe": key,
                "shot": str(OUT / f"chromium-{small_width}-shift-f.png"),
            },
            {**small, "url": None, "wait": 0, "probe": key, "shot": None},
            {
                **phone,
                "url": f"{self.base}?{PHONE[0]}-key#tasks/match",
                "wait": 1500,
                "probe": key,
                "shot": str(OUT / f"chromium-{PHONE[0]}-full.png"),
            },
            {
                **phone,
                "url": None,
                "wait": 0,
                "probe": key,
                "shot": str(OUT / f"chromium-{PHONE[0]}-normal.png"),
            },
        ]

    def check_layout(self, found: dict, width: int, height: int) -> None:
        """Args:
        found: what layout() measured with the mode on.
        width: the viewport width of the step.
        height: its viewport height.
        """
        ids = self.card_ids()
        self.assertNotIn("error", found, found)
        self.assertEqual(
            (found["full"], found["view"]), ("true", [width, height]), found
        )
        card, left, right = found["card"], found["left"], found["right"]
        self.assertTrue(left and right, found)
        self.assertLessEqual(
            abs(card["width"] - (width - left["width"] - right["width"])), SLACK, found
        )
        self.assertLessEqual(abs(card["top"] - found["nav"]), SLACK, found)
        self.assertLessEqual(abs(card["bottom"] - found["dock"]), SLACK, found)
        self.assertLessEqual(abs(left["left"]), SLACK, found)
        self.assertLessEqual(abs(right["right"] - width), SLACK, found)
        self.assertEqual(found["tokens"], sorted(ids.values()), found)
        self.assertEqual(
            (found["current"], found["largest"], found["dots"]),
            (ids["COMMIT"], True, True),
            found,
        )
        self.assertEqual(found["acts"], ["accept", "later", "reject"], found)
        head = found["head"]
        expected = {
            "row": True,
            "lines": 1,
            "kind": True,
            "kindIcon": True,
            "title": True,
            "fade": True,
            "toggle": "Normal size",
            "tip": head["text"],
        }
        self.assertEqual({key: head[key] for key in expected}, expected, head)
        self.assertLessEqual(head["height"], HEAD_MAX, head)
        self.assertIn("Skills", head["named"], head)
        if width <= NARROW:
            self.assertLessEqual(max(head["name"], head["kindName"]), 1, head)
            self.assertGreaterEqual(head["share"], 0.5, head)
        else:
            self.assertTrue(
                head["agent"] and head["name"] > 1 and head["kindName"] > 1, head
            )
        self.assertEqual((found["wide"], found["tall"]), (False, False), found)

    def check_scroll(self, found: dict) -> None:
        """Args:
        found: what SCROLL measured: the card's document scrolled to its end and the page asked to scroll.
        """
        self.assertGreater(found["room"], 100, found)
        self.assertGreater(found["scrolled"], 100, found)
        self.assertEqual(found["page"], [0, 0], found)
        for side in ("left", "right"):
            for edge in ("left", "right", "top", "bottom"):
                self.assertLessEqual(
                    abs(found["before"][side][edge] - found["after"][side][edge]),
                    SLACK,
                    found,
                )
        self.assertEqual(found["inView"], {"left": True, "right": True}, found)

    def check_key(self, on: dict, off: dict, width: int, height: int) -> None:
        """Args:
        on: what SHIFT_F found after Shift+F with the mode off.
        off: what it found after Shift+F again.
        width: the viewport width of the two steps.
        height: their viewport height.
        """
        self.assertNotIn("error", on, on)
        self.assertEqual(
            (on["before"], on["stored"], on["inView"]),
            ("false", "true", {"left": True, "right": True}),
            on,
        )
        self.check_layout(on["layout"], width, height)
        self.assertNotIn("error", off, off)
        self.assertEqual(
            (
                off["before"],
                off["stored"],
                off["layout"]["full"],
                off["layout"]["head"]["toggle"],
                off["layout"]["wide"],
            ),
            ("true", "false", "false", "Full size", False),
            off,
        )

    def test_chromium_full_size_fills_the_room_between_nav_and_bottom_bar_with_both_rails_and_survives_a_reload(
        self,
    ):
        data = self.drive(self.steps(), None)
        (OUT / "chromium-match-full-size.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        ids = self.card_ids()
        (big_width, big_height), (small_width, small_height) = SIZES
        (
            turned,
            scrolled,
            reloaded,
            small,
            small_scrolled,
            keys,
            back,
            off,
            stays,
            key_on,
            key_off,
            phone_on,
            phone_off,
        ) = data["results"]
        self.assertNotIn("error", turned, turned)
        self.assertEqual(
            (turned["before"]["full"], turned["before"]["toggle"]),
            ("false", "Full size"),
            turned,
        )
        self.assertTrue(
            turned["before"]["tip"].startswith("Full size: ")
            and turned["before"]["tip"].endswith(" · Shift+F"),
            turned,
        )
        self.assertLessEqual(turned["before"]["width"], 961, turned)
        self.check_layout(turned["after"], big_width, big_height)
        self.check_scroll(scrolled)
        self.check_layout(reloaded, big_width, big_height)
        self.check_layout(small, small_width, small_height)
        self.check_scroll(small_scrolled)
        self.assertEqual(
            {key: keys[key] for key in ("later", "before", "down")},
            {
                "later": [ids["COMMAND"], "true"],
                "before": [ids["COMMIT"], "true"],
                "down": True,
            },
            keys,
        )
        self.assertEqual(keys["file"], ["true", "true", True, True], keys)
        self.assertEqual(back, ["", "true", ids["COMMIT"]])
        self.assertEqual(
            off,
            {
                "full": "false",
                "width": off["width"],
                "under": True,
                "toggle": "Full size",
                "wide": False,
            },
            off,
        )
        self.assertLessEqual(off["width"], 961, off)
        self.assertEqual(stays, {"full": "false", "toggle": "Full size"})
        self.check_key(key_on, key_off, small_width, small_height)
        self.check_key(phone_on, phone_off, *PHONE)


@unittest.skipUnless(
    shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium"
)
class TestMatchFullRail(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        now = time.time()
        rows = {
            f"operator/row-{index:02d}": {
                "title": f"echo row {index}",
                "workdir": work.name,
                "description": f"row {index}",
                "check": "done",
                "roles": {"Skills": "A", "Operator": "R"},
            }
            for index in range(ROWS)
        }
        claim = {
            "office": "work/s1",
            "session": "s1",
            "runtime": "claude",
            "name": "Skills",
            "since": iso(now - 86400),
            "beat": now,
            "work": "match",
        }
        self.write_council({"work/s1/claim.json": claim, "rasci.json": rows})
        self.base = f"http://{self.host}/"

    def test_chromium_the_left_rail_scrolls_the_current_avatar_into_view_on_a_long_deck(
        self,
    ):
        width, height = SIZES[1]
        OUT.mkdir(parents=True, exist_ok=True)
        step = {
            "width": width,
            "height": height,
            "url": f"{self.base}?{width}-rail#tasks/match",
            "wait": 1500,
            "probe": probe(RAIL, DECIDE=str(DECIDE)),
            "shot": str(OUT / f"chromium-{width}-rail.png"),
        }
        data = self.drive([step], None)
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        measured = found["measured"]
        self.assertEqual(
            {
                key: measured[key]
                for key in ("full", "decided", "done", "inside", "page")
            },
            {
                "full": "true",
                "decided": DECIDE,
                "done": DECIDE,
                "inside": True,
                "page": [0, 0],
            },
            found,
        )
        self.assertGreater(measured["overflow"], 0, found)
        self.assertGreater(measured["scrolled"], 0, found)
        self.assertFalse(found["without"], found)


if __name__ == "__main__":
    unittest.main()
