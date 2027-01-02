"""Requirement 380: circles rank before the agents inside them, in the register and in the queue alike."""

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import time
import unittest

from _rasci_support import REPO_ROOT, RasciCase
from kvb_org_queue import support as fixtures

SKILLS = REPO_ROOT / "skills"
RANKING = fixtures._load(SKILLS / "kvb-org-rasci" / "scripts" / "core" / "ranking.py")
STARVING = fixtures._load(SKILLS / "kvb-org-queue" / "scripts" / "core" / "waiting" / "starving.py")
CIRCLES = {"alpha": {"name": "Alpha", "agents": ["Ada", "Bo"], "people": [], "circles": []}, "beta": {"name": "Beta", "agents": ["Cy", "Ada"], "people": [], "circles": []}}


def score(row: dict) -> float | None:
    return row.get("score")


def ranking_of(order: list[str], agents: list[str]) -> object:
    return RANKING.Ranking({name: name for name in ("Ada", "Bo", "Cy", "Dee")}, agents, RANKING.Circles(CIRCLES, order), score)


def ranking() -> object:
    return ranking_of(["alpha", "beta"], ["Cy", "Ada", "Bo"])


class TestChain(unittest.TestCase):
    STRONG = ({"circle": "alpha"}, {"worker": "Cy"}, {"prio": 1}, {"score": 9.0})
    WEAK = ({"circle": "beta"}, {"worker": "Bo"}, {"prio": 2}, {"score": 1.0})

    def test_each_layer_outranks_every_layer_below_it(self):
        for high, low in itertools.combinations(range(4), 2):
            with self.subTest(high=self.STRONG[high], low=self.STRONG[low]):
                same = {"circle": "alpha", "worker": "Cy"}
                rows = {"work/a-loses": {**same, **self.WEAK[high], **self.STRONG[low]}, "work/b-wins": {**same, **self.STRONG[high], **self.WEAK[low]}}
                self.assertEqual(ranking().ranked(rows), ["work/b-wins", "work/a-loses"])

    def test_a_circle_ranked_first_goes_first_even_when_the_other_ones_agent_ranks_higher(self):
        rows = {"work/a": {"worker": "Cy"}, "work/b": {"worker": "Bo"}}
        self.assertEqual(ranking().ranked(rows), ["work/b", "work/a"])
        self.assertEqual(ranking_of([], ["Cy", "Ada", "Bo"]).ranked(rows), ["work/a", "work/b"])

    def test_a_task_belongs_to_the_circle_it_names_else_to_the_first_one_of_its_agent(self):
        circles = RANKING.Circles(CIRCLES, ["beta", "alpha"])
        for row, agent, expected in (({}, "Ada", "alpha"), ({"circle": "beta"}, "Ada", "beta"), ({"circle": "gone"}, "Cy", "beta"), ({}, "Dee", "")):
            with self.subTest(row=row, agent=agent):
                self.assertEqual(circles.of(row, agent), expected)

    def test_tasks_that_differ_by_their_name_alone_share_a_rank_so_arrival_decides(self):
        rows = {"work/z": {"worker": "Ada"}, "work/a": {"worker": "Ada"}, "work/p": {"worker": "Ada", "prio": 1}, "work/b": {"worker": "Cy"}}
        ranks = ranking().ranks(rows)
        self.assertEqual(ranks, {"work/p": 0, "work/a": 1, "work/z": 1, "work/b": 2})
        queue = fixtures._load(fixtures.QUEUE)
        waiting = [fixtures.job(1, task="work/z", name="Ada"), fixtures.job(2, task="work/a", name="Ada"), fixtures.job(3, task="work/b", name="Cy"), fixtures.job(4, task="work/p", name="Ada")]
        self.assertEqual([job["id"] for job in queue.ordered(waiting, ranks, {"Cy": 0, "Ada": 1})], ["j4", "j1", "j2", "j3"])

    def test_an_absolute_priority_of_a_lower_circle_goes_before_a_higher_one(self):
        queue = fixtures._load(fixtures.QUEUE)
        ranks = ranking().ranks({"work/a": {"worker": "Ada"}, "work/b": {"worker": "Cy"}})
        waiting = [fixtures.job(1, task="work/a", name="Ada"), fixtures.job(2, task="work/b", name="Cy")]
        self.assertEqual([job["id"] for job in queue.ordered(waiting, ranks, {})], ["j1", "j2"])
        self.assertEqual([job["id"] for job in queue.ordered(waiting, ranks, {}, {"j2": ("absolute", "an override")})], ["j2", "j1"])

    def test_every_task_names_the_layer_that_placed_it(self):
        rows = {"work/a": {"worker": "Bo"}, "work/b": {"worker": "Ada"}, "work/c": {"worker": "Ada", "prio": 1}, "work/d": {"worker": "Cy"},
                "work/e": {"worker": "Cy"}, "work/f": {"worker": "Ada", "prio": 9, "after": ["work/a"]}}
        found = ranking().layers(rows)
        self.assertEqual({task: place["layer"] for task, place in found.items()},
                         {"work/c": "agent", "work/a": "agent", "work/f": "after", "work/b": "prio", "work/d": "circle", "work/e": "name"})
        self.assertEqual(found["work/d"]["text"], "circle Beta rank 2, agent Cy rank 1")
        self.assertEqual(found["work/b"]["text"], "circle Alpha rank 1, agent Ada rank 2, no prio")
        self.assertEqual(ranking_of([], []).layers({"work/a": {"worker": "Dee"}})["work/a"]["text"], "no circle, agent Dee without a rank, first in, first out")


    def test_a_task_stands_behind_the_ones_it_follows_however_long_the_chain_is_and_a_ring_ends(self):
        many = 3000
        chain = {f"work/{number:04}": {"after": [f"work/{number + 1:04}"]} for number in range(many)}
        self.assertEqual(ranking().ranked(chain), sorted(chain, reverse=True))
        ring = {"work/a": {"after": ["work/b", "work/gone"]}, "work/b": {"after": ["work/a"]}, "work/c": {"after": ["work/a", "work/c"]}}
        self.assertEqual(ranking().ranked(ring), ["work/b", "work/a", "work/c"])


class TestRegister(RasciCase):
    def setUp(self):
        super().setUp()
        self.kept = self.home / ".local" / "state" / "agents-council"
        self.kept.mkdir(parents=True)
        self.root.mkdir()
        (self.root / "agent-order.json").write_text(json.dumps({"agents": ["Cy", "Ada", "Bo"]}), encoding="utf-8")
        for circle in ("alpha", "beta"):
            self.circles("circle", circle, "--name", CIRCLES[circle]["name"], *(part for agent in CIRCLES[circle]["agents"] for part in ("--agent", agent)))

    def circles(self, *args: str) -> str:
        code, told = self.asked(*args)
        self.assertEqual(code, 0, told)
        return told

    def asked(self, *args: str) -> tuple[int, str]:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
        done = subprocess.run([sys.executable, str(SKILLS / "kvb-dream" / "scripts" / "circles.py"), *args], env=env, capture_output=True, text=True, timeout=60, check=False)
        return done.returncode, done.stdout + done.stderr

    def listed(self) -> list[str]:
        return [line.split(" | ")[2] for line in self._out("show")[2:] if line.startswith("| ")]

    def test_the_signed_order_ranks_the_register_and_a_circle_that_is_gone_ranks_nothing(self):
        self._run("set", "work/a", "--worker", "Cy")
        self._run("set", "work/b", "--worker", "Bo")
        self.assertEqual(self.listed(), ["work/a", "work/b"])
        self.assertIn("alpha, beta", self.circles("order", "alpha", "beta"))
        self.assertEqual(self.listed(), ["work/b", "work/a"])
        self.assertIn("place: circle Alpha rank 1, agent Bo rank 3", self._out("get", "work/b"))
        self.circles("drop", "alpha")
        self.assertEqual(self.listed(), ["work/a", "work/b"])
        self.assertIn("place: circle Beta rank 1, agent Cy rank 1", self._out("get", "work/a"))
        code, told = self.asked("order", "alpha")
        self.assertEqual(code, 2)
        self.assertIn("there is no circle alpha", told)

    def test_a_task_names_its_circle_and_only_one_that_exists(self):
        self.circles("order", "alpha", "beta")
        self._run("set", "work/a", "--worker", "Ada")
        self._run("set", "work/b", "--worker", "Bo")
        self.assertEqual(self._run("set", "work/a", "--circle", "beta").returncode, 0)
        self.assertEqual(self.listed(), ["work/b", "work/a"])
        refused = self._run("set", "work/a", "--circle", "gamma")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("argument --circle: there is no circle 'gamma'; the circles are alpha, beta", refused.stderr)
        self.assertEqual(self._run("set", "work/a", "--circle", "").returncode, 0)
        self.assertEqual(self.listed(), ["work/a", "work/b"])

    def test_a_broken_order_is_named_and_never_read_as_no_order(self):
        self._run("set", "work/a", "--worker", "Ada")
        for broken in ("[]", '{"order": "alpha"}', "{"):
            with self.subTest(broken=broken):
                (self.kept / RANKING.ORDER).write_text(broken, encoding="utf-8")
                done = self._run("show")
                self.assertEqual(done.returncode, 2)
                self.assertIn(RANKING.ORDER, done.stderr)
        (self.kept / RANKING.ORDER).unlink()
        for broken in ('{"alpha": null}', '{"alpha": {"name": "Alpha"}}', '{"alpha": {"agents": []}}'):
            with self.subTest(broken=broken):
                (self.kept / RANKING.CIRCLES).write_text(broken, encoding="utf-8")
                done = self._run("show")
                self.assertEqual(done.returncode, 2)
                self.assertIn("no name or no agents of the circle alpha", done.stderr)


class TestQueue(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    run_queue = fixtures.Commands.run_queue

    def rows(self, **fields: dict) -> dict[str, dict]:
        """Args:
            fields: what each of the two waiting jobs holds besides, by id.
        """
        queue = fixtures._load(fixtures.QUEUE)
        me = (os.getpid(), queue.identity(os.getpid()))
        now = time.time()
        self.write_store([{**fixtures.stored(seq, "waiting", me, (None, None)), "polled": now, "code": queue.CODE, "enqueued": now - waited, **fields.get(f"test_{seq}", {})}
                          for seq, waited in ((1, 3700), (2, 3500))])
        done = self.run_queue("list", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return {row["id"]: row for row in json.loads(done.stdout)}

    def test_a_job_past_the_limit_is_marked_and_keeps_its_place(self):
        rows = self.rows()
        self.assertEqual({key: row.get(STARVING.KEY) for key, row in rows.items()}, {"test-1": 60, "test-2": None})
        self.assertEqual([row["position"] for row in rows.values()], [1, 2])
        self.assertEqual({row["place"]["layer"] for row in rows.values()}, {"name"})
        self.cfg["policy"] = {"warn_minutes": 30}
        self.write_config()
        self.assertEqual([row.get(STARVING.KEY) for row in self.rows().values()], [30, 30])

    def test_a_job_the_operator_set_aside_or_put_first_raises_no_warning(self):
        for fields in ({"parked": {"reason": "later", "ts": time.time()}}, {"jump": {"ts": time.time(), "at": 0}}):
            with self.subTest(fields=fields):
                self.assertNotIn(STARVING.KEY, self.rows(test_1=fields)["test-1"])

    def test_jump_moves_a_late_job_to_the_front_and_waiting_alone_does_not(self):
        self.assertEqual(list(self.rows(test_2={"enqueued": time.time() - 90000})), ["test-1", "test-2"])
        self.assertEqual(self.run_queue("jump", "test-2").returncode, 0)
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertEqual([row["id"] for row in rows], ["test-2", "test-1"])


if __name__ == "__main__":
    unittest.main()
