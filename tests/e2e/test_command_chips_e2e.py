from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from kvb_orchestrator.tasks import TEXT_SHOWN

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-215-shots")))
COMMAND = ("make deploy " + " ".join(f"--flag-{n}=value-{n}" for n in range(60)))[:600]
LOG = "/state/queue/logs/q-2.log"
WALK = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const card = () => document.querySelector('#main .queue-tab .queue-card[data-job="@JOB@"]');
  if (!(await until(() => card(), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const sheetOpen = () => !document.getElementById("sheet").hidden;
  const onCard = Boolean(card().querySelector(".cmd-chip"));
  card().querySelector(".agent-face").click();
  const popup = Boolean(await until(() => document.getElementById("popup").open, 3000));
  const faceSheet = sheetOpen();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await until(() => !document.getElementById("popup").open, 3000);
  card().querySelector(".queue-reason").click();
  const sheet = await until(() => sheetOpen() && document.querySelector("#sheet .queue-sheet"), 3000);
  if (!sheet) {
    return {error: "no sheet"};
  }
  const chip = () => sheet.querySelector(".cmd-chip.job-cmd");
  const box = chip().getBoundingClientRect();
  const frame = sheet.getBoundingClientRect();
  const line = {height: box.height, lineHeight: parseFloat(getComputedStyle(chip()).lineHeight) || parseFloat(getComputedStyle(chip()).fontSize) * 1.6,
    cut: chip().scrollWidth > chip().clientWidth, insideCard: box.right <= frame.right + 1, insideRow: frame.right <= innerWidth + 1, full: chip().dataset.full};
  await sleep(300);
  chip().dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse"}));
  const tip = await until(() => {
    const node = document.getElementById("fulltext");
    return node && !node.hidden ? node : null;
  }, 3000);
  const hover = tip ? tip.querySelector(".fulltext-body").textContent : null;
  chip().dispatchEvent(new PointerEvent("pointerout", {bubbles: true, pointerType: "mouse", relatedTarget: document.body}));
  await sleep(400);
  chip().click();
  const shown = await until(() => {
    const node = document.getElementById("cmd-highlight");
    return node && !node.hidden ? node : null;
  }, 3000);
  const highlight = shown ? {text: shown.querySelector(".cmd-highlight-body").textContent, sheet: sheetOpen(), inside: shown.getBoundingClientRect().right <= innerWidth + 1} : null;
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await sleep(200);
  const closed = document.getElementById("cmd-highlight").hidden;
  const details = {terms: all("dd[data-term]", sheet).map((node) => [node.dataset.term, text(node)]), full: sheet.querySelector(".cmd-chip").dataset.full,
    start: Boolean(sheet.querySelector('[data-start="@JOB@"]')), tip: (card().getAttribute("data-tip") || card().getAttribute("title") || "").includes(chip().dataset.full.slice(0, 40))};
  return {onCard, line, hover, highlight, closed, popup, faceSheet, details, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCommandChips(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        script = queue_kit.install(self, time.time())
        rows = [{**row, "title": "Long deploy gate", "cmd": COMMAND, "workdir": "/repo/.worktrees/long", "need_gb": 6, "log": LOG} if row["id"] == queue_kit.WAITING else row
                for row in queue_kit.waiting_rows()]
        (script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")

    def test_chromium_keeps_a_600_character_command_on_one_line_and_routes_chip_face_and_card_at_1366_and_390(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#rules", "wait": 1500, "probe": WALK.replace("@HELPERS@", base.HELPERS).replace("@JOB@", queue_kit.WAITING),
                  "shot": str(OUT / f"chromium-command-chips-{width}.png")} for width, height in base.WIDTHS[1:]]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-command-chips.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        served = COMMAND[:TEXT_SHOWN]
        for (width, _), found in zip(base.WIDTHS[1:], data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                line = found["line"]
                self.assertFalse(found["onCard"])
                self.assertLess(line["height"], line["lineHeight"] * 1.5, line)
                self.assertTrue(line["cut"] and line["insideCard"] and line["insideRow"], line)
                self.assertEqual((line["full"], found["hover"]), (served, served))
                self.assertEqual(found["highlight"], {"text": served, "sheet": True, "inside": True})
                self.assertTrue(found["closed"])
                self.assertEqual((found["popup"], found["faceSheet"]), (True, False))
                details = found["details"]
                self.assertEqual((details["full"], details["start"], details["tip"]), (served, True, True))
                terms = dict(details["terms"])
                self.assertEqual((terms["Title"], terms["Workdir"], terms["Need"], terms["Log"], terms["Agent"]), ("Long deploy gate", "/repo/.worktrees/long", "6 GB", LOG, "Stage"))
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
