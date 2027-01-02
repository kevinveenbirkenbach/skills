from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from typing import ClassVar

from hub_support import REPO_ROOT
from kvb_orchestrator.council import UNASSIGNED, canonical_agent, canonical_agents
from kvb_orchestrator.register import agent_order
from kvb_orchestrator.tasks import queue_chain
from test_hub_circle_rank import ranks_of

TEMPLATES = REPO_ROOT / "orchestrator" / "templates"
RASCI = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
WORKERS = {
    "Skills": "Skills",
    "Skills (this session)": "Skills",
    "Skills session (robot)": "Skills",
    "Stage 2.0": "Stage 2.0",
    "Stage 2.0 (session 11e79cb1)": "Stage 2.0",
    "Main 2.0": "Main 2.0",
    "Main (session af1817ec)": "Main",
    "Avatar 3.0": "Avatar 3.0",
    "session 555f75e7 (Avatar 3.0); subagents general-purpose (opus) x3 for 002, 003, 004+007": "Avatar 3.0",
    "session 555f75e7 (Avatar 3.0)": "Avatar 3.0",
    "session 555f75e7 (Avatar 3.0); subagent general-purpose (default) B1 manifest": "Avatar 3.0",
    "subagent general-purpose (opus) for Main 2.0": "Main 2.0",
    "Main 2.0 + subagent general-purpose (opus)": "Main 2.0",
    "subagent general-purpose (opus)": UNASSIGNED,
    "subagent general-purpose (opus) x2": UNASSIGNED,
    "subagent general-purpose (opus): E2E code bugs 1-5,7,9,10": UNASSIGNED,
    "subagent general-purpose (opus) L3 then L4": UNASSIGNED,
    "subagent general-purpose (default model)": UNASSIGNED,
    "infinito-nexus-core-9c": "infinito-nexus-core-9c",
    "-": UNASSIGNED,
}
PARITY = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("rasci_parity", sys.argv[1])
rasci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rasci)
print(json.dumps(rasci.canonical_agents(json.loads(sys.argv[2]), json.loads(sys.argv[3]))))
"""
SORT_PROBE = """
const A = require(process.argv[1]);
const O = require(process.argv[2]);
const order = ["Beta", "Alpha"];
const rankOf = (name) => A.rank(order, [name]);
const claim = (office, kind, agent) => {
  const [dimension, line] = kind === "line" ? office.split("/") : ["", ""];
  return {office, kind, dimension, line, agent, address: agent, session: `s-${agent}`, work: "-", beat: null};
};
const claims = [claim("chair", "chair", "Zeta"), claim("identity/a-ldap", "line", "Alpha"), claim("identity/b-oidc", "line", "Beta"),
  claim("cluster/a-web", "cluster", "Alpha"), claim("cluster/b-gate", "cluster", "Beta"), claim("work/a", "work", "Alpha"), claim("work/b", "work", "Beta")];
const byHolder = (a, b) => A.by((entry) => rankOf(entry.agent))(a, b);
const view = (chart) => ({staff: chart.staff.map((entry) => entry.office), units: chart.units.map((unit) => unit.positions.map((entry) => entry.office))});
console.log(JSON.stringify({
  ranks: ["Beta", "Alpha", "Gamma"].map(rankOf),
  aliases: A.rank(order, ["s-1", "Alpha"]),
  sorted: A.sort(["Delta", "Alpha", "Gamma", "Beta"], rankOf),
  plain: A.sort(["Delta", "Alpha", "Gamma", "Beta"], () => -1),
  tips: [A.tip(0, 2), A.tip(1, 2), A.tip(-1, 2)],
  ranked: view(O.chart(claims, byHolder)),
  byOffice: view(O.chart(claims)),
}));
"""


class TestCanonicalAgent(unittest.TestCase):
    def test_every_real_worker_text_names_one_agent_or_unassigned(self):
        mapped = canonical_agents(list(WORKERS), [])
        for worker, expected in WORKERS.items():
            with self.subTest(worker=worker):
                self.assertEqual(mapped[worker], expected)

    def test_a_known_name_wins_over_the_stripped_guess(self):
        self.assertEqual(canonical_agent("Skills session (robot)", ["Skills session"]), "Skills session")
        self.assertEqual(canonical_agent("Skills session (robot)", []), "Skills")

    def test_a_subagent_counts_for_its_parent_only_when_the_parent_is_a_known_agent(self):
        self.assertEqual(canonical_agent("subagent general-purpose (opus) for Main 2.0", ["Main 2.0"]), "Main 2.0")
        self.assertEqual(canonical_agent("subagent general-purpose (opus) for Main 2.0", []), UNASSIGNED)
        self.assertEqual(canonical_agent("session 555f75e7", ["Avatar 3.0"]), UNASSIGNED)

    def test_without_canonical_names_the_raw_texts_would_stay_apart(self):
        raw = {worker for worker in WORKERS if worker.startswith(("Skills", "Main", "Stage"))}
        self.assertGreater(len(raw), len({canonical_agents(list(raw), [])[worker] for worker in raw}))

    def test_rasci_maps_every_worker_text_like_the_hub(self):
        known = ["Main 2.0", "Skills session"]
        with tempfile.TemporaryDirectory() as root:
            done = subprocess.run([sys.executable, "-c", PARITY, str(RASCI), json.dumps(list(WORKERS)), json.dumps(known)],
                                  capture_output=True, text=True, timeout=60, check=True, env={**os.environ, "AGENTS_COUNCIL_ROOT": root})
        self.assertEqual(json.loads(done.stdout), canonical_agents(list(WORKERS), known))


class TestAgentOrder(unittest.TestCase):
    TASKS: ClassVar[dict] = {
        "work/a": {"worker": "Alpha", "status": "running", "prio": 1},
        "work/a2": {"worker": "Alpha (session 1234abcd)", "status": "running", "prio": 2},
        "work/b": {"worker": "Beta session", "status": "queued", "prio": 3},
        "work/h": {"worker": "subagent general-purpose (opus) x2", "status": "running", "prio": 0},
        "work/s": {"worker": "subagent general-purpose (opus) for Beta", "status": "running", "prio": 4},
        "work/old": {"worker": "Retired", "status": "done"},
    }

    def test_the_stored_order_leads_one_row_per_agent_and_unassigned_stays_last(self):
        self.assertEqual(agent_order(self.TASKS, [], []), ["Alpha", "Beta", UNASSIGNED])
        self.assertEqual(agent_order(self.TASKS, [], ["Beta", "Alpha"]), ["Beta", "Alpha", UNASSIGNED])
        self.assertEqual(agent_order(self.TASKS, [], [UNASSIGNED, "Beta"]), ["Beta", "Alpha", UNASSIGNED])

    def test_the_register_rank_puts_every_task_of_a_stored_agent_first_whatever_its_worker_text(self):
        ranks = ranks_of(self.TASKS, ["Beta", "Alpha"])
        self.assertEqual(sorted(ranks, key=ranks.get), ["work/b", "work/s", "work/a", "work/a2", "work/h"])
        plain = ranks_of(self.TASKS, [])
        self.assertEqual(sorted(plain, key=plain.get), ["work/h", "work/a", "work/a2", "work/b", "work/s"])
        stored = ranks_of(self.TASKS, [UNASSIGNED, "Beta"])
        self.assertEqual(sorted(stored, key=stored.get), ["work/b", "work/s", "work/h", "work/a", "work/a2"])

    def test_the_grant_chain_ranks_a_holder_named_with_its_session_or_suffix_as_its_agent(self):
        now = time.time()
        names = ["Stranger", "Beta session", "Alpha (session af1817ec)", "subagent general-purpose (opus) x2"]
        queue = [({"id": f"q{seq}", "status": "waiting", "task": "work/none", "name": name, "seq": seq}, now) for seq, name in enumerate(names, 1)]
        self.assertEqual([entry for entry, _ in queue_chain(queue, {}, ["Alpha", "Beta"])], ["q3", "q2", "q1", "q4"])
        self.assertEqual([entry for entry, _ in queue_chain(queue, {}, ["Gamma"])], ["q1", "q2", "q3", "q4"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHubSort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", SORT_PROBE, str(TEMPLATES / "agentorder.js"), str(TEMPLATES / "organigram.js")],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_the_stored_order_ranks_and_the_rest_keeps_its_place_after_it(self):
        self.assertEqual((self.data["ranks"], self.data["aliases"]), ([0, 1, -1], 1))
        self.assertEqual(self.data["sorted"], ["Beta", "Alpha", "Delta", "Gamma"])
        self.assertEqual(self.data["plain"], ["Delta", "Alpha", "Gamma", "Beta"])

    def test_the_rank_reads_as_a_tooltip_never_for_an_unranked_agent(self):
        self.assertEqual(self.data["tips"], ["Priority 1 of 2", "Priority 2 of 2", ""])

    def test_the_organigram_puts_the_higher_ranked_holder_first_in_staff_and_every_unit(self):
        self.assertEqual(self.data["ranked"], {"staff": ["cluster/b-gate", "cluster/a-web"], "units": [["identity/b-oidc", "identity/a-ldap"], ["work/b", "work/a"]]})
        self.assertEqual(self.data["byOffice"], {"staff": ["cluster/a-web", "cluster/b-gate"], "units": [["identity/a-ldap", "identity/b-oidc"], ["work/a", "work/b"]]})


if __name__ == "__main__":
    unittest.main()
