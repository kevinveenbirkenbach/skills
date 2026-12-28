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
import queue_kit
import test_design_standard_e2e as design
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-316-queue-clock-shots")
KIT = """
  const ring = () => document.querySelector(`${QUEUE_PAGE} .queue-clock-ring`);
  const items =() => (ring() ? all(":scope > li:not(.is-leaving)", ring()) : []);
  const itemOf = (id) => (ring() ? ring().querySelector(`:scope > li[data-job="${id}"]`) : null);
  const order = () => items().map((node) => node.dataset.job);
  const angleOf = (node) => {
    const centre = ring().getBoundingClientRect();
    const box = node.getBoundingClientRect();
    const [dx, dy] = [box.left + box.width / 2 - centre.left - centre.width / 2, box.top + box.height / 2 - centre.top - centre.height / 2];
    return (Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360;
  };
  const opacityOf = (node) => Number(getComputedStyle(node).opacity);
  const real = await (await fetch("/api/state", {cache: "no-store"})).json();
  const runner = (real.queue_jobs || []).find((job) => job.status === "active");
  const waiter = (real.queue_jobs || []).find((job) => job.status === "waiting");
  const lens = {jobs: null, closed: -1};
  const pass = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    const response = await pass(input, init);
    const json = (data) => new Response(JSON.stringify(data), {status: 200, headers: {"Content-Type": "application/json"}});
    if (lens.jobs && url.startsWith("/api/match/closed")) {
      return json({closed: lens.closed});
    }
    if (lens.jobs && url.startsWith("/api/state")) {
      return json({...(await response.json()), queue_jobs: lens.jobs});
    }
    return response;
  };
  const ids = (count, from) => Array.from({length: count}, (_, slot) => `c-${slot + (from || 0)}`);
  const show = async (list, held, titles) => {
    lens.jobs = [{...runner, free: {cpu_percent: 35}}, ...list.map((id, slot) => ({...waiter, id, position: slot + 1, override: false, title: (titles || {})[id] || waiter.title,
      reason: (held || []).includes(id) ? "held by barrier q-9" : "waits in line"}))];
    lens.closed -= 1;
    return until(() => JSON.stringify(order()) === JSON.stringify(list), 8000);
  };
  const slots = (count) => items().map((node) => ({id: node.dataset.job, slot: Number(node.dataset.slot), angle: angleOf(node), want: Number(node.dataset.slot) * 360 / count,
    opacity: opacityOf(node), dot: node.classList.contains("is-dot")}));
  const clock = async () => {
    await screenShown(8000);
    await queuePage();
    const button = await until(() => document.querySelector('#main .queue-modes [data-mode="clock"]'), 8000);
    if (button && button.getAttribute("aria-pressed") !== "true") {
      button.click();
    }
    const runningChip = await until(() => document.querySelector('#main .queue-shows [data-show="running"]'), 8000);
    if (runningChip && runningChip.getAttribute("aria-pressed") === "true") {
      runningChip.click();
    }
    return until(ring, 8000);
  };
  const chipOf = (key) => document.querySelector(`#main .queue-shows [data-show="${key}"]`);
  const turning = () => [...ring().children].some((node) => node.getAnimations().some((motion) => motion instanceof CSSTransition));
  const enterFrames = (id, mover) => new Promise((resolve) => {
    const seen = [];
    const watch = new MutationObserver(() => {
      const node = itemOf(id);
      if (!node) {
        return;
      }
      watch.disconnect();
      const begin = performance.now();
      const sample = () => {
        const other = itemOf(mover);
        seen.push({t: Math.round(performance.now() - begin), angle: angleOf(node), opacity: opacityOf(node), mover: other ? angleOf(other) : null});
        if (performance.now() - begin < 1400 || turning()) {
          requestAnimationFrame(sample);
        } else {
          resolve(seen);
        }
      };
      sample();
    });
    watch.observe(ring(), {childList: true});
  });
  const leaveFrames = (id) => new Promise((resolve) => {
    const node = itemOf(id);
    const seen = [];
    const start = performance.now();
    let begin = null;
    const sample = () => {
      const leaving = node.classList.contains("is-leaving");
      if (leaving && begin === null) {
        begin = performance.now();
      }
      if (leaving) {
        seen.push({t: Math.round(performance.now() - begin), present: node.isConnected, angle: node.isConnected ? angleOf(node) : null, opacity: node.isConnected ? opacityOf(node) : null});
      }
      if ((begin !== null && !node.isConnected) || performance.now() - start > 12000) {
        resolve(seen);
        return;
      }
      requestAnimationFrame(sample);
    };
    sample();
  });
"""
REDIRECT = """(async () => {@HELPERS@
  await screenShown(8000);
  const page = await until(() => location.hash === "#tasks/queue" && document.querySelector(QUEUE_PAGE), 8000);
  return {hash: location.hash, page: Boolean(page)};
})()"""
MODES = """(async () => {@HELPERS@
  await screenShown(8000);
  if (!(await queuePage())) {
    return {error: "no Tasks › Queue"};
  }
  const switcher = () => document.querySelector("#main .queue-modes");
  if (!(await until(switcher, 8000))) {
    return {error: "no mode switch"};
  }
  const read = () => all("[data-mode]", switcher()).map((node) => ({id: node.dataset.mode, tag: node.tagName.toLowerCase(), label: node.getAttribute("aria-label"), tip: node.getAttribute("title"),
    icon: Boolean(node.querySelector("svg")), words: text(node), href: node.getAttribute("href"), pressed: node.getAttribute("aria-pressed")}));
  const before = read();
  const speeds = all('#main .queue-menu input[name="queue-carousel"]').map((input) => input.value);
  const pressed = switcher().querySelector('[data-mode="clock"]');
  pressed.focus();
  pressed.click();
  const dial = await until(() => document.querySelector(`${QUEUE_PAGE} .queue-clock-ring`), 8000);
  return {before, speeds, after: read(), dial: Boolean(dial), menu: Boolean(document.querySelector("#main .queue-menu:not([hidden])")), kept: JSON.parse(localStorage.getItem(QueueClock.KEY)),
    focus: pressed.isConnected && document.activeElement === pressed};
})()"""
RUNNING = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  chipOf("running").click();
  const now = Date.now() / 1000;
  const runners = [["r-a", 0.2], ["r-b", 0.9], ["r-c", 0.5]].map(([id, share]) => ({...runner, id, title: id, granted: now - share * 600, p85_s: 600}));
  lens.jobs = [...runners, ...ids(15).map((id, slot) => ({...waiter, id, position: slot + 1, override: false, reason: "waits in line"}))];
  lens.closed -= 1;
  await until(() => items().length === 18, 8000);
  await rest();
  const placed = items().map((node) => ({id: node.dataset.job, angle: angleOf(node), running: node.classList.contains("is-running")}));
  const centre = text(document.querySelector("#main .queue-clock-title"));
  const nulls = [...document.querySelectorAll("#main .queue-clock *")].filter((node) => [...node.childNodes].some((child) => child.nodeType === 3 && child.textContent.trim() === "null"))
    .map((node) => `${node.tagName.toLowerCase()}.${[...node.classList].join(".")}`);
  chipOf("running").click();
  await until(() => items().length === 15, 4000);
  const noRunning = order();
  chipOf("waiting").click();
  await until(() => items().length === 0, 4000);
  const none = order();
  chipOf("running").click();
  await until(() => items().length === 3, 4000);
  const onlyRunning = order();
  const shown = () => document.querySelector("#main .queue-shows").getClientRects().length > 0;
  const switches = {clock: shown()};
  document.querySelector('#main .queue-modes [data-mode="row"]').click();
  await until(() => !shown(), 4000);
  switches.row = shown();
  document.querySelector('#main .queue-modes [data-mode="clock"]').click();
  await until(shown, 4000);
  const want = ViewStore.get("filter.query");
  const stored = await need("the picked statuses in the view the hub keeps", async () => {
    const query = (await (await fetch("/api/view", {cache: "no-store"})).json()).filter.query;
    return query === want && query;
  });
  return {placed, centre, nulls, noRunning, none, onlyRunning, kept: TaskQuery.statusTicks(stored), switches,
    pressed: {running: chipOf("running").getAttribute("aria-pressed"), waiting: chipOf("waiting").getAttribute("aria-pressed")}};
})()"""
SHOWS_RELOADED = """(async () => {@HELPERS@@KIT@
  await screenShown(8000);
  await queuePage();
  await until(ring, 8000);
  await rest();
  const held = (real.queue_jobs || []).filter(QueueTab.held).map((job) => job.id);
  return {pressed: {running: chipOf("running").getAttribute("aria-pressed"), waiting: chipOf("waiting").getAttribute("aria-pressed")}, count: items().filter((node) => node.classList.contains("is-running")).length,
    waiting: items().filter((node) => !node.classList.contains("is-running") && !held.includes(node.dataset.job)).map((node) => node.dataset.job)};
})()"""
RELOADED = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const dial = await until(() => document.querySelector(`${QUEUE_PAGE} .queue-clock-ring`), 8000);
  const clock = document.querySelector('#main .queue-modes [data-mode="clock"]');
  return {dial: Boolean(dial), pressed: clock ? clock.getAttribute("aria-pressed") : null};
})()"""
CLOCK = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  const frame = ring().getBoundingClientRect();
  const dock = document.getElementById("dock");
  const fits = frame.top >= 0 && frame.bottom <= Math.min(innerHeight, dock ? dock.getBoundingClientRect().top : innerHeight);
  ring().scrollIntoView({block: "center"});
  await show(ids(5), ["c-3"]);
  await rest();
  const five = slots(5);
  const running = QueueTab.cards(lens.jobs).find((card) => card.status === "active");
  const centre = {title: text(document.querySelector("#main .queue-clock-title")), want: running ? running.headline : null, load: document.querySelector("#main .queue-clock-load").dataset.load,
    counts: Object.fromEntries(all("#main .queue-clock-count").map((node) => [node.dataset.count, text(node)])),
    tipped: all("#main .queue-clock-count, #main .queue-clock-load").every((node) => node.getAttribute("title"))};
  const entering = enterFrames("c-5", "c-1");
  await show(ids(6), ["c-3"]);
  const enter = await entering;
  const six = slots(6);
  const moving = items().map((node) => getComputedStyle(node)).map((style) => ({property: style.transitionProperty, duration: style.transitionDuration}));
  const leaving = leaveFrames("c-0");
  await show(ids(5, 1), ["c-3"]);
  const leave = await leaving;
  await show(ids(25));
  await rest();
  const dots = {slots: slots(25), dotted: ring().classList.contains("is-dotted")};
  const card = (id) => itemOf(id).querySelector(".queue-clock-card");
  card("c-6").focus();
  await until(() => opacityOf(card("c-6")) >= 0.99, 3000);
  Object.assign(dots, {focused: opacityOf(card("c-6")), other: opacityOf(card("c-7"))});
  card("c-6").blur();
  await show(ids(24));
  await rest();
  return {fits, five, centre, enter, six, moving, leave, dots, cards: slots(24), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
FOCUS = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  await show(ids(5));
  await until(() => items().every((node) => opacityOf(node) >= 0.99), 3000);
  const card = (id) => itemOf(id).querySelector(".queue-clock-card");
  const named = (id, words) => until(() => itemOf(id) && text(itemOf(id).querySelector(".queue-headline")) === words, 8000);
  const kept = card("c-2");
  kept.focus();
  await show(ids(5), [], {"c-3": "Renamed neighbour"});
  const neighbour = {renamed: Boolean(await named("c-3", "Renamed neighbour")), same: card("c-2") === kept, focused: document.activeElement === kept};
  await show(ids(5), [], {"c-3": "Renamed neighbour", "c-2": "Renamed focused"});
  const renamed = Boolean(await named("c-2", "Renamed focused"));
  const replaced = card("c-2");
  return {neighbour, own: {renamed, same: replaced === kept, focused: document.activeElement === replaced}};
})()"""
DOTS = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  await show(ids(25));
  await rest();
  ring().scrollIntoView({block: "center"});
  await rest();
  const box = itemOf("c-6").getBoundingClientRect();
  return {at: [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)]};
})()"""
HOVERED = """(async () => {@HELPERS@
  const ring = document.querySelector(`${QUEUE_PAGE} .queue-clock-ring`);
  const dot =ring.querySelector(':scope > li[data-job="c-6"]');
  const card = dot.querySelector(".queue-clock-card");
  const box = card.getBoundingClientRect();
  return {dot: dot.classList.contains("is-dot"), hovered: dot.matches(":hover"), opacity: Number(getComputedStyle(card).opacity),
    shown: all(":scope > li > .queue-clock-card", ring).filter((node) => Number(getComputedStyle(node).opacity) > 0.01).length,
    inside: box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight};
})()"""
DESIGNED = """(async () => {@HELPERS@@KIT@@DESIGN@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  await show(ids(6), ["c-3"]);
  await rest();
  return {cards: items().length, findings: designFindings()};
})()"""
CALM = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  if (!runner || !waiter) {
    return {error: "no queue fixture"};
  }
  await show(ids(5));
  await rest();
  const entering = enterFrames("c-5", "c-1");
  await show(ids(6));
  const enter = await entering;
  const durations = items().map((node) => getComputedStyle(node).transitionDuration);
  const six = slots(6);
  await show(ids(5, 1));
  return {calm: matchMedia("(prefers-reduced-motion: reduce)").matches, first: enter[0], durations, six, left: Boolean(itemOf("c-0"))};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT).replace("@DESIGN@", design.DESIGN)


def off(angle: float, want: float) -> float:
    """Args:
        angle: a measured angle in degrees clockwise from 12 o'clock.
        want: the angle it should show.

    Returns:
        Their distance around the dial, 0 to 180 degrees.
    """
    return abs((angle - want + 180) % 360 - 180)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueClock(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, name: str, template: str, **extra: object) -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            template: the probe, before probe() fills it.
            extra: driver keys that replace the defaults of a 1366 × 768 step on #tasks/queue.

        Returns:
            One step of the CDP driver.
        """
        return {"width": 1366, "height": 768, "url": f"{self.page_url}?316-{name}#tasks/queue", "probe": probe(template), "shot": str(OUT / f"chromium-{name}.png"), **extra}

    def results(self, name: str, steps: list[dict]) -> list[dict]:
        data = self.drive(steps, None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def assert_slots(self, slots: list[dict], count: int, dots: bool) -> None:
        self.assertEqual([slot["slot"] for slot in slots], list(range(count)), slots)
        for slot in slots:
            self.assertLessEqual(off(slot["angle"], slot["want"]), 2, slot)
            self.assertGreaterEqual(slot["opacity"], 0.99, slot)
            self.assertEqual(slot["dot"], dots, slot)

    def test_chromium_opens_tasks_queue_redirects_the_old_hash_and_keeps_the_picked_mode_over_a_reload(self):
        moved, modes, reloaded = self.results("modes", [self.step("redirect", REDIRECT, url=f"{self.page_url}?316-redirect#rules/queue"), self.step("modes", MODES), self.step("reload", RELOADED)])
        self.assertEqual(moved, {"hash": "#tasks/queue", "page": True})
        self.assertEqual([mode["id"] for mode in modes["before"]], ["row", "clock", "harbour"], modes)
        for mode in modes["before"]:
            self.assertTrue(mode["icon"] and mode["label"] and mode["tip"], mode)
            self.assertEqual(mode["words"], "", mode)
        harbour = modes["before"][2]
        self.assertEqual((harbour["tag"], harbour["href"]), ("a", "#harbour/queue"), harbour)
        self.assertEqual([mode["pressed"] for mode in modes["before"][:2]], ["true", "false"], modes)
        self.assertTrue({"slow", "normal"} <= set(modes["speeds"]), modes)
        self.assertEqual([mode["pressed"] for mode in modes["after"][:2]], ["false", "true"], modes)
        self.assertEqual((modes["dial"], modes["menu"], modes["kept"], modes["focus"]), (True, False, "clock", True), modes)
        self.assertEqual(reloaded, {"dial": True, "pressed": "true"})

    def test_chromium_keeps_the_focused_dial_card_through_a_redraw_and_replaces_only_a_renamed_one(self):
        (found,) = self.results("focus", [self.step("focus", FOCUS)])
        self.assertEqual(found["neighbour"], {"renamed": True, "same": True, "focused": True}, found)
        self.assertEqual(found["own"], {"renamed": True, "same": False, "focused": True}, found)

    def test_chromium_puts_the_running_jobs_before_12_shows_both_switches_in_clock_mode_only_and_keeps_them_over_a_reload(self):
        found, reloaded = self.results("running", [self.step("running", RUNNING), self.step("running-reload", SHOWS_RELOADED)])
        placed = {one["id"]: one for one in found["placed"]}
        self.assertEqual(len(placed), 18, found)
        for slot in range(15):
            with self.subTest(job=f"c-{slot}"):
                self.assertLessEqual(off(placed[f"c-{slot}"]["angle"], slot * 20), 2, placed[f"c-{slot}"])
                self.assertFalse(placed[f"c-{slot}"]["running"])
        for rank, job in enumerate(("r-b", "r-c", "r-a")):
            with self.subTest(job=job):
                self.assertLessEqual(off(placed[job]["angle"], 360 - (rank + 1) * 20), 2, placed[job])
                self.assertTrue(placed[job]["running"])
        self.assertIn(found["centre"], ("r-a", "r-b", "r-c"), found)
        self.assertEqual(found["nulls"], [], found)
        self.assertEqual((found["noRunning"], found["none"], sorted(found["onlyRunning"])), ([f"c-{slot}" for slot in range(15)], [], ["r-a", "r-b", "r-c"]), found)
        self.assertEqual((found["kept"], found["pressed"]), (["open", "work", "waits", "ended", "running", "held", "failed"], {"running": "true", "waiting": "false"}), found)
        self.assertEqual(found["switches"], {"clock": True, "row": False}, found)
        self.assertEqual(reloaded["pressed"], {"running": "true", "waiting": "false"}, reloaded)
        self.assertTrue(reloaded["count"] >= 1 and not reloaded["waiting"], reloaded)

    def test_chromium_turns_the_clock_cards_in_and_out_past_12_glides_on_n_and_dots_them_above_24(self):
        (found,) = self.results("clock", [self.step("clock", CLOCK)])
        self.assertTrue(found["fits"], found)
        self.assert_slots(found["five"], 5, False)
        centre = found["centre"]
        self.assertTrue(centre["want"], centre)
        self.assertEqual((centre["title"], centre["load"], centre["counts"], centre["tipped"]), (centre["want"], "65", {"running": "1", "waiting": "4", "held": "1"}, True), centre)
        enter = found["enter"]
        first, last = enter[0], enter[-1]
        self.assertLessEqual(off(first["angle"], 0), 3, first)
        self.assertLessEqual(first["opacity"], 0.05, first)
        self.assertLessEqual(off(last["angle"], 300), 2, last)
        self.assertGreaterEqual(last["opacity"], 0.99, last)
        movers = [frame["mover"] for frame in enter]
        self.assertLessEqual(off(movers[0], 72), 3, movers)
        self.assertLessEqual(off(movers[-1], 60), 2, movers)
        self.assertTrue(any(61.5 < mover < 70.5 for mover in movers), movers)
        self.assert_slots(found["six"], 6, False)
        for style in found["moving"]:
            self.assertIn("transform", style["property"].split(", "), style)
            self.assertTrue(any(float(part.rstrip("s")) > 0 for part in style["duration"].split(", ")), style)
        leave = found["leave"]
        shown = [frame for frame in leave if frame["present"]]
        self.assertTrue(shown and not leave[-1]["present"], leave)
        self.assertLessEqual(len(leave), 96, leave)
        self.assertGreaterEqual(shown[0]["opacity"], 0.75, shown)
        self.assertLessEqual(shown[-1]["opacity"], 0.25, shown)
        self.assertTrue(any(180 < frame["angle"] < 320 for frame in shown), shown)
        self.assertTrue(found["dots"]["dotted"], found["dots"])
        self.assert_slots(found["dots"]["slots"], 25, True)
        self.assertGreaterEqual(found["dots"]["focused"], 0.99, found["dots"])
        self.assertLessEqual(found["dots"]["other"], 0.01, found["dots"])
        self.assert_slots(found["cards"], 24, False)
        self.assertFalse(found["wide"])

    def test_chromium_opens_the_card_of_a_hovered_dot(self):
        (measured,) = self.results("dots", [self.step("dots", DOTS)])
        dots, hovered = self.results("hover", [self.step("dots", DOTS), {"width": 1366, "height": 768, "hover": measured["at"], "probe": probe(HOVERED), "shot": str(OUT / "chromium-1366-hover.png")}])
        self.assertEqual(dots["at"], measured["at"])
        self.assertEqual({key: hovered[key] for key in ("dot", "hovered", "shown", "inside")}, {"dot": True, "hovered": True, "shown": 1, "inside": True}, hovered)
        self.assertGreaterEqual(hovered["opacity"], 0.99, hovered)

    def test_chromium_keeps_the_clock_inside_its_frame_with_symbols_and_tooltips_at_900_and_1440(self):
        for found in self.results("design", [self.step(f"design-{width}", DESIGNED, width=width, height=height) for width, height in design.WIDTHS]):
            self.assertEqual((found["cards"], found["findings"]), (6, []), found)

    def test_chromium_places_the_cards_without_motion_under_reduced_motion(self):
        (found,) = self.results("calm", [self.step("calm", CALM, media=[{"name": "prefers-reduced-motion", "value": "reduce"}])])
        self.assertTrue(found["calm"], found)
        self.assertLessEqual(off(found["first"]["angle"], 300), 2, found)
        self.assertLessEqual(off(found["first"]["mover"], 60), 2, found)
        self.assertGreaterEqual(found["first"]["opacity"], 0.99, found)
        self.assertTrue(all(float(part.rstrip("s")) == 0 for duration in found["durations"] for part in duration.split(", ")), found)
        self.assert_slots(found["six"], 6, False)
        self.assertFalse(found["left"], found)


if __name__ == "__main__":
    unittest.main()
