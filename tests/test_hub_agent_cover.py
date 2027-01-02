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
ORDER_PAGE = HUB / "templates" / "page-agent-order.js"
NAMES = ("rankText", "rankMoved", "officeSplit")
STEPS = ("rankText", "rankShown", "rankMoved", "rankMove", "rankOrder", "agentRankStep", "signRankMove")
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


STEPPED = (REPO_ROOT / "tests" / "fixtures" / "agentorder" / "steps.js").read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRankSteps(unittest.TestCase):
    def stepped(self, *rounds: list) -> list[dict]:
        done = subprocess.run(["node", "-e", STEPPED, "\n".join([extracted(AGENT.read_text(encoding="utf-8"), STEPS), extracted(ORDER_PAGE.read_text(encoding="utf-8"), ("orderSame",))]), json.dumps(ORDER), json.dumps(rounds)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return json.loads(done.stdout)

    def test_several_steps_ask_the_passkey_once_for_the_final_order_and_the_rank_turns_after_it(self):
        (found,) = self.stepped([True, ["Dee", -1], ["Dee", -1], ["Dee", -1]])
        final = ["Dee", "Ann", "Bob", "Cid", "Eve"]
        self.assertEqual(found["shown"], ["#4 of 5 → #3, not signed", "#4 of 5 → #2, not signed", "#4 of 5 → #1, not signed"])
        self.assertEqual((found["waits"], found["asked"]), ([1500], [["Priority Dee", final]]))
        self.assertEqual((found["after"], found["order"]), ("#1 of 5", final))

    def test_a_refused_passkey_leaves_the_signed_rank_and_the_next_step_starts_from_it(self):
        refused, again = self.stepped([False, ["Bob", 1]], [True, ["Bob", -1]])
        self.assertEqual((refused["after"], refused["order"]), ("#2 of 5", ORDER))
        self.assertEqual(again["asked"], [["Priority Bob", ["Bob", "Ann", "Cid", "Dee", "Eve"]]])

    def test_steps_back_to_the_signed_order_and_past_an_end_ask_for_nothing(self):
        back, end = self.stepped([True, ["Cid", 1], ["Cid", -1]], [True, ["Ann", -1]])
        self.assertEqual((back["shown"], back["asked"], back["waits"]), (["#3 of 5 → #4, not signed", "#3 of 5"], [], []))
        self.assertEqual((end["shown"], end["asked"]), (["#1 of 5"], []))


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
        status, _, body = self.post_json("/api/board/order", {"agents": moved, "proof": self.board_proof("order", self.pin(), moved)}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.snapshot()["agent_order"], moved)


if __name__ == "__main__":
    unittest.main()
