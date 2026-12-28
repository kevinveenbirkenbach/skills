from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB

CALLER = Path(__file__).resolve().parent / "board_rules.js"
NOW = 1_000_000
KNOWN = {"operator": ["operator", "octo-owner"], "external": ["hermes", "ada"], "agents": ["main", "skills"]}
UNFOLDED = {"columns": {}, "lanes": {}, "cards": [], "front": None}
VIEW = {"limits": {"waits": None, "laptop": 3, "remote": 30, "done": None, "Legal": 1}, "working": {"laptop": 3, "remote": 31}, "may_steer": True, "history": []}


def task(name: str, **fields: object) -> dict:
    return {"task": name, "source": "agent", "kind": "task", "status": "queued", "worker": "Main", "prio": None, "wsjf": None, "after": [], "start": None, "end": None, "ended": False, **fields}


def card(source: str, name: str, **fields: object) -> dict:
    return {"task": name, "source": source, "kind": source, "worker": "-", "prio": None, "created": 1, **fields}


def remote(topic: str, **fields: object) -> dict:
    return {"topic": topic, "state": "working", "goal": f"goal of {topic}", "url": f"https://claude.ai/code/{topic}", "repository": "o/r", "model": "opus", "beat": NOW - 60, "start": NOW - 600, "unread": 0, "silent": False, "answerable": False,
            "questions": [], "subagents": [], "package": {"state": "none", "reason": ""}, "pull": None, **fields}


def pull(draft: bool) -> dict:
    return {"number": 7, "url": "https://github.com/o/r/pull/7", "draft": draft, "checks": "success"}


def column(name: str, cards: int) -> dict:
    return {"id": name, "label": name, "count": cards, "cards": cards}


class RulesCase(unittest.TestCase):
    def ask(self, *calls: tuple) -> list:
        asked = json.dumps([{"call": name, "args": args} for name, *args in calls])
        done = subprocess.run(["node", str(CALLER), str(HUB / "templates")], input=asked, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def laid(self, tasks: list[dict], others: list[dict], statuses: list[str], lanes: str) -> dict:
        return self.ask(("layout", tasks, others, {"now": NOW, "old": False, "lanes": lanes, "statuses": statuses}))[0]

    def sources(self) -> dict:
        github = [card("github", f"o/r#{number}", kind="pr", title=f"pull {number}", branch=branch, url=f"https://github.com/o/r/pull/{number}", state="OPEN", draft=False, checks="", review="REVIEW_REQUIRED", closes=[]) for number, branch in ((7, "wp/3-login"), (8, "docs"))]
        package = card("openproject", "OP#3", id=3, title="Login", column="open", github=[], text="Login", project={"id": 1}, boards=[])
        return {"remote": self.ask(("remoteCard", remote("g", pull=pull(False)))), "github": github, "openproject": [package], "gantt": [], "artifact": []}

    def names(self, flow: dict) -> list[str]:
        return [entry["id"] for entry in flow["columns"]]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBoardRules(RulesCase):
    def test_four_columns_stand_without_a_card(self):
        self.assertEqual(self.names(self.laid([], [], [], "priority")), ["waits", "laptop", "remote", "done"])

    def test_each_source_puts_its_card_into_the_column_of_its_state(self):
        rows = {
            "laptop": task("work/run", status="running"), "queued": task("work/wait"), "waits": task("work/ask", status="running", waiting=1), "done": task("work/end", status="done", ended=True, end=NOW),
            "draft": card("github", "o/r#1", kind="pr", draft=True), "running": card("openproject", "OP#1", column="running", own_status=""), "open": card("gantt", "OP-version#1", column="open"),
            "remote": card("remote", "topic", column="remote"), "review": card("remote", "handed", column="review"), "Legal": card("openproject", "OP#2", column="running", own_status="Legal"),
        }
        found = self.ask(*[("columnOf", row) for row in rows.values()])
        self.assertEqual(found, list(rows))

    def test_work_of_an_artifact_that_runs_here_stands_under_laptop(self):
        self.assertEqual(self.ask(("columnOf", card("artifact", "tree", column="running"))), ["laptop"])

    def test_a_status_openproject_knows_and_the_board_does_not_is_a_column_of_its_own_between_open_and_done(self):
        statuses = [{"id": 1, "name": "New", "default": True}, {"id": 2, "name": "In specification"}, {"id": 3, "name": "Legal"}, {"id": 4, "name": "In progress"}, {"id": 5, "name": "Closed", "closed": True}]
        packages = [{"id": number, "subject": f"package {number}", "status": statuses[at], "project": {"id": 1, "name": "p"}} for number, at in ((1, 2), (2, 1), (3, 3), (4, 0))]
        view = {"statuses": statuses, "work_packages": packages, "versions": []}
        whole, fewer = self.ask(("openproject", view, {}, NOW), ("openproject", {**view, "work_packages": packages[1:]}, {}, NOW))
        self.assertEqual(self.names(self.laid([], whole["rows"], whole["statuses"], "priority")), ["waits", "open", "In specification", "Legal", "laptop", "remote", "running", "done"])
        self.assertNotIn("Legal", self.names(self.laid([], fewer["rows"], fewer["statuses"], "priority")), "the column goes with its last card")

    def test_a_status_the_operator_mapped_to_a_column_opens_none_of_its_own(self):
        view = {"statuses": [{"id": 3, "name": "Legal"}], "work_packages": [{"id": 1, "subject": "a", "status": {"id": 3, "name": "Legal"}, "project": {"id": 1, "name": "p"}}], "versions": []}
        rows = self.ask(("openproject", view, {"3": "review"}, NOW))[0]
        self.assertEqual(self.ask(("columnOf", rows["rows"][0])), ["review"])

    def test_priority_holds_the_pins_one_to_three_and_stands_above_regular(self):
        rows = [task(f"work/{pin}", prio=pin) for pin in (1, 3, 4)] + [task("work/none")]
        flow = self.laid(rows, [card("github", "o/r#1", kind="issue", column="open")], [], "priority")
        held = {lane["id"]: [row["task"] for cell in lane["cells"].values() for row in cell] for lane in flow["lanes"]}
        self.assertEqual(list(held), ["priority", "regular"])
        self.assertEqual(held["priority"], ["work/1", "work/3"])
        self.assertEqual(set(held["regular"]), {"work/4", "work/none", "o/r#1"})

    def test_a_drop_writes_the_status_of_the_column_it_falls_on(self):
        view = {"statuses": [{"id": 1, "name": "New", "default": True, "position": 1}, {"id": 2, "name": "On site", "position": 2}, {"id": 3, "name": "In progress", "position": 3}]}
        waiting = card("openproject", "OP#1", id=1, status_id=1, column="open", own_status="", version="1", project={"id": 1})
        there = {**waiting, "status_id": 2, "column": "running", "own_status": "On site"}
        plans = self.ask(*[("dropped", row, column, view, {}) for row, column in ((waiting, "running"), (waiting, "On site"), (there, "running"), (there, "On site"))])
        self.assertEqual([plan["item"] and plan["item"]["changes"] for plan in plans], [{"status": 3}, {"status": 2}, {"status": 3}, None])

    def test_the_operator_puts_a_status_with_a_column_of_its_own_under_one_of_the_board_and_back(self):
        status = {"id": 2, "name": "On site"}
        there, back = self.ask(("overriding", status, "running", {"9": "review"}), ("overriding", status, "On site", {"2": "running", "9": "review"}))
        self.assertEqual((there, back), ({"2": "running", "9": "review"}, {"9": "review"}))
        package = card("openproject", "OP#1", id=1, status_id=1, column="open", own_status="", version="1", project={"id": 1})
        self.assertEqual(self.ask(("dropped", package, "running", {"statuses": [status]}, there))[0]["item"]["changes"], {"status": 2})

    def test_a_card_that_names_its_lane_stands_in_it(self):
        self.assertEqual(self.ask(("laneName", card("remote", "topic", lane="priority")), ("laneName", card("remote", "topic", lane="regular"))), ["priority", "regular"])

    def test_a_move_between_the_lanes_pins_and_unpins_and_leaves_a_pin_that_fits(self):
        rows = [(task("a", prio=pin), lane) for pin, lane in ((None, "priority"), (2, "priority"), (2, "regular"), (5, "regular"))]
        self.assertEqual(self.ask(*[("pinFor", row, lane, row) for row, lane in rows]), ["p3", None, "unpinned", None])

    def test_a_move_back_to_the_lane_the_hub_tells_asks_for_the_pin_the_hub_has(self):
        moves = [(task("a", prio=None), "priority", task("a", prio=2)), (task("a", prio=3), "regular", task("a", prio=None)), (task("a", prio=3), "regular", task("a", prio=5))]
        self.assertEqual(self.ask(*[("pinFor", *move) for move in moves]), ["p2", "unpinned", "p4"])

    def test_each_card_has_one_of_five_kinds_of_workers(self):
        rows = [
            (task("a", worker="Main"), "internal"), (task("a", worker="Operator"), "operator"), (task("a", worker="Hermes"), "external"), (task("a", worker="subagent general-purpose (opus) for Main"), "subagent"),
            (card("operator", "op-1", waiting=1), "operator"), (card("remote", "topic"), "remote"), (card("helper", "topic:1"), "subagent"), (card("github", "o/r#1", worker="somebody"), "external"),
            (card("github", "o/r#2", worker="octo-owner"), "operator"), (card("openproject", "OP#1", worker="Skills"), "internal"), (card("openproject", "OP#2"), "operator"), (card("artifact", "tree", worker="Ada"), "external"),
        ]
        self.assertEqual(self.ask(*[("workerOf", row, KNOWN) for row, _ in rows]), [kind for _, kind in rows])

    def test_a_remote_agent_stands_in_the_column_of_its_state(self):
        lanes = {
            "waits": remote("a", state="needs you"), "queued": remote("b", state="not started"), "remote": remote("c"), "review": remote("d", state="handed over"), "done": remote("e", state="merged"),
        }
        found = self.ask(*[("remoteCard", lane) for lane in lanes.values()])
        self.assertEqual([row["column"] for row in found], list(lanes))
        more = self.ask(("remoteCard", remote("f", pull=pull(True))), ("remoteCard", remote("g", pull=pull(False))), ("remoteCard", remote("h", state="closed")), ("remoteCard", remote("i", column="remote", lane="priority", state="merged")))
        self.assertEqual([(row["column"], row["lane"]) for row in more], [("remote", "regular"), ("review", "regular"), ("done", "regular"), ("remote", "priority")])

    def test_a_pull_request_of_a_remote_agent_has_no_second_card(self):
        groups = {**self.sources(), "openproject": []}
        merged, ticked, alone = (sorted(row["task"] for row in rows) for rows in self.ask(*[("merged", groups, view, out) for view, out in (("merged", []), ("merged", ["remote"]), ("github", []))]))
        self.assertEqual((merged, ticked, alone), (["g", "o/r#8"], ["o/r#7", "o/r#8"], ["o/r#7", "o/r#8"]))

    def test_a_work_package_keeps_the_state_of_the_pull_request_a_remote_agent_works_on(self):
        rows = {row["task"]: row for row in self.ask(("merged", self.sources(), "merged", []))[0]}
        self.assertEqual((rows["OP#3"]["column"], [(one["task"], one["present"]) for one in rows["OP#3"]["members"]]), ("review", [("o/r#7", True)]))

    def test_the_filter_reads_a_card_of_no_task_as_any_other(self):
        lanes = [remote("run"), remote("end", state="merged")]
        session = {"session": "s9", "name": "Core", "live": 1, "text": "1 of 4", "full": False, "helpers": []}
        ended, running, seats = self.ask(("remoteCard", lanes[1]), ("remoteCard", lanes[0]), ("seated", [], [session], {}))
        rows = [ended, running, *seats["rows"], *self.ask(("helperCards", running, [{"task": "reads", "model": "opus", "since": 9}]))[0]]
        work, done, live, words = ([row["task"] for row in found] for found in self.ask(*[("filtered", rows, text) for text in ("status:work", "status:ended", "status:open", "undefined")]))
        self.assertEqual((work, done, live, words), ([], ["end"], ["run", "session:s9", "run:1"], []))

    def test_the_helpers_of_a_session_hang_on_one_card_and_no_column_counts_them(self):
        rows = [task("work/first"), task("work/run", status="running"), task("work/also", status="running")]
        session = {"session": "s1", "name": "Main", "live": 2, "text": "1.5 of 4", "full": False, "helpers": [{"task": "reads", "model": "opus", "since": 1}, {"task": "tests", "model": "sonnet", "since": 2}]}
        seats = self.ask(("seated", rows, [session], {"Main": "s1"}))[0]
        self.assertEqual((list(seats["marks"]), seats["rows"]), (["work/run"], []))
        helpers = self.ask(("helperCards", rows[1], session["helpers"]))[0]
        self.assertEqual([(row["parent"], row["title"], row["model"]) for row in helpers], [("work/run", "reads", "opus"), ("work/run", "tests", "sonnet")])
        flow = self.laid(rows, helpers, [], "priority")
        laptop = next(entry for entry in flow["columns"] if entry["id"] == "laptop")
        self.assertEqual((laptop["count"], laptop["cards"]), (2, 4))

    def test_a_helper_stands_right_after_the_card_it_works_for(self):
        rows = [task("work/a", status="running"), task("work/b", status="running")]
        helpers = self.ask(("helperCards", rows[0], [{"task": "reads", "model": "opus", "since": 9}]))[0]
        flow = self.laid(rows, [card("artifact", "tree", column="running"), *helpers], [], "none")
        self.assertEqual([row["task"] for row in flow["lanes"][0]["cells"]["laptop"]], ["work/a", "work/a:1", "work/b", "tree"])

    def test_the_helpers_of_a_remote_agent_never_stand_beside_the_task_of_the_same_name(self):
        lane = remote("run", task="work/run", column="remote", subagents=[{"state": "running", "text": "reads"}])
        agent = self.ask(("remoteCard", lane))[0]
        helpers = self.ask(("helperCards", agent, agent["helpers"]))[0]
        flow = self.laid([task("work/run", status="running")], [agent, *helpers], [], "none")
        cells = flow["lanes"][0]["cells"]
        self.assertEqual([[row["source"] for row in cells[name]] for name in ("laptop", "remote")], [["agent"], ["remote", "helper"]])

    def test_a_task_of_the_waiting_list_is_a_card_until_the_register_or_an_agent_has_one(self):
        def waiting(topic: str, task: str, column: str, state: str) -> dict:
            return {"topic": topic, "task": task, "column": column, "lane": "priority", "title": f"goal of {topic}", "session": "", "pull": None, "seen": None, "worker": "remote", "repository": "o/r", "owner": "Main",
                    "queue": {"state": state, "reason": "no place is free", "why": "Nobody worked on this before.", "place": 1, "tries": 0}}

        data = {"lanes": [remote("runs")], "waiting": [waiting("new", "new", "queued", "waiting"), waiting("known", "work/known", "queued", "waiting"), waiting("odd", "odd", "waits", "changed")]}
        cards = self.ask(("remoteCards", data, [task("work/known")]))[0]
        self.assertEqual([(row["task"], row["column"], row["lane"], row["title"]) for row in cards], [("runs", "remote", "regular", "goal of runs"), ("new", "queued", "priority", "goal of new"), ("odd", "waits", "priority", "goal of odd")])
        flow = self.laid([task("work/known")], cards, [], "priority")
        self.assertEqual({entry["label"]: entry["count"] for entry in flow["columns"] if entry["count"]}, {"Waits on you": 1, "Waiting": 2, "Remote": 1})
        self.assertEqual(self.ask(("remoteCards", {"lanes": None}, []))[0], [])

    def test_a_task_of_the_waiting_list_has_one_card_also_once_its_brief_lies_on_the_list_of_agents(self):
        def listed(name: str, column: str, state: str | None) -> dict:
            return remote(name, task=name, state="not started", column=column, queue=state and {"state": state, "reason": "", "why": "", "place": 1, "tries": 0})

        lanes = [listed("work/held", "queued", "waiting"), listed("short", "queued", "waiting"), listed("work/new", "queued", "waiting"), listed("work/alone", "queued", None), listed("work/starts", "remote", "starting"), listed("work/refused", "waits", "given up")]
        known = [task(f"work/{name}") for name in ("held", "short", "alone", "starts", "refused")]
        self.assertEqual([(row["task"], row["column"]) for row in self.ask(("remoteCards", {"lanes": lanes}, known))[0]], [("work/new", "queued"), ("work/alone", "queued"), ("work/starts", "remote"), ("work/refused", "waits")])

    def test_a_session_with_helpers_and_no_task_gets_a_card_that_carries_them(self):
        session = {"session": "s9", "name": "Core", "live": 1, "text": "1 of 4", "full": False, "helpers": []}
        seats = self.ask(("seated", [], [session], {}))[0]
        self.assertEqual([row["task"] for row in seats["rows"]], list(seats["marks"]))
        self.assertEqual(self.ask(("columnOf", seats["rows"][0]), ("workerOf", seats["rows"][0], KNOWN)), ["laptop", "internal"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBoardRoom(RulesCase):
    def folded(self, cards: dict[str, int], kept: dict, narrow: bool) -> list[str]:
        return self.ask(("foldedColumns", [column(name, count) for name, count in cards.items()], {**UNFOLDED, **kept}, narrow))[0]

    def test_an_empty_column_folds_by_itself_and_opens_once_a_card_arrives(self):
        self.assertEqual(self.folded({"waits": 0, "laptop": 2}, {}, False), ["waits"])
        self.assertEqual(self.folded({"waits": 1, "laptop": 2}, {}, False), [])

    def test_a_click_folds_a_filled_column_and_opens_an_empty_one_until_that_changes(self):
        chosen = {"columns": {"waits": {"folded": False, "empty": True}, "laptop": {"folded": True, "empty": False}}}
        self.assertEqual(self.folded({"waits": 0, "laptop": 2}, chosen, False), ["laptop"])
        self.assertEqual(self.folded({"waits": 1, "laptop": 0}, chosen, False), ["laptop"], "an emptied column folds, a filled one opens")
        self.assertEqual(self.folded({"waits": 1, "laptop": 3}, {"columns": {"laptop": {"folded": True, "empty": True}}}, False), [], "a card that arrives opens the column folded while it was empty")

    def test_a_narrow_window_opens_one_column_at_a_time(self):
        cards = {"waits": 0, "laptop": 2, "done": 1}
        self.assertEqual(self.folded(cards, {}, True), ["waits", "done"])
        self.assertEqual(self.folded(cards, {"front": "done"}, True), ["waits", "laptop"])
        self.assertEqual(self.folded(cards, {"front": ""}, True), ["waits", "laptop", "done"])
        self.assertEqual(self.folded(cards, {"front": "gone"}, True), ["waits", "done"], "the picked column left with its last card")

    def test_what_a_browser_kept_in_another_form_folds_nothing(self):
        broken = [None, [], "x", {"columns": [1], "lanes": "x", "cards": [7, None], "front": 4}, {"columns": {"laptop": {"folded": "yes", "empty": False}}, "lanes": {"regular": 1}}]
        self.assertEqual(self.ask(*[("kept", raw) for raw in broken]), [UNFOLDED] * len(broken))

    def test_the_lanes_share_the_room_and_the_last_open_one_reaches_its_end(self):
        room = {"height": 1000, "width": 290}
        lanes = [{"id": "priority", "open": True, "fullest": 2}, {"id": "regular", "open": True, "fullest": 90}]
        whole, shut = self.ask(("plan", lanes, room), ("plan", [{**lanes[0], "open": False}, lanes[1]], room))
        self.assertLess(whole["heights"]["priority"], whole["heights"]["regular"])
        frame = self.ask(("plan", [{**lanes[1]}], room))[0]["heights"]["regular"]
        self.assertEqual(list(shut["heights"]), ["regular"])
        self.assertLess(whole["heights"]["priority"] + whole["heights"]["regular"], frame, "a second lane takes its frame from the room")
        self.assertGreater(shut["heights"]["regular"], whole["heights"]["regular"], "a folded lane gives its room away")

    def test_a_page_of_cards_never_needs_more_than_its_height(self):
        heights = [120, 173, 400, 1000]
        pages = self.ask(*[("pageOf", 500, height, 1) for height in heights])
        needs = self.ask(*[("heightFor", page, 1) for page in pages])
        self.assertTrue(all(need <= height for need, height in zip(needs, heights, strict=True)), list(zip(pages, needs, strict=True)))
        self.assertEqual(self.ask(("pageOf", 500, 400, 2))[0], 2 * pages[2])

    def test_a_limit_is_reached_lowered_and_raised(self):
        laptop, over = column("laptop", 9), {**VIEW, "limits": {**VIEW["limits"], "laptop": 2}}
        reached, lowered, raised = self.ask(("limitOf", VIEW, laptop), ("limitOf", over, laptop), ("limitOf", {**VIEW, "limits": {"laptop": 4}}, laptop))
        self.assertEqual([(one["works"], one["word"], one["full"]) for one in (reached, lowered, raised)], [(3, "3", False), (3, "2", True), (3, "4", False)])

    def test_a_column_without_a_count_of_the_hub_counts_its_cards_and_one_without_a_limit_is_endless(self):
        legal, waits, alone = self.ask(("limitOf", VIEW, column("Legal", 2)), ("limitOf", VIEW, column("waits", 5)), ("limitOf", None, column("waits", 5)))
        self.assertEqual((legal["works"], legal["full"]), (2, True))
        self.assertEqual((waits["word"], waits["full"], waits["steer"]), ("∞", False, True))
        self.assertEqual((alone["works"], alone["known"], alone["steer"]), (5, False, False))

    def test_the_head_of_waits_counts_the_card_of_an_agent_that_keeps_its_place_in_remote(self):
        view = {**VIEW, "working": {**VIEW["working"], "waits": 0}}
        self.assertEqual([one["works"] for one in self.ask(("limitOf", view, column("waits", 1)), ("limitOf", view, column("remote", 0)))], [1, 31])

    def test_a_limit_of_remote_above_the_most_that_start_says_so(self):
        hints = [self.ask(("limitOf", {**VIEW, "limits": {"laptop": limit, "remote": limit}}, column(name, 1)))[0]["hint"] for name, limit in (("remote", 26), ("remote", None), ("remote", 25), ("laptop", 26))]
        self.assertEqual(["at most 25 are started" in hint for hint in hints], [True, True, False, False])

    def test_a_column_the_hub_gives_no_limit_shows_its_cards_alone(self):
        found = self.ask(("limitOf", VIEW, column("queued", 5)))[0]
        self.assertEqual((found["works"], found["known"], found["steer"]), (5, False, False))

    def test_a_number_the_hub_does_not_know_is_no_zero_and_the_cards_count_where_nobody_holds_a_place(self):
        dark = {**VIEW, "working": {"laptop": 3, "remote": None, "Legal": 9}}
        remote_head, legal = self.ask(("limitOf", dark, column("remote", 0)), ("limitOf", dark, column("Legal", 1)))
        self.assertEqual((remote_head["works"], remote_head["full"], remote_head["word"]), (None, False, "30"))
        self.assertEqual((legal["works"], legal["full"]), (1, False))

    def test_only_a_page_that_may_steer_gets_the_button(self):
        self.assertFalse(self.ask(("limitOf", {**VIEW, "may_steer": False}, column("laptop", 1)))[0]["steer"])

    def test_a_typed_limit_is_a_whole_number_or_nothing(self):
        found = self.ask(*[("limitFrom", text) for text in ("12", " 0 ", "", "-1", "2.5", "many", "1000")])
        self.assertEqual(found[:3], [{"limit": 12}, {"limit": 0}, {"limit": None}])
        self.assertTrue(all("problem" in one for one in found[3:]), found)

    def test_an_answer_without_limits_is_none(self):
        self.assertEqual(self.ask(("steering", None), ("steering", {"limits": {}}), ("steering", VIEW)), [None, None, VIEW])


if __name__ == "__main__":
    unittest.main()
