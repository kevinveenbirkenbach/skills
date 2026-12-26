from __future__ import annotations

import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import flowtime
from kvb_org_queue import support as fixtures
from test_hub_queue_priority import node

FLOW_TIME = HUB / "templates" / "flowtime.js"
LOG_PY = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "kvb-org-perform"
    / "scripts"
    / "log.py"
)
PROBE = r"""
const F = require(process.argv[1]);
const records = [
  {kind: "row", entered: 100, started: null, done: null},
  {kind: "decision", entered: 40, started: null, done: null},
  {kind: "commit", entered: 90, started: null, done: 95},
  {kind: "queue", entered: 10, started: null, done: null},
];
console.log(JSON.stringify({
  spans: [F.span(45), F.span(90), F.span(720), F.span(5400), F.span(200000), F.span(-1), F.span(null)],
  centre: F.centre({flow: {p50: 600}, wait: {p50: 120}, work: {p50: 480}, n: 3}),
  none: [F.centre(null), F.centre({flow: {p50: null}})],
  slowest: F.slowest(records, 160).map((record) => [record.kind, record.wait]),
  kinds: F.ofKinds(records, ["queue", "row"]).map((record) => record.kind),
  queries: [F.query(["queue"], [1, 2], "Main 2.0"), F.query(F.KINDS.map((kind) => kind.id), null, "")],
}));
"""


def flow(
    kind: str,
    entered: float,
    started: float | None,
    done: float | None,
    agent: str = "",
) -> dict:
    return flowtime.measured(
        flowtime.record(kind, f"{kind}-{entered}", "t", agent, (entered, started, done))
    )


class TestFlowRecords(unittest.TestCase):
    def test_wait_work_flow_and_efficiency_derive_from_one_record(self):
        found = flow("queue", 100, 160, 400)
        self.assertEqual(
            (found["wait"], found["work"], found["flow"], found["efficiency"]),
            (60, 240, 300, 0.8),
        )

    def test_a_kind_without_start_reports_flow_time_only_and_no_efficiency(self):
        found = flow("decision", 100, 150, 400)
        self.assertIsNone(found["started"])
        self.assertEqual(
            (found["wait"], found["work"], found["flow"], found["efficiency"]),
            (None, None, 300, None),
        )

    def test_an_open_record_has_no_flow_and_a_running_one_its_wait_only(self):
        running = flow("task", 100, 130, None)
        self.assertEqual(
            (running["wait"], running["work"], running["flow"]), (30, None, None)
        )
        self.assertEqual(flow("queue", 100, None, None)["wait"], None)

    def test_times_out_of_order_are_dropped_and_no_entering_means_no_record(self):
        found = flow("queue", 100, 50, 80)
        self.assertEqual((found["started"], found["done"]), (None, None))
        self.assertIsNone(flowtime.record("queue", "q", "t", "", (None, 10, 20)))

    def test_percentiles_are_nearest_rank_on_a_fixed_fixture(self):
        values = [float(value) for value in range(1, 21)]
        self.assertEqual(
            [flowtime.percentile(values, share) for _, share in flowtime.QUANTILES],
            [10.0, 17.0, 19.0],
        )
        self.assertIsNone(flowtime.percentile([], 0.5))
        self.assertNotEqual(flowtime.percentile(values, 0.85), 18.0)

    def test_summary_groups_finished_records_per_kind_and_all(self):
        records = [
            flow("queue", 0, 10, 110),
            flow("queue", 0, 30, 330),
            flow("decision", 0, None, 50),
            flow("queue", 0, 5, None),
        ]
        found = flowtime.summary(records)
        self.assertEqual(set(found), {"queue", "decision", "all"})
        self.assertEqual(
            (
                found["queue"]["n"],
                found["queue"]["flow"]["p50"],
                found["queue"]["wait"]["p50"],
            ),
            (2, 110, 10),
        )
        self.assertEqual(found["decision"]["wait"]["n"], 0)
        self.assertEqual(found["all"]["n"], 3)

    def test_the_filter_keeps_kinds_agent_and_the_span(self):
        records = [
            flow("queue", 0, 1, 5, "A"),
            flow("row", 0, 1, 5, "A"),
            flow("queue", 0, 1, 5, "B"),
            flow("queue", 50, None, None, "A"),
        ]
        self.assertEqual(len(flowtime.chosen(records, ("queue",), "A", (0, 100))), 2)
        self.assertEqual(len(flowtime.chosen(records, ("queue",), "A", (10, 40))), 0)
        self.assertEqual(
            len(flowtime.chosen(records, flowtime.KINDS, None, (0, 100))), 4
        )

    def test_bands_count_queued_running_and_done_over_the_span(self):
        records = [
            flow("queue", 0, 10, 20),
            flow("queue", 0, None, None),
            flow("pr", 5, None, None),
        ]
        points = flowtime.bands(records, (0, 20), 2)
        self.assertEqual(
            [(point["queued"], point["running"], point["done"]) for point in points],
            [(2, 0, 0), (1, 2, 0), (1, 1, 1)],
        )

    def test_queue_records_read_the_enqueue_time_and_skip_settled_live_entries(self):
        history = [
            {
                "id": "test-1-9",
                "kind": "test",
                "signature": "make test",
                "enqueued": 100,
                "start": 160,
                "end": 400,
                "name": "Flow",
            },
            {"id": "test-2-9", "kind": "test", "start": 500, "end": 600},
        ]
        live = [
            ({"id": "test-3", "status": "active", "granted": 700}, 650),
            ({"id": "test-1", "hub_outcome": {"exit": 0}}, 100),
        ]
        found = [
            flowtime.measured(one) for one in flowtime.queue_records(history, live)
        ]
        self.assertEqual(
            [(one["id"], one["wait"], one["flow"], one["agent"]) for one in found],
            [
                ("test-1-9", 60, 300, "Flow"),
                ("test-2-9", 0, 100, ""),
                ("test-3", 50, None, ""),
            ],
        )

    def test_task_records_enter_at_created_and_skip_operator_mirrors(self):
        tasks = {
            "work/a": {
                "created": "2026-12-11T10:00:00+00:00",
                "start": "2026-12-11T10:10:00+00:00",
                "end": "2026-12-11T11:00:00+00:00",
                "status": "done",
                "worker": "Flow",
            },
            "operator/x": {"start": "2026-12-11T10:00:00+00:00", "status": "running"},
        }
        found = [flowtime.measured(one) for one in flowtime.task_records(tasks)]
        self.assertEqual(
            [(one["id"], one["wait"], one["flow"], one["agent"]) for one in found],
            [("work/a", 600, 3600, "Flow")],
        )

    def test_a_run_line_is_one_run_record_that_never_waits_and_bad_lines_are_skipped(
        self,
    ):
        lines = [
            {
                "kind": "run",
                "time": "2026-12-11T10:30:00+00:00",
                "minutes": 12,
                "session": "s1",
                "description": "lane a",
                "task": "t",
            },
            {"kind": "spawn", "time": "2026-12-11T10:30:00+00:00"},
            {"kind": "run", "time": "2026-12-11T10:30:00+00:00", "minutes": "x"},
            {"kind": "run", "minutes": 3},
            [1],
        ]
        found = [flowtime.measured(one) for one in flowtime.run_records(lines)]
        self.assertEqual(
            [
                (
                    one["kind"],
                    one["title"],
                    one["wait"],
                    one["work"],
                    one["flow"],
                    one["agent"],
                )
                for one in found
            ],
            [("run", "lane a", 0, 720, 720, "")],
        )

    def test_a_run_line_naming_an_agent_gives_its_record_that_agent_and_the_agent_filter_finds_it(
        self,
    ):
        stamp = "2026-12-11T10:30:00+00:00"
        found = flowtime.run_records(
            [
                {
                    "kind": "run",
                    "time": stamp,
                    "minutes": 5,
                    "description": "a",
                    "agent": "Flow",
                },
                {"kind": "run", "time": stamp, "minutes": 5, "description": "b"},
            ]
        )
        self.assertEqual([one["agent"] for one in found], ["Flow", ""])
        picked = flowtime.chosen(found, ("run",), "Flow", (0, time.time()))
        self.assertEqual([one["title"] for one in picked], ["a"])

    def test_the_run_records_read_the_same_minutes_the_routing_evidence_reads(self):
        spec = importlib.util.spec_from_file_location("log_under_test", LOG_PY)
        log = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(log)
        with tempfile.TemporaryDirectory() as folder:
            log.LOG = Path(folder) / "log.jsonl"
            stamp = "2026-12-11T10:30:00+00:00"
            hand = {
                "kind": "run",
                "time": stamp,
                "session": "s",
                "description": "lane",
                "task": "lane",
                "task_class": "lookup",
                "tier": "fast",
                "model": "m",
                "effort": "e",
                "mode": "serial",
                "minutes": 4,
                "tokens": 1,
                "outcome": "ok",
                "planner": "",
            }
            log.LOG.write_text(
                "\n".join(
                    json.dumps(line)
                    for line in (hand, {**hand, "minutes": 9, "by": log.HOOKED})
                )
                + "\n",
                encoding="utf-8",
            )
            flow = [
                one["flow"]
                for one in map(flowtime.measured, flowtime.run_records(log.run_lines()))
            ]
            evidence = [task["minutes"] * 60 for task in log.tasks("lookup")]
        self.assertEqual((flow, evidence), ([240], [240.0]))

    def test_the_kind_filter_accepts_run(self):
        self.assertEqual(flowtime.kinds_of({"kinds": ["run,queue"]}), ("run", "queue"))

    def test_cards_count_from_asked_to_picked(self):
        decisions = [
            {
                "id": "d1",
                "created_ts": 100.0,
                "decided": "1970-01-01T00:05:00+00:00",
                "status": "decided",
                "question": "Q",
                "agent": "Flow",
            },
            {
                "id": "d2",
                "created_ts": 100.0,
                "decided": None,
                "status": "pending",
                "question": "Q2",
            },
        ]
        found = [
            flowtime.measured(one)
            for one in flowtime.card_records("decision", decisions, "question")
        ]
        self.assertEqual(
            [(one["id"], one["flow"]) for one in found], [("d1", 200.0), ("d2", None)]
        )

    def test_the_queue_history_row_carries_the_enqueue_time_and_the_agent(self):
        queue = fixtures._load(fixtures.QUEUE)
        entry = {**fixtures.job(1), "enqueued": 123.0, "name": "Flow"}
        row = queue.finished(entry, "make test", None, False, None)
        self.assertEqual((row["enqueued"], row["name"]), (123.0, "Flow"))
        self.assertNotIn(
            "enqueued",
            queue.finished(
                {key: value for key, value in entry.items() if key != "enqueued"},
                "make test",
                None,
                False,
                None,
            ),
        )


class TestFlowTimeModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PROBE, str(FLOW_TIME))

    def test_span_names_a_duration_in_its_largest_unit(self):
        self.assertEqual(
            self.data["spans"],
            ["45 s", "1.5 min", "12 min", "1.5 h", "2.3 d", "–", "–"],
        )

    def test_the_clock_centre_shows_p50_and_wait_work(self):
        self.assertEqual(
            self.data["centre"],
            {"p50": "10 min", "split": "wait 2 min | work 8 min", "n": 3},
        )
        self.assertEqual(self.data["none"], [None, None])

    def test_slowest_lists_open_operator_items_longest_waiting_first(self):
        self.assertEqual(self.data["slowest"], [["decision", 120], ["row", 60]])

    def test_the_kind_filter_and_the_query(self):
        self.assertEqual(self.data["kinds"], ["row", "queue"])
        self.assertEqual(
            self.data["queries"],
            ["/api/flow?kinds=queue&from=1&to=2&agent=Main%202.0", "/api/flow"],
        )


class TestFlowRoute(HubCase):
    def test_a_finished_queue_job_reads_alike_in_the_route_and_the_clock_centre(self):
        now = time.time()
        history = [
            {
                "id": "test-1-9",
                "kind": "test",
                "signature": "make test",
                "enqueued": now - 400,
                "start": now - 340,
                "end": now - 100,
                "name": "Flow",
            }
        ]
        self.write_council({"queue-history.jsonl": self.jsonl(history)})
        status, _, body = self.get("/api/flow?kinds=queue")
        self.assertEqual(status, 200, body)
        found = json.loads(body)
        self.assertEqual(
            [
                (one["id"], round(one["wait"]), round(one["flow"]))
                for one in found["records"]
            ],
            [("test-1-9", 60, 300)],
        )
        self.assertEqual(round(found["summary"]["queue"]["flow"]["p50"]), 300)
        today = self.snapshot()["flow_today"]
        if flowtime.day_start(now) <= now - 100:
            self.assertEqual(round(today["flow"]["p50"]), 300)

    def test_a_bad_kind_or_span_is_refused(self):
        for query in ("kinds=queue,nope", "from=10&to=5", "from=soon"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"/api/flow?{query}")[0], 400)


if __name__ == "__main__":
    unittest.main()
