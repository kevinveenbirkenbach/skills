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

SCORES = {"fix": (92, "the unit tests cover it"), "break": (4, ""), "tokens": (100, ""), "speed": (100, ""), "security": (100, "no new input")}
PROBE = """(async () => {@HELPERS@
  const peek = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"], #main .match-deck-dot[data-card="@REF@"]'), 10000);
  if (peek && peek.classList.contains("match-deck-dot")) {
    peek.click();
  }
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"]'), 10000);
  const ring = card ? await until(() => card.querySelector(".score-ring"), 5000) : null;
  if (!ring) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  ring.scrollIntoView({block: "center"});
  const orbit = ring.querySelector(".score-orbit");
  const detail = ring.querySelector(".score-detail");
  const opacity = () => Number(getComputedStyle(orbit).opacity);
  const paused = () => getComputedStyle(orbit).animationPlayState === "paused";
  const turning = async () => {
    const turnA = getComputedStyle(orbit).transform;
    await sleep(600);
    return turnA !== getComputedStyle(orbit).transform;
  };
  const point = (metric) => ring.querySelector(`.score-point[data-metric="${metric}"]`);
  const frames = [...document.querySelectorAll(".score-detail")].map((box) => {
    const rect = box.getBoundingClientRect();
    return {display: getComputedStyle(box).display, area: rect.width * rect.height};
  });
  const before = opacity();
  const turningIdle = await turning();
  ring.dispatchEvent(new MouseEvent("mouseenter"));
  await sleep(800);
  const shown = opacity();
  const hovered = {paused: paused(), turning: await turning()};
  const points = [...ring.querySelectorAll(".score-point")].map((one) => ({metric: one.dataset.metric, tag: one.tagName, label: one.getAttribute("aria-label")}));
  point("fix").click();
  const ringBox = ring.getBoundingClientRect();
  const box = detail.getBoundingClientRect();
  const shift = parseFloat(detail.style.getPropertyValue("--shift")) || 0;
  const closer = detail.querySelector(".score-detail-close");
  const opened = {
    hidden: detail.hidden, words: text(detail), visible: box.width > 0 && box.height > 0, closer: closer && closer.getAttribute("aria-label"),
    arrowOff: Math.abs(box.left + box.width / 2 - shift - (ringBox.left + ringBox.width / 2)), below: box.top - ringBox.bottom,
    inside: box.left >= 0 && box.right <= document.documentElement.clientWidth, wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
  ring.dispatchEvent(new MouseEvent("mouseleave"));
  await sleep(1000);
  const openLeft = {paused: paused(), opacity: opacity(), turning: await turning()};
  point("security").click();
  const swapped = {hidden: detail.hidden, words: text(detail)};
  detail.querySelector(".score-detail-close").click();
  const byClose = detail.hidden;
  const released = {paused: paused(), turning: await turning()};
  point("fix").click();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  const byEscape = {hidden: detail.hidden, cardKept: card.isConnected};
  point("fix").click();
  document.body.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true}));
  const byOutside = detail.hidden;
  point("fix").click();
  point("fix").click();
  const bySamePoint = detail.hidden;
  const lingering = opacity();
  await sleep(3200);
  return {
    overall: ring.dataset.overall, label: ring.getAttribute("aria-label"), tone: ring.style.getPropertyValue("--ring-tone").trim(), frames,
    before, turningIdle, shown, hovered, points, opened, openLeft, swapped, byClose, released, byEscape, byOutside, bySamePoint, lingering, faded: opacity(),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestScoreRing(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        scores = {"Merge now": {metric: {"value": value, "reason": reason} for metric, (value, reason) in SCORES.items()}}
        arguments = {"question": "Merge the hub?", "options": [{"label": "Merge now", "description": "gate green"}, {"label": "Wait", "description": ""}],
                     "agent": "Skills session", "recommended": "Merge now", "scores": scores}
        result = self.tool("decision_request", arguments)
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def test_chromium_the_ring_orbit_pauses_on_hover_and_a_reasoned_point_opens_a_closable_detail_below_it(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@REF@", f"decision:{self.decision}")
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?ring{width}#tasks/match", "wait": 1500, "probe": probe,
                  "shot": self.shot(f"chromium-{width}-score-ring")} for width, height in ((1366, 768), (390, 844))]
        data = self.drive(steps, None)
        (base.OUT / "chromium-score-ring.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for found in data["results"]:
            with self.subTest(found=str(found)[:120]):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["overall"], "88")
                self.assertIn("Merge now: overall 88 %", found["label"])
                self.assertEqual(found["tone"], "hsl(106 75% 45%)")
                self.assertTrue(found["frames"])
                self.assertEqual({(frame["display"], frame["area"]) for frame in found["frames"]}, {("none", 0)})
                self.assertEqual((found["before"], found["shown"]), (0, 1))
                self.assertTrue(found["turningIdle"], found)
                self.assertEqual(found["hovered"], {"paused": True, "turning": False})
                self.assertEqual([(point["metric"], point["tag"]) for point in found["points"]],
                                 [("fix", "BUTTON"), ("break", "SPAN"), ("security", "BUTTON"), ("tokens", "SPAN"), ("speed", "SPAN")])
                self.assertTrue(all(point["label"] for point in found["points"]))
                opened = found["opened"]
                self.assertFalse(opened["hidden"])
                self.assertIn("the unit tests cover it", opened["words"])
                self.assertTrue(opened["visible"], opened)
                self.assertEqual(opened["closer"], "Close")
                self.assertLess(opened["arrowOff"], 3, opened)
                self.assertGreater(opened["below"], 0, opened)
                self.assertTrue(opened["inside"], opened)
                self.assertFalse(opened["wide"], opened)
                self.assertEqual(found["openLeft"], {"paused": True, "opacity": 1, "turning": False})
                self.assertFalse(found["swapped"]["hidden"])
                self.assertIn("no new input", found["swapped"]["words"])
                self.assertTrue(found["byClose"])
                self.assertEqual(found["released"], {"paused": False, "turning": True})
                self.assertEqual(found["byEscape"], {"hidden": True, "cardKept": True})
                self.assertTrue(found["byOutside"])
                self.assertTrue(found["bySamePoint"])
                self.assertGreater(found["lingering"], 0.5)
                self.assertEqual(found["faded"], 0)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
