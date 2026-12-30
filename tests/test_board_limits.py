"""Exercise the limits, the lanes, their history and the numbers of the board."""

from __future__ import annotations

import concurrent.futures
import errno
import json
import os
import shutil
import subprocess
import time
import unittest.mock
from pathlib import Path

from _board_case import TASKS, BoardCase
from cloud_support import listed, write_list
from hub_support import ASK, HUB
from kvb_orchestrator import boardlimits, cloudagents, github, openproject, wiplimit
from kvb_orchestrator.boardcolumns import cloud_column, package_column, task_column
from kvb_orchestrator.ledger import LAPSE_WINDOW
from kvb_org_queue.support import QUEUE, Commands, _load, stored
from test_hub_agent_start import PREVIEW_ROUTE, START_ROUTE, TASK, StartCase
from test_hub_kanban import change

RUNS = {"title": "x", "status": "running", "worker": "Stage", "roles": {"Stage": "RA"}}
RULE = {"kind": "ask", "tool": "Bash", "pattern": "make test*", "scope": "/repo*", "expires": int(time.time()) + 86400, "agent": "Skills", "why": "the gate runs make test"}


class QueueBeside(Commands, unittest.TestCase):
    """The queue of a laptop with a council of its own."""

    def runTest(self):
        pass


class TestLimits(BoardCase):
    def test_a_fresh_board_limits_remote_to_twenty_five_and_nothing_else(self):
        limits = self.board()["limits"]
        self.assertEqual(limits.pop("remote"), 25)
        self.assertEqual((set(limits.values()), {"waits", "laptop", "done", "open", "review", "queued", "running"} <= set(limits)), ({None}, True))

    def test_the_operator_changes_a_limit_with_the_passkey_and_the_history_says_so(self):
        begin = time.time()
        after = self.set_limit("laptop", None, 6)
        self.assertEqual((after["limits"]["laptop"], after["may_steer"]), (6, True))
        self.set_limit("laptop", 6, None)
        self.assertEqual(self.rows(), [("Operator", "limit:laptop", 6, None), ("Operator", "limit:laptop", None, 6)])
        newest, oldest = self.board()["history"]
        self.assertTrue(begin <= oldest["at"] <= newest["at"] <= time.time())
        self.assertEqual((newest["last"], oldest["last"]), (True, False))

    def test_without_a_signature_of_the_operator_over_this_change_nothing_changes(self):
        wanted = {"column": "remote", "old": 25, "new": 4}
        proof = self.signer.proof(self.route("/api/board/limit/sign", {**wanted, "new": 5})[1]["payload"], self.origin)
        for case, sent in {"none": None, "another number": proof}.items():
            with self.subTest(case):
                self.assertEqual(self.route("/api/board/limit", {**wanted, "proof": sent})[0], 400)
        self.untouched()

    def test_a_signature_counts_once_and_never_over_a_newer_limit(self):
        wanted = {"column": "remote", "old": 25, "new": 4}
        proof = self.signer.proof(self.route("/api/board/limit/sign", wanted)[1]["payload"], self.origin)
        self.assertEqual(self.route("/api/board/limit", {**wanted, "proof": proof})[0], 200)
        status, answer = self.route("/api/board/limit", {**wanted, "proof": proof})
        self.assertEqual((status, answer["reason"]), (409, boardlimits.STALE.format(4)))
        self.set_limit("remote", 4, 25)
        self.assertEqual(self.route("/api/board/limit", {**wanted, "proof": proof})[0], 400)
        self.assertEqual(self.board()["limits"]["remote"], 25)

    def test_a_value_that_is_no_limit_and_a_column_nobody_knows_are_refused(self):
        for new in (-1, 1000, 2.0, True, "5"):
            with self.subTest(new=new):
                self.assertEqual(self.route("/api/board/limit/sign", {"column": "remote", "old": 25, "new": new})[0], 400)
        for column in ("brake", "per_session", "", None, 3, ["remote"], {}):
            with self.subTest(column=column):
                self.assertEqual(self.route("/api/board/limit/sign", {"column": column, "old": None, "new": 5})[0], 400)
        self.assertEqual(self.route("/api/board/limit/sign", {"column": "remote", "old": 25, "new": 0})[0], 200)

    def test_one_click_takes_a_change_back_until_somebody_changes_it_again(self):
        self.set_limit("remote", 25, 4)
        self.set_limit("remote", 4, 8)
        newest, oldest = self.board()["history"]
        self.assertEqual(self.back(oldest["id"]), (409, {"reason": boardlimits.STALE.format(8)}))
        status, after = self.back(newest["id"])
        self.assertEqual((status, after["limits"]["remote"]), (200, 4))
        self.assertEqual(self.route("/api/board/back", {"id": newest["id"], "proof": None})[0], 400)
        self.assertEqual(self.route("/api/board/back/sign", {"id": "0" * 16})[0], 404)

    def test_a_store_that_does_not_read_is_no_missing_limit(self):
        self.set_limit("remote", 25, 4)
        file = self.state / boardlimits.BOARD_FILE
        kept = file.read_text(encoding="utf-8")
        for case, text in {"broken": "{", "no limits": "{}", "a word": json.dumps({"limits": {"remote": "many"}, "lanes": {}, "history": []}), "no lanes": json.dumps({"limits": {}, "history": []})}.items():
            with self.subTest(case):
                file.write_text(text, encoding="utf-8")
                self.assertEqual(self.get("/api/board")[0], 503)
                self.assertEqual(self.httpd.hub.board_hold("remote"), boardlimits.BROKEN)
                self.assertEqual(self.route("/api/board/limit/sign", {"column": "remote", "old": 25, "new": 9})[0], 503)
        file.write_text(kept, encoding="utf-8")
        self.assertEqual(self.board()["limits"]["remote"], 4)

    def test_the_history_keeps_the_newest_changes_and_every_limit(self):
        store = boardlimits.BoardStore(self.state / "many.json")
        store.add("Operator", "limit:laptop", None, 3)
        for number in range(boardlimits.HISTORY_KEPT):
            store.add("Operator", "limit:remote", number, number + 1)
        kept = store.read()
        self.assertEqual((len(kept["history"]), kept["history"][-1]["new"]), (boardlimits.HISTORY_KEPT, boardlimits.HISTORY_KEPT))
        self.assertEqual(store.limits(), {"laptop": 3, "remote": boardlimits.HISTORY_KEPT})

    def test_changes_that_come_at_once_all_stay_in_the_history(self):
        store = boardlimits.BoardStore(self.state / "many.json")
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda number: store.add("Operator", f"limit:c{number}", None, number), range(40)))
        kept = store.read()
        self.assertEqual((len(kept["history"]), kept["limits"]), (40, {f"c{number}": number for number in range(40)}))

    def test_a_limit_waits_for_no_lane_that_waits_for_the_register(self):
        with self.httpd.hub.board_store.turn("lane:work/plain"), concurrent.futures.ThreadPoolExecutor(1) as pool:
            self.assertEqual(pool.submit(self.set_limit, "remote", 25, 4).result(5)["limits"]["remote"], 4)

    def test_without_a_passkey_nobody_may_steer(self):
        self.approvers.unlink()
        self.assertFalse(self.board()["may_steer"])

    def test_a_limit_leaves_the_limits_of_the_subagents_alone(self):
        before = json.loads(self.get(wiplimit.WIP_ROUTE)[2])
        self.set_limit("laptop", None, 1)
        self.assertEqual(json.loads(self.get(wiplimit.WIP_ROUTE)[2]), before)


class TestLanes(BoardCase):
    def signed_lane(self, *argvs: list[str]) -> None:
        items = [change(argv, argv[1]) for argv in argvs]
        status, answer = self.route("/api/tasks", {"items": items, "proof": self.signed(items, self.signer)})
        self.assertEqual(status, 202, answer)
        self.run_runner()

    def test_a_lane_the_operator_signs_on_the_board_stands_in_the_history_and_goes_back(self):
        self.signed_lane(["set", "work/plain", "--prio", "3"], ["set", "work/pinned", "--status", "blocked"], ["set", "work/pinned", "--unpin"])
        self.assertEqual(self.pin_of("work/plain"), 3)
        self.assertEqual(sorted(self.rows()), [("Operator", "lane:work/pinned", "P2", "regular"), ("Operator", "lane:work/plain", "regular", "P3")])
        newest = next(row for row in self.board()["history"] if row["what"] == "lane:work/pinned")
        self.assertEqual(self.back(newest["id"])[0], 200)
        self.assertEqual(self.pin_of("work/pinned"), 2)

    def test_a_pin_behind_the_priority_lane_comes_back_as_it_was(self):
        self.signed_lane(["set", "work/plain", "--prio", "7"])
        self.signed_lane(["set", "work/plain", "--prio", "1"])
        self.assertEqual(self.back(self.board()["history"][0]["id"])[0], 200)
        self.assertEqual(self.pin_of("work/plain"), 7)

    def test_the_history_names_the_lane_a_signed_change_found_when_it_ran(self):
        items = [change(["set", "work/plain", "--prio", "3"], "work/plain"), change(["set", "work/pinned", "--prio", "3"], "work/pinned"), change(["set", "work/pinned", "--unpin"], "work/pinned")]
        self.assertEqual(self.route("/api/tasks", {"items": items, "proof": self.signed(items, self.signer)})[0], 202)
        self.httpd.hub.steer("Main 3.0", "lane:work/plain", "regular", "P1")
        self.run_runner()
        self.assertEqual(self.rows(), [
            ("Operator", "lane:work/pinned", "P3", "regular"), ("Operator", "lane:work/pinned", "P2", "P3"),
            ("Operator", "lane:work/plain", "P1", "P3"), ("Main 3.0", "lane:work/plain", "regular", "P1"),
        ])

    def test_every_pin_the_register_takes_can_be_taken_back(self):
        self.real.run(boardlimits.RASCI, ["set", "work/plain", "--prio", "1500"])
        self.httpd.hub.steer("Main 3.0", "lane:work/plain", "P1500", "P1")
        self.assertEqual(self.back(self.board()["history"][0]["id"])[0], 200)
        self.assertEqual(self.pin_of("work/plain"), 1500)

    def test_a_pin_the_register_does_not_take_is_refused_with_its_reason(self):
        self.write_council({"rasci.json": {**TASKS, "work/plain": {**TASKS["work/plain"], "prio": -3}}})
        self.httpd.hub.steer("Main 3.0", "lane:work/plain", "P-3", "P1")
        status, answer = self.back(self.board()["history"][0]["id"])
        self.assertEqual((status, "--prio" in answer["text"], self.pin_of("work/plain")), (400, True, 1))

    def test_a_task_that_ended_or_moved_again_is_not_taken_back(self):
        self.signed_lane(["set", "work/plain", "--prio", "1"])
        lane = self.board()["history"][0]
        self.real.run(boardlimits.RASCI, ["set", "work/plain", "--prio", "2"])
        self.assertEqual(self.back(lane["id"]), (409, {"reason": boardlimits.STALE.format("P2")}))
        self.real.run(boardlimits.RASCI, ["set", "work/plain", "--prio", "1", "--status", "stopped"])
        status, answer = self.back(lane["id"])
        self.assertEqual((status, "no open task" in answer["text"]), (400, True))
        self.assertEqual(len(self.rows()), 1)

    def test_a_refusal_of_the_register_keeps_no_history(self):
        self.scripts.run = unittest.mock.Mock(return_value={"command": "rasci.py", "code": 2, "stdout": "", "stderr": "no such task"})
        with self.assertRaisesRegex(boardlimits.ToolError, "no such task"):
            self.httpd.hub.steer("Operator", "lane:work/plain", "regular", "P1")
        self.assertEqual(self.rows(), [])

    def test_a_lane_whose_history_cannot_be_kept_is_not_moved_by_the_hub(self):
        (self.state / boardlimits.BOARD_FILE).write_text("{", encoding="utf-8")
        with self.assertRaises(boardlimits.Unavailable):
            self.httpd.hub.steer("Main 3.0", "lane:work/plain", "regular", "P1")
        self.assertIsNone(self.pin_of("work/plain"))

    def test_a_lane_nobody_can_write_down_before_its_job_runs_stops_no_job(self):
        jobs, change_of = self.httpd.hub.jobs, self.httpd.hub.jobs.change

        def full(job_id: str, changes: dict) -> dict:
            if "lane" in changes:
                raise OSError(errno.ENOSPC, "No space left on device")
            return change_of(job_id, changes)

        with unittest.mock.patch.object(jobs, "change", full):
            self.signed_lane(["set", "work/plain", "--prio", "1"])
        self.assertEqual(([job["status"] for job in jobs.listed()], self.pin_of("work/plain")), (["done"], 1))
        self.assertEqual(self.rows(), [("Operator", "lane:work/plain", "regular", "P1")])
        titles = [entry["title"] for entry in self.httpd.hub.log.listed()]
        self.assertIn("Lane of work/plain is not in the history", titles)

    def test_a_signed_lane_is_applied_also_when_its_history_cannot_be_kept(self):
        (self.state / boardlimits.BOARD_FILE).write_text("{", encoding="utf-8")
        self.signed_lane(["set", "work/plain", "--prio", "1"])
        self.assertEqual(self.pin_of("work/plain"), 1)
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed()], ["done"])

    def test_the_queue_takes_a_task_in_the_order_of_its_new_lane(self):
        queue = QueueBeside()
        queue.setUp()
        self.addCleanup(queue.doCleanups)
        holder = (os.getpid(), _load(QUEUE).identity(os.getpid()))
        waiting = [{**stored(seq, "waiting", holder, holder), "task": task, "enqueued": time.time() - 60 + seq} for seq, task in enumerate(("work/pinned", "work/plain"), 1)]

        def order() -> list[str]:
            (queue.root / "rasci.json").write_text((self.council / "rasci.json").read_text(encoding="utf-8"), encoding="utf-8")
            queue.write_store(waiting)
            found = queue.run_queue("list", "--json")
            self.assertEqual(found.returncode, 0, found.stderr)
            return [row["task"] for row in json.loads(found.stdout)]

        self.assertEqual(order(), ["work/pinned", "work/plain"])
        self.httpd.hub.steer("Operator", "lane:work/plain", "regular", "P1")
        self.assertEqual(order(), ["work/plain", "work/pinned"])


class TestWorking(BoardCase):
    def test_the_numbers_come_from_the_register_the_cloud_and_openproject(self):
        self.write_council({"rasci.json": {
            "work/a": RUNS, "work/b": {**RUNS, "status": "blocked", "start": "2026-12-25T08:00:00+00:00"}, "work/c": {**RUNS, "status": "blocked"}, "work/d": {**RUNS, "status": "queued"},
            "work/e": {**RUNS, "status": "done"}, "work/f": {**RUNS, "status": "stopped"}, "work/helper": {**RUNS, "worker": "subagent general-purpose (opus) for Stage"},
            "operator/row": {"title": "x", "status": "queued", "worker": "Operator"}, "operator/old": {"title": "x", "status": "done"},
        }})
        write_list(self.kept, [listed("one"), listed("two", state="needs you"), listed("three", state="merged"), listed("four", state="not started")], 0, "")
        self.assertEqual(self.board()["working"], {"waits": 1, "laptop": 2, "remote": 2, "done": 3, "open": 0, "queued": 3})
        for number, wait in enumerate((lambda: self.decision("Wait"), lambda: self.request("feat: x", ""), lambda: self.create_ask(ASK), lambda: self.tool("rule_request", RULE)), 2):
            wait()
            self.assertEqual(self.board()["working"]["waits"], number)

    def test_a_card_that_lapsed_long_ago_waits_for_nobody(self):
        self.create_ask(ASK)
        self.decision("Wait")
        self.assertEqual(self.board()["working"]["waits"], 2)
        hub, long_ago = self.httpd.hub, time.time() - LAPSE_WINDOW - 60
        (ask,), (decision,) = hub.asks.pending(), hub.decisions.pending()
        hub.asks.change(ask["id"], {"expires": long_ago})
        hub.decisions.change(decision["id"], {"expires": long_ago})
        self.assertEqual(self.board()["working"]["waits"], 0)

    def test_a_register_row_of_any_shape_leaves_the_board_open(self):
        for field in ("worker", "status", "prio", "start", "roles", "title"):
            for value in (["x"], {"x": 1}, 7, None, True):
                with self.subTest(field=field, value=value):
                    self.write_council({"rasci.json": {**TASKS, "work/odd": {**RUNS, field: value}}})
                    board = self.board()
                    self.assertGreaterEqual(board["working"]["laptop"], 1)
                    self.assertEqual(self.route("/api/board/limit/sign", {"column": "remote", "old": 25, "new": 9})[0], 200)

    def test_a_task_of_an_external_principal_takes_no_place(self):
        self.write_council({"rasci.json": {"work/a": RUNS, "work/b": {**RUNS, "worker": "Partner"}}})
        with unittest.mock.patch.object(type(self.httpd.hub), "principal_names", return_value={"Partner"}):
            self.assertEqual(self.httpd.hub.column_work()["laptop"], 1)

    def test_a_status_of_openproject_is_a_column_while_a_card_has_it(self):
        def package(number: int, status: dict | None) -> dict:
            return {"id": number, "subject": "x", "url": f"https://op.example/wp/{number}", "status": status}

        def plan(*packages: dict) -> None:
            statuses = [{"id": 1, "name": "On site"}, {"id": 2, "name": "Rejected", "closed": True}, {"id": 3, "name": "Review"}]
            folder = self.kept / openproject.OPENPROJECT
            folder.mkdir(exist_ok=True)
            (folder / openproject.OPENPROJECT_FILE).write_text(json.dumps({"version": openproject.VERSION, "url": "https://op.example", "statuses": statuses, "work_packages": list(packages)}), encoding="utf-8")

        plan(package(1, {"id": 1, "name": "On site"}), package(2, {"id": 2, "name": "Rejected"}), package(3, {"id": 3, "name": "Review"}), package(4, None))
        board = self.board()
        self.assertEqual({name: number for name, number in board["working"].items() if name not in ("laptop", "waits", "remote")}, {"done": 1, "open": 1, "queued": 1, "On site": 1, "review": 1})
        self.assertIsNone(board["limits"]["On site"])
        self.assertEqual(self.set_limit("On site", None, 2)["limits"]["On site"], 2)
        plan()
        self.assertNotIn("On site", self.board()["working"])
        self.assertEqual(self.set_limit("On site", 2, None)["limits"]["On site"], None)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_hub_and_page_put_each_status_of_openproject_into_the_same_column(self):
        names = ("New", "In specification", "Specified", "Confirmed", "To be scheduled", "Scheduled", "In progress", "Developed", "In testing", "Tested", "Test failed", "Closed", "On hold", "Rejected", "Ready", "Draft", "Doing", "On site", "remote", "laptop", "waits", "", *("Reject it", "Cancelled", "Duplicate", "Done", "Resolved", "Finished", "Review", "QA", "Qatar", "Verify", "Approval", "Wait", "Blocked", "Feedback", "Paused", "Work", "Implement", "Build", "Open", "ToDo", "To do", "Backlog"))
        statuses = [{"id": number, "name": name, "closed": name == "Rejected", "default": name == "On site"} for number, name in enumerate(names, 1)] + [{"id": 90 + number, "name": "Doing", "closed": True, "default": False} for number in range(4)]
        overrides = {"90": "queued", "91": "done", "92": "ready", "93": "running"}
        asked = json.dumps({"statuses": statuses, "overrides": overrides})
        page = subprocess.run(["node", str(Path(__file__).resolve().parent / "board_statuses.js"), str(HUB / "templates")], input=asked, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(page.returncode, 0, page.stderr)
        known = {status["id"]: status for status in statuses}
        hub = {str(status["id"]): package_column({"status": {"id": status["id"], "name": status["name"]}}, known, overrides) for status in statuses}
        self.assertEqual(hub, json.loads(page.stdout))
        self.assertTrue(set(hub.values()).isdisjoint(("remote", "laptop", "waits", "")), hub)
        self.assertEqual(package_column({"status": {"id": 404, "name": "Gone"}}, known, {"404": "done"}), "open")

    def test_a_cloud_agent_holds_its_place_from_start_to_end(self):
        lanes = {state: cloud_column({"state": state, "status": None, "handed": False, "queue": None}) for state in ("working", "silent", "needs an answer", "at the limit", "done", "closed", "failed")}
        self.assertEqual(lanes, {"working": "remote", "silent": "remote", "needs an answer": "remote", "at the limit": "remote", "done": "done", "closed": "done", "failed": "done"})
        self.assertEqual(cloud_column({"state": "broken", "status": {"state": "handed-over"}, "handed": False, "queue": None}), "done")

    def test_an_agent_that_handed_in_gives_its_place_back_and_a_start_no_list_shows_yet_holds_one(self):
        write_list(self.kept, [listed("one"), listed("two")], 0, "")
        self.assertEqual(self.board()["working"]["remote"], 2)
        folder = self.kept / github.GITHUB
        (folder / cloudagents.STORE_FILE).write_text(json.dumps({"packages": {"two": {"finished": True, "at": time.time()}}}), encoding="utf-8")
        self.assertEqual(self.board()["working"]["remote"], 1)
        tasks = [{"topic": topic, "state": state, "holds": holds} for topic, state, holds in (("three", "no sign of life", True), ("four", "waiting", False))]
        (folder / cloudagents.QUEUE_FILE).write_text(json.dumps({"v": 1, "tasks": tasks}), encoding="utf-8")
        self.assertEqual((self.board()["working"]["remote"], self.board()["working"]["queued"]), (2, 2))

    def test_an_agent_the_waiting_list_started_holds_its_place_before_the_host_saw_it_start(self):
        before = self.board()["working"]
        write_list(self.kept, [listed("one"), *(listed(topic, state="not started") for topic in ("two", "four", "five", "six")), listed("three", state="start failed")], 0, "")
        tasks = [{"topic": topic, "state": state, "holds": holds} for topic, state, holds in (("two", "starting", True), ("three", "no sign of life", True), ("four", "waiting", False), ("five", "no sign of life", False))]
        (self.kept / github.GITHUB / cloudagents.QUEUE_FILE).write_text(json.dumps({"v": 1, "tasks": tasks}), encoding="utf-8")
        working = self.board()["working"]
        self.assertEqual((before["remote"], working["remote"]), (None, 3))
        self.assertEqual({name: working[name] - before[name] for name in ("queued", "waits", "done")}, {"queued": 2, "waits": 1, "done": 0})

    def test_an_agent_that_starts_again_holds_its_place_while_the_host_still_calls_it_over(self):
        write_list(self.kept, [listed(state, state=state) for state in ("done", "merged", "failed")], 0, "")
        for state, held in (("starting", 3), ("working", 3), ("no sign of life", 3), ("over", 0)):
            with self.subTest(state):
                (self.kept / github.GITHUB / cloudagents.QUEUE_FILE).write_text(json.dumps({"v": 1, "tasks": [{"topic": topic, "state": state, "holds": held > 0} for topic in ("done", "merged", "failed")]}), encoding="utf-8")
                self.assertEqual(self.board()["working"]["remote"], held)

    def test_a_start_nobody_hears_of_for_longer_than_a_day_waits_for_somebody_and_holds_no_place(self):
        write_list(self.kept, [listed("one", state="silent")], 0, "")
        for holds, held in ((True, 1), (False, 0)):
            with self.subTest(holds=holds):
                (self.kept / github.GITHUB / cloudagents.QUEUE_FILE).write_text(json.dumps({"v": 1, "tasks": [{"topic": "one", "state": "no sign of life", "holds": holds}]}), encoding="utf-8")
                self.assertEqual(self.board()["working"]["remote"], held)

    def test_a_task_without_a_status_waits_to_be_started(self):
        self.assertEqual(task_column({}), "queued")


class TestHold(BoardCase):
    def hold(self) -> str | None:
        return self.httpd.hub.board_hold("remote")

    def test_the_board_names_remote_full_at_the_number_that_works_until_the_limit_is_raised(self):
        write_list(self.kept, [listed("one"), listed("two")], 0, "")
        self.assertIsNone(self.hold())
        self.set_limit("remote", 25, 2)
        self.assertEqual(self.hold(), "remote is at its limit: 2 of 2")
        self.set_limit("remote", 2, 3)
        self.assertIsNone(self.hold())
        self.set_limit("remote", 3, None)
        self.assertIsNone(self.hold())

    def test_a_limit_below_the_number_that_works_stops_nobody(self):
        write_list(self.kept, [listed("one"), listed("two")], 0, "")
        self.set_limit("remote", 25, 1)
        self.set_limit("laptop", None, 0)
        self.assertEqual({name: self.board()["working"][name] for name in ("remote", "laptop")}, {"remote": 2, "laptop": 1})
        self.assertEqual((self.httpd.hub.jobs.listed(), self.scripts.calls, self.pin_of("work/pinned")), ([], [], 2))
        self.assertEqual(self.hold(), "remote is at its limit: 2 of 1")

    def test_without_a_list_of_the_cloud_agents_the_board_names_no_free_place(self):
        self.assertIsNone(self.board()["working"]["remote"])
        self.assertEqual(self.hold(), "nobody knows how many work in remote now")


class TestLaptopStart(StartCase):
    def limit(self, number: int | None) -> None:
        store = self.httpd.hub.board_store
        store.add("Operator", "limit:laptop", store.limits().get("laptop"), number)

    def test_a_laptop_at_its_limit_starts_no_further_agent_and_a_raised_limit_frees_it(self):
        self.add_task(TASK, status="queued")
        self.add_task("work/other", status="running", workdir="")
        proof, held = self.proof(), "laptop is at its limit: 1 of 1"
        self.limit(1)
        self.assertEqual(self.route(PREVIEW_ROUTE, {"task": TASK, "note": ""})[1]["reason"], held)
        status, answer = self.route(START_ROUTE, {"task": TASK, "note": "", "proof": proof})
        self.assertEqual((status, answer["text"].strip(), self.agent_jobs()), (400, f"not started: {held}", []))
        self.limit(2)
        started = self.started()
        self.assertEqual([job["id"] for job in self.agent_jobs()], [started])

    def test_a_task_that_has_its_place_on_the_laptop_gets_its_agent_again_at_the_limit(self):
        self.add_task("work/other", status="running", workdir="")
        self.limit(2)
        self.assertEqual(self.httpd.hub.board_hold("laptop"), "laptop is at its limit: 2 of 2")
        started = self.started()
        self.assertEqual([job["id"] for job in self.agent_jobs()], [started])


if __name__ == "__main__":
    unittest.main()
