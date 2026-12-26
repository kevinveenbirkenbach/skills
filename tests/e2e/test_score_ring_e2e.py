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
  const before = opacity();
  ring.dispatchEvent(new MouseEvent("mouseenter"));
  await sleep(800);
  const shown = opacity();
  const turnA = getComputedStyle(orbit).transform;
  await sleep(600);
  const turnB = getComputedStyle(orbit).transform;
  const points = [...ring.querySelectorAll(".score-point")].map((point) => ({metric: point.dataset.metric, tag: point.tagName, label: point.getAttribute("aria-label")}));
  ring.querySelector('.score-point[data-metric="fix"]').click();
  const detail = ring.querySelector(".score-detail");
  const opened = {hidden: detail.hidden, words: text(detail)};
  ring.dispatchEvent(new MouseEvent("mouseleave"));
  await sleep(1000);
  const lingering = opacity();
  await sleep(3200);
  return {
    overall: ring.dataset.overall, label: ring.getAttribute("aria-label"), tone: ring.style.getPropertyValue("--ring-tone").trim(),
    layout, before, shown, turning: turnA !== turnB, points, opened, lingering, faded: opacity(), wide: document.documentElement.scrollWidth > innerWidth + 1,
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

    def test_chromium_the_ring_orbits_on_hover_fades_after_leave_and_opens_a_reasoned_point(self):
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
                self.assertEqual((found["before"], found["shown"]), (0, 1))
                self.assertTrue(found["turning"], found)
                self.assertEqual([(point["metric"], point["tag"]) for point in found["points"]],
                                 [("fix", "BUTTON"), ("break", "SPAN"), ("security", "BUTTON"), ("tokens", "SPAN"), ("speed", "SPAN")])
                self.assertTrue(all(point["label"] for point in found["points"]))
                self.assertFalse(found["opened"]["hidden"])
                self.assertIn("the unit tests cover it", found["opened"]["words"])
                self.assertGreater(found["lingering"], 0.5)
                self.assertEqual(found["faded"], 0)
                self.assertFalse(found["wide"], found)
                self.assertEqual(found["layout"]["closedShown"], 0, found["layout"])
                self.assertEqual(len(set(map(tuple, found["layout"]["edges"]))), 1, found["layout"])
                self.assertEqual((found["layout"]["number"], found["layout"]["frame"]), ("none", "0px"), found["layout"])


if __name__ == "__main__":
    unittest.main()
