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
  await rest();
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"]'), 10000);
  const ring = card ? await until(() => card.querySelector(".score-ring"), 5000) : null;
  if (!ring) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  ring.scrollIntoView({block: "center"});
  const other = card.querySelector(".option.other");
  const edges = (node) => {
    const box = node.getBoundingClientRect();
    return [Math.round(box.left), Math.round(box.right)];
  };
  const layout = {
    closedShown: [...card.querySelectorAll(".score-detail[hidden]")].filter((node) => getComputedStyle(node).display !== "none").length,
    edges: [card.querySelector(".option-row > .option"), card.querySelector(".options > button.option"), other].filter(Boolean).map(edges),
    number: getComputedStyle(other, "::before").content, frame: getComputedStyle(other).borderTopWidth,
  };
  const orbit = ring.querySelector(".score-orbit");
  const opacity = () => Number(getComputedStyle(orbit).opacity);
  const detail = ring.querySelector(".score-detail");
  const point = (metric) => ring.querySelector(`.score-point[data-metric="${metric}"]`);
  const turns = async () => {
    await painted(2);
    const start = getComputedStyle(orbit).transform;
    await dwell(600, "an orbit that rests has to stand still for that long, and one that turns has moved by then");
    return getComputedStyle(orbit).transform !== start;
  };
  const before = opacity();
  const turning = {idle: await turns()};
  ring.dispatchEvent(new MouseEvent("mouseenter"));
  await need("the orbit at full opacity", () => opacity() === 1);
  const shown = opacity();
  turning.pointer = await turns();
  const points = [...ring.querySelectorAll(".score-point")].map((one) => ({metric: one.dataset.metric, tag: one.tagName, label: one.getAttribute("aria-label")}));
  ring.dispatchEvent(new MouseEvent("mouseleave"));
  await dwell(1000, "the orbit lingers after the pointer left: its fade starts 3000 ms later, so this timer always ends first");
  const lingering = opacity();
  turning.left = await turns();
  await need("the end of the orbit's fade", () => opacity() === 0);
  const faded = opacity();
  point("fix").focus();
  turning.focus = await turns();
  point("fix").click();
  const box = detail.getBoundingClientRect();
  const opened = {hidden: detail.hidden, words: text(detail), below: box.top >= ring.getBoundingClientRect().bottom, inside: box.left >= 0 && box.top >= 0 && box.right <= innerWidth && box.bottom <= innerHeight,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
  point("fix").blur();
  turning.open = await turns();
  detail.querySelector('button[aria-label="Close"]').click();
  const closed = {button: detail.hidden};
  point("fix").click();
  point("fix").dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  closed.escape = detail.hidden;
  closed.card = card.isConnected;
  point("security").click();
  closed.other = !detail.hidden && text(detail).includes("no new input");
  document.body.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true}));
  closed.beside = detail.hidden;
  return {
    overall: ring.dataset.overall, label: ring.getAttribute("aria-label"), tone: ring.style.getPropertyValue("--ring-tone").trim(),
    layout, before, shown, turning, points, opened, closed, lingering, faded, wide: document.documentElement.scrollWidth > innerWidth + 1,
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

    def test_chromium_the_ring_rests_while_held_and_its_detail_closes_by_button_escape_and_a_press_beside_it(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@REF@", f"decision:{self.decision}")
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?ring{width}#tasks/match", "probe": probe,
                  "shot": self.shot(f"chromium-{width}-score-ring")} for width, height in ((1366, 768), (390, 844))]
        data = self.drive(steps, None)
        (base.OUT / "chromium-score-ring.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for found in data["results"]:
            with self.subTest(found=str(found)[:120]):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["overall"], "88")
                self.assertIn("Merge now: overall 88 %", found["label"])
                self.assertEqual(found["tone"], "hsl(106 75% 45%)")
                self.assertEqual((found["before"], found["shown"]), (0, 1))
                self.assertEqual(found["turning"], {"idle": True, "pointer": False, "left": True, "focus": False, "open": False})
                self.assertEqual([(point["metric"], point["tag"]) for point in found["points"]],
                                 [("fix", "BUTTON"), ("break", "SPAN"), ("security", "BUTTON"), ("tokens", "SPAN"), ("speed", "SPAN")])
                self.assertTrue(all(point["label"] for point in found["points"]))
                self.assertFalse(found["opened"]["hidden"])
                self.assertIn("the unit tests cover it", found["opened"]["words"])
                self.assertEqual([found["opened"][key] for key in ("below", "inside", "wide")], [True, True, False], found["opened"])
                self.assertEqual(found["closed"], {"button": True, "escape": True, "card": True, "other": True, "beside": True})
                self.assertGreater(found["lingering"], 0.5)
                self.assertEqual(found["faded"], 0)
                self.assertFalse(found["wide"], found)
                self.assertEqual(found["layout"]["closedShown"], 0, found["layout"])
                self.assertEqual(len(set(map(tuple, found["layout"]["edges"]))), 1, found["layout"])
                self.assertEqual((found["layout"]["number"], found["layout"]["frame"]), ("none", "0px"), found["layout"])


if __name__ == "__main__":
    unittest.main()
