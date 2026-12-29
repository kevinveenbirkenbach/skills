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

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-317-motion-shots")
REPOS = {"keel": "e2e/keel", "hull": "e2e/hull", "masts": "e2e/masts", "sails": "e2e/sails", "sailed": "e2e/sailed"}
LENS = {
    "nodes": [{"id": "e2e-ann", "kind": "session", "label": "Ann"}, {"id": "e2e-cid", "kind": "session", "label": "Cid"}],
    "presence": {"e2e-ann": "working", "e2e-cid": "alive"},
    "tasks": [{"task": f"e2e-{name}", "worker": "Ann", "repo": repo, "ended": None, "kind": "work"} for name, repo in REPOS.items()],
}
INIT = """() => {
  const NOON = 12;
  Date.prototype.getHours = () => NOON;
  const lens = @LENS@;
  const repos = @REPOS@;
  const now = Date.now() / 1000;
  const green = (ts) => ({state: "green", ts});
  window.harbourLens = {
    radio: [], mail: [], grants: [], jobs: [], cards: 0, cpu: null, freeze: false, last: {}, reads: 0,
    releases: {
      [repos.keel]: {merged: [now - 500], changelog: [], gates: [], ci: null, tags: []},
      [repos.hull]: {merged: [now - 500, now - 400, now - 300], changelog: [], gates: [], ci: null, tags: []},
      [repos.masts]: {merged: [now - 500, now - 450], changelog: [now - 100], gates: [], ci: null, tags: []},
      [repos.sails]: {merged: [now - 500, now - 450], changelog: [now - 100], gates: [[now - 50, true]], ci: green(now - 40), tags: []},
      [repos.sailed]: {merged: [now - 900, now - 850], changelog: [now - 800], gates: [[now - 700, true]], ci: green(now - 650), tags: [[now - 600, "0.9.0"]]},
    },
  };
  window.harbourFrames = 0;
  window.harbourFrameTimes = [];
  window.harbourAsked = 0;
  const frame = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (callback) => {
    window.harbourAsked += callback && callback.name === "harbourFrame" ? 1 : 0;
    return frame(callback);
  };
  const pass = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    const harbour = url.startsWith("/api/harbour") && !url.startsWith("/api/harbour/");
    const kind = harbour ? "harbour" : url.startsWith("/api/state") ? "state" : null;
    if (!kind) {
      return pass(input, init);
    }
    const held = window.harbourLens;
    const reply = (body) => new Response(body, {status: 200, headers: {"Content-Type": "application/json"}});
    if (held.freeze && held.last[kind]) {
      return reply(held.last[kind]);
    }
    const real = await (await pass(input, init)).json();
    const merged = harbour ? {...real, releases: held.releases, cpu: held.cpu || real.cpu}
      : {...real, graph: {...(real.graph || {}), everyone: [...((real.graph || {}).everyone || []), ...lens.nodes]}, presence: {...(real.presence || {}), ...lens.presence},
        tasks: lens.tasks, queue_jobs: [], radio: held.radio, mail: held.mail, grants: held.grants, jobs: held.jobs, badges: {...(real.badges || {}), tasks: held.cards}};
    held.last[kind] = JSON.stringify(merged);
    held.reads += harbour ? 1 : 0;
    return reply(held.last[kind]);
  };
  const spy = window.setInterval(() => {
    if (typeof HarbourRegistry === "object") {
      window.clearInterval(spy);
      HarbourRegistry.register("event", {id: "e2e-scene", on: "scene", run: ({scene}) => {
        window.harbourSeen = scene;
      }});
      HarbourRegistry.register("tween", {id: "e2e-spin", at: (sprite) => (window.harbourSpin && window.harbourSeen && sprite.id === window.harbourSeen.sprites[0].id ? {dx: 0} : null)});
      HarbourRegistry.register("layer", {id: "e2e-count", depth: 0, draw: () => {
        window.harbourFrames += 1;
        window.harbourFrameTimes.push(performance.now());
        const end = performance.now() + (window.harbourBusy || 0);
        while (performance.now() < end) {
          Math.sqrt(end);
        }
      }});
    }
  }, 5);
}"""
KIT = """
  const repos = @REPOS@;
  const screen = () => document.querySelector("#main .harbour-screen");
  const held = () => window.harbourLens;
  const engine = () => HarbourEngine.page();
  const view = () => HarbourEngine.view(engine(), Date.now() / 1000, {calm: false, detail: HarbourPace.TOP});
  const figure = (key) => (window.harbourSeen ? window.harbourSeen.entities.find((one) => one.kind === "worker" && one.principals[0] === key) || null : null);
  const quiet = () => e2eWaits.until(async () => {
    const from = window.harbourFrames;
    await rest();
    await painted(60, "a harbour that still moved would have painted");
    return window.harbourFrames === from && "settled";
  }, 15000);
  const ready = async () => {
    await screenShown(8000);
    const seeded = await until(() => figure("e2e-ann") && figure("e2e-cid") && engine() && engine().anchors && engine().history && view().ships.get(repos.sails), 30000);
    await quiet();
    return Boolean(seeded);
  };
  const flight = (p) => {
    const ann = figure("e2e-ann").box;
    const cid = figure("e2e-cid").box;
    const [w, h] = HARBOUR_SPRITES.sprites.find((one) => one.name === "mailbox").world;
    const from = {x: ann.x + ann.w / 2, y: ann.y + ann.h / 3};
    const to = {x: cid.x - w - 0.05 + w / 2, y: cid.y + cid.h - h / 2};
    const eased = p * p * (3 - 2 * p);
    const lift = Math.min(6, 0.3 * Math.hypot(to.x - from.x, to.y - from.y)) * 4 * p * (1 - p);
    return {ex: from.x + (to.x - from.x) * eased, ey: from.y + (to.y - from.y) * eased - lift};
  };
  const post = (extra) => ({ts: Date.now() / 1000, class: "post", from: "Ann", source: "e2e-ann", to: ["Cid"], targets: ["e2e-cid"], text: "Harbour post\\nsecond line", readers: [], ...extra});
  const letter = (ts) => {
    const item = view().items.find((one) => one.carrier === "letter" && one.to === "e2e-cid" && (ts === undefined || one.ts === ts));
    return item ? {p: item.p, x: item.x, y: item.y, icon: item.icon, ...flight(item.p)} : null;
  };
  const unread = () => (view().mail === null ? "unknown" : view().mail.get("e2e-cid"));
  const count = async (span) => {
    const [start, from] = [window.harbourFrames, performance.now()];
    await painted(span, "the paintings in this span are counted");
    return {drawn: window.harbourFrames - start, seconds: (performance.now() - from) / 1000};
  };
  const ticks = (left) => new Promise((resolve) => {
    const tick = () => (left <= 1 ? resolve() : ((left -= 1), window.requestAnimationFrame(tick)));
    window.requestAnimationFrame(tick);
  });
"""
FROZEN = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const reads = held().reads;
  const reread = await until(() => held().reads > reads && "reread", 25000);
  await quiet();
  held().freeze = true;
  const settled = reread && (await quiet());
  const mark = window.harbourFrames;
  const from = performance.now();
  await dwell(60000, "a fixed state has to stay without a frame for a whole minute");
  const still = window.harbourFrames - mark;
  const at = window.harbourFrameTimes.slice(mark).map((time) => Math.round(time - from));
  const items = view().items.length;
  held().radio = [post({})];
  held().freeze = false;
  const moved = await until(() => letter() && window.harbourFrames > mark + still && "moved", 20000);
  return {settled, still, at, items, moved};
})()"""
CARRIERS = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const sent = Date.now() / 1000;
  held().radio = [post({ts: sent})];
  const first = await until(() => letter(sent), 20000);
  const later = await until(() => {
    const one = letter(sent);
    return one && first && one.p > first.p && one;
  }, 5000);
  held().mail = [post({ts: sent})];
  const raised = await until(() => unread() === 1 && 1, 25000);
  held().mail = [post({ts: sent, readers: [{session: "e2e-cid", name: "Cid", read: Date.now() / 1000}]})];
  const lowered = await until(() => unread() === 0 && "lowered", 25000);
  held().mail = null;
  const unknown = await until(() => unread() === "unknown" && "unknown", 25000);
  return {first, later, raised, lowered, unknown, symbol: Boolean(first && document.getElementById(first.icon))};
})()"""
SHIPS = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const ship = (repo) => {
    const one = view().ships.get(repo);
    return one ? [one.stage.milestone, one.stage.sprite, one.departure ? one.departure.version : null] : null;
  };
  const shown = Object.fromEntries(Object.entries(repos).map(([name, repo]) => [name, ship(repo)]));
  held().releases[repos.sails].tags = [[Date.now() / 1000 - 30, "1.2.3"]];
  const sailing = await until(() => ship(repos.sails)[2] === "1.2.3" && ship(repos.sails), 45000);
  const sailed = await until(() => ship(repos.sails)[2] === null && ship(repos.sails)[0] === null && ship(repos.sails), 20000);
  const known = held().releases;
  const marked = () => document.querySelector("#main .harbour-unknown:not([data-vanishing])");
  held().releases = null;
  const unknown = await until(() => view().ships.get(repos.masts).unknown && marked() && marked().getAttribute("aria-label") && ship(repos.masts), 45000);
  held().releases = known;
  const back = await until(() => !view().ships.get(repos.masts).unknown && !marked() && "known", 45000);
  return {shown, sailing, sailed, unknown, back};
})()"""
REPLAY = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const ts = Math.floor(Date.now() / 1000) - 600;
  held().radio = [post({ts})];
  const listed = await until(() => engine().history.events.some((event) => event.ts === ts) && "listed", 20000);
  const live = view().items.filter((item) => item.ts === ts).length;
  const scrub = document.querySelector("#main .harbour-replay-time");
  const replayed = [];
  for (const offset of [15, 30, 45]) {
    const mark = window.harbourFrames;
    scrub.value = String(ts + offset);
    scrub.dispatchEvent(new Event("input", {bubbles: true}));
    const drawn = await until(() => window.harbourFrames > mark && "drawn", 5000);
    replayed.push({offset, drawn, mode: engine().clock.mode, at: engine().clock.at - ts, letter: letter(ts)});
  }
  document.querySelector("#main .harbour-replay button[aria-label='Live']").click();
  const back = await until(() => engine().clock.mode === "live" && "live", 5000);
  return {listed, live, replayed, back, labelled: Boolean(scrub.getAttribute("aria-label") && (scrub.getAttribute("data-tip") || scrub.getAttribute("title") || scrub.getAttribute("data-full-title")))};
})()"""
PACE = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  window.harbourSpin = true;
  const spun = window.harbourFrames;
  document.dispatchEvent(new Event("visibilitychange"));
  const moving = await until(() => window.harbourFrames - spun >= 3 && "moving", 5000);
  const shown = await count(120);
  Object.defineProperty(document, "hidden", {configurable: true, get: () => true});
  document.dispatchEvent(new Event("visibilitychange"));
  await ticks(3);
  const [asked, drawn] = [window.harbourAsked, window.harbourFrames];
  await painted(60, "a hidden harbour that went on would have asked or painted");
  const hidden = {asked: window.harbourAsked - asked, frames: window.harbourFrames - drawn};
  delete document.hidden;
  document.dispatchEvent(new Event("visibilitychange"));
  const back = await until(() => window.harbourFrames > drawn + hidden.frames && "back", 5000);
  held().cpu = {cpu: 99, upper: 10};
  const hot = await until(() => HarbourPace.page.step === 1000 / HarbourPace.HOT_FPS && "hot", 45000);
  const throttled = await count(120);
  held().cpu = null;
  window.harbourBusy = 60;
  const none = await until(() => HarbourPace.detail(HarbourPace.page, performance.now()) === 0 && "0", 8000);
  window.harbourBusy = 0;
  window.harbourSpin = false;
  return {moving, shown, hidden, back, hot, throttled, none};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT).replace("@REPOS@", json.dumps(REPOS))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHarbourMotion(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def step(self, name: str, template: str) -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            template: the probe, before probe() fills it.

        Returns:
            One 1366 x 768 step of the CDP driver on #harbour.
        """
        return {"width": 1366, "height": 768, "url": f"{self.base}?317-motion-{name}#harbour", "probe": probe(template), "shot": str(OUT / f"chromium-{name}.png")}

    def result(self, name: str, template: str) -> dict:
        data = self.drive([self.step(name, template)], None, init=INIT.replace("@LENS@", json.dumps(LENS)).replace("@REPOS@", json.dumps(REPOS)))
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        (found,) = data["results"]
        self.assertIsInstance(found, dict, data["results"])
        self.assertNotIn("error", found, found)
        return found

    def assert_on_arc(self, item: dict) -> None:
        self.assertAlmostEqual(item["x"], item["ex"], places=6, msg=item)
        self.assertAlmostEqual(item["y"], item["ey"], places=6, msg=item)

    def test_chromium_draws_no_frame_for_a_minute_on_a_fixed_state_and_moves_again_for_a_planted_post(self):
        found = self.result("frozen", FROZEN)
        self.assertEqual(found["settled"], "settled")
        self.assertEqual((found["still"], found["items"]), (0, 0), found)
        self.assertEqual(found["moved"], "moved", found)

    def test_chromium_flies_a_new_post_on_its_arc_and_raises_the_flag_until_read_or_unknown(self):
        found = self.result("carriers", CARRIERS)
        first, later = found["first"], found["later"]
        self.assertTrue(first and later, found)
        self.assertLess(first["p"], later["p"])
        self.assert_on_arc(first)
        self.assert_on_arc(later)
        self.assertTrue(found["symbol"], first["icon"])
        self.assertEqual((found["raised"], found["lowered"], found["unknown"]), (1, "lowered", "unknown"), found)

    def test_chromium_shows_each_slipway_milestone_sails_a_newly_listed_tag_off_and_keeps_the_ships_while_releases_are_unknown(self):
        found = self.result("ships", SHIPS)
        expected = {"keel": ["keel", "ship-keel", None], "hull": ["hull", "ship-hull", None], "masts": ["masts", "ship-masts", None], "sails": ["sails", "ship-sails", None],
                    "sailed": [None, None, None]}
        self.assertEqual(found["shown"], expected)
        self.assertEqual(found["sailing"][2], "1.2.3", found)
        self.assertEqual(found["sailed"], [None, None, None], found)
        self.assertEqual(found["unknown"], ["masts", "ship-masts", None], found)
        self.assertEqual(found["back"], "known", found)

    def test_chromium_replays_an_old_post_at_its_arc_that_live_never_moved(self):
        found = self.result("replay", REPLAY)
        self.assertEqual((found["listed"], found["live"]), ("listed", 0), found)
        for one in found["replayed"]:
            with self.subTest(offset=one["offset"]):
                self.assertEqual((one["drawn"], one["mode"]), ("drawn", "replay"), one)
                self.assertAlmostEqual(one["at"], one["offset"], places=3)
                self.assertAlmostEqual(one["letter"]["p"], one["offset"] / 60, places=3)
                self.assert_on_arc(one["letter"])
        self.assertEqual(found["back"], "live")
        self.assertTrue(found["labelled"])

    def test_chromium_paces_frames_skips_them_while_hidden_throttles_on_a_hot_cpu_and_drops_detail_over_budget(self):
        found = self.result("pace", PACE)
        self.assertEqual(found["moving"], "moving", found)
        self.assertGreater(found["shown"]["drawn"], 10, found)
        self.assertLessEqual(found["shown"]["drawn"], 32 * found["shown"]["seconds"], found)
        self.assertEqual(found["hidden"], {"asked": 0, "frames": 0}, found)
        self.assertEqual((found["back"], found["hot"]), ("back", "hot"), found)
        self.assertGreaterEqual(found["throttled"]["drawn"], 5, found)
        self.assertLessEqual(found["throttled"]["drawn"], 11 * found["throttled"]["seconds"], found)
        self.assertEqual(found["none"], "0", found)


if __name__ == "__main__":
    unittest.main()
