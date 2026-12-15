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
import test_rank_badge_e2e as rank

OUT = rank.OUT
MEASURE = """
  const faces = (scope) => all(`${scope} .avatar[data-face]`).filter((face) => face.dataset.face !== "-" && face.getClientRects().length && !face.closest('[data-rank-place="column"]'));
  const measure = (face) => {
    const box = face.closest(".agent-avatar");
    const slot = slotOf(face);
    const circle = face.getBoundingClientRect();
    const plate = slot ? slot.getBoundingClientRect() : null;
    return {
      size: circle.width,
      place: box ? box.dataset.rankPlace : null,
      plated: slot ? plated(face, slot) : null,
      wide: plate ? plate.width <= circle.width * 1.1 + 1 : null,
      words: slot ? text(slot).replace(/\\s+/g, "") : null,
      glyphs: slot ? slot.querySelectorAll(".rank-badge__content path").length : 0,
      label: slot ? (slot.getAttribute("data-tip").match(/displayed as (\\S+) in base/) || [])[1] : null,
      stroke: box ? Boolean(box.querySelector(":scope > .rank-stroke")) : false,
    };
  };
"""
PLATES = """(async () => {@HELPERS@@DRAWN@@MEASURE@
  await screenShown(8000);
  await until(() => faces("#main").length && drawn(), 8000);
  await sleep(400);
  const found = faces("#main");
  return {count: found.length, plates: found.map(measure)};
})()"""
DIALOG = """(async () => {@HELPERS@@DRAWN@@MEASURE@
  await screenShown(8000);
  await streamShowsAll();
  const links = () => all("#main button.agent-link").filter((node) => node.getClientRects().length);
  if (!(await until(() => links().length, 10000))) {
    return {count: 0, plates: [], error: "no agent link"};
  }
  links()[0].click();
  await until(() => document.getElementById("popup").open && faces("#popup").length && drawn(), 8000);
  await sleep(400);
  const found = faces("#popup");
  return {count: found.length, plates: found.map(measure)};
})()"""
STRIP = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  await until(() => all("#main .match-deck-token").length && drawn(), 8000);
  await sleep(400);
  const tokens = all("#main .match-deck-token").filter((token) => !token.classList.contains("match-deck-key") && token.querySelector(".avatar[data-face]"));
  return {count: tokens.length, tokens: tokens.map((token) => ({
    plate: Boolean(token.querySelector(".agent-avatar[data-rank-place='plate'] > .rank-badge-slot > svg")),
    dot: token.children.length !== 1 || !token.firstElementChild.classList.contains("agent-avatar"),
    size: token.querySelector(".avatar[data-face]").getBoundingClientRect().width,
  }))};
})()"""
RINGS = """(async () => {@HELPERS@
  await screenShown(8000);
  await until(() => all("#main .avatar-rings").length, 8000);
  const bands = (rings) => {
    const image = getComputedStyle(rings, "::before").backgroundImage;
    const stops = [...image.matchAll(/(\\d+(?:\\.\\d+)?)%/g)].map((one) => Number(one[1]));
    return {image, stops, face: rings.querySelector(".avatar").getBoundingClientRect().width, outer: parseFloat(getComputedStyle(rings, "::before").width)};
  };
  return all("#main .avatar-rings").slice(0, 6).map(bands);
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRankPlates(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def step(self, width: int, height: int, name: str, route: str, source: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.base}?{width}-{name}{route}", "wait": 1500, "probe": source, "shot": str(OUT / f"chromium-342-{width}-{name}.png")}

    def check(self, steps: list[dict], data: dict) -> None:
        self.assertEqual(data["errors"], [])
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(view=step["url"]):
                self.assertGreater(found["count"], 0, found)
                for one in found["plates"]:
                    if one["size"] >= 25.5:
                        self.assertEqual((one["place"], one["plated"], one["wide"]), ("plate", True, True), one)
                        self.assertEqual(one["words"], "", one)
                        self.assertGreater(one["glyphs"], 1, one)
                        self.assertRegex(one["label"], r"^\w+$", one)
                    else:
                        self.assertEqual((one["place"], one["stroke"], one["words"]), ("stroke", True, None), one)

    def test_every_avatar_of_26_px_or_more_wears_a_plate_on_its_ring_band_below_the_face_with_only_its_number(self):
        steps = [self.step(width, height, rank.slug(route), route, rank.probe(PLATES, MEASURE=MEASURE)) for width, height in rank.WIDTHS for route in rank.VIEWS]
        data = self.drive(steps, None, init=rank.WATCH)
        (OUT / "chromium-342-plates.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.check(steps, data)

    def test_the_agent_dialog_plates_sit_on_the_ring_band_below_the_face(self):
        steps = [self.step(width, height, "dialog", "#stream/all", rank.probe(DIALOG, MEASURE=MEASURE)) for width, height in rank.WIDTHS]
        self.check(steps, self.drive(steps, None, init=rank.WATCH))

    def test_the_deck_strip_avatars_carry_a_plate_and_no_verdict_dot(self):
        steps = [self.step(width, height, "strip", "#tasks/match", rank.probe(STRIP)) for width, height in rank.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertGreater(found["count"], 0, found)
            for token in found["tokens"]:
                self.assertEqual((token["plate"], token["dot"]), (True, False), token)
                self.assertGreaterEqual(token["size"], 25.5, token)

    def test_the_three_ring_bands_touch_the_face_and_each_other_with_no_gap(self):
        steps = [self.step(width, height, "rings", "#agents/hierarchy", RINGS.replace("@HELPERS@", base.HELPERS)) for width, height in rank.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertTrue(found, found)
            for rings in found:
                self.assertAlmostEqual(rings["outer"] / rings["face"], 1.6, delta=0.02, msg=rings)
                self.assertEqual(rings["stops"], [62.5, 62.5, 75, 75, 87.5, 87.5, 100, 100], rings)


if __name__ == "__main__":
    unittest.main()
