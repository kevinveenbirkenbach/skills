from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import unittest
from datetime import UTC, datetime

from cloud_support import CLOUDSTAT, asks, listed
from hub_support import HUB
from kvb_orchestrator import cloudagents

sys.path.insert(0, str(CLOUDSTAT.parent))
import cloudstat

NOW = 1_800_000_000
AGENTS = ["Skills session", "Stage", "Main 2.0", "Skills", "walle support"]
PAGE = r"""
const Module = require(process.argv[1]);
const {name, calls} = JSON.parse(process.argv[2]);
console.log(JSON.stringify(calls.map((args) => Module[name](...args))));
"""


def carded(topic: str, *statuses: str | None) -> dict:
    """Returns:
        A lane that needs the operator, with one question per status of its
        card, None for a question without one.
    """
    return listed(topic, state="needs you", questions=[asks("Which port?", card=status and {"id": "1", "status": status}) for status in statuses])


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestCloudBoard(unittest.TestCase):
    def called(self, module: str, name: str, calls: list) -> list:
        """Args:
            module: a page script that is a module of its own.
            calls: the arguments of each call.

        Returns:
            What its function name returns for each of calls.
        """
        done = subprocess.run(["node", "-e", PAGE, str(HUB / "templates" / module), json.dumps({"name": name, "calls": calls})], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def board(self, name: str, *args: object) -> object:
        """Returns:
            What the function name of cloudboard.js returns for args.
        """
        return self.called("cloudboard.js", name, [args])[0]

    def line(self, *lanes: dict, **top: object) -> tuple[list[str], list[str], str]:
        found = self.board("summary", {"t": NOW - 180, "error": "", "lanes": list(lanes), "more": 0, "rules": None, **top}, NOW)
        return [one["words"] for one in found["alarms"]], found["rest"], found["age"]

    def test_the_line_counts_each_state_once_and_sets_what_the_operator_should_look_at_apart(self):
        lanes = [carded("a", None), carded("b", "pending"), carded("c", "failed"), carded("d", "sent"), carded("e", "queued"), listed("f"), listed("g"), listed("h", state="silent", silent=True), listed("i", state="done"),
                 listed("j", state="needs an answer"), listed("k", state="needs an answer"), listed("l", state="at the limit"), listed("m", state="handed over")]
        self.assertEqual(self.line(*lanes), (["3 need you", "1 silent"], ["2 need an answer", "1 at the limit", "2 working", "2 answered", "1 handed over", "1 done"], "data 3 min old"))
        self.assertEqual(self.line(carded("a", None), t=NOW - 7200, error="GitHub did not answer"), (["1 needs you"], [], "data 2 h old: GitHub did not answer"))
        self.assertEqual(self.line(t=None, more=4), ([], [], "no answer from GitHub yet, 4 more pull requests not listed"))

    def test_a_repository_whose_main_is_open_shows_in_the_line_also_while_the_board_is_folded(self):
        gap = {"name": "o/r", "main": "open", "note": ""}
        for gaps, words in (([], []), ([gap], ["main not closed in 1 repository"]), ([gap, {**gap, "main": "unknown"}], ["main not closed in 2 repositories"])):
            with self.subTest(words=words):
                self.assertEqual(self.line(listed("a"), rules={"at": NOW, "error": "", "closed": 3, "gaps": gaps})[0], words)

    def test_an_agent_is_answered_only_once_every_question_to_the_operator_has_an_answer_under_way(self):
        laptop = asks("Which name?", to="laptop")
        for lane, state in ((carded("a", "sent", "queued"), "answered"), (carded("a", "sent", "pending"), "needs you"), (carded("a", "sent", None), "needs you"), ({**carded("a", "sent"), "questions": [*carded("a", "sent")["questions"], laptop]}, "answered"),
                            ({**listed("a", state="needs an answer"), "questions": [laptop]}, "needs an answer")):
            with self.subTest(state=state):
                self.assertEqual(self.board("stateOf", lane), state)

    def test_a_lane_github_gives_no_answer_for_says_so_with_its_age_and_the_line_counts_them(self):
        lanes = [listed("a"), listed("b", unread=True, read=NOW - 720), listed("c", unread=True, read=None)]
        self.assertEqual(self.called("cloudboard.js", "silence", [[lane, NOW] for lane in lanes]), ["", "no answer from GitHub for 12 min", "no answer from GitHub yet"])
        self.assertEqual(self.line(*lanes, t=NOW)[2], "data 0 min old, 2 without an answer from GitHub")
        self.assertEqual(self.line(*lanes[1:], t=NOW - 720, error="GitHub did not answer")[2], "data 12 min old: GitHub did not answer")

    def test_the_sign_of_life_reads_as_seen_or_as_silent_and_not_at_all_before_a_start(self):
        lanes = [listed("a", beat=NOW - 720), listed("b", beat=NOW - 2700, silent=True), listed("c", beat=None)]
        self.assertEqual(self.called("cloudboard.js", "life", [[lane, NOW] for lane in lanes]), ["seen 12 min ago", "silent for 45 min", ""])

    def test_a_share_shows_with_its_age_and_reset_and_a_missing_or_outdated_one_never_as_a_number(self):
        use = {"week": 74.2, "resets": iso(NOW + 7200), "measured": iso(NOW - 720)}
        for held, by, words in ((use, "", "74 % of the week, measured 12 min ago, resets in 2 h"), (use, "walle-tv", "74 % of the week, measured 12 min ago by walle-tv alone, resets in 2 h"), (None, "", "not measured, so nobody asks it to hand over"),
                                ({**use, "resets": iso(NOW - 1)}, "", "not measured since its reset")):
            with self.subTest(words=words):
                self.assertEqual(self.board("share", {"label": "account-3", "use": held, "by": by}, NOW), words)

    def test_the_board_stays_open_for_a_postbox_without_agents_or_rules(self):
        empty = {"lanes": [], "rules": None, "postbox": None}
        cases = (empty, {**empty, "lanes": None}, {**empty, "postbox": {"at": None, "error": "it failed", "agents": []}}, {**empty, "rules": {"gaps": []}}, {**empty, "lanes": [listed("a")]})
        self.assertEqual([self.board("isBare", data) for data in cases], [True, True, False, False, False])

    def test_the_postbox_names_how_far_each_agent_is_and_what_went_wrong(self):
        agents = [{"topic": "a", "joined": False, "sent": False}, {"topic": "b", "joined": True, "sent": False}, {"topic": "c", "joined": True, "sent": True}, {"topic": "d", "joined": True, "sent": True}]
        for postbox, told in (
            ({"at": NOW - 120, "error": "", "agents": agents}, {"words": "sealed postbox · not joined yet: a · waits for its order: b · order sent: c, d · looked 2 min ago", "failed": False}),
            ({"at": None, "error": "the server answered 503", "agents": []}, {"words": "sealed postbox · nobody invited · never looked · the server answered 503", "failed": True}), (None, None),
        ):
            with self.subTest(told=told):
                self.assertEqual(self.board("postboxTold", postbox, NOW), told)

    def test_the_rules_name_each_gap_and_say_when_nobody_looked_or_the_look_failed(self):
        gaps = [{"name": "o/a", "main": "open", "note": "the rule is missing"}, {"name": "o/b", "main": "open", "note": ""}, {"name": "o/c", "main": "unknown", "note": ""}]
        rules = {"at": NOW - 7200, "error": "", "closed": 1, "gaps": gaps}
        self.assertEqual(self.board("rulesTold", rules, NOW), {"gaps": ["main is open in o/a (the rule is missing), o/b", "nobody could read the rule for main in o/c"], "calm": "main is closed in 1 repository, looked 2 h ago"})
        self.assertEqual(self.board("rulesTold", {**rules, "gaps": [], "closed": 12, "error": "timed out"}, NOW), {"gaps": [], "calm": "the last look at the rules failed: timed out; the one before: 2 h ago"})
        self.assertEqual(self.board("rulesTold", None, NOW), {"gaps": [], "calm": "nobody has looked at the rules on GitHub yet"})

    def test_messages_read_as_sent_read_or_answered_and_what_is_not_read_yet_comes_first(self):
        sent, read, answered = ({"read": read, "answered": answered} for read, answered in ((False, False), (True, False), (True, True)))
        for messages, words in (([], ""), ([sent], "1 message, 1 not read yet"), ([sent, read, answered], "3 messages, 1 not read yet"), ([read, answered], "2 messages, read"), ([answered], "1 message, answered")):
            with self.subTest(words=words):
                self.assertEqual(self.board("talk", messages), words)
        self.assertEqual([one["words"] for one in self.called("cloudboard.js", "markOf", [[sent], [read], [answered]])], ["sent, not read yet", "read", "answered"])

    def test_a_lane_belongs_to_the_agent_of_that_name_else_to_one_that_starts_with_it_else_to_the_chairman(self):
        for word, owner in (("Skills", "Skills"), ("skills", "Skills"), ("main", "Main 2.0"), ("Walle Support", "walle support"), ("walle", "walle support"), ("core", "Stage"), ("", "Stage")):
            with self.subTest(word=word):
                self.assertEqual(self.board("ownerOf", word, AGENTS, "Stage"), owner)

    def test_a_lane_of_nobody_says_that_there_is_no_chairman_while_the_chair_is_vacant(self):
        self.assertEqual([self.board("ownerOf", word, AGENTS, "") for word in ("core", "", "skills")], ["No chairman", "No chairman", "Skills"])

    def test_the_chairman_is_the_agent_of_the_claim_of_the_chair(self):
        held, line = {"office": "chair", "kind": "chair", "agent": "Stage"}, {"office": "area/line", "kind": "line", "dimension": "area", "agent": "Skills"}
        self.assertEqual(self.called("organigram.js", "chairman", [[[line, held]], [[line]], [[{**held, "agent": ""}]], [[]]]), ["Stage", "", "", ""])

    def test_the_agent_with_the_most_urgent_lane_comes_first_and_the_lanes_of_each_by_urgency(self):
        states = {"skills-a": "done", "skills-b": "working", "skills-c": "at the limit", "skills-d": "handed over", "stage-a": "working", "stage-z": "silent", "core-x": "needs an answer", "main-1": "working"}
        found = [(group["owner"], [lane["topic"] for lane in group["lanes"]]) for group in self.board("groups", [listed(topic, state=state) for topic, state in states.items()], AGENTS, "Cosmos")]
        self.assertEqual(found, [("Cosmos", ["core-x"]), ("Stage", ["stage-z", "stage-a"]), ("Skills", ["skills-c", "skills-b", "skills-d", "skills-a"]), ("Main 2.0", ["main-1"])])

    def test_a_pull_request_reads_as_number_draft_and_checks(self):
        for pull, words in (({"number": 44, "draft": True, "checks": "success"}, "#44 draft, checks green"), ({"number": 7, "draft": False, "checks": "failure"}, "#7, checks red"), ({"number": 7, "draft": False, "checks": ""}, "#7")):
            with self.subTest(words=words):
                self.assertEqual(self.board("pullWords", pull), words)

    def test_an_agent_is_under_way_from_its_start_until_it_ends_and_counts_as_neither_before(self):
        states = {"needs you": True, "needs an answer": True, "silent": True, "at the limit": True, "working": True, "start failed": False, "failed": False, "stopped": False, "handed over": False, "done": False, "merged": False, "closed": False, "not started": None}
        found = self.called("cloudboard.js", "runs", [[listed("a", state=state)] for state in states])
        self.assertEqual(dict(zip(states, found, strict=True)), states)

    def test_the_signs_of_one_swimlane_never_overlap_and_give_way_only_to_the_left(self):
        ends = [400, 400, 400, 400, 401, 90, 405, 12, 399, 400]
        placed = self.board("slots", ends, 12, 3)
        self.assertTrue(all(one["x"] <= end for one, end in zip(placed, ends, strict=True)), placed)
        self.assertEqual([placed[at]["x"] for at in (5, 6, 7)], [90, 405, 12])
        for row in range(3):
            taken = sorted(one["x"] for one in placed if one["row"] == row)
            self.assertTrue(all(right - left >= 12 for left, right in itertools.pairwise(taken)), placed)

    def test_the_cloud_agents_around_one_agent_stand_outward_and_neither_on_each_other_nor_on_its_name_however_many_they_are(self):
        for count in (1, 9, 10, 40):
            spots = [(spot["x"], spot["y"]) for spot in self.called("space.js", "cloud", [[{"x": 300, "y": 0, "angle": 0}, index, count] for index in range(count)])]
            with self.subTest(count=count):
                self.assertTrue(all(x > 300 for x, _ in spots), spots)
                self.assertGreaterEqual(min((math.dist(one, two) for one, two in itertools.combinations(spots, 2)), default=20), 20)
                self.assertGreaterEqual(self.called("space.js", "cloudEdge", [[count]])[0], max(math.dist((300, 0), spot) for spot in spots) + 10)


class TestStates(unittest.TestCase):
    def test_the_board_knows_every_state_the_script_gives_and_in_its_order(self):
        done = subprocess.run(["node", "-p", "JSON.stringify(Object.keys(require(process.argv[1]).ICONS))", str(HUB / "templates" / "cloudboard.js")], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual([state for state in json.loads(done.stdout) if state != "answered"], list(cloudstat.ORDER))
        self.assertEqual(cloudagents.STATES, cloudstat.ORDER)


if __name__ == "__main__":
    unittest.main()
