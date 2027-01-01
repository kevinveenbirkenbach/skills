"""Exercise requirement 351: the hub lists every review run from one source."""

from __future__ import annotations

import json
import time
from unittest import main, mock

import _review_runs_fake as fake
from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import reviewruns

FIELDS = {"id", "job", "agent", "session", "repository", "target", "base", "head", "files", "tier", "state", "place", "reason", "ram", "lenses", "verdict", "stamped"}
DEMO = "github.com/me/demo"


class RunsCase(HubCase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.root = fake.install(self, self.now)

    def answer(self, path: str) -> dict:
        status, _, body = self.get(path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def runs(self) -> dict[str, dict]:
        return {run["id"]: run for run in self.answer("/api/state")["review_runs"]}

    def entries(self, **changes: dict) -> None:
        """Args:
            changes: per queue id, its dashes as underscores, the fields to
                change on its entry, None to take the entry out.
        """
        held = [{**entry, **changes.get(entry["id"].replace("-", "_"), {})} for entry in fake.entries(self.root, self.now) if changes.get(entry["id"].replace("-", "_"), {}) is not None]
        self.write_council({"queue.json": {"seq": 3, "entries": held}})


class TestOneSource(RunsCase):
    def test_the_state_lists_a_running_and_a_waiting_run_with_every_field(self):
        listed = self.answer("/api/state")["review_runs"]
        self.assertEqual([run["id"] for run in listed], [fake.RUNS["running"], fake.RUNS["waiting"], fake.RUNS["stamped"]])
        for run in listed:
            self.assertEqual(set(run), FIELDS)
        running, waiting, _ = listed
        shared = {"repository": DEMO, "target": f"range {fake.BASE}..HEAD", "base": fake.BASE, "files": 12, "tier": "medium", "verdict": "", "stamped": ""}
        self.assertEqual({key: running[key] for key in (*shared, "job", "agent", "session", "head", "state", "place", "reason")},
                         {**shared, "job": "review-1", "agent": "Ann", "session": "s-ann", "head": fake.HEADS["running"], "state": "running", "place": None, "reason": ""})
        self.assertEqual({key: waiting[key] for key in (*shared, "job", "agent", "session", "head", "state", "place", "reason")},
                         {**shared, "job": "review-2", "agent": "Bob", "session": "s-bob", "head": fake.HEADS["waiting"], "state": "waiting", "place": 2, "reason": fake.REASON})
        self.assertEqual([(lens["name"], lens["state"], lens["minutes"]) for lens in running["lenses"]], [("security", "clean", 4), ("quality", "running", 5), ("secrets", "waiting", None), ("principles", "findings", 1)])
        self.assertEqual((running["ram"]["booked"], waiting["ram"]), (fake.BOOKED["review-1"], {"booked": fake.BOOKED["review-2"], "peak": None}))
        self.assertGreater(running["ram"]["peak"], 0)

    def test_negative_control_no_review_job_no_run(self):
        self.entries(review_1={"kind": "test"}, review_2=None)
        self.assertEqual([run["state"] for run in self.runs().values()], ["stamped"])

    def test_a_review_job_without_a_record_is_listed_with_what_the_queue_says(self):
        self.entries(review_1=None, review_2={"cmd": "python3 -I review.py held-base --repo /x"})
        run = self.runs()["review-2"]
        self.assertEqual((run["agent"], run["repository"], run["place"], run["lenses"], run["files"], run["head"]), ("Bob", DEMO, 2, [], None, ""))

    def test_a_run_whose_hold_is_gone_before_its_lenses_ended_is_left_out(self):
        self.entries(review_1=None)
        self.assertEqual({run["state"] for run in self.runs().values()}, {"waiting", "stamped"})

    def test_a_job_queue_py_has_not_listed_yet_waits_behind_the_listed_ones(self):
        self.entries(review_1={"id": "review-9", "status": "waiting"})
        self.assertEqual({run["job"]: run["place"] for run in self.runs().values() if run["state"] == "waiting"}, {"review-2": 2, "review-9": 3})

    def test_a_store_nobody_can_read_leaves_the_queue_s_own_words(self):
        self.write_council({"review.sqlite3": "no database"})
        listed = self.answer("/api/state")["review_runs"]
        self.assertEqual([(run["job"], run["state"], run["lenses"]) for run in listed], [("review-1", "running", []), ("review-2", "waiting", [])])

    def test_a_malformed_record_is_no_run(self):
        fake.stored(self.council, "runs", {"d" * 16: {"head": "d" * 40, "announced": 1, "lenses": [{"name": "security", "state": "odd"}]}, "e" * 16: []}, self.now)
        self.assertEqual(set(self.runs()), set(fake.RUNS.values()))

    def test_a_row_of_the_store_of_another_type_stops_neither_page(self):
        store = fake.store_module()
        record = fake.record("stamped", self.root, self.now)
        for key, value, at in (("d" * 16, {**record, "tree": ["x"]}, self.now), ("e" * 16, {**record, "tree": {}}, self.now), ("8" * 16, {**record, "tree": "\ud800"}, self.now),
                               ("7" * 16, {**record, "announced": 10**400}, self.now), ("f" * 16, record, "soon"), (b"\xff", record, self.now), ("9" * 16, record, b"\xff")):
            with self.subTest(key=key), store.opened(self.council / store.NAME) as connection:
                store.written(connection, "runs", [(key, value, None)], at=at)
                store.written(connection, "stamps", [(fake.TREES["running"], {"verdict": "clean"}, None)], at=b"\xff")
            for path in ("/api/state", "/api/harbour"):
                self.assertEqual({run["id"] for run in self.answer(path)["review_runs"]}, set(fake.RUNS.values()))

    def test_old_runs_and_every_worktree_cost_one_look_each_poll(self):
        old = {f"{at:016x}": fake.record("stamped", self.root, self.now) for at in range(20)}
        fake.stored(self.council, "runs", old, self.now - reviewruns.RECENT_SECONDS - 60)
        with mock.patch.object(reviewruns, "described", wraps=reviewruns.described) as described, mock.patch.object(reviewruns, "worktrees_of", wraps=reviewruns.worktrees_of) as worktrees:
            self.runs()
        self.assertEqual({call.args[0] for call in described.call_args_list}, set(fake.RUNS.values()))
        self.assertEqual(worktrees.call_count, 1)


class TestStamp(RunsCase):
    def ended(self, name: str) -> None:
        ended = [{"name": "security", "state": "clean", "started": self.now - 60, "ended": self.now - 30, "reason": ""}]
        fake.stored(self.council, "runs", {fake.RUNS[name]: {**fake.record(name, self.root, self.now), "lenses": ended}}, self.now)

    def test_a_run_shows_the_verdict_and_time_of_the_stamp_that_lands_after_it(self):
        self.entries(review_1=None)
        self.ended("running")
        self.assertEqual(self.runs()[fake.RUNS["running"]]["state"], "ended")
        fake.stamp(self.council, "running", "blocked", self.now)
        run = self.runs()[fake.RUNS["running"]]
        self.assertEqual((run["state"], run["verdict"], run["stamped"]), ("stamped", "blocked", fake.iso(self.now)))

    def test_negative_control_a_stamp_from_before_the_run_is_not_its_own(self):
        self.entries(review_1=None)
        self.ended("running")
        fake.stamp(self.council, "running", "clean", self.now - 3600)
        self.assertEqual(self.runs()[fake.RUNS["running"]]["state"], "ended")

    def test_the_stamped_run_keeps_the_agent_and_repository_its_record_names(self):
        run = self.runs()[fake.RUNS["stamped"]]
        self.assertEqual((run["agent"], run["session"], run["repository"], run["verdict"]), ("Cid", "s-cid", "scan/outside/elsewhere", "clean"))

    def test_a_run_of_yesterday_is_gone(self):
        fake.stored(self.council, "runs", {fake.RUNS["stamped"]: fake.record("stamped", self.root, self.now)}, self.now - reviewruns.RECENT_SECONDS - 60)
        self.assertNotIn(fake.RUNS["stamped"], self.runs())


class TestHarbour(RunsCase):
    def test_the_harbour_answers_the_same_runs_as_the_state(self):
        shown = self.answer("/api/harbour")["review_runs"]
        self.assertEqual(shown, self.answer("/api/state")["review_runs"])
        self.assertEqual(len(shown), 3)

    def test_negative_control_both_follow_the_queue(self):
        before = self.answer("/api/harbour")["review_runs"]
        self.entries(review_1=None)
        after = self.answer("/api/harbour")["review_runs"]
        self.assertNotEqual(before, after)
        self.assertEqual(after, self.answer("/api/state")["review_runs"])


class TestCardHeads(RunsCase):
    def heads(self, command: str, place: str) -> list[str] | None:
        """Returns:
            The heads /api/match names on the card of an operator row that
            runs command in the worktree place, None without any.
        """
        row = {"title": command, "workdir": str(self.root / place), "description": "send it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/send": row}})
        cards = {card["id"]: card for card in self.answer("/api/match")["cards"]}
        return cards["operator/send" if "operator/send" in cards else "operator:operator/send"].get("heads")

    def test_a_push_card_names_the_head_of_the_worktree_it_runs_in(self):
        for command in ("git push origin HEAD", "git sign && gipsn", "gh pr create --fill"):
            with self.subTest(command=command):
                self.assertEqual(self.heads(command, fake.PLACES["running"]), [fake.HEADS["running"]])

    def test_a_merge_of_a_pull_request_names_the_pinned_head(self):
        self.assertEqual(self.heads(f"gh pr merge 44 --repo a/b --match-head-commit {fake.HEADS['waiting']}", fake.PLACES["running"]), [fake.HEADS["waiting"]])

    def test_a_merge_preview_names_the_commit_it_brings_in(self):
        merge = {"kind": "merge", "head": "1" * 40, "base": "2" * 40, "target": "3" * 40, "error": ""}
        self.assertEqual(reviewruns.heads_of({"command": "git merge x", "merge": merge}, {}), ["3" * 40])
        self.assertEqual(reviewruns.heads_of({"command": "git commit-tree x", "merge": {**merge, "kind": "commit-tree"}}, {}), [])

    def test_negative_control_a_card_that_sends_nothing_names_none(self):
        self.assertIsNone(self.heads("make test", fake.PLACES["running"]))
        self.assertIsNone(self.heads("git push origin HEAD", "nowhere"))
        self.assertEqual(reviewruns.heads_of({"command": ASK["command"]}, {}), [])


if __name__ == "__main__":
    main()
