"""Exercise requirement 351 in kvb-code-review: what a run says of itself."""

from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace
from unittest import main, mock

from hub_support import REPO_ROOT
from kvb_orchestrator import crons, reviewruns
from review_support import (
    HIGH,
    STORE,
    ReviewCase,
    queue_job_variable,
    script,
    store_module,
)

FOUND = json.dumps([{**HIGH, "tool": "lizard", "lens": "ccn"}])


class ProgressCase(ReviewCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {**self.env, queue_job_variable(): "review-1"})
        patch.start()
        self.addCleanup(patch.stop)
        self.council = self.root / "council"
        self.review = script("review")
        self.hub = SimpleNamespace(council=self.council, queue_order=SimpleNamespace(get=lambda **_asked: None), tree=SimpleNamespace(get=lambda: {"repos": []}))

    def announced(self) -> tuple[dict, list, dict]:
        """Returns:
            (found, jobs, skipped) of a run that announced itself and whose
            hold the queue lists as active.
        """
        args = self.review.parser().parse_args(["run", "--repo", str(self.repo), "--target", self.target, "--task", "work/review", "--tier", "full"])
        found = self.review.state(args.repo, args.target, [], args)
        jobs, skipped = self.review.review_run.lens_jobs(found, args)
        hold = ["queue.py", "hold", "--", str(REPO_ROOT / "skills" / "kvb-code-review" / "scripts" / "review.py"), "held-base"]
        held = self.review.review_progress.announced(found, jobs, skipped, hold)
        self.assertEqual(held[:-1], [*hold, "--run"])
        entry = {"id": "review-1", "kind": "review", "status": "active", "enqueued": time.time() - 5, "name": "Ann", "session": "s-ann", "repository": "demo", "workdir": str(self.repo), "cmd": " ".join(held[3:])}
        (self.council / "queue.json").write_text(json.dumps({"seq": 1, "entries": [entry]}), encoding="utf-8")
        return {**found, "run": held[-1]}, jobs, skipped

    def shown(self) -> list[dict]:
        return reviewruns.listed(self.hub, crons.queue_entries(self.council, list), time.time())

    def states(self) -> dict[str, str]:
        [run] = self.shown()
        return {lens["name"]: lens["state"] for lens in run["lenses"]}

    def executed(self, answers: dict[str, dict]) -> tuple[dict[str, dict], dict]:
        """Args:
            answers: per lens what its process ends with, code 0 and an
                empty answer unless given.

        Returns:
            (seen, run): per lens what the hub showed of all lenses while it
            ran, and the run's found.
        """
        found, jobs, skipped = self.announced()
        seen = {}

        def run_one(_repo: object, job: tuple) -> tuple[str, dict]:
            name = job[0].name
            seen[name] = self.states()
            return name, {"started": time.time(), "code": 0, "stdout": "[]", "stderr": "", **answers.get(name, {})}

        with mock.patch.object(self.review.review_lenses, "run_one", run_one):
            self.review.review_run.executed(found, jobs, skipped)
        return seen, found


class TestProgress(ProgressCase):
    def test_a_lens_runs_on_the_hub_while_it_runs_and_ends_clean_or_with_findings(self):
        seen, _ = self.executed({"principles": {"stdout": FOUND}, "security": {"stdout": json.dumps({"security": 100, "findings": []})}})
        order = list(seen)
        self.assertGreater(len(order), 2)
        for at, name in enumerate(order):
            with self.subTest(lens=name):
                self.assertEqual(seen[name][name], "running")
                self.assertEqual({seen[name][later] for later in order[at + 1:]} - {"waiting"}, set())
                self.assertNotIn("running", {seen[name][earlier] for earlier in order[:at]})
        after = self.states()
        self.assertEqual((after["security"], after["principles"]), ("clean", "findings"))
        self.assertNotIn("running", after.values())

    def test_a_lens_whose_findings_are_all_accepted_is_clean_when_it_ends_and_when_the_memory_answers(self):
        with mock.patch.object(self.review.review_run.review_accepted, "parted", lambda _repo, findings: ([], findings)):
            self.executed({"principles": {"stdout": FOUND}})
            self.assertEqual(self.states()["principles"], "clean")
            self.announced()
            self.assertEqual(self.states()["principles"], "clean")

    def test_a_list_of_accepted_ones_nobody_can_read_leaves_the_findings_and_every_later_lens(self):
        def parted(_repo: object, findings: list[dict]) -> tuple[list[dict], list[dict]]:
            if findings:
                raise ValueError("line 1")
            return [], []

        with mock.patch.object(self.review.review_run.review_accepted, "parted", parted):
            self.executed({"principles": {"stdout": FOUND}})
        states = self.states()
        self.assertEqual(states["principles"], "findings")
        self.assertEqual(set(states.values()) & {"waiting", "running"}, set())

    def test_a_finding_the_change_only_brings_along_leaves_its_lens_clean(self):
        with mock.patch.object(self.review.review_run.review_own, "own", lambda _repo, _scope, _findings: []):
            self.executed({"principles": {"stdout": FOUND}})
        self.assertEqual(self.states()["principles"], "clean")

    def test_a_lens_that_breaks_off_is_skipped_with_its_reason(self):
        self.executed({"security": {"stdout": "no json"}})
        [run] = self.shown()
        lens = next(lens for lens in run["lenses"] if lens["name"] == "security")
        self.assertEqual(lens["state"], "skipped")
        self.assertNotEqual(lens["reason"], "")

    def test_negative_control_before_the_first_lens_starts_none_runs(self):
        self.announced()
        self.assertNotIn("running", self.states().values())
        self.assertIn("waiting", self.states().values())

    def test_the_ended_run_keeps_its_agent_once_the_queue_forgot_it(self):
        self.executed({})
        (self.council / "queue.json").write_text(json.dumps({"seq": 1, "entries": []}), encoding="utf-8")
        [run] = self.shown()
        self.assertEqual((run["state"], run["job"], run["agent"], run["session"], run["repository"]), ("ended", "review-1", "Ann", "s-ann", "demo"))

    def test_an_old_run_nobody_wrote_goes_when_the_next_one_is_announced(self):
        progress = script("review_progress")
        store = store_module()
        self.council.mkdir(exist_ok=True)
        with store.opened(self.root / STORE) as connection:
            store.written(connection, "runs", [("old", {}, None)], at=time.time() - progress.KEPT_SECONDS - 60)
            store.written(connection, "runs", [("young", {}, None)])
            self.announced()
            self.assertEqual(set(store.fetched(connection, "runs", ["old", "young"])), {"young"})


class TestHeldRun(ReviewCase):
    def runs(self) -> list[dict]:
        return list(reviewruns.stored((self.root / STORE).parent)[0].values())

    def test_a_run_through_the_queue_leaves_one_record_with_every_lens_ended(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        [run] = self.runs()
        self.assertEqual((run["head"], run["files"]), (self.head(), 2))
        self.assertEqual({lens["state"] for lens in run["lenses"]} & {"waiting", "running"}, set())
        self.assertIn("quality", {lens["name"] for lens in run["lenses"]})

    def test_negative_control_a_dry_run_and_a_run_with_nothing_due_announce_none(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target, "--dry-run")
        self.assertEqual(self.runs(), [])
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(len(self.runs()), 1)

    def head(self) -> str:
        return script("review_scope").commit(self.repo, "HEAD")


if __name__ == "__main__":
    main()
