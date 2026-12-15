from __future__ import annotations

import functools
import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
CLOCK = TEMPLATES / "queueclock.js"
QUEUE_TAB = TEMPLATES / "queuetab.js"
PROBE = r"""
const [clockPath, tabPath] = process.argv.slice(1);
const C = require(clockPath);
const Q = require(tabPath);
const job = (id, status, position, extra = {}) => ({id, kind: "test", agent: "Stage", session: "s2", task: "work/a", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
const waiting = (count) => Array.from({length: count}, (_, at) => job(`w${at + 1}`, "waiting", at + 1));
const line = (ids) => ids.map((id, at) => job(id, "waiting", at + 1));
const slots = (angleOf, count) => Array.from({length: count}, (_, slot) => angleOf(slot, count));
const lay = (rows, shown = C.shows(null), now = 0) => C.layout(Q.cards(rows), rows, now, shown);
const ringAngles = (count) => lay(waiting(count)).ring.map((entry) => entry.angle);
const actives = (count) => Array.from({length: count}, (_, at) => job(`r${at + 1}`, "active", "run"));
const mixed = (run, wait) => lay([...actives(run), ...waiting(wait)]).ring.map((one) => [one.id, one.angle]);
const naiveEnter = (target) => ({from: {angle: C.FULL, opacity: 0}, to: {angle: target, opacity: 1}});

const log = [];
let flushes = 0;
const timers = [];
const doc = {activeElement: null, defaultView: {setTimeout: (run, ms) => timers.push([run, ms])}, createElement: (tag) => element(tag, "")};
function element(tag, text) {
  const node = {tagName: tag.toUpperCase(), text, children: [], parent: null, dataset: {}, attrs: {}, inert: false, className: "", ownerDocument: doc,
    get firstElementChild() {
      return node.children[0] || null;
    },
    get nextElementSibling() {
      return node.parent ? node.parent.children[node.parent.children.indexOf(node) + 1] || null : null;
    },
    get innerHTML() {
      return node.text + node.children.map((kid) => `<${kid.tagName} ${JSON.stringify(kid.attrs)}>${kid.innerHTML}</${kid.tagName}>`).join("");
    },
    insertBefore(kid, before) {
      kid.remove();
      const at = before ? node.children.indexOf(before) : -1;
      node.children.splice(at < 0 ? node.children.length : at, 0, kid);
      kid.parent = node;
      return kid;
    },
    append(...kids) {
      kids.forEach((kid) => node.insertBefore(kid, null));
    },
    remove() {
      if (node.parent) {
        node.parent.children.splice(node.parent.children.indexOf(node), 1);
        node.parent = null;
      }
    },
    replaceChildren(...kids) {
      [...node.children].forEach((kid) => kid.remove());
      node.append(...kids);
    },
    setAttribute(key, value) {
      node.attrs[key] = String(value);
    },
    getAttribute(key) {
      return Object.hasOwn(node.attrs, key) ? node.attrs[key] : null;
    },
    hasAttribute(key) {
      return Object.hasOwn(node.attrs, key);
    },
    removeAttribute(key) {
      delete node.attrs[key];
    },
    getAttributeNames() {
      return Object.keys(node.attrs);
    },
    contains(other) {
      for (let at = other; at; at = at.parent) {
        if (at === node) {
          return true;
        }
      }
      return false;
    },
    focus() {
      doc.activeElement = node;
    },
    getBoundingClientRect() {
      flushes += 1;
      return {};
    },
  };
  let opacity = "";
  node.style = {
    get opacity() {
      return opacity;
    },
    set opacity(value) {
      opacity = value;
      log.push([node.dataset.job || "list", "opacity", value, flushes]);
    },
    setProperty(key, value) {
      log.push([node.dataset.job || "list", key, value, flushes]);
    },
  };
  const names = () => node.className.split(" ").filter(Boolean);
  node.classList = {
    contains: (name) => names().includes(name),
    add: (name) => {
      node.className = [...new Set([...names(), name])].join(" ");
    },
    toggle: (name, on) => {
      node.className = (on ? [...new Set([...names(), name])] : names().filter((one) => one !== name)).join(" ");
    },
  };
  return node;
}
const titles = {};
const tips = {};
const make = (entry) => {
  const card = element("div", titles[entry.id] || entry.id);
  card.setAttribute("title", tips[entry.id] || entry.id);
  card.setAttribute("tabindex", "0");
  return card;
};
const draw = (list, rows, calm) => {
  C.paint(list, lay(rows), {calm, make});
  return list.children.map((item) => ({job: item.dataset.job, angle: Number(item.dataset.angle), opacity: Number(item.style.opacity), classes: item.className, inert: item.inert}));
};
const history = (id, key) => log.filter(([who, what]) => who === id && what === key).map(([, , value, flushed]) => [value, flushed]);
const ids = (list) => list.children.map((item) => item.dataset.job);
const settle = () => timers.splice(0).forEach(([run]) => run());

const running = job("a1", "active", "run", {title: "Gate of the alpha line", free: {cpu_percent: 31}});
const dial = element("ol", "");
const drawn = {};
const before = flushes;
drawn.first = draw(dial, waiting(5), false);
drawn.firstFlushes = flushes - before;
drawn.grown = draw(dial, waiting(6), false);
drawn.growLog = {w6: history("w6", "--angle"), w5: history("w5", "--angle").slice(-1)};
drawn.shrunk = draw(dial, waiting(6).filter((row) => row.id !== "w1"), false);
drawn.motion = `${Q.MOTION_MS}ms`;
drawn.timers = timers.map(([, ms]) => ms);
drawn.beforeTimers = ids(dial);
settle();
drawn.settled = ids(dial);
const calmFrom = [flushes, timers.length];
drawn.calmJoin = draw(dial, [running, ...waiting(7).filter((row) => row.id !== "w1")], true);
drawn.calmLeave = draw(dial, [running, ...waiting(7).filter((row) => !["w1", "w2"].includes(row.id))], true);
drawn.calmMoves = [flushes - calmFrom[0], timers.length - calmFrom[1]];
const dotsAt = (count) => {
  const list = element("ol", "");
  draw(list, waiting(count), true);
  return {list: list.className, dotted: list.children.filter((item) => item.classList.contains("is-dot")).length};
};

const emptied = element("ol", "");
draw(emptied, line(["e1", "e2"]), false);
draw(emptied, [], false);
settle();
const emptyCount = emptied.children.length;
draw(emptied, line(["e3"]), false);
draw(element("ol", ""), line(["e4"]), false);
const entry = {emptied: emptyCount, joined: history("e3", "opacity"), fresh: history("e4", "opacity")};

const ordered = element("ol", "");
draw(ordered, line(["o1", "o2", "o3", "o4"]), false);
const moved = line(["o3", "o1", "o4", "o2"]);
const order = {before: ids(ordered), ring: lay(moved).ring.map((one) => one.id)};
draw(ordered, moved, false);
order.after = ids(ordered);
order.aria = ordered.children.map((item) => [item.dataset.job, item.getAttribute("aria-posinset"), item.getAttribute("aria-setsize")]);
const shrunk = line(["o4", "o2", "o3"]);
draw(ordered, shrunk, false);
order.leftRing = lay(shrunk).ring.map((one) => one.id);
order.leftShown = ordered.children.filter((item) => !item.classList.contains("is-leaving")).map((item) => item.dataset.job);
order.leaving = ordered.children.filter((item) => item.classList.contains("is-leaving")).map((item) => item.dataset.job);
settle();

const focusDial = element("ol", "");
const rows = line(["f1", "f2", "f3"]);
draw(focusDial, rows, false);
const itemOf = (id) => focusDial.children.find((node) => node.dataset.job === id);
const kept = itemOf("f2").firstElementChild;
kept.focus();
titles.f3 = "f3 renamed";
tips.f2 = "a newer tooltip";
draw(focusDial, rows, false);
const focus = {neighbour: {same: itemOf("f2").firstElementChild === kept, focused: doc.activeElement === kept, tip: kept.getAttribute("title")}};
titles.f2 = "f2 renamed";
draw(focusDial, rows, false);
const replaced = itemOf("f2").firstElementChild;
focus.own = {same: replaced === kept, focused: doc.activeElement === replaced, text: replaced.text};
settle();

const turn = element("ol", "");
draw(turn, line(["t2", "t3"]), false);
draw(turn, line(["t1", "t2", "t3"]), false);

const state = [running, job("w1", "waiting", 1), job("w2", "waiting", 2, {reason: "held by barrier q-9"}), job("w3", "waiting", 3, {reason: "drained for Main"}), job("w4", "waiting", 4, {reason: "load 91 % above the band"})];
const guard = [job("g1", "waiting", 1, {reason: "override held by the live guard"}), job("g2", "waiting", 2, {reason: "package 95 °C reaches the cap 90 °C"}), job("g3", "waiting", 3, {reason: "waits in line behind g1"})];
const targets = [0, 72, 144, 180, 216, 288];

console.log(JSON.stringify({
  angles: Object.fromEntries([1, 5, 24].map((count) => [count, ringAngles(count)])),
  shifted: Object.fromEntries([1, 5, 24].map((count) => [count, slots((slot, all) => C.angle(slot + 1, all), count)])),
  dots: [23, 24, 25, 100].map(C.dotted),
  dotsAt23: [23, 24, 25].map((count) => count > 23),
  ring: lay(state).ring.map((one) => [one.id, one.slot, one.angle]),
  mixed: Object.fromEntries([[0, 0], [1, 0], [3, 0], [0, 1], [1, 1], [3, 1], [0, 15], [1, 15], [3, 15]].map(([run, wait]) => [`${run}/${wait}`, mixed(run, wait)])),
  byShare: lay([job("r1", "active", "run", {granted: 0, p85_s: 100}), job("r2", "active", "run", {granted: 0, p85_s: 50}), job("r3", "active", "run"), ...waiting(3)], C.shows(null), 40).ring
    .filter((one) => one.angle < 0).sort((one, other) => other.angle - one.angle).map((one) => [one.id, one.arc && one.arc.percent]),
  hidden: [{running: false, waiting: true}, {running: true, waiting: false}, {running: false, waiting: false}].map((shown) => lay(state, shown).ring.map((one) => one.id)),
  shows: [null, {running: false}, {waiting: false}, {running: "no"}].map(C.shows),
  nullTitle: [C.centre([{id: "n1", status: "active", headline: null}], []).title, C.centre([{id: "n2", status: "active", headline: undefined}], []).title],
  enter: targets.map((target) => [target, C.enter(target)]),
  naiveEnter: targets.map((target) => [target, naiveEnter(target)]),
  leave: [C.leave(0, 5), C.leave(216, 5), C.leave(0, 1)],
  centre: C.centre(Q.cards(state), state),
  centreIdle: C.centre(Q.cards(waiting(2)), waiting(2)),
  centreGuard: C.centre(Q.cards(guard), guard).counts,
  narrowHeld: guard.filter((row) => /^(held by barrier|drained for)/.test(row.reason)).length,
  modes: ["row", "clock", "harbour", "factory", null, 3].map(C.mode),
  drawn,
  dotsAt: {24: dotsAt(24), 25: dotsAt(25)},
  entry, order, focus,
  turn: history("t1", "--angle"),
}));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(CLOCK), str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def expected(count: int) -> list[float]:
    return [slot * 360 / count for slot in range(count)]


def around(running: int, waiting: int) -> list[list]:
    """Args:
        running: the running jobs r1, r2, ... none with a p85.
        waiting: the waiting jobs w1, w2, ... in queue order.

    Returns:
        Their [id, angle] ring in slot order (361): the waiting ones clockwise
        from 12 o'clock, the running ones counter-clockwise before it, r1
        nearest 12.
    """
    count = running + waiting
    return [[f"w{slot + 1}", slot * 360 / count] for slot in range(waiting)] + [[f"r{rank + 1}", -(rank + 1) * 360 / count] for rank in reversed(range(running))]


def travels(motion: dict) -> float:
    """Args:
        motion: an enter() or leave() path, {from, to} each with an angle.

    Returns:
        The degrees the card turns along the path.
    """
    return abs(motion["to"]["angle"] - motion["from"]["angle"])


class TestQueueClock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_each_card_sits_at_its_slot_times_360_over_n(self):
        for count in (1, 5, 24):
            with self.subTest(count=count):
                self.assertEqual(self.data["angles"][str(count)], expected(count))

    def test_negative_control_an_angle_off_by_one_slot_fails_the_check(self):
        for count in (5, 24):
            with self.subTest(count=count):
                self.assertNotEqual(self.data["shifted"][str(count)], expected(count))

    def test_above_24_cards_turn_to_dots_and_a_threshold_of_23_fails_the_check(self):
        self.assertEqual(self.data["dots"], [False, False, True, True])
        self.assertNotEqual(self.data["dotsAt23"], self.data["dots"][:3])

    def test_the_ring_holds_the_waiting_jobs_from_12_slot_0_next_to_run_and_the_running_one_before_12(self):
        self.assertEqual(self.data["ring"], [["w1", 0, 0], ["w2", 1, 72], ["w3", 2, 144], ["w4", 3, 216], ["a1", 4, -72]])

    def test_running_and_waiting_jobs_share_one_ring_the_waiting_clockwise_from_12_the_running_before_it(self):
        for run, wait in ((0, 0), (1, 0), (3, 0), (0, 1), (1, 1), (3, 1), (0, 15), (1, 15), (3, 15)):
            with self.subTest(running=run, waiting=wait):
                self.assertEqual(self.data["mixed"][f"{run}/{wait}"], around(run, wait))

    def test_the_running_job_closest_to_its_p85_sits_nearest_12_and_each_carries_its_arc(self):
        self.assertEqual(self.data["byShare"], [["r2", 80], ["r1", 40], ["r3", None]])

    def test_each_switch_hides_its_group_and_only_a_kept_false_turns_a_group_off(self):
        self.assertEqual(self.data["hidden"], [["w1", "w2", "w3", "w4"], ["a1"], []])
        self.assertEqual(self.data["shows"], [{"running": True, "waiting": True}, {"running": False, "waiting": True}, {"running": True, "waiting": False}, {"running": True, "waiting": True}])

    def test_the_centre_title_stays_empty_never_null_for_a_running_job_without_a_headline(self):
        self.assertEqual(self.data["nullTitle"], ["", ""])

    def test_a_joining_card_starts_unseen_at_12_and_never_turns_more_than_half_the_dial(self):
        for target, path in self.data["enter"]:
            with self.subTest(target=target):
                self.assertIn(path["from"]["angle"], (0, 360))
                self.assertEqual((path["from"]["opacity"], path["to"]["angle"], path["to"]["opacity"]), (0, target, 1))
                self.assertLessEqual(travels(path), 180)
        self.assertEqual(travels(dict(self.data["enter"])[0]), 0)

    def test_negative_control_a_card_entering_from_360_sweeps_a_full_turn_at_slot_0(self):
        self.assertEqual(travels(dict(self.data["naiveEnter"])[0]), 360)

    def test_a_done_card_turns_past_12_and_fades(self):
        for path in self.data["leave"]:
            with self.subTest(path=path):
                self.assertGreaterEqual(path["from"]["angle"], 0)
                self.assertLess(path["to"]["angle"], 0)
                self.assertEqual((path["from"]["opacity"], path["to"]["opacity"]), (1, 0))
        self.assertEqual(self.data["leave"][0]["to"]["angle"], -72)

    def test_the_centre_shows_the_running_title_the_load_and_the_counts(self):
        self.assertEqual(self.data["centre"], {"title": "Gate of the alpha line", "load": 69, "counts": {"running": 1, "waiting": 2, "held": 2}})
        self.assertEqual(self.data["centreIdle"], {"title": "", "load": None, "counts": {"running": 0, "waiting": 2, "held": 0}})

    def test_the_live_guard_and_the_thermal_cap_count_as_held_as_the_row_reads_them(self):
        self.assertEqual(self.data["centreGuard"], {"running": 0, "waiting": 1, "held": 2})

    def test_negative_control_a_count_of_barriers_and_drains_alone_misses_the_guard_holds(self):
        self.assertNotEqual(self.data["narrowHeld"], self.data["centreGuard"]["held"])

    def test_the_mode_switch_keeps_row_or_clock_and_falls_back_to_row(self):
        self.assertEqual(self.data["modes"], ["row", "clock", "row", "row", "row", "row"])


class TestQueueClockPaint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_first_draw_places_each_card_at_its_slot_at_once(self):
        drawn = self.data["drawn"]
        self.assertEqual([(item["job"], item["angle"], item["opacity"]) for item in drawn["first"]], [(f"w{n + 1}", n * 72, 1) for n in range(5)])
        self.assertEqual(drawn["firstFlushes"], 0)

    def test_a_joining_card_starts_at_12_unseen_and_turns_to_its_slot_after_one_flush_while_the_others_glide(self):
        grown = {item["job"]: item for item in self.data["drawn"]["grown"]}
        self.assertEqual([grown[f"w{n + 1}"]["angle"] for n in range(6)], [n * 60 for n in range(6)])
        start, end = self.data["drawn"]["growLog"]["w6"]
        self.assertEqual((start[0], end[0]), ("360deg", "300deg"))
        self.assertEqual(end[1], start[1] + 1)
        self.assertEqual(self.data["drawn"]["growLog"]["w5"][0][0], "240deg")

    def test_a_leaving_card_turns_past_12_fades_goes_inert_and_leaves_once_the_queue_motion_ran(self):
        drawn = self.data["drawn"]
        gone = next(item for item in drawn["shrunk"] if item["job"] == "w1")
        self.assertEqual((gone["angle"], gone["opacity"], gone["inert"]), (-60, 0, True))
        self.assertIn("is-leaving", gone["classes"])
        self.assertEqual([f"{ms}ms" for ms in drawn["timers"]], [drawn["motion"]])
        self.assertIn("w1", drawn["beforeTimers"])
        self.assertNotIn("w1", drawn["settled"])

    def test_with_reduced_motion_cards_take_and_leave_their_slots_without_motion(self):
        drawn = self.data["drawn"]
        self.assertEqual(drawn["calmMoves"], [0, 0])
        self.assertEqual({item["job"]: item["opacity"] for item in drawn["calmJoin"]}["w7"], 1)
        self.assertNotIn("w2", [item["job"] for item in drawn["calmLeave"]])

    def test_25_cards_draw_as_dots_and_24_stay_cards(self):
        self.assertEqual(self.data["dotsAt"]["25"]["dotted"], 25)
        self.assertIn("is-dotted", self.data["dotsAt"]["25"]["list"])
        self.assertEqual(self.data["dotsAt"]["24"]["dotted"], 0)
        self.assertNotIn("is-dotted", self.data["dotsAt"]["24"]["list"])

    def test_a_job_joining_an_emptied_dial_enters_unseen_from_12(self):
        entry = self.data["entry"]
        self.assertEqual(entry["emptied"], 0)
        (hidden, first), (shown, then) = entry["joined"]
        self.assertEqual((hidden, shown, then), ("0", "1", first + 1))

    def test_negative_control_the_first_draw_of_a_fresh_dial_places_without_entering(self):
        self.assertEqual([value for value, _ in self.data["entry"]["fresh"]], ["1"])

    def test_the_dom_follows_the_slot_order_and_names_place_and_size(self):
        order = self.data["order"]
        self.assertEqual(order["after"], order["ring"])
        self.assertEqual(order["aria"], [[job, str(slot + 1), "4"] for slot, job in enumerate(order["ring"])])
        self.assertEqual((order["leftShown"], order["leaving"]), (order["leftRing"], ["o1"]))

    def test_negative_control_the_drawn_order_before_the_move_is_not_the_slot_order(self):
        self.assertNotEqual(self.data["order"]["before"], self.data["order"]["ring"])

    def test_a_card_whose_content_stays_keeps_its_node_its_focus_and_takes_a_newer_tooltip(self):
        self.assertEqual(self.data["focus"]["neighbour"], {"same": True, "focused": True, "tip": "a newer tooltip"})

    def test_negative_control_a_card_whose_content_changed_is_replaced_and_hands_the_focus_on(self):
        self.assertEqual(self.data["focus"]["own"], {"same": False, "focused": True, "text": "f2 renamed"})

    def test_a_card_joining_at_slot_0_only_fades_in_without_turning(self):
        self.assertEqual([value for value, _ in self.data["turn"]], ["0deg", "0deg"])


if __name__ == "__main__":
    unittest.main()
