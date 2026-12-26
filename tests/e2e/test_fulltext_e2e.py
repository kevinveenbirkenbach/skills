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
from hub_support import ASK

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-158-fulltext-shots")))
WIDTHS = ((1920, 1080), (390, 844))
QUESTION = "Which of the two release plans should the hub follow? " + "Plan detail " * 95 + "and that is the end."
CWD = "/home/op/Repositories/github.com/example-organisation/a-repository-with-a-rather-long-name/worktrees/feature/tooltip"
LONG_CWD = CWD + "/nested-directory-name" * 60
PROBE = """(async () => {@HELPERS@
  const target = await until(() => document.querySelector(@SELECTOR@), 15000);
  if (!target) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  target.scrollIntoView({block: "center"});
  let copied = "";
  navigator.clipboard.writeText = async (value) => {
    copied = value;
  };
  const tip = () => document.getElementById("fulltext");
  const shown = () => tip() && !tip().hidden;
  target.dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse"}));
  const early = shown();
  if (!(await until(shown, 2000))) {
    return {error: "no tooltip after hover"};
  }
  const body = tip().querySelector(".fulltext-body");
  const box = tip().getBoundingClientRect();
  const events = getComputedStyle(tip()).pointerEvents;
  const buttons = tip().querySelectorAll("button").length;
  getSelection().removeAllRanges();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "c", ctrlKey: true, bubbles: true, cancelable: true}));
  await sleep(100);
  const icon = text(tip().querySelector(".fulltext-copy"));
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await sleep(100);
  const look = getComputedStyle(body);
  return {early, full: body.textContent, copied, icon, events, buttons, closed: !shown(), mono: look.fontFamily.toLowerCase().includes("mono"),
    inside: box.left >= 0 && box.top >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1, width: box.width / innerWidth, title: target.getAttribute("title")};
})()"""
HEADLINE = """(async () => {@HELPERS@
  const target = await until(() => document.querySelector(@SELECTOR@), 15000);
  if (!target) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  target.scrollIntoView({block: "center"});
  const rect = target.getBoundingClientRect();
  const look = getComputedStyle(target);
  return {full: target.textContent, wide: target.scrollWidth > target.clientWidth + 1, tall: target.scrollHeight > target.clientHeight + 1, lines: Math.round(rect.height / parseFloat(look.lineHeight === "normal" ? look.fontSize : look.lineHeight)),
    inside: rect.left >= 0 && rect.right <= innerWidth + 1, ellipsis: look.textOverflow, clamp: look.webkitLineClamp};
})()"""
TALL = (390, 360)
TOUCH = """(async () => {@HELPERS@
  const target = await until(() => document.querySelector(@SELECTOR@), 15000);
  if (!target) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const scrolled = {at: Date.now(), mark: () => {
    scrolled.at = Date.now();
  }};
  window.addEventListener("scroll", scrolled.mark, {capture: true, passive: true});
  target.scrollIntoView({block: "center"});
  let copied = "";
  navigator.clipboard.writeText = async (value) => {
    copied = value;
  };
  const tip = () => document.getElementById("fulltext");
  const shown = () => tip() && !tip().hidden;
  const touch = (node, kind, extra) => node.dispatchEvent(new PointerEvent(kind, {bubbles: true, pointerType: "touch", ...extra}));
  const middle = () => {
    const box = tip().getBoundingClientRect();
    return {hit: document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2), inside: box.left >= 0 && box.top >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1};
  };
  await until(() => Date.now() - scrolled.at > 250, 3000);
  window.removeEventListener("scroll", scrolled.mark, {capture: true});
  target.dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse"}));
  if (!(await until(shown, 2000))) {
    const edge = target.getBoundingClientRect();
    return {error: "no tooltip after hover", tip: tip() ? [tip().hidden, tip().className] : null, target: [edge.top, edge.bottom, target.scrollHeight, target.clientHeight], height: innerHeight};
  }
  const hover ={events: getComputedStyle(tip()).pointerEvents, through: !tip().contains(middle().hit), tappable: tip().classList.contains("fulltext-touch")};
  const body = tip().querySelector(".fulltext-body");
  const key = tip().querySelector(".fulltext-key");
  const keyBox = key ? key.getBoundingClientRect() : {width: -1, height: -1};
  const described = document.getElementById(target.getAttribute("aria-describedby") || "");
  const spoken = described ? [...described.children].filter((kid) => kid.getAttribute("aria-hidden") !== "true").map((kid) => kid.textContent).join(" ") : "";
  const look = getComputedStyle(body);
  const tall = {cut: tip().classList.contains("fulltext-cut"), clipped: body.scrollHeight > body.clientHeight + 1, inside: middle().inside,
    ellipsis: getComputedStyle(tip(), "::after").content, mask: look.maskImage || look.webkitMaskImage || ""};
  const reader = {spoken: spoken.endsWith(" Ctrl+C copies"), full: spoken.startsWith(body.textContent), size: [keyBox.width, keyBox.height], clip: key ? getComputedStyle(key).clipPath : null,
    visible: text(body).includes("Ctrl+C")};
  getSelection().removeAllRanges();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "c", ctrlKey: true, bubbles: true, cancelable: true}));
  await sleep(100);
  tall.copied = copied;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await sleep(100);
  copied = "";
  touch(target, "pointerdown");
  if (!(await until(shown, 2000))) {
    return {error: "no tooltip after a long press"};
  }
  touch(target, "pointerup");
  touch(target, "pointerout", {relatedTarget: null});
  await sleep(400);
  const spot = middle();
  const press = {stays: shown(), tappable: tip().classList.contains("fulltext-touch"), events: getComputedStyle(tip()).pointerEvents, hit: tip().contains(spot.hit)};
  const tapped = press.hit ? spot.hit : body;
  touch(tapped, "pointerdown");
  touch(tapped, "pointerup");
  tapped.click();
  await sleep(100);
  Object.assign(press, {copied, icon: text(tip().querySelector(".fulltext-copy")), open: shown()});
  touch(document.body, "pointerdown");
  press.away = !shown();
  return {hover, tall, reader, press};
})()"""


class FullTextCase(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    selector = ""
    name = ""

    def walk(self, probe: str) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        found = []
        for width, height in WIDTHS:
            steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500,
                      "probe": probe.replace("@HELPERS@", base.HELPERS).replace("@SELECTOR@", json.dumps(f"#main .match-card.front {self.selector}")),
                      "shot": str(OUT / f"chromium-{width}-{self.name}.png")}]
            data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
            (OUT / f"chromium-{width}-{self.name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
            found.append(data["results"][0])
        return found

    def check(self, result: dict, full: str, mono: bool) -> None:
        self.assertNotIn("error", result, result)
        self.assertFalse(result["early"], result)
        self.assertEqual(result["full"], full)
        self.assertEqual((result["copied"], result["icon"], result["buttons"], result["events"]), (full, "✓", 0, "none"), result)
        self.assertEqual((result["closed"], result["inside"], result["mono"]), (True, True, mono), result)
        self.assertLessEqual(result["width"], 0.61, result)


class HeadlineCase(FullTextCase):
    selector = ".match-title"

    def setUp(self):
        super().setUp()
        self.claim("s4", "Stage session")
        status, _, body = self.post_json("/api/decisions", {"question": QUESTION, "options": [{"label": "Plan A", "description": "a"}, {"label": "Plan B", "description": "b"}], "session": "s4", "timeout": 3600, "multi": False}, self.local())
        self.assertEqual(status, 201, body)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHeadlineTooltip(HeadlineCase):
    name = "headline"

    def test_chromium_shows_all_1200_characters_of_a_decision_headline_at_1920_and_390(self):
        self.assertGreaterEqual(len(QUESTION), 1200)
        for result in self.walk(HEADLINE):
            self.assertNotIn("error", result, result)
            self.assertEqual(result["full"], QUESTION)
            self.assertEqual((result["wide"], result["tall"], result["inside"], result["ellipsis"], result["clamp"]), (False, False, True, "clip", "none"), result)
            self.assertGreater(result["lines"], 3, result)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTouchTallAndSpokenTooltip(FullTextCase):
    name = "touch"
    selector = '.match-where[data-place="worktree"]'

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.create_ask({**ASK, "cwd": LONG_CWD, "timeout": 3600})

    def tour(self) -> dict:
        """Returns:
            What TOUCH found hovering, long-pressing and tapping the headline in a window shorter than its tooltip.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        width, height = TALL
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#tasks/match", "wait": 1500,
                  "probe": TOUCH.replace("@HELPERS@", base.HELPERS).replace("@SELECTOR@", json.dumps(f"#main .match-card.front {self.selector}")),
                  "shot": str(OUT / f"chromium-{width}x{height}-{self.name}.png")}]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / f"chromium-{width}x{height}-{self.name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        result = data["results"][0]
        self.assertNotIn("error", result, result)
        return result

    def test_chromium_a_long_press_opens_a_tappable_tooltip_a_tap_copies_and_a_hovered_one_stays_click_through(self):
        result = self.tour()
        self.assertEqual(result["hover"], {"events": "none", "through": True, "tappable": False})
        self.assertEqual(result["press"], {"stays": True, "tappable": True, "events": "auto", "hit": True, "copied": LONG_CWD, "icon": "✓", "open": True, "away": True})

    def test_chromium_clamps_a_text_taller_than_the_window_with_a_fade_and_an_ellipsis_and_ctrl_c_copies_all(self):
        tall = self.tour()["tall"]
        self.assertEqual((tall["cut"], tall["clipped"], tall["inside"], tall["copied"]), (True, True, True, LONG_CWD), tall)
        self.assertIn("…", tall["ellipsis"])
        self.assertIn("gradient", tall["mask"])

    def test_chromium_tells_a_screen_reader_that_ctrl_c_copies_without_showing_it(self):
        reader = self.tour()["reader"]
        self.assertEqual(reader, {"spoken": True, "full": True, "size": [1, 1], "clip": "inset(50%)", "visible": False})


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPathTooltip(FullTextCase):
    selector = '.match-where[data-place="worktree"]'
    name = "path"

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.create_ask({**ASK, "cwd": CWD, "timeout": 3600})

    def test_chromium_shows_the_whole_worktree_path_in_monospace_at_1920_and_390(self):
        for result in self.walk(PROBE):
            self.check(result, CWD, True)


if __name__ == "__main__":
    unittest.main()
