from __future__ import annotations

import json
import subprocess
import unittest

from _resource_probe_support import (
    BEHIND,
    ESCALATED,
    FIXTURE,
    MISMATCH,
    MODULE,
    QH,
    RAM,
    T,
)

OWNERS = {QH: {"agent": "Stage", "task": "a"}, "test-1001": {"agent": "Docs", "task": "work/gone"}}
PROBE = """
const R = require(process.argv[1]);
const T = Number(process.argv[2]);
@FIXTURE@
const lines = R.lines(samples);
const pick = (list) => list.map((entry) => [entry.name, entry.kind, entry.points]);
console.log(JSON.stringify({
  zones: R.ZONES,
  disks: pick(lines.disks),
  host: pick(lines.host),
  gpu: pick(lines.gpu),
  segments: R.segments([[T, 1], [T + 60, null], [T + 120, 3], [T + 180, 4], [T + 4000, 5]]),
  waits: R.waits(samples),
  blocked: R.blocked(samples),
  hung: R.hung(samples),
  threshold: R.BLOCKED,
  under: R.blocked([...samples.slice(0, 4), row(T + 240, 1, 1, 1, asleep, root, {head: {id: 5, waited_s: 9000}}), row(T + 300, 1, 1, 1, asleep, root, {head: {id: "x", waited_s: "900"}, hung: "test-1"})]),
  quiet: R.hung(samples.slice(0, 5)),
  rows: (() => {
    const mark = R.blocked(samples)[0];
    const live = [{id: "quality-high-1002", status: "waiting", override: false}, {id: "test-1001", status: "active"}, {id: "deploy-1003", status: "waiting"}];
    return {
      waiting: R.queueRows(mark, live),
      granted: R.queueRows(mark, [{id: "quality-high-1002", status: "active"}, null]).heads.map((row) => row.job),
      unread: R.queueRows(mark, null).heads.map((row) => row.job),
      ownerless: R.queueRows(R.blocked(samples)[1], live),
      hung: R.queueRows(R.hung(samples)[1], live),
      unmarked: R.queueRows({steps: [{id: "x", reason: "", from: T, to: T}], hung: ["constructor"]}, []),
    };
  })(),
  asleep: R.asleep(samples),
  unknown: R.unknown(samples),
  causeless: R.unknown([row(T, 1, 1, 0, {...unread, error: ""}, root), row(T + 60, 1, 1, 0, {...unread, error: 7}, root), row(T + 120, 1, 1, 0, {...unread, error: "other"}, root), row(T + 180, 1, 1, 0, asleep, root), row(T + 240, 1, 1, 0, unread, root)]),
  stack: R.stack(tokens),
  hardware: R.hardware(samples).map((entry) => [entry.name, entry.kind, entry.points.length]),
  accumulated: R.accumulate(tokens),
  many: (() => {
    let seed = 7;
    const next = () => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed;
    };
    const rows = Array.from({length: 80}, () => ({t: T + 3600 * (next() % 12), agent: ["A", "B", "C"][next() % 3], model: "m", input: (next() % 900) - 100, output: next() % 50, cache_read: next() % 2 ? NaN : 7, cache_write: 0}));
    const sums = R.accumulate(rows);
    const totals = R.stack(rows).totals;
    return {
      rising: sums.lines.every((line) => line.points.every(([, value], index) => !index || value >= line.points[index - 1][1])),
      finals: Object.fromEntries(sums.lines.map((line) => [line.agent, line.points[line.points.length - 1][1]])),
      totals, top: sums.top, lengths: [...new Set(sums.lines.map((line) => line.points.length))],
    };
  })(),
  burnup: R.burnup([{t: 1, scope: 2, done: 0}, {t: 2, scope: 4, done: 1}, {t: 3, scope: 5, done: 5}, {t: 4, scope: 4, done: 4}]),
  empty: R.burnup([{t: 1, scope: 0, done: 0}]),
  steps: (() => {
    const order = ["hardware", "tokens", "combined", "accounts", "usage"];
    const picked = ["usage", "hardware", "accounts"];
    const walked = (delta) => {
      const seen = [];
      let current = "hardware";
      for (let round = 0; round < 4; round += 1) {
        const next = R.stepPanel(order, picked, current, delta);
        seen.push(`${next.kind} ${next.index}/${next.count}`);
        current = next.kind;
      }
      return seen;
    };
    return {
      forward: walked(1), backward: walked(-1), here: R.stepPanel(order, picked, "accounts", 0),
      unpicked: [R.shownPanel(order, picked, "combined"), R.shownPanel(order, picked, "tokens"), R.shownPanel(order, ["hardware", "tokens"], "usage"), R.shownPanel(order, picked, "gone"), R.shownPanel(order, [], "hardware")],
      fromUnpicked: [R.stepPanel(order, picked, "combined", 1).kind, R.stepPanel(order, picked, "combined", -1).kind],
      alone: R.stepPanel(order, ["tokens"], "tokens", 1), none: R.stepPanel(order, [], "tokens", 1),
    };
  })(),
}));
""".replace("@FIXTURE@", FIXTURE)


class TestResourcesModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(MODULE), str(T)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_bands_mark_idle_below_thirty_and_saturated_above_ninety_percent(self):
        self.assertEqual(self.data["zones"], [{"kind": "idle", "from": 0, "to": 30}, {"kind": "saturated", "from": 90, "to": 100}])

    def test_disks_cpu_ram_swap_gpu_and_vram_become_percent_lines_on_one_time_axis(self):
        times = [T, T + 60, T + 120, T + 180, T + 240, T + 300, T + 5000, T + 5060]
        self.assertEqual(self.data["disks"], [["/", "disk", [[t, 25] for t in times]], ["/mnt", "disk", [[T + 120, 25]]]])
        self.assertEqual([name for name, _, _ in self.data["host"]], ["CPU", "RAM", "Swap"])
        self.assertEqual(self.data["host"][0][2], [[t, cpu] for t, cpu in zip(times, (20, 40, 45, 70, 30, 35, 10, 10), strict=True)])
        gpu, vram = self.data["gpu"]
        self.assertEqual((gpu[0], gpu[1], vram[0], vram[1]), ("0000:01:00.0", "util", "0000:01:00.0", "vram"))
        self.assertEqual(gpu[2], [[T, None], [T + 60, None], [T + 120, 80], [T + 180, 90], [T + 240, 10], [T + 300, None], [T + 5000, None], [T + 5060, None]])
        self.assertEqual(vram[2][2:5], [[T + 120, 50], [T + 180, 60], [T + 240, 10]])

    def test_a_line_breaks_at_a_missing_value_and_at_a_gap_of_more_than_half_an_hour(self):
        self.assertEqual(self.data["segments"], [[[T, 1]], [[T + 120, 3], [T + 180, 4]], [[T + 4000, 5]]])

    def test_a_marker_spans_rows_where_jobs_waited_while_cpu_and_ram_stayed_under_half(self):
        self.assertEqual(self.data["waits"], [{"from": T + 60, "to": T + 180, "peak": 3}, {"from": T + 240, "to": T + 300, "peak": 1}, {"from": T + 5000, "to": T + 5060, "peak": 1}])

    def test_a_blocked_span_needs_a_head_that_waited_ten_minutes_and_keeps_its_last_reason_and_steps(self):
        self.assertEqual(self.data["threshold"], 600)
        self.assertEqual(self.data["blocked"], [
            {
                "from": T + 240, "to": T + 360, "peak": 660, "head": QH, "reason": RAM,
                "steps": [{"id": QH, "reason": ESCALATED, "from": T + 240, "to": T + 240}, {"id": QH, "reason": RAM, "from": T + 300, "to": T + 300}],
                "hung": ["test-1001"], "jobs": OWNERS,
            },
            {"from": T + 5060, "to": T + 5120, "peak": 1200, "head": "deploy-1003", "reason": BEHIND, "steps": [{"id": "deploy-1003", "reason": BEHIND, "from": T + 5060, "to": T + 5060}], "hung": [], "jobs": {}},
        ])

    def test_a_head_under_ten_minutes_or_without_an_id_or_a_numeric_wait_is_not_blocked(self):
        self.assertEqual(self.data["under"], [])

    def test_a_hung_span_marks_rows_listing_a_suspect_hung_job_independent_of_the_head(self):
        self.assertEqual(self.data["hung"], [
            {"from": T + 300, "to": T + 360, "peak": 1, "steps": [{"id": QH, "reason": RAM, "from": T + 300, "to": T + 300}], "hung": ["test-1001"], "jobs": OWNERS},
            {"from": T + 5000, "to": T + 5060, "peak": 1, "steps": [], "hung": ["test-1001"], "jobs": {}},
        ])
        self.assertEqual(self.data["quiet"], [])

    def test_queue_head_rows_carry_agent_and_task_and_only_the_last_step_of_a_job_that_still_waits_offers_a_skip(self):
        rows = self.data["rows"]
        self.assertEqual(rows["waiting"], {
            "heads": [
                {"id": QH, "reason": ESCALATED, "from": T + 240, "to": T + 240, "agent": "Stage", "task": "a", "job": None},
                {"id": QH, "reason": RAM, "from": T + 300, "to": T + 300, "agent": "Stage", "task": "a", "job": {"id": QH, "status": "waiting", "override": False}},
            ],
            "hung": [{"id": "test-1001", "agent": "Docs", "task": "work/gone"}],
        })
        self.assertEqual((rows["granted"], rows["unread"]), ([None, None], [None, None]))
        self.assertEqual(rows["ownerless"]["heads"], [{"id": "deploy-1003", "reason": BEHIND, "from": T + 5060, "to": T + 5060, "agent": "", "task": "", "job": {"id": "deploy-1003", "status": "waiting"}}])
        self.assertEqual(rows["hung"], {"heads": [], "hung": [{"id": "test-1001", "agent": "", "task": ""}]})
        self.assertEqual(rows["unmarked"], {"heads": [{"id": "x", "reason": "", "from": T, "to": T, "agent": "", "task": "", "job": None}], "hung": [{"id": "constructor", "agent": "", "task": ""}]})

    def test_an_asleep_gpu_gets_its_own_spans(self):
        self.assertEqual(self.data["asleep"],[{"name": "0000:01:00.0", "spans": [{"from": T, "to": T + 120, "peak": 1}, {"from": T + 5000, "to": T + 5120, "peak": 1}]}])

    def test_an_awake_gpu_without_a_reading_gets_unknown_spans_apart_from_asleep_ones(self):
        self.assertEqual(self.data["unknown"], [{"name": "0000:01:00.0", "spans": [{"from": T + 300, "to": T + 360, "peak": 1, "causes": [MISMATCH]}]}])

    def test_an_unknown_span_names_each_distinct_nvidia_smi_error_of_its_rows_once(self):
        self.assertEqual(self.data["causeless"], [{"name": "0000:01:00.0", "spans": [
            {"from": T, "to": T + 180, "peak": 1, "causes": ["other"]},
            {"from": T + 240, "to": T + 300, "peak": 1, "causes": [MISMATCH]},
        ]}])

    def test_tokens_stack_per_hour_with_the_biggest_agent_at_the_bottom(self):
        stack = self.data["stack"]
        self.assertEqual((stack["agents"], stack["top"]), (["Stage", "Skills"], 500))
        first, second = stack["bars"]
        self.assertEqual((first["t"], first["total"]), (T, 385))
        self.assertEqual([(part["agent"], part["from"], part["to"], part["models"]) for part in first["parts"]], [("Stage", 0, 10, ["opus"]), ("Skills", 10, 385, ["opus", "haiku"])])
        self.assertEqual({key: first["parts"][1][key] for key in ("input", "output", "cache_read", "cache_write")}, {"input": 15, "output": 20, "cache_read": 300, "cache_write": 40})
        self.assertEqual((second["t"], [(part["agent"], part["to"]) for part in second["parts"]]), (T + 3600, [("Stage", 500)]))

    def test_the_hardware_series_merge_disks_host_and_gpu_lines_onto_one_axis(self):
        self.assertEqual(self.data["hardware"], [["/", "disk", 8], ["/mnt", "disk", 1], ["CPU", "host", 8], ["RAM", "host", 8], ["Swap", "host", 8], ["0000:01:00.0", "util", 8], ["0000:01:00.0", "vram", 8]])

    def test_accumulated_tokens_are_per_agent_running_sums_from_zero_at_each_hour_end(self):
        found = self.data["accumulated"]
        self.assertEqual((found["agents"], found["top"]), (["Stage", "Skills"], 510))
        self.assertEqual(found["lines"], [{"agent": "Stage", "points": [[T, 0], [T + 3600, 10], [T + 7200, 510]]}, {"agent": "Skills", "points": [[T, 0], [T + 3600, 375], [T + 7200, 375]]}])

    def test_accumulated_sums_never_decrease_and_end_at_each_agents_total(self):
        many = self.data["many"]
        self.assertTrue(many["rising"])
        self.assertEqual(many["finals"], many["totals"])
        self.assertEqual(many["top"], max(many["totals"].values()))
        self.assertEqual(len(many["lengths"]), 1)

    def test_burnup_scales_done_and_scope_to_percent_of_the_largest_scope_in_the_window(self):
        found = self.data["burnup"]
        self.assertEqual(found["top"], 5)
        self.assertEqual(found["done"], [[1, 0], [2, 20], [3, 100], [4, 80]])
        self.assertEqual(found["scope"], [[1, 40], [2, 80], [3, 100], [4, 80]])
        self.assertEqual(self.data["empty"], {"top": 0, "done": [[1, 0]], "scope": [[1, 0]]})

    def test_the_switch_steps_through_the_picked_panels_in_menu_order_and_wraps_at_either_end(self):
        steps = self.data["steps"]
        self.assertEqual(steps["forward"], ["accounts 2/3", "usage 3/3", "hardware 1/3", "accounts 2/3"])
        self.assertEqual(steps["backward"], ["usage 3/3", "accounts 2/3", "hardware 1/3", "usage 3/3"])
        self.assertEqual(steps["here"], {"kind": "accounts", "index": 2, "count": 3})
        self.assertEqual(steps["alone"], {"kind": "tokens", "index": 1, "count": 1})
        self.assertEqual(steps["none"], {"kind": None, "index": 0, "count": 0})

    def test_an_unpicked_current_panel_moves_the_switch_to_the_next_picked_one(self):
        steps = self.data["steps"]
        self.assertEqual(steps["unpicked"], ["accounts", "accounts", "hardware", "hardware", None])
        self.assertEqual(steps["fromUnpicked"], ["usage", "hardware"])


if __name__ == "__main__":
    unittest.main()
