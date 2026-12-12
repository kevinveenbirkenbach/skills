from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const L = require(`${process.argv[1]}/datalinks.js`);
const G = require(`${process.argv[1]}/datagrid.js`);
const known = {cards: new Set(["review:r1", "decision:d1", "review:f1"]), operator: new Set(["operator/live"]), queue: new Set(["q1"])};
const digest = "a".repeat(64);
const cells = {
  approval: ["item", JSON.stringify({kind: "review", id: "r1", verb: "approve"}), {}],
  approvalGone: ["item", JSON.stringify({kind: "review", id: "r0", verb: "deny"}), {}],
  run: ["item", JSON.stringify({job: "j1", task: "operator/live", code: 0, status: "done"}), {}],
  jobs: ["item", JSON.stringify({jobs: ["j2", "j3"], status: "queued"}), {}],
  decision: ["item", "decision:d1", {}],
  decisionGone: ["item", "decision:d0", {}],
  operator: ["item", "operator/live", {}],
  operatorGone: ["item", "operator/gone", {}],
  queue: ["item", JSON.stringify({kind: "job-cancel", id: "q1", verb: "cancel"}), {}],
  queueGone: ["item", JSON.stringify({kind: "job-cancel", id: "q0", verb: "cancel"}), {}],
  file: ["item", `file:${digest}`, {payload: {card: "review:f1", path: "src/a.py"}}],
  fileGone: ["item", `file:${digest}`, {payload: {card: "review:f0", path: "src/a.py"}}],
  plain: ["item", "session:abc", {}],
  hash: ["hash", "decision:d1", {}],
  number: ["seq", 4680, {}],
  fileWithoutCard: ["item", `file:${digest}`, {}],
};
const table = Object.fromEntries(Object.entries(cells).map(([name, [column, value, record]]) => [name, L.targetsOf(column, value, record).map((found) => ({...found, ...L.resolve(found, known)}))]));
const agents = {Skills: "s1"};
console.log(JSON.stringify({
  table,
  actors: ["Skills", "operator", "hub", "Nobody", "", null].map((actor) => L.actorAgent(actor, (who) => agents[who] || null)),
  fresh: [G.fresh(["3", "2", "1"], ["5", "4", "3", "2"]), G.fresh(["3", "2"], ["3", "2"]), G.fresh([], ["1"]), G.fresh(["3"], ["9", "8"])],
  merged: [G.merged({keys: ["3", "2"], rows: [[3], [2]]}, {keys: ["2", "1"], rows: [[2], [1]]}), G.merged({keys: ["3", "2"], rows: [[3], [2]]}, {keys: ["5", "4", "3"], rows: [[5], [4], [3]]}, 2)],
  follow: [G.follow(0, 1, false), G.follow(1, 2, false), G.follow(3, 1, true)],
  pill: [G.pill(0), G.pill(1), G.pill(12)],
  kept: [G.keptScroll(600, 640, 700, false), G.keptScroll(0, 0, 60, true)],
  routes: [G.pageRoute("audit", "audit", {offset: 200, q: " beta ", filters: {kind: "decision.created", item: " "}, key: ""}), G.pageRoute("audit", "audit", {offset: 0, q: "", filters: {}, key: "4680"})],
  links: ["#data/audit/audit/4680", "#data/register/rows/operator%2Fx", "#data/register/rows/operator/x", "#data/audit", "#data", "#tasks/match", "#data/a/b/%E0%A4%A"].map(G.deepLink),
  linkTo: G.linkTo("register", "rows", "operator/x"),
  time: [G.isTime("ts", 1700000000), G.isTime("created_ts", 1700000000), G.isTime("seq", 1700000000), G.isTime("ts", 4680), G.isTime("ts", "1700000000")],
  clock: [G.clock(1700000000, 1700000030), G.clock(1700000000, 1700000000 + 125), G.clock(1700000000, 1700000000 + 3599)],
  chips: [JSON.stringify({kind: "run", job: "j1", code: 2, status: "failed", text: "long"}), JSON.stringify({k: 1}), "plain", 3, null].map(G.chips),
  box: [G.boxHeight(56, 700, 80, 240), G.boxHeight(56, 300, 80, 240), G.boxHeight(56, 700, 40, 240)],
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDataLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def shape(self, name: str) -> list[tuple]:
        return [(found["kind"], found["key"], found["hash"], found["live"]) for found in self.data["table"][name]]

    def test_every_kind_maps_to_its_view_and_a_gone_target_is_not_live(self):
        expected = {
            "approval": [("card", "review:r1", "#tasks/match", True)],
            "approvalGone": [("card", "review:r0", "#tasks/match", False)],
            "run": [("job", "j1", "#data/jobs/rows/j1", True), ("operator", "operator/live", "#tasks/operator", True)],
            "jobs": [("job", "j2", "#data/jobs/rows/j2", True), ("job", "j3", "#data/jobs/rows/j3", True)],
            "decision": [("decision", "decision:d1", "#tasks/match", True)],
            "decisionGone": [("decision", "decision:d0", "#tasks/match", False)],
            "operator": [("operator", "operator/live", "#tasks/operator", True)],
            "operatorGone": [("operator", "operator/gone", "#tasks/operator", False)],
            "queue": [("queue", "q1", "#tasks/queue", True)],
            "queueGone": [("queue", "q0", "#tasks/queue", False)],
            "file": [("file", "review:f1", "#tasks/match", True)],
            "fileGone": [("file", "review:f0", "#tasks/match", False)],
        }
        for name, shape in expected.items():
            with self.subTest(cell=name):
                self.assertEqual(self.shape(name), shape)

    def test_a_link_lands_on_the_element_of_its_target(self):
        table = self.data["table"]
        self.assertEqual(table["approval"][0]["land"], '.match-card.front[data-card="review:r1"]')
        self.assertEqual(table["file"][0]["land"], '.match-card.front[data-card="review:f1"] .match-file[data-path="src/a.py"]')
        self.assertEqual(table["operator"][0]["land"], '.inbox-list > li[data-ref="operator:operator/live"]')
        self.assertEqual(table["queue"][0]["land"], '.queue-card[data-job="q1"], .queue-clock-card[data-job="q1"]')
        self.assertEqual(table["run"][0]["land"], '.data-row[data-key="j1"]')
        self.assertEqual(table["approval"][0]["label"], "r1")

    def test_negative_control_a_plain_id_a_digest_column_and_a_number_stay_text(self):
        for name in ("plain", "hash", "number", "fileWithoutCard"):
            with self.subTest(cell=name):
                self.assertEqual(self.data["table"][name], [])

    def test_an_agent_actor_links_and_the_operator_and_hub_do_not(self):
        self.assertEqual(self.data["actors"], ["s1", None, None, None, None, None])

    def test_new_rows_count_only_ahead_of_the_first_shown_row(self):
        self.assertEqual(self.data["fresh"], [2, 0, 0, 2])
        appended, prepended = self.data["merged"]
        self.assertEqual(appended, {"keys": ["3", "2", "1"], "rows": [[3], [2], [1]]})
        self.assertEqual(prepended, {"keys": ["5", "4", "3", "2"], "rows": [[5], [4], [3], [2]]})

    def test_the_pill_counts_while_scrolled_and_the_first_visible_row_keeps_its_place(self):
        self.assertEqual(self.data["follow"], [1, 3, 0])
        self.assertEqual(self.data["pill"], ["", "1 new ↑", "12 new ↑"])
        self.assertEqual(self.data["kept"], [660, 0])

    def test_the_page_route_carries_offset_search_filters_and_key(self):
        self.assertEqual(self.data["routes"], ["/api/data?db=audit&table=audit&offset=200&q=beta&f.kind=decision.created", "/api/data?db=audit&table=audit&key=4680"])

    def test_a_deep_link_names_store_table_and_key(self):
        self.assertEqual(self.data["links"], [
            {"store": "audit", "table": "audit", "key": "4680"}, {"store": "register", "table": "rows", "key": "operator/x"}, {"store": "register", "table": "rows", "key": "operator/x"},
            None, None, None, None,
        ])
        self.assertEqual(self.data["linkTo"], "#data/register/rows/operator%2Fx")

    def test_readable_time_marks_time_columns_and_reads_relative_within_the_hour(self):
        self.assertEqual(self.data["time"], [True, True, False, False, False])
        self.assertEqual(self.data["clock"], ["just now", "2 min ago", "59 min ago"])

    def test_item_chips_show_the_main_fields_and_leave_other_cells_alone(self):
        self.assertEqual(self.data["chips"], [[["job", "j1"], ["code", "2"], ["status", "failed"]], None, None, None, None])

    def test_the_box_leaves_below_it_the_margin_it_has_above(self):
        self.assertEqual(self.data["box"], [596, 240, 660])


if __name__ == "__main__":
    unittest.main()
