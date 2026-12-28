from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from _rasci_support import RasciCase


class TestRasci(RasciCase):
    def _ranked(self) -> list[str]:
        return [line.split(" | ")[2].split(":")[0] for line in self._out("show")[2:] if line.startswith("| ")]

    def test_agents_order_ranks_before_the_pins_and_never_touches_them(self):
        self._run("set", "work/a1", "--worker", "Alpha", "--prio", "1")
        self._run("set", "work/b1", "--worker", "Beta", "--prio", "1")
        self._run("set", "work/b2", "--worker", "Beta", "--prio", "2")
        self._run("set", "work/c1", "--worker", "Gamma")
        self._run("set", "work/d1", "--worker", "Delta")
        self._claim("security/gui", "s9", "Epsilon", "line")
        self.assertEqual(
            self._out("agents"),
            ["1\tAlpha\t1\twork/a1", "2\tBeta\t2\twork/b1, work/b2", "3\tGamma\t1\twork/c1", "4\tDelta\t1\twork/d1", "5\tEpsilon\t0\t-"],
        )
        self.assertEqual(self._ranked(), ["work/a1", "work/b1", "work/b2", "work/c1", "work/d1"])
        register = (self.root / "rasci.json").read_text(encoding="utf-8")
        self.assertEqual(
            self._out("agents", "order", "Gamma, Beta,Epsilon"),
            ["agent order: Gamma, Beta, Epsilon; the others follow by register rank; task --prio pins unchanged"],
        )
        self.assertEqual((self.root / "rasci.json").read_text(encoding="utf-8"), register)
        stored = json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["agents"], ["Gamma", "Beta", "Epsilon"])
        self.assertEqual(
            self._out("agents"),
            ["1\tGamma\t1\twork/c1", "2\tBeta\t2\twork/b1, work/b2", "3\tEpsilon\t0\t-", "4\tAlpha\t1\twork/a1", "5\tDelta\t1\twork/d1"],
        )
        self.assertEqual(self._ranked(), ["work/c1", "work/b1", "work/b2", "work/a1", "work/d1"])
        self.assertIn("prio: 1", self._out("get", "work/a1"))
        for args in (("agents", "order", "Gamma,Nobody"), ("agents", "order", "Beta,Beta"), ("agents", "order", " , "), ("agents", "sort")):
            with self.subTest(args=args):
                self.assertEqual(self._run(*args).returncode, 2)
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8")), stored)

    def test_agents_lists_one_row_per_agent_with_its_sessions_and_subagents_and_unassigned_last(self):
        for task, worker in (("work/m1", "Main 2.0"), ("work/m2", "subagent general-purpose (opus) for Main 2.0"), ("work/m3", "Main 2.0 + subagent general-purpose (opus)"),
                             ("work/s1", "Skills (this session)"), ("work/s2", "Skills session (robot)"), ("work/u1", "subagent general-purpose (opus) x2"),
                             ("work/u2", "-"), ("work/t1", "Stage 2.0 (session 11e79cb1)")):
            self._run("set", task, "--worker", worker)
        self.assertEqual([line.split("\t")[1:3] for line in self._out("agents")],
                         [["Main 2.0", "3"], ["Skills", "2"], ["Stage 2.0", "1"], ["Unassigned", "2"]])
        self.assertEqual(self._run("agents", "order", "Unassigned,Stage 2.0,Skills").returncode, 0)
        self.assertEqual([line.split("\t")[1] for line in self._out("agents")], ["Stage 2.0", "Skills", "Main 2.0", "Unassigned"])
        self.assertEqual(self._ranked()[:3], ["work/t1", "work/s1", "work/s2"])
        self.assertEqual(self._run("agents", "order", "Skills session (robot)").returncode, 2)

    def test_a_stored_agent_without_a_task_keeps_its_place_through_a_save_and_gets_it_back_on_return(self):
        for task, worker in (("work/a1", "Alpha"), ("work/b1", "Beta"), ("work/c1", "Gamma")):
            self._run("set", task, "--worker", worker)
        self.assertEqual(self._run("agents", "order", "Alpha,Beta,Gamma").returncode, 0)
        self._run("set", "work/b1", "--status", "done")
        self.assertEqual([line.split("\t")[1] for line in self._out("agents")], ["Alpha", "Gamma"])
        self.assertEqual(self._run("agents", "order", "Gamma,Alpha").returncode, 0)
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))["agents"], ["Gamma", "Alpha", "Beta"])
        self._run("set", "work/b2", "--worker", "Beta")
        self.assertEqual([line.split("\t")[1] for line in self._out("agents")], ["Gamma", "Alpha", "Beta"])
        self.assertEqual(self._run("agents", "order", "Beta,Gamma").returncode, 0)
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))["agents"], ["Beta", "Gamma", "Alpha"])
        self.assertEqual(self._run("agents", "order", "Delta").returncode, 2)

    def test_a_stale_pin_of_an_unlisted_agent_ranks_after_every_listed_agent(self):
        self._run("set", "work/old", "--worker", "Retired", "--prio", "1")
        self._run("set", "work/x1", "--worker", "Main")
        self._run("set", "work/x2", "--worker", "Main", "--prio", "5")
        self._run("set", "work/y1", "--worker", "Stage")
        self._run("set", "work/z1", "--worker", "Other")
        self.assertEqual(self._run("agents", "order", "Stage,Main").returncode, 0)
        self.assertEqual(self._ranked(), ["work/y1", "work/x2", "work/x1", "work/old", "work/z1"])
        self.assertIn("prio: 1", self._out("get", "work/old"))

    def test_the_old_order_command_stores_the_agent_order_and_says_so(self):
        self._run("set", "work/a1", "--worker", "Alpha", "--prio", "3")
        self._run("set", "work/b1", "--worker", "Beta")
        done = self._run("order", "Beta,Alpha")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("rasci: `order` is now `agents order`", done.stderr)
        self.assertIn("no longer writes --prio pins", done.stderr)
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))["agents"], ["Beta", "Alpha"])
        self.assertIn("prio: 3", self._out("get", "work/a1"))
        self.assertNotIn("prio: 1", self._out("get", "work/b1"))

    def test_a_broken_agent_order_file_ranks_like_none(self):
        self._run("set", "work/a1", "--worker", "Alpha")
        self._run("set", "work/b1", "--worker", "Beta")
        for text in ("{not json", json.dumps({"agents": "Beta"}), json.dumps({"agents": [1, "Beta"]}), json.dumps([1])):
            with self.subTest(text=text):
                (self.root / "agent-order.json").write_text(text, encoding="utf-8")
                self.assertEqual(self._ranked(), ["work/a1", "work/b1"])

    def test_the_agent_order_never_reads_or_writes_through_a_link_fifo_or_deep_nesting(self):
        self._run("set", "work/a1", "--worker", "Alpha")
        self._run("set", "work/b1", "--worker", "Beta")
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_text(json.dumps({"agents": ["Beta"]}), encoding="utf-8")
        order = self.root / "agent-order.json"
        order.symlink_to(outside)
        self.assertEqual(self._ranked(), ["work/a1", "work/b1"])
        order.unlink()
        order.write_text("[" * 100000, encoding="utf-8")
        self.assertEqual(self._ranked(), ["work/a1", "work/b1"])
        order.unlink()
        os.mkfifo(order, 0o600)
        self.assertEqual(self._run("agents", timeout=20).stdout.splitlines(), ["1\tAlpha\t1\twork/a1", "2\tBeta\t1\twork/b1"])
        order.unlink()
        lock = self.root / "rasci.lock"
        lock.unlink(missing_ok=True)
        planted = Path(self.tmp.name) / "planted.lock"
        lock.symlink_to(planted)
        refused = self._run("agents", "order", "Beta,Alpha")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("agents order", refused.stderr)
        self.assertFalse(planted.exists() or order.exists())


if __name__ == "__main__":
    unittest.main()
