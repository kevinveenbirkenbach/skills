"""Exercise requirement 351 in the Harbour."""

from __future__ import annotations

import json
import time
import unittest

import _review_runs_fake as fake
from _harbour_review_page import probed
from _review_runs_page import LAST, STAMPED, run, runs
from hub_case import HubCase

DEMO, OTHER = "github.com/me/demo", "github.com/me/other"
NODES = [{"id": f"s-{name.lower()}", "kind": "session", "label": name} for name in ("Ann", "Bob", "Cid", "Dee")]
STATE = {"graph": {"everyone": NODES}, "presence": {node["id"]: "working" for node in NODES}, "tasks": [], "queue_jobs": []}
SCENE = """
const [state, repos, reviewRuns] = args;
const {model, scene} = yard(state, {repos, memory: "ok", review_runs: reviewRuns});
out.crates = Object.fromEntries(crates(scene).map((one) => [one.id, one]));
out.shed = scene.entities.find((one) => one.id === "station:inspection-shed").box;
out.piers = Object.fromEntries(scene.entities.filter((one) => one.kind === "pier").map((one) => [one.repo, one.box]));
out.paints = Object.fromEntries([...new Set(crates(scene).flatMap((one) => one.marks.map((mark) => mark.paint)))].map((paint) => [paint, painted(paint)]));
out.notes = Object.fromEntries(model.workers.map((one) => [one.label, one.note]));
"""
SPOTS = """
global.HarbourCamera = {};
const overlay = require(overlayPath);
const element = () => ({children: [], attrs: {}, dataset: {}, textContent: "", classList: {contains: () => true}, append(...nodes) {
  this.children.push(...nodes);
}, setAttribute(name, value) {
  this.attrs[name] = value;
}, getAttribute(name) {
  return this.attrs[name] === undefined ? null : this.attrs[name];
}, get firstElementChild() {
  return this.children[0];
}, get lastElementChild() {
  return this.children.at(-1);
}, querySelectorAll() {
  return this.children;
}});
const layer = Object.assign(element(), {ownerDocument: {createElement: element, activeElement: null}});
const spots = overlay.sync(layer, scene.entities, () => null);
out.spots = Object.fromEntries(scene.entities.filter((one) => one.kind === "worker").map((one) => {
  const node = spots.get(one.id);
  return [one.label, {name: node.attrs["aria-label"], tag: node.firstElementChild.lastElementChild.textContent, label: one.label}];
}));
"""


def drawn(listed: list[dict], extra: str = "") -> dict:
    return probed(SCENE + extra, STATE, [DEMO, OTHER], listed)


def across(box: dict, outer: dict) -> bool:
    return outer["x"] <= box["x"] and box["x"] + box["w"] <= outer["x"] + outer["w"]


def plates(crate: dict) -> str:
    return "".join(mark["paint"].removeprefix("review-digit-") for mark in crate["marks"])


class TestReviewCrates(unittest.TestCase):
    def test_each_waiting_run_is_a_crate_with_its_place_before_the_shed(self):
        far = run("w12", "waiting", head="9" * 40, place=12, agent="Dee", session="s-dee")
        found = drawn([*runs(), far])
        waiting = [found["crates"][f"review:{ident}"] for ident in ("w2", "w9", "w12")]
        self.assertEqual([(crate["at"], crate["place"], plates(crate)) for crate in waiting], [("front", 2, "2"), ("front", 9, "9"), ("front", 12, "12")])
        self.assertEqual({(paint, look["text"]) for paint, look in found["paints"].items() if "digit" in paint}, {(f"review-digit-{digit}", digit) for digit in "129"})
        shed = found["shed"]
        for crate in waiting:
            self.assertEqual(crate["sprites"], ["crate"])
            self.assertTrue(across(crate["box"], shed), crate)
            self.assertGreater(crate["box"]["y"] + crate["box"]["h"], shed["y"] + shed["h"])
        self.assertEqual(waiting[0]["label"], "Review #2 · Bob · waits for RAM")
        self.assertEqual(sorted(crate["box"]["x"] for crate in waiting), [crate["box"]["x"] for crate in waiting])

    def test_a_running_run_stands_inside_with_a_lamp_per_lens_in_the_colour_of_its_state(self):
        found = drawn(runs())
        crate, shed = found["crates"]["review:r1"], found["shed"]
        self.assertEqual({mark["lens"]: found["paints"][mark["paint"]] for mark in crate["marks"]}, {
            "security": {"fill": "ok", "text": "✓"}, "quality": {"fill": "warn", "text": "▶"}, "secrets": {"fill": "neutral", "text": "…"}, "principles": {"fill": "bad", "text": "!"}, "legal": {"fill": "info", "text": "»"}})
        self.assertEqual(crate["at"], "inside")
        for box in (crate["box"], *(mark["box"] for mark in crate["marks"])):
            self.assertTrue(across(box, shed) and shed["y"] < box["y"] and box["y"] + box["h"] < shed["y"] + shed["h"], box)
        self.assertTrue(crate["problem"])

    def test_a_stamped_run_is_sealed_and_moves_to_the_gangway_of_its_repository(self):
        found = drawn(runs())
        crate = found["crates"]["review:s1"]
        self.assertEqual((crate["at"], crate["repo"], [mark["paint"] for mark in crate["marks"]]), ("gangway", OTHER, ["review-seal-clean"]))
        self.assertEqual(found["paints"]["review-seal-clean"], {"fill": "ok", "text": "✓"})
        self.assertTrue(across(crate["box"], found["piers"][OTHER]))
        self.assertFalse(across(crate["box"], found["piers"][DEMO]))
        before = drawn([run("s1", "running", head=STAMPED, repository=OTHER)])["crates"]["review:s1"]
        self.assertEqual((before["at"], [mark["paint"] for mark in before["marks"] if "seal" in mark["paint"]]), ("inside", []))

    def test_the_gangway_keeps_the_newest_stamps_and_a_blocked_one_is_a_problem(self):
        stamps = [run(f"s{at}", "stamped", head=str(at) * 40, verdict="blocked" if at == 0 else "clean", stamped="2026-12-28T10:00:00+00:00", lenses=[]) for at in range(6)]
        found = drawn(stamps)["crates"]
        self.assertEqual(sorted(found), [f"review:s{at}" for at in range(4)])
        self.assertEqual([found[f"review:s{at}"]["problem"] for at in range(4)], [True, False, False, False])

    def test_the_verdict_of_a_stamped_run_counts_more_than_what_its_lenses_found(self):
        for state, verdict, problem in (("stamped", "clean", False), ("ended", "", True)):
            with self.subTest(state=state):
                listed = run("s1", state, head=STAMPED, verdict=verdict, lenses=[{"name": "security", "state": "findings", "minutes": 1, "reason": ""}])
                self.assertEqual(drawn([listed])["crates"]["review:s1"]["problem"], problem)

    def test_an_ended_run_stays_inside_while_the_row_has_room(self):
        ended = [run(f"e{at}", "ended", head=str(at) * 40, job=None) for at in range(4)]
        self.assertEqual(sorted(drawn([run("r1", "running"), *ended])["crates"]), ["review:e0", "review:e1", "review:r1"])

    def test_negative_control_without_a_run_there_is_no_crate(self):
        self.assertEqual(drawn([])["crates"], {})

    def test_the_scene_is_built_again_for_a_lens_that_ends_and_not_for_a_minute(self):
        base, older = run("r1", "running"), run("r1", "running")
        older["lenses"][1] = {**older["lenses"][1], "minutes": 6}
        ended = run("r1", "running")
        ended["lenses"][1] = {**ended["lenses"][1], "state": "clean"}
        same, changed = probed("out.sigs = args.map((run) => sigOf({review_runs: [run]}));\nout.pair = [out.sigs[0] === out.sigs[1], out.sigs[0] === out.sigs[2]];", base, older, ended)["pair"]
        self.assertEqual((same, changed), (True, False))


class TestFigure(unittest.TestCase):
    def test_the_figure_of_an_agent_says_which_review_it_waits_on(self):
        later = run("w11", "waiting", head=LAST, place=11, agent="Bob", session="s-bob")
        found = drawn([later, *runs()], SPOTS)
        self.assertEqual(found["notes"], {"Ann": "", "Bob": "waits on review #2", "Cid": "waits on review #9", "Dee": ""})
        self.assertEqual(found["spots"]["Bob"], {"name": "Bob · waits on review #2", "tag": "Bob · waits on review #2", "label": "Bob"})
        self.assertEqual(found["spots"]["Ann"], {"name": "Ann", "tag": "Ann", "label": "Ann"})


class TestOneList(HubCase):
    def test_the_card_the_queue_tab_and_the_harbour_read_the_same_entries(self):
        fake.install(self, time.time())
        state, harbour = (json.loads(self.get(path)[2]) for path in ("/api/state", "/api/harbour"))
        found = probed("""
        const [state, harbour, heads] = args;
        const strip = (list) => Object.fromEntries(list.map((run) => [run.id, {state: run.state, place: run.place, job: run.job, lenses: run.lenses.map((lens) => lens.state)}]));
        out.cards = strip(heads.map((head) => ReviewRuns.matched({heads: [head]}, state.review_runs)));
        out.queue = strip(ReviewRuns.line(state.review_runs));
        const {scene} = yard(state, harbour);
        out.harbour = Object.fromEntries(crates(scene).map((one) => [one.id, {place: one.place, job: one.job, at: one.at, repo: one.repo, marks: one.marks.map((mark) => mark.paint)}]));
        """, state, harbour, list(fake.HEADS.values()))
        self.assertEqual(state["review_runs"], harbour["review_runs"])
        running, waiting, stamped = (fake.RUNS[name] for name in ("running", "waiting", "stamped"))
        self.assertEqual(set(found["cards"]), {running, waiting, stamped})
        self.assertEqual(found["queue"], {ident: found["cards"][ident] for ident in (running, waiting)})
        self.assertEqual({ident.removeprefix("review:"): (one["place"], one["job"]) for ident, one in found["harbour"].items()}, {ident: (one["place"], one["job"]) for ident, one in found["cards"].items()})
        self.assertEqual(sorted(found["harbour"][f"review:{running}"]["marks"]), sorted(f"review-lamp-{state}" for state in found["cards"][running]["lenses"]))
        self.assertEqual([found["harbour"][f"review:{ident}"]["at"] for ident in (running, waiting, stamped)], ["inside", "front", "gangway"])


class TestOpen(unittest.TestCase):
    def test_a_crate_opens_its_queue_job_and_a_sealed_one_the_match_deck(self):
        scenario = """
        const open = entries.find((entry) => entry.kind === "event" && entry.on === "open").run;
        page.state.queue_jobs = [{id: "review-w2"}];
        [{kind: "review", job: "review-w2"}, {kind: "review", job: "review-s1"}, {kind: "bench", job: "review-w2"}].forEach((entity) => open({entity}));
        out.opened = opened;
        """
        self.assertEqual(probed(scenario)["opened"], [["job", "review-w2"], ["go", "match", None]])


if __name__ == "__main__":
    unittest.main()
