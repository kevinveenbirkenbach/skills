from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import skill_scripts
from test_hub_match_cli_only import extracted

AGENT = HUB / "templates" / "page-agent.js"
NAMES = ("rankText", "rankMoved", "officeSplit")
ORDER = ["Ann", "Bob", "Cid", "Dee", "Eve"]
OFFICES = ["identity/oidc", "identity/ldap", "web/nextcloud", "web/gitea", "svc/db", "svc/proxy"]
PROBE = r"""
const vm = require("vm");
const sandbox = {};
vm.runInNewContext(process.argv[1], sandbox);
const [order, offices] = [JSON.parse(process.argv[2]), JSON.parse(process.argv[3])];
const kept = [...order];
console.log(JSON.stringify({
  ranks: ["Ann", "Cid", "Eve", "Zed"].map((name) => sandbox.rankText(order, name)),
  up: sandbox.rankMoved(order, "Cid", -1),
  down: sandbox.rankMoved(order, "Cid", 1),
  ends: [sandbox.rankMoved(order, "Ann", -1), sandbox.rankMoved(order, "Eve", 1), sandbox.rankMoved(order, "Zed", -1)],
  untouched: JSON.stringify(order) === JSON.stringify(kept),
  splits: [6, 5, 1].map((room) => sandbox.officeSplit(offices, room)),
}));
"""


def probed(source: str) -> dict:
    """Args:
        source: page-agent.js, or a changed copy for a negative control.

    Returns:
        What PROBE found over the rank text, the rank moves and the office split of the agent dialog's cover (353).
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source, NAMES), json.dumps(ORDER), json.dumps(OFFICES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAgentCover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = AGENT.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_the_rank_names_the_place_in_the_signed_order_and_its_length_and_an_agent_outside_it_reads_not_ranked(self):
        self.assertEqual(self.data["ranks"], ["#1 of 5", "#3 of 5", "#5 of 5", "Not ranked"])

    def test_up_and_down_swap_the_agent_with_its_neighbour_and_leave_the_signed_order_untouched(self):
        self.assertEqual(self.data["up"], ["Ann", "Cid", "Bob", "Dee", "Eve"])
        self.assertEqual(self.data["down"], ["Ann", "Bob", "Dee", "Cid", "Eve"])
        self.assertTrue(self.data["untouched"])

    def test_neither_end_moves_past_the_order_and_an_agent_outside_it_does_not_move(self):
        self.assertEqual(self.data["ends"], [None, None, None])

    def test_the_plus_chip_counts_0_1_and_5_hidden_offices_and_its_tooltip_lists_them(self):
        self.assertEqual([(len(split["shown"]), split["more"], split["tip"]) for split in self.data["splits"]], [
            (6, "", ""),
            (5, "+1", "svc/proxy"),
            (1, "+5", "identity/ldap, web/nextcloud, web/gitea, svc/db, svc/proxy"),
        ])

    def test_negative_control_a_step_the_wrong_way_fails(self):
        changed = self.source.replace("order.indexOf(name) + step]", "order.indexOf(name) - step]", 1)
        self.assertNotEqual(changed, self.source)
        self.assertNotEqual(probed(changed)["up"], self.data["up"])


STEP = r"""
const vm = require("vm");
const sandbox = {};
vm.runInNewContext(process.argv[1], sandbox);
console.log(JSON.stringify(sandbox.rankMoved(JSON.parse(process.argv[2]), process.argv[3], Number(process.argv[4]))));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAgentRankStep(HubCase):
    def test_an_up_step_sent_through_the_hub_api_changes_the_order_the_page_reads(self):
        self.claim("s1", "Skills session")
        self.claim("s2", "Gatekeeper")
        self.write_council({"rasci.json": {"work/a": {"worker": "A", "status": "running", "prio": 2}, "work/b": {"worker": "B", "status": "queued", "prio": 1}}})
        before = self.snapshot()["agent_order"]
        done = subprocess.run(["node", "-e", STEP, extracted(AGENT.read_text(encoding="utf-8"), ("rankMoved",)), json.dumps(before), "A", "-1"], capture_output=True, text=True, timeout=60, check=True)
        moved = json.loads(done.stdout)
        self.assertNotEqual(moved, before)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        real = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=Path(home.name))
        self.scripts.run = real.run
        status, _, body = self.post_json("/api/board/order", {"agents": moved}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.snapshot()["agent_order"], moved)


if __name__ == "__main__":
    unittest.main()
