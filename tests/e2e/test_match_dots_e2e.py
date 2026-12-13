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
import test_match_review_e2e as matched
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-297-strip-shots")))
STRIP = """(async () => {@HELPERS@@CARD@
  const strip = () => document.querySelector("#main .match-deck-strip");
  if (!(await until(() => card() && strip() && all("#main .match-deck-strip .match-deck-token").length === 3, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const tokens = () => all("#main .match-deck-strip .match-deck-token").map((token) => {
    const box = token.getBoundingClientRect();
    const rings = token.querySelector(".avatar-rings");
    return {card: token.dataset.card, side: token.closest(".match-deck-side") ? token.closest(".match-deck-side").dataset.side : "now", ring: token.dataset.ring,
      current: token.getAttribute("aria-current") === "true", key: token.classList.contains("match-deck-key"), x: box.left + box.width / 2, width: box.width,
      tip: token.dataset.tip || "", native: token.hasAttribute("title"), inner: rings ? getComputedStyle(rings.querySelector(".avatar"), "::after").backgroundColor : ""};
  });
  const bar = () => {
    const row = document.querySelector("#main .match-actions");
    const box = row.getBoundingClientRect();
    const shown = all(".match-act", row).map((button) => button.getBoundingClientRect()).filter((one) => one.width > 0);
    return {left: box.left, right: box.right, bottom: box.bottom, first: shown[0].left, last: shown[shown.length - 1].right, count: shown.length,
      gaps: shown.slice(1).map((one, index) => Math.round(one.left - shown[index].right)), faces: all(".match-act-face", row).map((face) => Math.round(face.getBoundingClientRect().width))};
  };
  const look = () => {
    const box = strip().getBoundingClientRect();
    return {front: card().dataset.card, tokens: tokens(), centre: box.left + box.width / 2, left: box.left, right: box.right, top: box.top, digits: /[0-9]/.test(strip().textContent),
      tip: strip().dataset.tip || "", wide: strip().scrollWidth > strip().clientWidth + 1 || document.documentElement.scrollWidth > innerWidth + 1, bar: bar()};
  };
  const before = look();
  const target = "@COMMAND@";
  document.querySelector(`#main .match-deck-dot[data-card="${target}"]`).click();
  await until(() => card() && card().dataset.card === target, 4000);
  await sleep(700);
  const jumped = look();
  document.querySelector("#main .match-actions .match-later").click();
  await until(() => card() && card().dataset.card !== target, 4000);
  await sleep(1100);
  const skipped = look();
  await pick(target);
  await sleep(400);
  const pages = await seeFiles();
  await sleep(700);
  const moving = {...look(), pages, marks: fileMarks(card()).map((mark) => mark.dataset.seen), files: all(".match-file", card()).map((file) => [file.dataset.path, file.dataset.state || "", Boolean(file.querySelector(":scope > summary .file-seen"))])};
  const buttons = all("#main .match-actions .match-accept").map((button) => ({disabled: button.disabled, tip: button.dataset.tip || "", seen: button.dataset.seen || ""}));
  document.querySelector("#main .match-actions .match-accept").click();
  await until(() => all('#main .match-deck-side[data-side="done"] .match-deck-token').length === 1, 4000);
  await sleep(700);
  const accepted = {...look(), toasts: all("#toasts .toast").map(text), buttons};
  const front = card() ? card().dataset.card : "";
  const later = document.querySelector("#main .match-actions .match-later, #main .match-actions .match-skip");
  if (later && !later.disabled) {
    later.click();
    await until(() => card() && card().dataset.card !== front, 4000);
    await sleep(1100);
  }
  const behind = look();
  await pick("@COMMIT@");
  await sleep(400);
  document.querySelector("#main .match-actions .match-reject").click();
  const sheet = () => document.getElementById("sheet");
  const field = await until(() => sheet().querySelector("textarea.match-feedback"), 3000);
  let rejected = null;
  if (field) {
    field.value = "split the change in two";
    field.dispatchEvent(new Event("input", {bubbles: true}));
    sheet().querySelector(".match-feedback-reject").click();
    await until(() => all('#main .match-deck-side[data-side="done"] .match-deck-token').length === 2, 4000);
    await sleep(700);
    rejected = look();
  }
  return {before, jumped, skipped, moving, accepted, behind, front, rejected};
})()"""


def tone(color: str) -> str:
    """Args:
        color: a computed CSS colour, rgb(r, g, b) or rgba(r, g, b, a).

    Returns:
        green, red or grey by its dominant channel, other for any other hue.
    """
    red, green, blue = (int(float(part)) for part in color[color.index("(") + 1 : color.index(")")].split(",")[:3])
    if max(red, green, blue) - min(red, green, blue) <= 40:
        return "grey"
    if green > red + 40 and green >= blue:
        return "green"
    return "red" if red > green + 40 and red > blue + 40 else "other"


def probe(**values: object) -> str:
    found = STRIP.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD)
    for name, value in values.items():
        found = found.replace(f"@{name}@", str(value))
    return found


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchDots(HubCase):
    drive = base.OrchestratorE2ECase.drive
    cards = matched.TestMatchReview.cards
    review = matched.TestMatchReview.review
    payload = matched.TestMatchReview.payload

    def setUp(self):
        super().setUp()
        self.cards()

    def test_chromium_the_strip_centres_the_current_avatar_rings_by_verdict_jumps_and_sends_a_skipped_card_behind_the_key(self):
        OUT.mkdir(parents=True, exist_ok=True)
        widths = ((1366, 900), (390, 844))
        command = "operator:operator/issue"
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-strip#tasks/match", "wait": 1500, "probe": probe(COMMAND=command, COMMIT=f"review:{self.commit}"), "shot": str(OUT / f"chromium-{width}-strip.png")} for width, height in widths]
        data = self.drive(steps, None)
        (OUT / "chromium-strip.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        ids = {f"review:{self.commit}", command, f"review:{self.stale}"}
        for (width, _), found in zip(widths, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                before = found["before"]
                self.assertEqual({one["card"] for one in before["tokens"]}, ids, found)
                current = [one for one in before["tokens"] if one["current"]]
                self.assertEqual([(one["card"], one["side"]) for one in current], [(before["front"], "now")], found)
                self.assertLessEqual(abs(current[0]["x"] - before["centre"]), 2, found)
                self.assertTrue(all(current[0]["width"] > one["width"] for one in before["tokens"] if not one["current"]), found)
                self.assertTrue(all(one["ring"] == "open" and not one["native"] and one["tip"] for one in before["tokens"]), found)
                self.assertFalse(before["digits"], found)
                self.assertIn("coming", before["tip"])
                self.assertFalse(before["wide"], found)
                self.assertEqual(found["jumped"]["front"], command, found)
                skipped = found["skipped"]
                self.assertEqual(skipped["tokens"][-1]["card"], command, found)
                self.assertGreater(skipped["tokens"][-1]["x"], skipped["centre"], found)
                accepted = found["accepted"]
                done = [one for one in accepted["tokens"] if one["side"] == "done"]
                self.assertEqual([(one["card"], one["ring"]) for one in done], [(command, "accepted")], found)
                self.assertLess(done[0]["x"], accepted["centre"], found)
                self.assertIn("rgb", done[0]["inner"], found)
                self.assertTrue(any(one["key"] for one in accepted["tokens"]), found)
                self.assertFalse(accepted["digits"], found)
                behind = found["behind"]["tokens"]
                key_at = next(index for index, one in enumerate(behind) if one["key"])
                self.assertIn(found["front"], [one["card"] for one in behind[key_at + 1:]], found)
                self.assertIsNotNone(found["rejected"], found)
                done = {one["card"]: one for one in found["rejected"]["tokens"] if one["side"] == "done"}
                self.assertEqual((done[command]["ring"], done[f"review:{self.commit}"]["ring"]), ("accepted", "rejected"), found)
                self.assertNotEqual(done[command]["inner"], done[f"review:{self.commit}"]["inner"], found)
                self.assertFalse(found["rejected"]["digits"], found)
                self.assertEqual((tone(done[command]["inner"]), tone(done[f"review:{self.commit}"]["inner"])), ("green", "red"), found)
                self.assertEqual({tone(one["inner"]) for one in found["rejected"]["tokens"] if one["ring"] == "open" and not one["key"]}, {"grey"}, found)
                moving, after = found["moving"], found["accepted"]
                was = {one["card"]: one["x"] for one in moving["tokens"]}
                shifted = {one["card"]: round(one["x"] - was[one["card"]]) for one in after["tokens"] if one["card"] in was}
                self.assertEqual(set(shifted), set(was), found)
                self.assertTrue(all(step < -1 for step in shifted.values()), shifted)
                for shown in (found["before"], found["rejected"]):
                    bar = shown["bar"]
                    self.assertLessEqual(abs(shown["left"] - bar["left"]), 1, shown)
                    self.assertLessEqual(abs(shown["right"] - bar["right"]), 1, shown)
                    self.assertTrue(-1 <= shown["top"] - bar["bottom"] <= 8, shown)
                    self.assertLessEqual(abs((bar["first"] + bar["last"]) / 2 - (bar["left"] + bar["right"]) / 2), 2, shown)
                    self.assertLessEqual(max(bar["gaps"]) - min(bar["gaps"]), 1, shown)
                    self.assertGreaterEqual(max(bar["faces"]), 64, shown)


if __name__ == "__main__":
    unittest.main()
