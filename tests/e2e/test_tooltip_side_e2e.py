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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-264-tooltip-shots")))
WIDTHS = ((1366, 768), (390, 844))
SENT = [{"text": f"radio message number {index} with enough words to need a preview", "channel": "broadcast", "to": "*", "ts": 1_765_000_000_000 + index} for index in range(6)]
SEED = """() => {
  localStorage.setItem("kvb-orchestrator.radio-sent", JSON.stringify(@SENT@));
}"""
HOVER = """
  const tip = () => document.getElementById("fulltext");
  const shown = () => tip() && !tip().hidden;
  const alphaOf = (color) => {
    const slash = color.match(/\\/\\s*([\\d.]+)\\s*\\)$/);
    if (slash) {
      return Number(slash[1]);
    }
    const parts = color.match(/rgba?\\(([^)]+)\\)/);
    return parts ? Number(parts[1].split(",")[3] === undefined ? 1 : parts[1].split(",")[3]) : null;
  };
  const hover = async (target, path) => {
    for (const [x, y] of path.slice(0, -1)) {
      document.dispatchEvent(new PointerEvent("pointermove", {bubbles: true, pointerType: "mouse", clientX: x, clientY: y}));
    }
    const [x, y] = path[path.length - 1];
    target.dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse", clientX: x, clientY: y}));
    const early = shown();
    if (!(await until(shown, 2000))) {
      return null;
    }
    await painted(2);
    const box = tip().getBoundingClientRect();
    const anchor = target.getBoundingClientRect();
    const room = {above: anchor.top - 8 - box.height >= 8, below: anchor.bottom + 8 + box.height <= innerHeight - 8, left: anchor.left - 8 - box.width >= 8, right: anchor.right + 8 + box.width <= innerWidth - 8};
    const overlap = box.left < anchor.right && box.right > anchor.left && box.top < anchor.bottom && box.bottom > anchor.top;
    const inside = box.left >= 0 && box.top >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1;
    const found = {early, side: tip().getAttribute("data-side"), room, title: target.getAttribute("title"), overlap, inside, events: getComputedStyle(tip()).pointerEvents, alpha: alphaOf(getComputedStyle(tip()).backgroundColor)};
    target.dispatchEvent(new PointerEvent("pointerout", {bubbles: true, pointerType: "mouse", relatedTarget: document.body}));
    await until(() => !shown(), 2000);
    await rest();
    return found;
  };
"""
SWEEP_PAGES = ("#home", "#stream", "#tasks/list", "#rules/overview", "#resources/overview")
SWEEP_PER_PAGE = 4
SWEEP_TOTAL = 20
SWEEP = """(async () => {@HELPERS@@HOVER@
  const measured = [];
  for (const page of @PAGES@) {
    location.hash = page;
    await screenShown(8000);
    await rest();
    const targets = () => all("#main [title], #main [data-tip], #dock [title], #dock [data-tip]").filter((node) => {
      const rect = node.getBoundingClientRect();
      return rect.width > 4 && rect.height > 4 && rect.top >= 0 && rect.bottom <= innerHeight && !node.closest("[hidden], details:not([open]) > :not(summary)");
    }).slice(0, @PER@);
    for (let index = 0; index < targets().length; index += 1) {
      const target = targets()[index];
      const rect = target.getBoundingClientRect();
      const x = rect.left + rect.width / 2;
      const found = await hover(target, [[x - 40, rect.top - 40], [x - 20, rect.top - 20], [x - 4, rect.top - 4], [x, rect.top + 2]]);
      if (found) {
        measured.push({page, side: found.side, overlap: found.overlap, inside: found.inside});
      }
    }
  }
  return {measured};
})()"""
PROBE = """(async () => {@HELPERS@@HOVER@
  const field = await until(() => all('textarea[data-history="radio"]').find((node) => node.getClientRects().length), 15000);
  if (!field) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const recall = field.closest("form") ? field.closest("form").querySelector(".composer-recall") : null;
  if (recall) {
    recall.click();
  } else {
    field.focus();
    field.dispatchEvent(new KeyboardEvent("keydown", {key: "r", ctrlKey: true, bubbles: true, cancelable: true}));
  }
  const entries = await until(() => {
    const found = all('.slash-list[aria-label="Sent messages"] .slash-option[id]');
    return found.length >= 4 ? found : null;
  }, 5000);
  if (!entries) {
    return {error: "no sent messages list"};
  }
  const entry = entries[2];
  const box = entry.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const down = await hover(entry, [[x, box.top - 40], [x, box.top - 20], [x, box.top - 4], [x, box.top + 4]]);
  const up = await hover(entry, [[x, box.bottom + 40], [x, box.bottom + 20], [x, box.bottom + 4], [x, box.bottom - 4]]);
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  const docked = all("#dock [title], #dock [data-tip]").filter((node) => node.getClientRects().length && node.getBoundingClientRect().width > 0);
  const middle = docked.find((node) => {
    const rect = node.getBoundingClientRect();
    return rect.left > 120 && rect.right < innerWidth - 120;
  }) || docked[0];
  let right = null;
  let left = null;
  if (middle) {
    const rect = middle.getBoundingClientRect();
    const y = rect.top + rect.height / 2;
    right = await hover(middle, [[rect.left - 60, y + 1], [rect.left - 30, y], [rect.left - 4, y], [rect.left + 4, y]]);
    left = await hover(middle, [[rect.right + 60, y - 1], [rect.right + 30, y], [rect.right + 4, y], [rect.right - 4, y]]);
  }
  return {down, up, right, left, docked: docked.length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTooltipSideE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def expect(self, found: dict, away: str) -> None:
        """Args:
            found: what the probe saw hovering one element.
            away: the side opposite the pointer's motion, which the tooltip takes whenever it has room there.
        """
        self.assertIsNotNone(found, found)
        self.assertFalse(found["early"], found)
        self.assertIsNone(found["title"], found)
        self.assertEqual((found["events"], found["inside"]), ("none", True), found)
        self.assertTrue(0.25 <= found["alpha"] <= 0.35, found)
        if found["side"] != "pinned":
            self.assertFalse(found["overlap"], found)
        if found["room"][away]:
            self.assertIn(away, found["side"].split("-"), found)

    def test_chromium_opens_previews_and_dock_tooltips_away_from_the_pointer_at_1366_and_390(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Stage 2.0")
        local = f"http://localhost:{self.port}/"
        seed = SEED.replace("@SENT@", json.dumps(sorted(SENT, key=lambda row: -row["ts"])))
        for width, height in WIDTHS:
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"{local}?{width}-{time.time_ns()}#radio", "probe": PROBE.replace("@HELPERS@", base.HELPERS).replace("@HOVER@", HOVER), "shot": str(OUT / f"chromium-{width}-tooltip-side.png")}
                data = self.drive([step], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"), seed)
                (OUT / f"chromium-{width}-tooltip-side.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                result = data["results"][0]
                self.assertNotIn("error", result, result)
                self.expect(result["down"], "above")
                self.expect(result["up"], "below")
                self.assertGreater(result["docked"], 0, result)
                self.expect(result["right"], "left")
                self.expect(result["left"], "right")

    def test_chromium_never_covers_the_hovered_element_over_20_elements_on_5_pages(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Stage 2.0")
        probe = SWEEP.replace("@HELPERS@", base.HELPERS).replace("@HOVER@", HOVER).replace("@PAGES@", json.dumps(SWEEP_PAGES)).replace("@PER@", str(SWEEP_PER_PAGE))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?sweep-{time.time_ns()}#home", "probe": probe, "shot": str(OUT / "chromium-1366-tooltip-sweep.png")}
        data = self.drive([step], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-1366-tooltip-sweep.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        measured = data["results"][0]["measured"]
        self.assertGreaterEqual(len(measured), SWEEP_TOTAL, measured)
        self.assertEqual({one["page"] for one in measured}, set(SWEEP_PAGES), measured)
        self.assertEqual([one for one in measured if not one["inside"] or (one["overlap"] and one["side"] != "pinned")], [], measured)


if __name__ == "__main__":
    unittest.main()
