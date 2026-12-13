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

import test_match_release_card_e2e as deck

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-266-card-tint-shots")))
SIZES = ((1366, 900), (390, 844))
MODES = ("light", "dark")
MATCH = """(async () => {@HELPERS@@CARD@@STEPS@
  const root = document.documentElement;
  for (const [name, value] of Object.entries(Ambience.THEMES["@MODE@"])) {
    root.style.setProperty(`--${name}`, value);
  }
  root.dataset.mode = "@MODE@";
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const read = () => {
    const front = card();
    const head = front.querySelector(":scope > .match-head");
    return {id: front.dataset.card, kind: front.dataset.kind, tint: front.dataset.tint || null, tintKind: front.dataset.tintKind, poles: Number(front.dataset.poles),
      source: front.style.getPropertyValue("--tint-source-hue").trim(), kindHue: front.style.getPropertyValue("--tint-kind-hue").trim(),
      colours: ["owner", "repository", "worktree", "branch"].map((pole) => front.style.getPropertyValue(`--pole-${pole}`).trim()),
      tip: head ? head.title : "", base: getComputedStyle(front).backgroundImage, head: head ? getComputedStyle(head).backgroundImage : ""};
  };
  const seen = [];
  for (const id of all("#main .match-deck-dot").map((dot) => dot.dataset.card)) {
    if (card().dataset.card !== id) {
      await pick(id);
      await sleep(200);
    }
    seen.push(read());
  }
  if (!seen.length) {
    seen.push(read());
  }
  const eye = () => document.querySelector('#page-hidden .hidden-eye[data-page="match"]');
  const reset = () => eye().querySelector(".hidden-eye-reset");
  const waits = () => parseInt(text(document.querySelector("#page-tools .match-bar > span.muted")), 10);
  const look = () => ({state: eye().dataset.state, count: text(eye().querySelector(".hidden-eye-count")), pressed: reset().getAttribute("aria-pressed"), waits: waits(), filters: Funnel.count(["tasks/match"])});
  const start = look();
  await Funnel.flip("tasks/match", "show", seen[0].kind, true);
  await Funnel.flip("tasks/match", "show", "greyed", true);
  await until(() => eye().dataset.state === "hidden", 4000);
  await sleep(300);
  const filtered = look();
  reset().click();
  await until(() => eye().dataset.state === "shown", 4000);
  await sleep(300);
  const shown = look();
  reset().click();
  await until(() => eye().dataset.state === "hidden", 4000);
  await sleep(300);
  const again = look();
  await Funnel.flip("tasks/match", "show", seen[0].kind, false);
  await Funnel.flip("tasks/match", "show", "greyed", false);
  await until(() => eye().dataset.state === "none", 4000);
  await sleep(300);
  const swatches = Funnel.items("tasks/match", "show").filter((item) => ["Source", "Kind"].includes(item.group)).map((item) => [item.id, item.swatch]);
  return {seen, start, filtered, shown, again, swatches, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
STREAM = """(async () => {@HELPERS@
  location.hash = "#stream";
  const rows = () => all("#main .feed > li.entry");
  await until(() => rows().length, 8000);
  await sleep(500);
  const tinted = rows().filter((row) => row.dataset.tint);
  return {rows: rows().length, tinted: tinted.length, tips: tinted.map((row) => row.title), image: tinted.length ? getComputedStyle(tinted[0]).backgroundImage : "",
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
BOARD = """(async () => {@HELPERS@
  location.hash = "#tasks/board";
  await until(() => document.querySelector("#main .kanban-box"), 8000);
  await sleep(500);
  return {cards: all("#main .kanban-card").length, tinted: all("#main .kanban-card[data-tint], #main .kanban-box [data-tint]").length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCardTint(deck.ReleaseDeck):
    def run_steps(self, width: int, height: int, mode: str) -> list[dict]:
        """Args:
            width: the viewport width.
            height: the viewport height.
            mode: light or dark, the theme the Match probe applies.

        Returns:
            The results of the Match, Stream and Board probes in that order.
        """
        name = f"chromium-{width}-{mode}"
        steps = [
            {"width": width, "height": height, "url": f"{self.base}?{width}-{mode}#tasks/match", "wait": 1500, "probe": deck.probe(MATCH, mode=mode), "shot": str(OUT / f"{name}-match.png")},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": deck.probe(STREAM), "shot": str(OUT / f"{name}-stream.png")},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": deck.probe(BOARD), "shot": None},
        ]
        data = self.drive(steps, None, init=deck.INIT)
        (OUT / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return data["results"]

    def check_match(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        seen = found["seen"]
        for one in seen:
            self.assertIn(one["tint"], ("agents", "prs", "issues"), one)
            self.assertIn("linear-gradient", one["base"], one)
            self.assertGreaterEqual(one["head"].count("radial-gradient("), 4, one)
            self.assertEqual(one["poles"], sum(colour != "transparent" for colour in one["colours"]), one)
            self.assertTrue(one["tip"].startswith("Source: "), one)
        self.assertTrue(any(one["poles"] >= 2 for one in seen), seen)
        self.assertTrue(found["swatches"], found)
        self.assertTrue(all(isinstance(hue, int) for _, hue in found["swatches"]), found["swatches"])
        self.assertEqual(len({hue for key, hue in found["swatches"] if key in ("agents", "prs", "issues")}), 3, found["swatches"])
        hues = {}
        for one in seen:
            hues.setdefault(one["tintKind"], set()).add(one["kindHue"])
        self.assertTrue(all(len(found_hues) == 1 for found_hues in hues.values()), hues)
        self.assertEqual(len({next(iter(found_hues)) for found_hues in hues.values()}), len(hues), hues)
        self.assertFalse(found["wide"], found)

    def check_eye(self, found: dict) -> None:
        filtered, shown, again = found["filtered"], found["shown"], found["again"]
        self.assertEqual((filtered["state"], filtered["filters"]), ("hidden", 2), found)
        self.assertGreater(int(filtered["count"]), 0, found)
        self.assertEqual((shown["state"], shown["pressed"], shown["count"], shown["filters"], shown["waits"]), ("shown", "true", filtered["count"], 2, found["start"]["waits"]), found)
        self.assertEqual((again["state"], again["count"], again["filters"], again["waits"]), ("hidden", filtered["count"], 2, filtered["waits"]), found)

    def test_chromium_tints_cards_and_rows_switches_the_filtered_cards_and_leaves_kanban_alone(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for width, height in SIZES:
            for mode in MODES:
                with self.subTest(width=width, mode=mode):
                    match, stream, board = self.run_steps(width, height, mode)
                    self.check_match(match)
                    self.check_eye(match)
                    self.assertGreater(stream["rows"], 0, stream)
                    self.assertEqual(stream["tinted"], stream["rows"], stream)
                    self.assertIn("radial-gradient", stream["image"], stream)
                    self.assertTrue(any(tip.startswith("Source: ") for tip in stream["tips"]), stream)
                    self.assertFalse(stream["wide"], stream)
                    self.assertEqual(board["tinted"], 0, board)


if __name__ == "__main__":
    unittest.main()
