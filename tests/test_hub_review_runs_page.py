"""Exercise requirement 351 on the Match cards and in the Queue tab."""

from __future__ import annotations

import re
import shutil
import unittest

import _review_runs_page as page
from hub_support import HUB

STRIP = r"""
const [runs, cards] = given;
const {slot, paint, sandbox} = page({review_runs: runs});
for (const [name, card] of Object.entries(cards)) {
  const box = slot({id: name, ...card});
  const strip = box.children[0];
  out[name] = !strip ? null : {state: strip.attrs["data-run-state"], name: strip.attrs["aria-label"], words: words(strip), icons: all(strip, (_, one) => one.tag === "svg").map((one) => one.attrs.name),
    lenses: all(strip, (attrs) => attrs["data-lens"]).map((one) => [one.attrs["data-lens"], one.attrs["data-state"], words(one)]),
    waits: all(strip, (_, one) => holds(one, "review-wait")).map(words), times: all(strip, (_, one) => one.tag === "time").map((one) => one.attrs["data-ts"])};
}
"""
FOLLOW = r"""
const [runs, card] = given;
const state = {review_runs: runs};
const {slot, paint, sandbox} = page(state);
const box = slot(card);
const lens = () => all(box, (attrs) => attrs["data-lens"] === "<quality>").map((one) => one.attrs["data-state"]);
sandbox.slots = [box];
const cards = new Map([[card.id, card]]);
paint(cards);
out.same = [lens(), box.drawn];
state.review_runs = JSON.parse(JSON.stringify(runs).replace('"state":"running","minutes":5', '"state":"clean","minutes":6'));
paint(cards);
out.moved = [lens(), box.drawn];
state.review_runs = [];
paint(cards);
out.gone = [box.children.length, box.drawn];
"""
GROUP = r"""
const [state, shown] = given;
const {group} = page(state, shown ? {shownQueueJobs: () => state.queue_jobs.filter((job) => shown.includes(job.id)), agentRowShown: (session) => session !== "s-cid"} : {});
const box = node("div", {});
group(box);
out.children = box.children.length;
out.heads = all(box, (_, one) => one.tag === "th").map(words);
out.rows = all(box, (attrs) => attrs["data-run"]).map((row) => [row.attrs["data-run"], ...row.children.map(words)]);
out.columns = all(box, (attrs) => attrs["data-run"]).map((row) => row.children.map((cell) => cell.attrs["data-label"]))[0] || [];
out.group = all(box, (attrs) => attrs["data-group"]).map((one) => [one.attrs["data-group"], one.attrs["aria-label"]]);
"""
VIEW = r"""
const [source] = given;
const view = vm.runInNewContext(`${source}\nqueueView`, {queueTab: {dom: {kept: "kept", reviews: "reviews", jobs: "jobs", waits: "waits", more: "more"}}, queueSettingsView: () => ["settings"]});
out.now = view("now");
out.settings = view("settings");
"""


@unittest.skipUnless(shutil.which("node"), "node missing")
class TestCardStrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cards = {"push": {"kind": "command", "heads": [page.RUNNING]}, "waiting": {"kind": "command", "heads": ["f" * 40, page.WAITING]}, "pinned": {"kind": "command", "heads": [page.WAITING[:9]]},
                 "github": {"kind": "pr", "github": True, "sha": page.STAMPED}, "other": {"kind": "command", "heads": ["f" * 40]}, "short": {"kind": "command", "heads": ["aaa"]}, "plain": {"kind": "decision"}}
        cls.shown = page.probed(STRIP, page.runs(), cards)
        cls.none = page.probed(STRIP, None, cards)

    def test_a_push_card_of_a_running_run_lists_each_lens_with_state_and_minutes(self):
        shown = self.shown["push"]
        self.assertEqual((shown["state"], shown["name"], shown["waits"]), ("running", "Review run", []))
        self.assertEqual(shown["lenses"], [
            ["<security>", "clean", "clean <security> 4 min"], ["<quality>", "running", "running <quality> 5 min"], ["<secrets>", "waiting", "waiting <secrets> –"],
            ["<principles>", "findings", "findings <principles> under 1 min"], ["<legal>", "skipped", "skipped <legal> – <nothing to read>"]])
        self.assertIn("RAM booked / peak 12 GiB / 2 GiB", shown["words"])

    def test_no_two_lens_states_share_an_icon(self):
        icons = self.shown["push"]["icons"][1:]
        self.assertEqual(len(icons), len(page.LENSES))
        self.assertEqual(len(set(icons)), len(icons))

    def test_a_waiting_run_shows_its_place_and_reason(self):
        for name in ("waiting", "pinned"):
            with self.subTest(card=name):
                self.assertEqual(self.shown[name]["waits"], ["<#2 in the queue · waits for RAM>"])
                self.assertIn("3 GiB / –", self.shown[name]["words"])

    def test_a_stamped_run_shows_its_verdict_and_time_instead_of_its_lenses(self):
        shown = self.shown["github"]
        self.assertEqual((shown["state"], shown["lenses"], shown["times"]), ("stamped", [], [1798452000]))
        self.assertIn("<clean>", shown["words"])

    def test_negative_control_a_card_no_run_reads_has_no_strip(self):
        self.assertEqual([self.shown[name] for name in ("other", "short", "plain")], [None, None, None])
        self.assertEqual(set(self.none.values()), {None})

    def test_the_strip_follows_its_run_and_stays_while_nothing_changed(self):
        out = page.probed(FOLLOW, page.runs(), {"id": "operator:x", "heads": [page.RUNNING]})
        self.assertEqual(out, {"same": [["running"], 1], "moved": [["clean"], 2], "gone": [0, 3]})


@unittest.skipUnless(shutil.which("node"), "node missing")
class TestReviewsGroup(unittest.TestCase):
    def test_the_group_lists_the_held_runs_by_place_with_every_column(self):
        out = page.probed(GROUP, {"review_runs": page.runs()}, None)
        self.assertEqual(out["group"], [["reviews", "Reviews"]])
        self.assertEqual(out["heads"], ["Place", "Agent", "Repository", "Files", "Tier", "State", "RAM booked / peak", "Reason"])
        self.assertEqual(out["columns"], out["heads"])
        self.assertEqual(out["rows"], [
            ["r1", "<–>", "Ann", "<github.com/me/demo>", "<12>", "<medium>", "running", "<12 GiB / 2 GiB>", "<–>"],
            ["w2", "<#2>", "Bob", "<github.com/me/demo>", "<12>", "<medium>", "waiting", "<3 GiB / –>", "<waits for RAM>"],
            ["w9", "<#9>", "Cid", "<github.com/me/demo>", "<–>", "<–>", "waiting", "<– / –>", "<waits for its turn>"]])

    def test_the_group_stands_below_a_failed_read_and_above_the_other_jobs_on_now_alone(self):
        source = re.search(r"  function queueView\(sub\) \{.*?\n  \}", (HUB / "templates" / "queue" / "page.js").read_text(encoding="utf-8"), re.DOTALL)[0]
        self.assertEqual(page.probed(VIEW, source), {"now": ["kept", "reviews", "jobs", "waits", "more"], "settings": ["settings"]})

    def test_the_group_hides_what_the_queue_page_hides(self):
        jobs = [{"id": "review-r1"}, {"id": "review-w2"}]
        out = page.probed(GROUP, {"review_runs": page.runs(), "queue_jobs": jobs}, ["review-w2"])
        self.assertEqual([row[0] for row in out["rows"]], ["w2"])

    def test_negative_control_without_a_held_run_there_is_no_group(self):
        for runs in ([page.runs()[-1]], [], None):
            with self.subTest(runs=runs):
                self.assertEqual(page.probed(GROUP, {"review_runs": runs}, None)["children"], 0)


if __name__ == "__main__":
    unittest.main()
