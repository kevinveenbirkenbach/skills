from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import match_deck_kit as deck_kit
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-280-idle-deck-shots")))
WIDTHS = ((1920, 1080), (390, 844))
TOKEN = "ghp_" + "Z9y8X7w6" * 5
HELPERS = """
  const front = () => document.querySelector("#main .match-deck .match-card.front");
  const slot = () => document.querySelector("#main .match-actions .match-pause");
  const fill = () => {
    const node = slot() && slot().querySelector(".match-pause-fill");
    return node ? new DOMMatrixReadOnly(getComputedStyle(node).transform).d : null;
  };
  const lightness = (colour) => {
    const scale = colour.startsWith("color(") ? 1 : 255;
    const [r, g, b] = colour.match(/[\\d.]+/g).slice(0, 3).map((part) => Number(part) / scale);
    return (Math.max(r, g, b) + Math.min(r, g, b)) / 2;
  };
  const turned = async (id, ms) => until(() => front() && front().dataset.card !== id && !front().dataset.fly, ms);
"""
PAUSE = """(async () => {@HELPERS@
  await screenShown(8000);
  if (!(await until(() => slot() && slot().dataset.slot === "pause", 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const stays = [];
  const watch = () => {
    const key = slot() && front() ? `${front().dataset.card} ${slot().dataset.slot}` : "";
    if (key && (!stays.length || stays.at(-1).key !== key)) {
      stays.push({key, fresh: fill()});
    }
    if (key) {
      stays.at(-1).late = fill();
    }
    requestAnimationFrame(watch);
  };
  watch();
  const {fresh, late} = await need("a card whose fill ran from its start to near its end", () => stays.slice(1).find((stay) => stay.late > 0.8));
  const face = slot().querySelector(".match-act-face");
  const tones = [lightness(getComputedStyle(face).backgroundColor), lightness(getComputedStyle(slot().querySelector(".match-pause-fill")).backgroundColor)];
  const before = front().dataset.card;
  await turned(before, 6000);
  const held = front().dataset.card;
  slot().click();
  await until(() => slot().dataset.slot === "play", 2000);
  const pausedSlot = [slot().dataset.slot, text(slot().querySelector(".match-pause-glyph"))];
  const frozen = [fill()];
  await dwell(1000, "a running fill would grow by a third in this time");
  frozen.push(fill());
  await dwell(5000, "an unpaused deck shows its next card after 3 s");
  const stayed = front().dataset.card;
  const halted = stays.length;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "q", bubbles: true, cancelable: true}));
  const running = await need("the running fill after play", () => stays[halted]);
  const played = [slot().dataset.slot, text(slot().querySelector(".match-pause-glyph")), running.fresh];
  const moved = await turned(held, 4000);
  return {fresh, late, tones, held, pausedSlot, frozen, stayed, played, moved: Boolean(moved),
    stamps: all("#main .match-release-stamp").length, later: all("#main .match-actions .match-later:not(.match-pause)").length,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
FLIP = """(async () => {@HELPERS@
  await screenShown(8000);
  if (!(await until(() => slot() && front() && front().dataset.live === "true", 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  slot().click();
  await until(() => slot().dataset.slot === "play", 2000);
  const card = front().dataset.card;
  front().querySelector(".match-blocked").click();
  const back = await until(() => document.querySelector("#main .match-card.front.match-live"), 4000);
  if (!back) {
    return {error: "no live log"};
  }
  const log = () => text(document.querySelector("#main .match-live-log")) || "";
  const firstLog = log();
  const lines = firstLog.split("\\n");
  await until(() => log() !== firstLog, 4000);
  const laterLog = log();
  const status = text(document.querySelector("#main .match-live-status"));
  const links = [document.querySelector("#main .match-live-full").getAttribute("href"), text(document.querySelector("#main .match-live-cancel"))];
  const pausedFlipped = slot().dataset.slot;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await until(() => !document.querySelector("#main .match-live"), 2000);
  const flippedBack = !document.querySelector("#main .match-live") && front().dataset.card === card;
  await dwell(3500, "an unpaused deck shows its next card after 3 s");
  return {card, lines: lines.length, masked: firstLog.includes("***"), leaked: firstLog.includes("@TOKEN@") || laterLog.includes("@TOKEN@"),
    followed: laterLog !== firstLog, status, links, pausedFlipped, flippedBack, stillPaused: [slot().dataset.slot, front().dataset.card === card],
    stamps: all("#main .match-release-stamp").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


ACCEPT = """(async () => {@HELPERS@
  await screenShown(8000);
  if (!(await until(() => slot() && slot().dataset.slot === "pause", 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  slot().click();
  await until(() => slot().dataset.slot === "play", 2000);
  const accept = () => document.querySelector("#main .match-actions .match-accept");
  const icons = () => all(".match-act-face > .bi", accept());
  const samples = [];
  const flips = () => samples.filter((pair, at) => at && (pair[0] >= 0.5) !== (samples[at - 1][0] >= 0.5)).length;
  await painted(1);
  const started = performance.now();
  await needWithin(15000, "eight steps between the two icons", () => {
    samples.push(icons().map((node) => Number(getComputedStyle(node).opacity)));
    return flips() >= 8;
  });
  const ms = performance.now() - started;
  const face = accept().querySelector(".match-act-face");
  const box = face.getBoundingClientRect();
  const found = {running: accept().dataset.running, glyphs: icons().map((node) => node.querySelector("use").getAttribute("href")), samples, ms, period: icons()[0].getAnimations().find((motion) => motion.animationName === "match-accept-step").effect.getComputedTiming().duration,
    round: getComputedStyle(face).borderTopLeftRadius, square: Math.abs(box.width - box.height) <= 1, disabled: accept().disabled, tip: accept().dataset.tip || "",
    words: all("#main .match-actions .match-act").map((node) => text(node).replace(text(node.querySelector(".match-pause-glyph")) || "", "").trim()).filter(Boolean), native: all("#main .match-actions .match-act").filter((node) => node.hasAttribute("title")).length,
    stamps: all("#main .match-release-stamp").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
  document.documentElement.classList.add("calm");
  await rest();
  found.calm = icons().map((node) => [node.querySelector("use").getAttribute("href"), Number(getComputedStyle(node).opacity), getComputedStyle(node).animationName]);
  document.documentElement.classList.remove("calm");
  const frontId = () => document.querySelector("#main .match-card.front").dataset.card;
  const clicked = frontId();
  accept().click();
  found.accepted = {moved: Boolean(await until(() => frontId() !== clicked, 3000)), tally: text(document.querySelector("#page-tools .match-tally"))};
  const release = () => document.querySelector("#main .match-actions .match-release");
  found.release = (await until(release, 3000)) ? {disabled: release().disabled || release().getAttribute("aria-disabled") === "true", rows: all("#main .match-decision").length} : null;
  return found;
})()"""
SETTLE = """(async () => {@HELPERS@@ASK@
  await screenShown(8000);
  const accept = () => document.querySelector("#main .match-actions .match-accept");
  if (!(await until(() => accept() && accept().dataset.running === "true", 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const poll = MatchClock.bounded(@REFRESH@);
  await askOpened("@MARK@");
  let reads = 0;
  const send = window.fetch;
  window.fetch = (path, init) => {
    reads += String(path) === "/api/match" && accept() && accept().dataset.running === "true" ? 1 : 0;
    return send(path, init);
  };
  const settled = Boolean(await until(() => accept() && accept().dataset.running !== "true", poll * 1000 + 5000));
  const asked = reads;
  const icons = () => all(".match-act-face > .bi", accept()).map((node) => [node.querySelector("use").getAttribute("href"), Number(getComputedStyle(node).opacity)]);
  await until(() => icons().every(([href, opacity]) => (href === "#bi-check-lg" ? opacity >= 0.9 : opacity <= 0.1)), 3000);
  return {settled, asked, poll, icons: icons(), stamps: all("#main .match-release-stamp").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
MARK = "f" * 64


def flips(samples: list[list[float]]) -> int:
    """Args:
        samples: the opacities of Accept's two icons, one pair per look.

    Returns:
        How often the leading icon crossed half opacity.
    """
    lead = [pair[0] >= 0.5 for pair in samples]
    return sum(1 for one, two in pairwise(lead) if one != two)


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS + HELPERS).replace("@TOKEN@", TOKEN)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestIdleDeckPause(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"workdir": "/r", "description": "runs", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}}
        tasks = ("operator/deploy", "operator/build", "operator/lint")
        self.write_council({"rasci.json": {task: {**row, "title": f"make {task.split('/')[1]}"} for task in tasks}})
        self.jobs = {}
        for index, task in enumerate(tasks):
            fields = {"task": task, "command": f"make {task.split('/')[1]}", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": ""}
            output = "".join(f"step {n}\n" for n in range(60)) + f"push with {TOKEN}\n"
            self.jobs[task] = self.httpd.hub.jobs.add({**fields, "code": None, "output": output, "created_ts": now - 30 + index, "started": now - 30, "finished": None, "dismissed": False})["id"]
        self.stop = threading.Event()
        self.ticker = threading.Thread(target=self.tick, daemon=True)
        self.ticker.start()
        self.addCleanup(self.ticker.join)
        self.addCleanup(self.stop.set)
        self.page_url = f"http://localhost:{self.port}/"

    def tick(self) -> None:
        count = 0
        while not self.stop.wait(0.5):
            count += 1
            for job_id in self.jobs.values():
                record = self.httpd.hub.jobs.get(job_id)
                self.httpd.hub.jobs.note(job_id, {"output": f"{record['output']}tick {count}\n"})

    def run_steps(self, name: str, source: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#tasks/match", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            self.assertFalse(result["wide"], result)
            self.assertEqual(result["stamps"], 0, result)
        return data["results"]

    def test_chromium_pause_freezes_the_fill_and_the_card_play_moves_on(self):
        for found in self.run_steps("pause", PAUSE):
            self.assertLess(found["fresh"], 0.15, found)
            self.assertGreater(found["late"], 0.8, found)
            self.assertLessEqual(abs(found["tones"][0] - found["tones"][1]), 0.10, found)
            self.assertEqual(found["pausedSlot"], ["play", "▶"], found)
            self.assertEqual(found["frozen"][0], found["frozen"][1], found)
            self.assertEqual(found["stayed"], found["held"], found)
            self.assertEqual(found["played"][:2], ["pause", "⏸"], found)
            self.assertLess(found["played"][2], 0.15, found)
            self.assertTrue(found["moved"], found)
            self.assertEqual(found["later"], 0, found)

    def test_chromium_a_running_card_flips_to_its_live_masked_log_and_esc_flips_it_back_still_paused(self):
        for found in self.run_steps("flip", FLIP):
            self.assertEqual(found["lines"], 40, found)
            self.assertTrue(found["masked"], found)
            self.assertFalse(found["leaked"], found)
            self.assertTrue(found["followed"], found)
            self.assertEqual(found["links"], ["#tasks/operator", "⏹ Cancel row"], found)
            self.assertEqual(found["pausedFlipped"], "play", found)
            self.assertTrue(found["flippedBack"], found)
            self.assertEqual(found["stillPaused"], ["play", True], found)
        self.assertEqual({self.httpd.hub.jobs.get(job_id)["status"] for job_id in self.jobs.values()}, {"running"})

    def test_chromium_a_running_card_keeps_round_accept_which_steps_between_a_walking_and_a_standing_person(self):
        for found in self.run_steps("accept", ACCEPT):
            self.assertEqual(found["running"], "true", found)
            self.assertEqual(found["glyphs"], ["#bi-person-walking", "#bi-person-standing"], found)
            self.assertEqual((found["round"], found["square"], found["disabled"]), ("50%", True, False), found)
            self.assertIn("its job runs", found["tip"])
            self.assertEqual((found["words"], found["native"]), ([], 0), found)
            self.assertGreaterEqual(flips(found["samples"]), 8, found)
            self.assertLessEqual(flips(found["samples"]) / found["ms"], 12 / 7000, found)
            self.assertAlmostEqual(found["period"], 1400, delta=1, msg=found)
            self.assertTrue(all(sorted(pair) == [0, 1] for pair in found["samples"]), found)
            self.assertEqual(found["calm"], [["#bi-person-walking", 1, "none"], ["#bi-person-standing", 0, "none"]], found)
            self.assertEqual(found["accepted"], {"moved": True, "tally": "1"}, found)
            self.assertEqual(found["release"], {"disabled": False, "rows": 1}, found)
        self.assertEqual({self.httpd.hub.jobs.get(job_id)["status"] for job_id in self.jobs.values()}, {"running"})

    def finish_jobs(self) -> None:
        for job_id in self.jobs.values():
            self.httpd.hub.jobs.change(job_id, {"status": "done", "code": 0, "finished": time.time()})

    def test_chromium_accept_settles_on_the_check_within_one_poll_once_the_job_ends(self):
        width, height = WIDTHS[0]
        step = {"width": width, "height": height, "url": f"{self.page_url}?{width}-settle#tasks/match", "probe": probe(SETTLE).replace("@ASK@", deck_kit.ASK_OPENED).replace("@MARK@", MARK).replace("@REFRESH@", json.dumps(self.snapshot()["settings"]["match"]["refresh"])), "shot": str(OUT / f"chromium-{width}-settle.png")}
        with deck_kit.on_opened_ask(self.httpd.hub, MARK, self.finish_jobs):
            data = self.drive([step], None)
        (OUT / "chromium-settle.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["settled"], found)
        self.assertGreater(found["poll"], 0, found)
        self.assertLessEqual(found["asked"], 2, found)
        shown = [href for href, opacity in found["icons"] if opacity >= 0.9]
        self.assertEqual(shown, ["#bi-check-lg"], found)
        self.assertTrue(all(opacity <= 0.1 for href, opacity in found["icons"] if href != "#bi-check-lg"), found)
        self.assertEqual((found["stamps"], found["wide"]), (0, False), found)


if __name__ == "__main__":
    unittest.main()
