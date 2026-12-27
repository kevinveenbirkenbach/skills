from __future__ import annotations

import json
import math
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
import test_queue_mini_e2e as mini
import test_rank_badge_e2e as rank
from hub_case import HubCase
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-294-head-fade-shots")))
SIZES = ((1366, 900), (1366, 700), (1920, 1080))
MODES = (("s1", "Skills", "guarded", "blocked"), ("s2", "Stage", "free", "writable"))
GRID = (6, 3)
HEAD = """(async () => {@HELPERS@@CARD@
  await screenShown(8000);
  if (!(await until(() => card() && card().querySelector(".match-head .avatar-rings[data-isolation='sandbox'], .match-head .avatar-rings[data-isolation='none']"), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(500);
  const rgba = (value) => {
    const parts = (String(value).match(/-?[\\d.]+/g) || []).map(Number);
    const scale = String(value).startsWith("color(") ? 255 : 1;
    return [parts[0] * scale, parts[1] * scale, parts[2] * scale, parts.length > 3 ? parts[3] : 1];
  };
  const read = () => {
    const front = card();
    const head = front.querySelector(":scope > .match-head");
    const rings = head.querySelector(".avatar-rings");
    const top = front.getBoundingClientRect().top;
    const ring = rings.getBoundingClientRect();
    const name = head.querySelector(".match-name");
    return {id: front.dataset.card, height: front.clientHeight, fade: parseFloat(getComputedStyle(head, "::after").height), fadeImage: getComputedStyle(head, "::after").backgroundImage,
      centre: ring.top + ring.height / 2 - top, isolation: rings.dataset.isolation, inner: getComputedStyle(rings).getPropertyValue("--ring-isolation").trim(), tip: rings.dataset.tip || "",
      native: rings.hasAttribute("title"), badges: head.querySelectorAll(".mode-badge").length, oneLine: name.getClientRects().length === 1 && name.scrollWidth <= name.clientWidth + 1,
      nameOver: Number(getComputedStyle(name).zIndex === "auto" ? 0 : getComputedStyle(name).zIndex) >= 0};
  };
  const seen = [];
  for (const id of all("#main .match-deck-strip .match-deck-dot").map((token) => token.dataset.card)) {
    if (card().dataset.card !== id) {
      await pick(id);
      await sleep(400);
    }
    if (card().querySelector(":scope > .match-head .avatar-rings")) {
      seen.push(read());
    }
  }
  const cardHead = card().querySelector(":scope > .match-head");
  const texts = [cardHead.querySelector(".match-name"), cardHead.querySelector(".match-age")].filter(Boolean);
  const inks = texts.map((node) => rgba(getComputedStyle(node).color));
  const veil = document.createElement("style");
  veil.nonce = (document.querySelector("[nonce]") || {}).nonce || "";
  veil.textContent = ".match-head :is(.match-name, .match-age), .match-head :is(.match-name, .match-age) * { color: transparent !important; text-shadow: none !important; }";
  document.head.append(veil);
  if (@CONTROL@) {
    texts.forEach((node, index) => node.style.setProperty("background", `rgb(${inks[index].slice(0, 3).join(", ")})`, "important"));
  }
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const behind = texts.map((node, index) => {
    const box = node.getBoundingClientRect();
    return {ink: inks[index], box: {left: box.left, top: box.top, right: box.right, bottom: box.bottom}};
  });
  return {seen, behind, scale: devicePixelRatio, tinted: getComputedStyle(cardHead).backgroundImage.includes("radial-gradient"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


STAMP = """(async () => {@HELPERS@@DRAWN@@CARD@
  await screenShown(8000);
  const face = () => (card() ? card().querySelector(":scope > .match-head .avatar-stamp .avatar[data-face]") : null);
  const slot = () => (face() ? face().closest(".agent-avatar").querySelector(":scope > .rank-badge-slot") : null);
  if (!(await until(() => slot() && slot().querySelector("svg"), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const held = [card(), face(), slot(), card().querySelector(".match-title")];
  if (@CONTROL@) {
    all("#main .match-head .avatar-stamp > *").forEach((node) => Object.assign(node.style, {position: "absolute", top: "calc(var(--avatar-stamp) / -2)"}));
  }
  await sleep(400);
  const [frame, top, badge, title] = held.map((node) => node.getBoundingClientRect());
  return {
    stamp: parseFloat(getComputedStyle(card().querySelector(".match-head > .match-bar")).getPropertyValue("--avatar-stamp")),
    size: parseFloat(getComputedStyle(held[1]).width),
    above: top.top < frame.top - 1,
    inside: top.left >= frame.left - 0.5 && top.right <= frame.right + 0.5,
    badge: badge.width > 0 && plated(face(), slot()),
    covers: !(title.right <= top.left || title.left >= top.right || title.bottom <= top.top || title.top >= top.bottom),
  };
})()"""


def probe(control: bool = False, source: str = HEAD) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@DRAWN@", rank.DRAWN).replace("@CARD@", matched.CARD).replace("@CONTROL@", json.dumps(control))


def luminance(rgb: list[float]) -> float:
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in (channel / 255 for channel in rgb)]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def ratio(ink: list[float], ground: tuple[int, ...]) -> float:
    """Args:
        ink: the text colour as [r, g, b, alpha].
        ground: the rendered pixel behind the text.

    Returns:
        The WCAG contrast ratio of the ink laid over that pixel against the pixel.
    """
    shown = [ink[index] * ink[3] + ground[index] * (1 - ink[3]) for index in range(3)]
    light, dark = sorted((luminance(shown), luminance(list(ground[:3]))), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def behind_contrast(shot: Path, found: dict) -> list[float]:
    """Args:
        shot: the screenshot taken after the probe hid the head's name and age text.
        found: the probe's answer: each text's ink and box, and the device scale.

    Returns:
        Per text the lowest contrast of its ink against the rendered pixels behind it, fade, radial tint and pattern
        included, on a GRID of points across its box.
    """
    scale, lowest = found["scale"], []
    for text in found["behind"]:
        box = text["box"]
        xs = [math.floor((box["left"] + (box["right"] - box["left"]) * (at + 0.5) / GRID[0]) * scale) for at in range(GRID[0])]
        ys = [math.floor((box["top"] + (box["bottom"] - box["top"]) * (at + 0.5) / GRID[1]) * scale) for at in range(GRID[1])]
        channels, rows = mini.png_rows(shot, max(ys))
        lowest.append(min(ratio(text["ink"], tuple(rows[y][x * channels:x * channels + 3])) for x in xs for y in ys))
    return lowest


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchHeadFade(HubCase):
    drive = base.OrchestratorE2ECase.drive
    cards = matched.TestMatchReview.cards
    review = matched.TestMatchReview.review
    payload = matched.TestMatchReview.payload

    def setUp(self):
        super().setUp()
        self.cards()
        now = time.time()
        sessions = {sid: {"name": name, "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True} for sid, name, _, _ in MODES}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        for sid, _, mode, check in MODES:
            status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": sid, "mode": {"mode": mode, "probe": check}}, self.local())
            self.assertEqual(status, 200, body)

    def test_chromium_the_head_fade_covers_an_eighth_the_avatar_sits_on_the_fade_and_the_isolation_shows_as_ring(self):
        OUT.mkdir(parents=True, exist_ok=True)
        shots = [OUT / f"chromium-{width}x{height}-head.png" for width, height in SIZES] + [OUT / "chromium-control-head.png"]
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}x{height}-head#tasks/match", "wait": 1500, "probe": probe(), "shot": str(shot)} for (width, height), shot in zip(SIZES, shots, strict=False)]
        steps.append({**steps[0], "url": f"{self.base}?control-head#tasks/match", "probe": probe(True), "shot": str(shots[-1])})
        data = self.drive(steps, None)
        (OUT / "chromium-head.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        heights = set()
        for (width, height), shot, found in zip(SIZES, shots, data["results"], strict=False):
            with self.subTest(size=f"{width}x{height}"):
                self.assertNotIn("error", found, found)
                self.assertFalse(found["wide"], found)
                self.assertTrue(found["seen"], found)
                self.assertTrue(found["tinted"], found)
                self.assertEqual(len(found["behind"]), 2, found)
                self.assertGreaterEqual(min(behind_contrast(shot, found)), 4.5, found)
                modes = {}
                for head in found["seen"]:
                    heights.add(head["height"])
                    self.assertLessEqual(abs(head["fade"] / head["height"] - 0.125), 0.01, head)
                    self.assertIn("linear-gradient", head["fadeImage"], head)
                    self.assertTrue(0 < head["centre"] < head["fade"], head)
                    self.assertEqual((head["badges"], head["native"], head["oneLine"], head["nameOver"]), (0, False, True, True), head)
                    self.assertIn("Isolation: ", head["tip"], head)
                    modes[head["isolation"]] = head["inner"]
                self.assertIn("sandbox", modes, found)
                self.assertIn("none", modes, found)
                self.assertNotEqual(modes["sandbox"], modes["none"], found)
        self.assertGreaterEqual(len(heights), 3)
        with self.subTest(case="negative control: a ground the colour of the ink"):
            self.assertLess(max(behind_contrast(shots[-1], data["results"][-1])), 1.5, data["results"][-1])

    def test_chromium_the_match_stamp_is_32_px_inside_the_head_bar_with_its_badge_bottom_right_and_the_title_clear(self):
        OUT.mkdir(parents=True, exist_ok=True)
        runs = [(width, height, control) for width, height in ((900, 900), (1440, 900)) for control in (False, True)]
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-stamp-{control}#tasks/match", "wait": 1500, "probe": probe(control, STAMP),
                  "shot": str(OUT / f"chromium-312-{width}-match-stamp-{control}.png")} for width, height, control in runs]
        data = self.drive(steps, None)
        (OUT / "chromium-312-match-stamp.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control):
                self.assertNotIn("error", found, found)
                if control:
                    self.assertTrue(found["above"], found)
                    continue
                self.assertAlmostEqual(found["size"], found["stamp"], delta=0.5)
                self.assertAlmostEqual(found["stamp"], 32, delta=0.5)
                self.assertEqual((found["above"], found["inside"], found["badge"], found["covers"]), (False, True, True, False), found)


if __name__ == "__main__":
    unittest.main()
