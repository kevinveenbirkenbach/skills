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
from test_hub_queue_overlay import board_council

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-240-shots")))
LOG = "q-1-1700000000000000001"
SECRET = "plain-secret-words"
NEEDS = {"cpu_percent": 30, "ram_bytes": 4_000_000_000, "disk_bytes": 1_000_000_000}
FREE = {"cpu_percent": 31, "ram_bytes": 3_000_000_000, "disk_bytes": 50_000_000_000}
OPEN = """
  await screenShown(8000);
  await queuePage();
  const card = (id) => document.querySelector(`#main .queue-tab .queue-cards [data-job="${id}"]`);
  const order = () => all("#main .queue-tab .queue-cards > .queue-card").map((node) => node.dataset.job);
  const signs = [];
  const tails = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    if (String(path) === "/api/queue/log/tail") {
      tails.push(Date.now());
    }
    return send(path, init);
  };
  if (!(await until(() => card("q-1") && card("q-3"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
"""
DRAG = """(async () => {@HELPERS@@OPEN@
  const before = order();
  const data = new DataTransfer();
  card("q-3").dispatchEvent(new DragEvent("dragstart", {bubbles: true, dataTransfer: data}));
  card("q-4").dispatchEvent(new DragEvent("dragover", {bubbles: true, cancelable: true, dataTransfer: data}));
  card("q-4").dispatchEvent(new DragEvent("drop", {bubbles: true, cancelable: true, dataTransfer: data}));
  const after = await until(() => order().indexOf("q-3") < order().indexOf("q-4") && order(), @WAIT@);
  return {before, after: after || order(), signs};
})()"""
TAIL = """(async () => {@HELPERS@@OPEN@
  card("q-1").click();
  const box = await until(() => document.querySelector("#sheet .queue-tail"), 8000);
  const shown = await until(() => box && box.textContent.includes("token=") && box.textContent, 8000);
  await need("a second read of the tail while the sheet is open", () => tails.length >= 2);
  const open = tails.length;
  const cancel = Boolean(document.querySelector("#sheet .queue-cancel"));
  const badge = text(document.querySelector("#sheet .queue-badge"));
  document.querySelector('#sheet [aria-label="Close"]').click();
  await dwell(4500, "a tail that went on would be read twice more, once every 2 s");
  return {shown, open, closed: tails.length - open, cancel, badge};
})()"""
CANCEL = """(async () => {@HELPERS@@OPEN@
  card("q-3").click();
  const fold = await until(() => document.querySelector("#sheet .queue-cancel"), 8000);
  fold.querySelector("summary").click();
  const go = fold.querySelector("[data-cancel]");
  const field = fold.querySelector("input");
  const idle = go.disabled;
  field.value = "frees the slot";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const typed = go.disabled;
  go.click();
  const gone = await until(() => !card("q-3"), 45000);
  return {idle, typed, signs, gone: Boolean(gone)};
})()"""
ROW = """(async () => {@HELPERS@@OPEN@
  const cards = all("#main .queue-tab .queue-cards > .queue-card");
  const tops = new Set(cards.map((node) => Math.round(node.getBoundingClientRect().top)));
  const badges = cards.map((node) => [node.dataset.job, node.querySelector(".queue-dot").dataset.state, node.querySelector(".queue-dot").getAttribute("aria-label")]);
  const bars = cards.map((node) => [all(".queue-bar", node).length, (node.getAttribute("title").match(/^(?:CPU|RAM|Disk): needs/gm) || []).length]);
  const titles = cards.map((node) => {
    const look = getComputedStyle(node.querySelector(".queue-headline"));
    return {line: look.whiteSpace === "nowrap" && look.textOverflow === "ellipsis", title: node.getAttribute("title")};
  });
  const strip = document.querySelector("#main .queue-head-strip");
  for (let step = 0; step < 12; step += 1) {
    const beyond = document.querySelector("#main .queue-row .queue-step.is-beyond");
    if (!beyond || getComputedStyle(beyond).visibility === "hidden") {
      break;
    }
    beyond.click();
    await rest();
  }
  const list = document.querySelector("#main .queue-tab .queue-cards");
  const shown = all(":scope > .queue-card", list);
  const box = list.getBoundingClientRect();
  const end = shown[shown.length - 1].getBoundingClientRect();
  return {order: order(), rows: tops.size, badges, bars, titles, next: strip ? strip.dataset.next : null, reached: end.right <= box.right + 1 && end.left >= box.left - 1,
    snap: getComputedStyle(list).scrollSnapType, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
CAROUSEL = """(async () => {@HELPERS@@OPEN@
  const menu = await until(() => document.querySelector("#main .queue-menu"), 8000);
  menu.querySelector("summary").click();
  const checked = () => (document.querySelector('#main .queue-menu input[name="queue-carousel"]:checked') || {}).value || null;
  const first = checked();
  if ("@PICK@") {
    menu.querySelector('input[value="@PICK@"]').click();
  }
  const list = document.querySelector("#main .queue-tab .queue-cards");
  list.dispatchEvent(new PointerEvent("pointerenter"));
  await rest();
  const left = () => document.querySelector("#main .queue-tab .queue-cards").scrollLeft;
  const held = left();
  await dwell(@HOLD@, "a row nothing holds glides one card on every 3 s");
  const still = left() === held;
  list.dispatchEvent(new PointerEvent("pointerleave"));
  return {first, picked: checked(), still};
})()"""


def probe(source: str, **marks: str) -> str:
    source = source.replace("@OPEN@", OPEN).replace("@HELPERS@", base.HELPERS)
    for mark, value in marks.items():
        source = source.replace(f"@{mark}@", value)
    return source


def rows(order: tuple[str, ...]) -> list[dict]:
    """Args:
        order: the waiting ids by position.

    Returns:
        The fixture rows with q-3 and q-4 in one band, needs and free on
        each, the running q-1 naming its log, the waiting ones at their
        position of order.
    """
    shown = []
    for row in queue_kit.waiting_rows():
        if row["id"] in order or row["status"] == "active":
            place = order.index(row["id"]) + 1 if row["id"] in order else row["position"]
            band = "feature" if row["id"] in ("q-3", "q-4") else row["class"]
            shown.append({**row, "position": place, "class": band, "needs": NEEDS, "free": FREE, **({"log": LOG} if row["id"] == "q-1" else {})})
    return sorted(shown, key=lambda row: (row["status"] != "active", row["position"] if isinstance(row["position"], int) else 0))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueCards(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.script = queue_kit.install(self, now)
        council = board_council(now)
        council["queue.json"]["entries"] = [{**entry, "log": LOG} if entry["id"] == "q-1" else entry for entry in council["queue.json"]["entries"]]
        self.write_council(council)
        logs = self.council / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / f"{LOG}.log").write_text("".join(f"step {n}\n" for n in range(300)) + f"token={SECRET}\n", encoding="utf-8")
        self.write_rows(("q-2", "q-4", "q-3"))
        self.page_url = f"http://localhost:{self.port}/"

    def write_rows(self, order: tuple[str, ...]) -> None:
        (self.script.parent / "rows.json").write_text(json.dumps(rows(order)), encoding="utf-8")
        self.httpd.hub.queue_order.stale()

    def step(self, width: int, height: int, name: str, source: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#rules", "probe": source, "shot": str(OUT / f"chromium-{width}-queue-{name}.png")}

    def test_a_drop_inside_the_band_signs_one_move_and_the_new_order_shows_after_the_refresh(self):
        def moved() -> None:
            if queue_kit.queue_jobs(self):
                self.write_rows(("q-2", "q-3", "q-4"))

        self.beside(moved)
        found = self.drive([self.step(1366, 768, "drag", probe(DRAG, WAIT="45000"))], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], ["q-1", "q-2", "q-4", "q-3"])
        self.assertEqual(found["signs"], [[{"kind": "queue", "argv": ["move", "q-3", "--before", "q-4"]}]])
        self.assertEqual(found["after"], ["q-1", "q-2", "q-3", "q-4"])
        self.assertEqual([job["argv"] for job in queue_kit.queue_jobs(self)], [["move", "q-3", "--before", "q-4"]])

    def test_a_cancelled_passkey_leaves_the_order_unchanged(self):
        self.pin()
        found = self.drive([self.step(1366, 768, "drag-cancel", probe(DRAG, WAIT="3000"))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["after"], found["before"])
        self.assertEqual(queue_kit.queue_jobs(self), [])

    def test_a_running_card_opens_the_masked_tail_which_refreshes_while_open_and_stops_when_closed(self):
        found = self.drive([self.step(1366, 768, "tail", probe(TAIL))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn("token=***", found["shown"])
        self.assertNotIn(SECRET, found["shown"])
        self.assertEqual(len(found["shown"].splitlines()), 200)
        self.assertGreaterEqual(found["open"], 2)
        self.assertLessEqual(found["closed"], 1)
        self.assertEqual((found["cancel"], found["badge"]), (False, "▶"))

    def test_cancel_stays_disabled_until_a_reason_is_typed_signs_once_and_the_card_goes(self):
        def cancelled() -> None:
            if queue_kit.queue_jobs(self):
                self.write_rows(("q-2", "q-4"))

        self.beside(cancelled)
        found = self.drive([self.step(1366, 768, "cancel", probe(CANCEL))], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["idle"], found["typed"]), (True, False))
        self.assertEqual(found["signs"], [[{"kind": "queue", "argv": ["cancel", "q-3", "--operator", "--reason", "frees the slot"]}]])
        self.assertTrue(found["gone"], found)

    def test_one_row_with_badges_bars_and_one_line_titles_whose_next_button_reaches_the_last_card(self):
        for width, height in ((1920, 1080), (390, 844)):
            with self.subTest(width=width):
                found = self.drive([self.step(width, height, "row", probe(ROW))], None)["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["order"], ["q-1", "q-2", "q-4", "q-3"])
                self.assertEqual(found["rows"], 1)
                self.assertEqual([badge[1] for badge in found["badges"]], ["running", "waiting", "waiting", "waiting"])
                self.assertEqual(found["badges"][3][2], "Waiting: Position 3 of 3 in the queue")
                self.assertEqual(found["bars"][1:], [[0, 3]] * 3)
                self.assertTrue(all(title["line"] and title["title"] for title in found["titles"]), found["titles"])
                self.assertEqual(found["next"], "q-2")
                self.assertTrue(found["reached"], found)
                self.assertIn("x", found["snap"])
                self.assertFalse(found["wide"])

    def test_the_carousel_is_off_by_default_its_pick_survives_a_reload_and_it_stands_still_on_hover(self):
        steps = [self.step(1366, 768, "carousel-pick", probe(CAROUSEL, PICK="normal", HOLD="3500")), self.step(1366, 768, "carousel-reload", probe(CAROUSEL, PICK="", HOLD="3500"))]
        first, second = self.drive(steps, None)["results"]
        self.assertNotIn("error", first, first)
        self.assertEqual((first["first"], first["picked"], first["still"]), ("off", "normal", True))
        self.assertEqual((second["first"], second["still"]), ("normal", True))


if __name__ == "__main__":
    unittest.main()
