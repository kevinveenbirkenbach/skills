from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import time
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import queue_kit
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from test_queue_cards_e2e import FREE, NEEDS

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-299-shots")))
ARRIVING = "q-9"
SKY_HOURS = (12, 0)
SKY_CLOCK = r"""() => {
  const hour = /sky(\d+)/.exec(location.search);
  if (hour) {
    const real = Date.now.bind(Date);
    const day = new Date(real());
    const shift = Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), Number(hour[1])) - real();
    Date.now = () => real() + shift;
  }
}"""
PHASES = 8
EDGE_POINTS = 8
LUMA = (0.2126, 0.7152, 0.0722)
LUMA_TOLERANCE = 12
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CHANNELS = {2: 3, 6: 4}
OPEN = """
  await screenShown(8000);
  await queuePage();
  const card = (id) => document.querySelector(`#main .queue-tab .queue-cards [data-job="${id}"]`);
  if (!(await until(() => card("q-1") && card("q-3"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const sample = async (nodes, ms) => {
    const rows = [];
    const end = performance.now() + ms;
    do {
      rows.push(nodes().map((node) => {
        const look = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return node.isConnected ? {x: box.left, top: box.top, opacity: Number(look.opacity), transform: look.transform, filter: look.filter, shadow: look.boxShadow} : null;
      }));
      await new Promise((done) => requestAnimationFrame(done));
    } while (performance.now() < end);
    return rows;
  };
  const inside = (rows) => rows.every((row) => row.every((one) => !one || ((one.shadow === "none" || one.shadow.includes("inset")) && one.transform === "none")));
  const heartbeat = () => {
    const old = new CSSStyleSheet();
    old.replaceSync(`@keyframes spill { 0%, 42%, 100% { transform: scale(1); box-shadow: 0 0 4px 0 var(--beat); } 10%, 30% { transform: scale(1.025); box-shadow: 0 0 12px 3px var(--beat); } }
      #main .queue-card.is-working { animation-name: spill !important; }`);
    const sheets = document.adoptedStyleSheets;
    document.adoptedStyleSheets = [...sheets, old];
    return () => {
      document.adoptedStyleSheets = sheets;
    };
  };
"""
MINI = """(async () => {@HELPERS@@OPEN@
  const look = (node) => ({parts: all("[data-mini]", node).map((part) => part.dataset.mini), extra: all(".queue-slider, .cmd-chip, .queue-eta, .queue-ring, .queue-badge, input[type=range]", node).length,
    tip: node.getAttribute("title"), over: all(":not(.avatar-stamp, .avatar-stamp *)", node).filter((part) => {
      const box = part.getBoundingClientRect();
      const frame = node.getBoundingClientRect();
      return part.getClientRects().length && part.checkVisibility() && (box.left < frame.left - 0.5 || box.right > frame.right + 0.5 || box.top < frame.top - 0.5 || box.bottom > frame.bottom + 0.5);
    }).length});
  const reason = card("q-3").querySelector(".queue-reason");
  const line = getComputedStyle(reason);
  card("q-3").click();
  const sheet = await until(() => document.querySelector("#sheet .queue-sheet"), 8000);
  return {waiting: look(card("q-3")), running: look(card("q-1")), reason: {nowrap: line.whiteSpace, ellipsis: line.textOverflow, title: reason.getAttribute("title")},
    sheet: sheet ? {sliders: all(".queue-slider", sheet).length, times: all("[data-time]", sheet).map((node) => node.dataset.time)} : null};
})()"""
PULSE = """(async () => {@HELPERS@@OPEN@
  const running = () => [card("q-1")];
  const kept = await sample(running, 1300);
  const animation = getComputedStyle(card("q-1")).animationName;
  const undo = heartbeat();
  const spilled = await sample(running, 1300);
  undo();
  return {name: animation, inside: inside(kept), control: inside(spilled)};
})()"""
EDGE = """(async () => {@HELPERS@@OPEN@
  if (@CONTROL@ && !window.e2eUndo) {
    window.e2eUndo = heartbeat();
  }
  const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const colour = (node, token) => {
    const swatch = document.createElement("i");
    swatch.style.color = `var(${token})`;
    node.append(swatch);
    const found = getComputedStyle(swatch).color;
    swatch.remove();
    return found;
  };
  const measure = async () => {
    const node = card("q-1");
    await frames();
    if (!node.isConnected) {
      return null;
    }
    const style = getComputedStyle(node);
    const beat = node.getAnimations().find((one) => one.animationName === style.animationName);
    if (!beat) {
      return {error: `no ${style.animationName} animation on the running card`};
    }
    beat.pause();
    beat.currentTime = @PHASE@ * beat.effect.getComputedTiming().duration;
    await frames();
    if (!node.isConnected) {
      return null;
    }
    const box = node.getBoundingClientRect();
    const reach = parseFloat(style.getPropertyValue("--avatar-ring-reach"));
    if (Number.isNaN(reach)) {
      return {error: "no --avatar-ring-reach on the running card"};
    }
    const stamps = all(".avatar-stamp *", node).map((part) => part.getBoundingClientRect()).filter((one) => one.width > 0 && one.height > 0)
      .map((one) => ({left: one.left - reach * one.width, top: one.top - reach * one.height, right: one.right + reach * one.width, bottom: one.bottom + reach * one.height}));
    return {animation: style.animationName, phase: @PHASE@, mode: document.documentElement.dataset.mode, box: {left: box.left, top: box.top, right: box.right, bottom: box.bottom},
      border: parseFloat(style.borderTopWidth), radius: parseFloat(style.borderTopLeftRadius), scale: box.width / node.offsetWidth,
      shadow: style.boxShadow, beat: colour(node, "--beat"), ok: colour(node, "--ok"), stamps};
  };
  for (let tries = 0; tries < 5; tries += 1) {
    const found = await measure();
    if (found) {
      return found;
    }
    await until(() => card("q-1"), 4000);
  }
  return {error: "the running card redrew under every measurement"};
})()"""
FLOW = """(async () => {@HELPERS@@OPEN@
  const order = () => all("#main .queue-tab .queue-cards > .queue-card").map((node) => node.dataset.job);
  card("q-3").click();
  const fold = await until(() => document.querySelector("#sheet .queue-cancel"), 8000);
  fold.querySelector("summary").click();
  const field = fold.querySelector("input");
  field.value = "frees the slot";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  fold.querySelector("[data-cancel]").click();
  const ghost = await e2eWaits.untilTurned(() => document.querySelector('#main .queue-cards [data-job="q-3"].is-leaving'), 45000, () => painted(1));
  if (!ghost) {
    return {error: "no leaving card", order: order()};
  }
  const before = order();
  const index = before.indexOf("q-3");
  const right = before[index + 1];
  const tracked = () => [card("q-3"), card(right), card("@ARRIVING@")].map((node) => node || document.createElement("i"));
  const rows = await sample(tracked, 1400);
  await need("the row at rest without the cancelled card", () => !card("q-3") && !card("@ARRIVING@").classList.contains("is-arriving"));
  rows.push(...(await sample(tracked, 0)));
  const at = (step, n) => rows[step][n];
  const last = rows.length - 1;
  const third = Math.floor(last / 3);
  const named = ["q-3", right, "@ARRIVING@"];
  const missing = [[0, 0], [third, 0], [0, 1], [last, 1], [0, 2], [last, 2]].filter(([step, n]) => !at(step, n)).map(([step, n]) => `${named[n]} is not in the row at sample ${step} of ${last}`);
  if (missing.length) {
    return {error: missing.join("; "), order: order()};
  }
  const plain = document.createElement("li");
  plain.className = "queue-card";
  document.body.append(plain);
  const still = await sample(() => [plain], 300);
  plain.remove();
  return {before, right, ghost: {start: at(0, 0), mid: at(third, 0)}, neighbour: {start: at(0, 1).x, end: at(last, 1).x}, arriving: {start: at(0, 2), end: at(last, 2)},
    tops: new Set(rows.flatMap((row) => row.slice(0, 2).filter((one) => one && one.opacity > 0).map((one) => Math.round(one.top)))).size,
    gone: !card("q-3"), control: {opacity: still[0][0].opacity, transform: still[0][0].transform}};
})()"""
HOME_WIDGET = """(async () => {@HELPERS@@HOME@
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "stream/queue", w: 12, h: 3}]);
  await go("home");
  const strip = await until(() => document.querySelector('#main .home-tile[data-pin="panel:stream/queue"] .queue-cards'), 8000);
  const box = strip ? strip.closest(".home-tile") : null;
  return box ? {cards: all(".queue-card", box).map((node) => node.dataset.job), extra: all(".queue-head-strip, .queue-menu, .queue-batch, .agent-feedback, .queue-group, h3, h4", box.querySelector(".home-body")).length,
    area: Boolean(box.querySelector('[data-area="Queue strip"] [data-area="Queue cards"]'))} : {error: text(document.getElementById("main"))};
})()"""
FILTER = """(async () => {@HELPERS@@OPEN@
  const ids = () => all("#main .queue-tab .queue-cards > .queue-card:not(.is-leaving)").map((node) => node.dataset.job);
  const shell = () => document.querySelector('#dock-filter details.funnel[data-funnel="page"]');
  const item = () => (Funnel.open(Funnel.VIEW_CAT) ? shell().querySelector(`[data-funnel-widget="rules/queue"][data-section="show"][data-funnel-item="${ViewStore.id("class", "hotfix")}"]`) : null);
  const before = ids();
  const hotfix = await until(item, 4000);
  if (!hotfix) {
    return {error: "no hotfix item in the one filter", before};
  }
  hotfix.click();
  const hidden = await until(() => !ids().includes("q-2") && ids(), 4000);
  (await until(item, 4000)).click();
  const back = await until(() => ids().includes("q-2") && ids(), 4000);
  return {before, hidden, back};
})()"""


def probe(source: str, **marks: str) -> str:
    source = source.replace("@OPEN@", OPEN).replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME).replace("@ARRIVING@", ARRIVING)
    for mark, value in marks.items():
        source = source.replace(f"@{mark}@", value)
    return source


def paeth(left: int, up: int, corner: int) -> int:
    guess = left + up - corner
    return min((abs(guess - left), 0, left), (abs(guess - up), 1, up), (abs(guess - corner), 2, corner))[2]


PNG_FILTERS = (lambda left, up, corner: 0, lambda left, up, corner: left, lambda left, up, corner: up, lambda left, up, corner: (left + up) // 2, paeth)


def png_rows(path: Path, last: int) -> tuple[int, list[bytes]]:
    """Args:
        path: a non-interlaced 8-bit RGB or RGBA PNG, as Chromium's screenshots are.
        last: the last pixel row wanted.

    Returns:
        (channels, rows): the bytes per pixel and the unfiltered rows 0 to last.
    """
    data = path.read_bytes()
    at, header, packed = len(PNG_SIGNATURE), b"", []
    while at < len(data):
        size = int.from_bytes(data[at:at + 4], "big")
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + size]
        header = body if kind == b"IHDR" else header
        packed += [body] if kind == b"IDAT" else []
        at += size + 12
    if data[:len(PNG_SIGNATURE)] != PNG_SIGNATURE or (header[8], header[12]) != (8, 0) or header[9] not in PNG_CHANNELS:
        raise AssertionError(f"{path}: no 8-bit non-interlaced RGB or RGBA PNG")
    channels = PNG_CHANNELS[header[9]]
    stride = int.from_bytes(header[:4], "big") * channels
    raw = zlib.decompress(b"".join(packed))
    rows, above = [], bytearray(stride)
    for y in range(last + 1):
        start = y * (stride + 1)
        pick, line = PNG_FILTERS[raw[start]], bytearray(raw[start + 1:start + 1 + stride])
        for x in range(stride):
            left, corner = (line[x - channels], above[x - channels]) if x >= channels else (0, 0)
            line[x] = (line[x] + pick(left, above[x], corner)) & 255
        rows.append(bytes(line))
        above = line
    return channels, rows


def spaced(start: float, end: float) -> list[int]:
    return [round(start + (end - start) * (at + 0.5) / EDGE_POINTS) for at in range(EDGE_POINTS)]


def stamped(x: int, y: int, stamps: list[dict]) -> bool:
    """Args:
        x, y: a pixel of the screenshot.
        stamps: the boxes the probe found under the card's avatar stamp, its rings' reach included.

    Returns:
        Whether the pixel lies under one of them.
    """
    return any(stamp["left"] <= x <= stamp["right"] and stamp["top"] <= y <= stamp["bottom"] for stamp in stamps)


def edge_pixels(shot: Path, found: dict) -> list[tuple[int, ...] | None]:
    """Args:
        shot: the screenshot taken right after the EDGE probe.
        found: the probe's answer: the card's border box, border width, corner radius, scale and the boxes of its avatar stamp.

    Returns:
        The RGB of the first pixel inside the border at EDGE_POINTS places along each side, the rounded corners left out,
        None at a place under the avatar stamp.
    """
    box, inset = found["box"], found["border"] * found["scale"]
    skip = found["radius"] * found["scale"] + inset
    xs, ys = spaced(box["left"] + skip, box["right"] - skip), spaced(box["top"] + skip, box["bottom"] - skip)
    top, bottom = math.floor(box["top"] + inset), math.ceil(box["bottom"] - inset) - 1
    left, right = math.floor(box["left"] + inset), math.ceil(box["right"] - inset) - 1
    points = [(x, top) for x in xs] + [(x, bottom) for x in xs] + [(left, y) for y in ys] + [(right, y) for y in ys]
    channels, rows = png_rows(shot, max(y for _, y in points))
    return [None if stamped(x, y, found["stamps"]) else tuple(rows[y][x * channels:x * channels + 3]) for x, y in points]


def luma(pixel: tuple[int, ...]) -> float:
    return sum(weight * value for weight, value in zip(LUMA, pixel, strict=True))


def faults(pixels: list[tuple[int, ...] | None], reference: list[tuple[int, ...] | None]) -> list[int]:
    """Returns:
        The places sampled in both whose pixel is no longer green or darker than the reference pixel at the same place.
    """
    return [at for at, (pixel, base) in enumerate(zip(pixels, reference, strict=True)) if pixel and base and (pixel[1] <= max(pixel[0], pixel[2]) or luma(pixel) < luma(base) - LUMA_TOLERANCE)]


def sides(pixels: list[tuple[int, ...] | None]) -> list[int]:
    """Returns:
        Per side of the card (top, bottom, left, right) how many of its places were sampled.
    """
    return [sum(pixel is not None for pixel in pixels[at:at + EDGE_POINTS]) for at in range(0, len(pixels), EDGE_POINTS)]


def shadow_size(shadow: str) -> float:
    return sum(float(number) for number in re.findall(r"(-?[\d.]+)px", shadow)[2:4])


def shadow_colour(shadow: str) -> str:
    found = re.match(r"rgba?\([^)]*\)", shadow)
    return found.group(0) if found else ""


GONE = ("q-3",)


def rows(cancelled: bool, gone: tuple[str, ...]) -> list[dict]:
    """Args:
        cancelled: whether gone left the queue and ARRIVING joined it.
        gone: the jobs the cancel takes, q-3 with any other that leaves too.

    Returns:
        The fixture rows with needs and free on each, learned values on q-3, q-3 between q-2 and q-4, and after the
        cancel gone is gone and ARRIVING waits last.
    """
    places = {"q-2": 1, "q-3": 2, "q-4": 3}
    shown = [{**row, "needs": NEEDS, "free": FREE, **({"position": places[row["id"]]} if row["id"] in places else {}),
              **({"learning": {"values": {"cpu": {"learned": 30, "effective": 30}}}} if row["id"] == "q-3" else {})} for row in queue_kit.waiting_rows()]
    if cancelled:
        shown = [row for row in shown if row["id"] not in gone] + [{**shown[-1], "id": ARRIVING, "position": 4}]
    return shown


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueMini(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        self.write_rows(False, GONE)
        self.page_url = f"http://localhost:{self.port}/"

    def write_rows(self, cancelled: bool, gone: tuple[str, ...]) -> None:
        shown = self.script.parent / "rows.json"
        written = shown.with_suffix(".new")
        written.write_text(json.dumps(rows(cancelled, gone)), encoding="utf-8")
        written.replace(shown)
        self.httpd.hub.queue_order.stale()

    def step(self, name: str, source: str, hash_: str = "rules") -> dict:
        return {"width": 1366, "height": 768, "url": f"{self.page_url}?{name}#{hash_}", "probe": source, "shot": str(OUT / f"chromium-1366-queue-{name}.png")}

    def test_a_mini_card_holds_its_six_parts_inside_its_frame_and_the_rest_in_its_tooltip_and_sheet(self):
        found = self.drive([self.step("mini", probe(MINI))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["waiting"]["parts"], ["face", "title", "dot", "bar", "reason", "start"])
        self.assertEqual(found["running"]["parts"], ["face", "title", "dot", "bar", "reason"])
        self.assertEqual((found["waiting"]["extra"], found["running"]["extra"], found["waiting"]["over"], found["running"]["over"]), (0, 0, 0, 0))
        self.assertIn("Kind ", found["waiting"]["tip"])
        self.assertEqual((found["reason"]["nowrap"], found["reason"]["ellipsis"]), ("nowrap", "ellipsis"))
        self.assertTrue(found["reason"]["title"])
        self.assertEqual(found["sheet"], {"sliders": 4, "times": ["queued", "since", "eta"]})

    def test_the_running_pulse_stays_inside_the_border_and_the_global_heartbeat_would_not(self):
        found = self.drive([self.step("pulse", probe(PULSE))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["name"], "lub-dub-glow")
        self.assertTrue(found["inside"], found)
        self.assertFalse(found["control"], found)

    def test_the_running_pulse_keeps_the_cards_own_green_along_the_inner_border_at_every_phase_under_a_day_and_a_night_sky_and_the_global_heartbeat_would_not(self):
        runs = [(hour, control, at / PHASES) for hour in SKY_HOURS for control in (False, True) for at in range(PHASES)]
        steps = [self.step(f"edge-sky{hour}-{'glow' if control else 'pulse'}-{phase:.3f}", probe(EDGE, PHASE=str(phase), CONTROL=json.dumps(control))) for hour, control, phase in runs]
        steps = [step if at % (2 * PHASES) == 0 else {**step, "url": None, "wait": 0} for at, step in enumerate(steps)]
        data = self.drive(steps, None, init=SKY_CLOCK)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
        found = [{**result, "pixels": edge_pixels(Path(step["shot"]), result)} for step, result in zip(steps, data["results"], strict=True)]
        modes = set()
        for at, hour in enumerate(SKY_HOURS):
            pulse, glow = found[2 * PHASES * at:2 * PHASES * at + PHASES], found[2 * PHASES * at + PHASES:2 * PHASES * (at + 1)]
            modes |= {one["mode"] for one in pulse}
            reference = min(pulse, key=lambda one: shadow_size(one["shadow"]))["pixels"]
            for one in pulse:
                with self.subTest(hour=hour, phase=one["phase"]):
                    self.assertIn("inset", one["shadow"], one)
                    self.assertEqual((one["beat"], shadow_colour(one["shadow"])), (one["ok"], one["ok"]), one)
                    self.assertTrue(one["stamps"] and all(sides(one["pixels"])), one)
                    self.assertEqual(faults(one["pixels"], reference), [], one)
            with self.subTest(hour=hour, part="global heartbeat"):
                self.assertTrue(any(faults(one["pixels"], reference) for one in glow), glow)
        self.assertEqual(len(modes), len(SKY_HOURS), modes)

    def test_a_cancelled_card_slides_out_left_and_fades_while_the_row_closes_up_and_a_new_one_slides_in_from_the_right(self):
        def cancelled() -> None:
            if queue_kit.queue_jobs(self):
                self.write_rows(True, GONE)

        self.beside(cancelled)
        found = self.drive([self.step("flow", probe(FLOW))], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        ghost, neighbour, arriving = found["ghost"], found["neighbour"], found["arriving"]
        self.assertGreater(ghost["start"]["opacity"], ghost["mid"]["opacity"])
        self.assertLess(ghost["mid"]["x"], ghost["start"]["x"])
        self.assertLess(neighbour["end"], neighbour["start"] - 100)
        self.assertEqual(found["tops"], 1)
        self.assertTrue(found["gone"], found)
        self.assertLess(arriving["start"]["opacity"], 1)
        self.assertIn("grayscale", arriving["start"]["filter"])
        self.assertNotEqual(arriving["start"]["transform"], "none")
        self.assertEqual((arriving["end"]["opacity"], arriving["end"]["transform"], arriving["end"]["filter"]), (1, "none", "none"))
        self.assertEqual(found["control"], {"opacity": 1, "transform": "none"})

    def test_a_card_that_left_the_row_while_it_was_watched_is_named(self):
        self.beside(lambda: queue_kit.queue_jobs(self) and self.write_rows(True, ("q-3", "q-4")))
        found = self.drive([self.step("missing", probe(FLOW))], self.authenticator())["results"][0]
        self.assertRegex(found.get("error", ""), r"^q-4 is not in the row at sample (\d+) of \1$", found)

    def test_a_queue_list_read_while_it_is_written_anew_is_whole(self):
        shown = self.script.parent / "rows.json"
        with shown.open("rb", buffering=0) as reader:
            before = reader.read(1)
            self.write_rows(True, GONE)
            before += reader.read()
        self.assertEqual((json.loads(before), json.loads(shown.read_bytes())), (rows(False, GONE), rows(True, GONE)))

    def test_the_pinned_queue_widget_holds_only_the_cards_strip(self):
        found = self.drive([self.step("home", probe(HOME_WIDGET), "stream")], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["cards"], ["q-1", "q-2", "q-3", "q-4"])
        self.assertEqual((found["extra"], found["area"]), (0, True))

    def test_the_one_filter_hides_a_kind_on_the_queue_page_and_shows_it_again(self):
        found = self.drive([self.step("filter", probe(FILTER))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn("q-2", found["before"])
        self.assertEqual(found["hidden"], [job for job in found["before"] if job != "q-2"])
        self.assertEqual(found["back"], found["before"])


if __name__ == "__main__":
    unittest.main()
