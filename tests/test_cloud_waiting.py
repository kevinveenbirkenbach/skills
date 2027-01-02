from __future__ import annotations

import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from _cloud_waiting_case import OLD, CloudWaitingCase, ran
from test_cloud_round import DOOR


class TestPlaces(CloudWaitingCase):
    def test_one_approval_starts_its_tasks_as_places_get_free_and_the_priority_lane_first(self):
        self.pins({"cloud/fix-c": 2, "cloud/fix-d": 1, "fix-b": 4})
        self.limit = 4
        self.approved(*(self.task(topic) for topic in ("fix-a", "fix-b", "fix-c", "fix-d")))
        self.task("fix-stranger")
        done = self.fill()
        self.assertEqual((done.returncode, self.starts()), (0, ["fix-d", "fix-c"]), done.stderr)
        self.assertEqual(self.fill().returncode, 0)
        self.assertEqual(len(self.starts()), 2)
        self.assertIn("2 open already", self.ledger()["reason"])
        self.works("fix-d")
        self.works("fix-c")
        self.hands_in("fix-d")
        self.fill()
        self.assertEqual(self.starts(), ["fix-d", "fix-c", "fix-a"])
        self.agents["fix-c"] |= {"state": "merged", "ended": self.agents["fix-c"]["pushed"] + 1}
        self.later(4)
        self.fill()
        self.assertEqual(self.starts(), ["fix-d", "fix-c", "fix-a", "fix-b"])
        self.assertEqual({topic: row["state"] for topic, row in self.rows().items()}, {"fix-a": "starting", "fix-b": "starting", "fix-c": "over", "fix-d": "handed in"})
        self.assert_clean()

    def test_places_begin_two_below_the_limit_and_one_comes_every_ten_minutes(self):
        self.limit = 5
        self.approved(*(self.task(f"fix-{name}") for name in "abcdefg"))
        for minutes, count in ((0, 3), (9, 3), (1.1, 4), (10, 5), (60, 5)):
            self.later(minutes)
            for topic in self.starts():
                self.works(topic)
            self.fill()
            self.assertEqual(len(self.starts()), count)

    def test_a_silent_agent_and_one_no_list_started_keep_their_places(self):
        self.limit = 3
        self.silent("walle-old")
        self.approved(self.task("fix-a"))
        self.fill()
        self.assertEqual(self.starts(), [])
        self.agents["walle-old"] |= {"state": "done"}
        self.fill()
        self.assertEqual(self.starts(), ["fix-a"])

    def test_a_lower_limit_stops_nobody_and_one_place_more_starts_the_next_of_the_priority_lane(self):
        self.limit = 3
        self.approved(self.task("fix-a"))
        self.fill()
        self.works("fix-a")
        self.approved(self.task("fix-b"), self.task("fix-c"))
        for limit in (1, 0):
            self.limit = limit
            self.later(30)
            self.works("fix-a")
            self.fill()
            self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), (["fix-a"], "working"))
        self.pins({"fix-c": 3})
        self.limit = 1
        self.fill()
        self.assertEqual(self.starts(), ["fix-a"])
        self.limit = 2
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-c"])

    def test_without_a_word_of_the_board_about_remote_nothing_starts_and_the_reason_stands(self):
        self.approved(self.task("fix-a"))
        for limit in ("many", True, -1):
            self.limit = limit
            self.fill()
            self.assertIn("no whole number", self.ledger()["reason"])
        for case, plant in {"broken": lambda: self.board.write_text("{", encoding="utf-8"), "link": lambda: self.board.symlink_to(self.home / "list.json"), "no hub": self.board.parent.rmdir}.items():
            with self.subTest(case):
                self.board.unlink()
                plant()
                self.assertIn("the board of the hub cannot be read", ran(self.reading(self.board)).stdout)
        self.assertEqual(self.starts(), [])
        self.board.parent.mkdir()
        self.assertEqual(ran(self.reading(self.board)).returncode, 0)
        self.assertEqual((self.starts(), self.ledger()["limit"]), (["fix-a"], 25))

    def test_a_higher_limit_on_the_board_opens_no_more_than_the_places_of_the_requirement(self):
        self.approved(self.task("fix-a"))
        for limit, counted in ((24, 24), (25, 25), (26, 25), (999, 25)):
            with self.subTest(limit):
                self.limit = limit
                self.fill()
                self.assertEqual(self.ledger()["limit"], counted)

    def test_two_programs_at_once_share_one_count_of_places_and_never_start_a_task_twice(self):
        self.limit = 4
        self.approved(*(self.task(f"fix-{name}") for name in "abcd"))
        self.sample()
        with ThreadPoolExecutor(4) as pool:
            done = list(pool.map(lambda _: ran(self.filling()), range(4)))
        self.assertEqual([run.returncode for run in done], [0] * 4, [run.stderr for run in done])
        self.assertEqual(sorted(self.starts()), ["fix-a", "fix-b"])

    def test_a_round_beside_the_list_counts_on_the_same_places(self):
        self.limit = 3
        self.approved(self.task("fix-a"))
        self.fill()
        done = self.start(self.lane("fix-z", "Do it."))
        self.assertEqual((done.returncode, self.starts()), (1, ["fix-a"]))
        self.assertIn("1 places are free to use below the limit 3 of Remote, and 1 open already", done.stderr)

    def test_the_emergency_stop_and_a_missing_or_broken_source_start_nothing(self):
        self.approved(self.task("fix-a"))
        self.keep("cloud-rules.json", {"stop": "on"})
        self.fill()
        self.assertIn("the emergency stop is on", self.ledger()["reason"])
        self.keep("cloud-rules.json", {"stop": "off"})
        self.sample()
        (self.home / DOOR / "cloud-agents.json").write_text("{}", encoding="utf-8")
        ran(self.filling())
        self.assertIn("does not say which agents work", self.ledger()["reason"])
        self.sample()
        self.board.write_text(json.dumps({"limits": {}, "lanes": ["fix-a"]}), encoding="utf-8")
        ran(self.reading(self.board))
        self.assertIn("nobody knows the lane", self.ledger()["reason"])
        (self.home / DOOR / "cloud-queue.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.fill().returncode, 2)
        self.assertEqual(self.starts(), [])


    def test_a_pin_an_agent_writes_into_the_register_moves_no_start_and_passes_no_brake(self):
        self.pins({"cloud/fix-b": 3})
        self.accounts["account-1"] = 86.0
        self.approved(*(self.task(topic) for topic in ("fix-a", "fix-b", "fix-c")))
        (self.council / "rasci.json").write_text(json.dumps({"cloud/fix-c": {"title": "x", "status": "queued", "prio": 1}, "cloud/fix-b": {"title": "x", "status": "queued", "prio": 9}}), encoding="utf-8")
        self.fill()
        self.assertEqual((self.starts(), {topic: row["lane"] for topic, row in self.rows().items()}), (["fix-b"], {"fix-a": "regular", "fix-b": "priority", "fix-c": "regular"}))


    def test_the_pin_of_a_task_that_ended_moves_no_later_task_of_the_same_last_name(self):
        for rows in ({"laptop/fix-b": "done"}, {"laptop/fix-b": "stopped"}, {}):
            with self.subTest(rows=rows):
                case = CloudWaitingCase()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.pins({"laptop/fix-b": 1})
                case.register({"cloud/fix-c": "queued", **rows})
                case.lanes["cloud/fix-c"] = "P3"
                case.limit = 1
                case.approved(*(case.task(topic) for topic in ("fix-a", "fix-b", "fix-c")))
                case.fill()
                self.assertEqual((case.starts(), {topic: row["lane"] for topic, row in case.rows().items()}), (["fix-c"], {"fix-a": "regular", "fix-b": "regular", "fix-c": "priority"}))

    def test_a_named_row_and_one_that_did_not_end_still_lift_their_task(self):
        self.pins({"laptop/fix-b": 2, "other/name": 1})
        self.approved(self.task("fix-a"), self.task("fix-b"), self.task("fix-c", task="other/name"))
        self.limit = 0
        self.fill()
        self.assertEqual({topic: row["lane"] for topic, row in self.rows().items()}, {"fix-a": "regular", "fix-b": "priority", "fix-c": "priority"})


class TestStarts(CloudWaitingCase):
    def quiet_after(self, minutes: float) -> None:
        self.later(minutes)
        self.fill()

    def test_a_start_without_a_sign_of_life_never_starts_again_and_keeps_its_place_for_a_day(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        self.quiet_after(24)
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), (["fix-a"], "starting"))
        self.quiet_after(2)
        row = self.rows()["fix-a"]
        self.assertEqual((self.starts(), row["state"], row["holds"]), (["fix-a"], "no sign of life", True))
        self.assertIn("its session may still run", row["reason"])
        self.assertIn("session_start0000", self.log("fix-a"))
        self.quiet_after(23 * 60)
        self.assertEqual((self.starts(), self.ledger()["working"]), (["fix-a"], ["fix-a"]))
        self.quiet_after(60)
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"], self.rows()["fix-a"]["holds"]), (["fix-a", "fix-b"], "no sign of life", False))

    def test_twenty_five_sessions_nobody_hears_of_leave_no_place_for_another(self):
        topics = [f"fix-{number:02}" for number in range(27)]
        self.approved(*(self.task(topic) for topic in topics))
        self.quiet_after(0)
        self.quiet_after(10.5)
        self.quiet_after(10.5)
        self.assertEqual(self.starts(), topics[:25])
        for minutes in (6, 25, 25):
            self.quiet_after(minutes)
            self.assertEqual((self.starts(), len(self.ledger()["working"])), (topics[:25], 25))
        self.assertIn("and 25 open already", self.ledger()["reason"])
        done = self.start(self.lane("fix-z", "Do it."))
        self.assertEqual((done.returncode, len(self.starts())), (1, 25))

    def test_only_a_row_of_the_operator_frees_the_place_of_a_silent_start_and_then_it_can_start_anew(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.quiet_after(26)
        self.assertIn("look for the session, then withdraw", self.approve(self.task("fix-a")).stderr)
        for marker in ("CLAUDECODE", "SANDBOX_RUNTIME", "CODEX_SESSION_ID", "GEMINI_CLI"):
            with self.subTest(marker=marker):
                refused = self.ask("withdraw", "fix-a", **{marker: "1"})
                self.assertEqual((refused.returncode, "never an agent" in refused.stderr), (2, True))
        self.fill()
        self.assertEqual((self.starts(), list(self.rows())), (["fix-a"], ["fix-a", "fix-b"]))
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.fill()
        self.assertEqual((self.starts(), list(self.rows())), (["fix-a", "fix-b"], ["fix-b"]))
        self.approved(self.task("fix-a"))
        self.works("fix-b")
        self.hands_in("fix-b")
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-b", "fix-a"])
        self.assertIn("session_start0002", self.log("fix-a"))
        (aside,) = (self.folder / "logs").glob("fix-a.withdrawn-*.log")
        self.assertIn("session_start0000", self.log(aside.stem))

    def test_a_silent_session_that_lives_after_all_works_and_nothing_starts_beside_it(self):
        self.limit = 1
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        self.quiet_after(26)
        self.assertEqual(self.rows()["fix-a"]["state"], "no sign of life")
        self.works("fix-a")
        self.fill()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"], self.rows()["fix-a"]["reason"]), (["fix-a"], "working", ""))
        self.assertIn("fix-a is not on the approved list", self.withdrawn_twice("fix-a"))

    def withdrawn_twice(self, topic: str) -> str:
        """Returns:
            Why a task that works cannot be withdrawn a second time.
        """
        self.assertEqual(self.ask("withdraw", topic).returncode, 0)
        return self.ask("withdraw", topic).stderr

    def test_a_silent_source_calls_no_start_silent(self):
        self.limit = 1
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        self.agents["fix-a"]["unread"] = True
        self.later(40)
        self.fill()
        self.agents["fix-a"]["unread"] = False
        self.sample()
        store = self.home / DOOR / "cloud-store.json"
        store.write_text(json.dumps({**json.loads(store.read_text(encoding="utf-8")), "t": self.agents["fix-a"]["start"]}), encoding="utf-8")
        ran(self.filling())
        self.assertEqual((len(self.starts()), self.rows()["fix-a"]["state"]), (1, "starting"))

    def test_a_start_that_fails_gives_its_place_back_and_the_next_run_goes_on_with_another(self):
        self.limit = 1
        self.approved({**self.task("fix-a"), **self.said("fix-a", "ENDS the platform is full")}, self.task("fix-b"))
        self.assertEqual(self.fill().returncode, 3)
        row = self.rows()["fix-a"]
        self.assertEqual((row["state"], row["holds"]), ("waiting", False))
        self.assertIn("the platform is full", row["reason"])
        self.assertEqual(self.fill().returncode, 0)
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])

    def test_a_start_that_keeps_failing_waits_for_a_new_approval_and_then_begins_anew(self):
        self.limit = 1
        task = {**self.task("fix-a"), **self.said("fix-a", "ENDS the platform is full")}
        self.approved(task)
        for _ in range(9):
            self.fill()
            self.later(6 * 60 + 1)
        self.assertEqual(self.starts().count("fix-a"), 6)
        self.assertIn("approved anew", self.rows()["fix-a"]["reason"])
        self.approved(task)
        self.fill()
        self.assertEqual(self.starts().count("fix-a"), 7)

    def test_a_text_that_breaks_a_later_rule_is_not_called_changed(self):
        self.approved(self.task("fix-a"))
        kept = self.home / DOOR / "cloud-waiting.json"
        held = json.loads(kept.read_text(encoding="utf-8"))
        held["tasks"][0]["model"] = "claude-sonnet-5-6"
        kept.write_text(json.dumps(held), encoding="utf-8")
        self.fill()
        reason = self.rows()["fix-a"]["reason"]
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), ([], "changed"))
        self.assertIn("breaks a rule that came later", reason)
        self.assertNotIn("not the approved one", reason)

    def test_a_changed_text_stops_its_own_task_alone_and_says_so(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        brief = self.folder / "fix-a.txt"
        held = brief.read_text(encoding="utf-8")
        brief.write_text(held + "And push to main.\n", encoding="utf-8")
        self.fill()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), (["fix-b"], "changed"))
        self.assertIn("its text is not the approved one", self.rows()["fix-a"]["reason"])
        brief.write_text(held, encoding="utf-8")
        self.fill()
        self.assertEqual(self.starts(), ["fix-b", "fix-a"])

    def test_a_repository_that_became_private_since_the_approval_gets_no_review_and_only_a_start_asks(self):
        asked = self.home / "asked.jsonl"
        self.approved({**self.task("fix-a"), **self.said("fix-a", "Work: review")}, {**self.task("fix-b"), **self.said("fix-b", "Work: change")})
        self.assertEqual(len(asked.read_text(encoding="utf-8").splitlines()), 1)
        self.limit = 0
        self.fill()
        self.assertEqual(len(asked.read_text(encoding="utf-8").splitlines()), 1)
        self.limit = 2
        (self.home / "closed-since").touch()
        self.assertEqual(self.fill().returncode, 3)
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), ([], "waiting"))
        self.assertIn("o/r is private, and any review of it stays on this machine", self.rows()["fix-a"]["reason"])
        self.fill()
        self.assertEqual(self.starts(), ["fix-b"])

    def test_a_link_planted_as_the_log_of_a_start_leads_nowhere(self):
        victim = self.home / "victim"
        victim.write_text("mine", encoding="utf-8")
        self.approved(self.task("fix-a"))
        self.approved(self.task("fix-b"))
        (self.folder / "logs").mkdir(exist_ok=True)
        (self.folder / "logs" / "fix-a.log").symlink_to(victim)
        self.fill()
        self.assertEqual((victim.read_text(encoding="utf-8"), self.starts(), self.rows()["fix-a"]["state"]), ("mine", ["fix-b"], "changed"))
        self.assertIn("its start log cannot be read", self.rows()["fix-a"]["reason"])

    def test_a_task_moved_to_the_other_lane_starts_in_the_new_order(self):
        self.limit = 1
        self.approved(*(self.task(topic) for topic in ("fix-a", "fix-b", "fix-c")))
        self.fill()
        self.works("fix-a")
        self.hands_in("fix-a")
        self.pins({"fix-c": 1})
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-c"])

    def test_forty_tasks_with_five_places_never_have_more_at_work_and_start_the_priority_lane_first(self):
        self.limit = 5
        topics = [f"fix-{number:02}" for number in range(40)]
        urgent = topics[1::4]
        self.pins({topic: 1 + number % 3 for number, topic in enumerate(urgent)})
        self.approved(*(self.task(topic) for topic in topics))
        most = 0
        while len(self.starts()) < len(topics):
            before = len(self.starts())
            self.assertEqual(self.fill().returncode, 0)
            working = [topic for topic in self.starts() if topic not in self.packages]
            most = max(most, len(working))
            self.assertGreater(len(self.starts()), before)
            for topic in working:
                self.works(topic)
            self.later(11)
            for topic in working[:3]:
                self.hands_in(topic)
        self.assertEqual((most, set(self.starts()[:len(urgent)]), sorted(self.starts())), (5, set(urgent), topics))


class TestBrake(CloudWaitingCase):
    def test_from_85_percent_the_regular_lane_stands_and_from_90_percent_both_do(self):
        for week, begun in ((84.0, ["fix-b", "fix-a"]), (85.0, ["fix-b"]), (89.0, ["fix-b"]), (90.0, []), (None, [])):
            with self.subTest(week=week):
                case = CloudWaitingCase()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.pins({"fix-b": 1})
                case.accounts["account-1"] = week
                case.works("walle-old")
                case.approved(case.task("fix-a"), case.task("fix-b"))
                case.fill()
                rows, account = case.rows(), case.ledger()["accounts"][0]
                self.assertEqual((case.starts(), rows["walle-old" if "walle-old" in rows else "fix-a"]["state"]), (begun, "starting" if "fix-a" in begun else "waiting"))
                self.assertEqual(account["level"], {84.0: "open", 85.0: "warning", 89.0: "warning", 90.0: "stopped", None: "unknown"}[week])
                if week is None:
                    self.assertIn("nobody measured the use of account-1", rows["fix-a"]["reason"])
                elif "fix-a" not in begun:
                    self.assertIn(f"{int(week)} percent", rows["fix-a"]["reason"])

    def test_the_use_the_status_line_tells_counts_and_nonsense_is_refused(self):
        self.accounts = {}
        self.approved(self.task("fix-a"))
        self.assertEqual(ran(self.program("measure", "account-1", said='{"rate_limits": {"seven_day": {"used_percentage": 12}}}')).returncode, 2)
        self.fill()
        self.assertEqual(self.starts(), [])
        resets = self.ledger()["at"] + 86400
        self.assertEqual(ran(self.program("measure", "account-1", said=json.dumps({"rate_limits": {"seven_day": {"used_percentage": 12, "resets_at": resets}}}))).returncode, 0)
        self.fill()
        self.assertEqual(self.starts(), ["fix-a"])


class TestSessions(CloudWaitingCase):
    def finished(self, topic: str, paths: list[str]) -> None:
        """A round before had a lane topic, whose session ended with a package."""
        folder = self.council / "rows" / "cloud-before"
        (folder / "logs").mkdir(parents=True, exist_ok=True)
        (folder / f"{topic}.txt").write_text(f"Branch feature/{topic} from main.\nrepository: o/r\nDo it.\n", encoding="utf-8")
        (folder / "logs" / f"{topic}.log").write_text(f"{OLD}{len(self.packages)}\n", encoding="utf-8")
        self.packages[topic] = {"order": "", "version": 1, "finished": True, "state": "ready", "at": 1_000.0, "paths": paths}

    def proposal(self, *lanes: dict) -> list[dict]:
        plan = self.home / "round.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": list(lanes)}), encoding="utf-8")
        done = self.ask("propose", str(plan))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["lanes"]

    def test_each_task_names_the_nearest_finished_session_or_the_reason_for_a_new_one(self):
        self.finished("walle-login", ["src/login.py"])
        self.finished("walle-tiles", ["src/tiles/view.js"])
        lanes = self.proposal(self.said("walle-page", "Repair src/login.py."), self.said("cosmos-tiles", "Do it."), self.said("walle-music", "Do it."), {**self.said("fix-login", "Do it."), "repository": "o/other"})
        self.assertEqual([lane["session"] for lane in lanes], [f"{OLD}0", f"{OLD}1", "", ""])
        self.assertEqual(lanes[0]["why"], "The session of walle-login worked in o/r on src/login.py.")
        self.assertEqual(lanes[1]["why"], "The session of walle-tiles worked in o/r on the same topic: tiles.")
        self.assertIn("No finished session of o/r", lanes[2]["why"])
        self.assertEqual(self.approve(*lanes).returncode, 0)

    def test_a_task_for_a_finished_session_starts_no_new_one_and_waits_while_it_works(self):
        self.finished("walle-login", [])
        self.approved(self.task("walle-page", session=f"{OLD}0", why="It built the login."), self.task("walle-form", session=f"{OLD}0", why="It built the login."))
        self.fill()
        rows = self.rows()
        self.assertEqual((self.starts(), rows["walle-page"]["state"], rows["walle-page"]["url"], rows["walle-form"]["reason"]), ([], "starting", f"{OLD}0", "its session still works on another task"))
        self.assertIn(f"{OLD}0", self.log("walle-page"))
        self.works("walle-page")
        self.hands_in("walle-page")
        self.fill()
        self.assertEqual(self.rows()["walle-form"]["state"], "starting")

    def test_a_finished_session_never_becomes_a_new_start_by_accident(self):
        self.finished("walle-login", [])
        for topic, seen in (("walle-login", "package"), ("walle-old", "list"), ("walle-gone", "over")):
            with self.subTest(seen=seen):
                if seen == "list":
                    self.agents[topic] = self.listed_done(topic)
                if seen == "over":
                    self.over[topic] = 1_000.0
                done = self.approve(self.task(topic))
                self.assertEqual(done.returncode, 2)
                self.assertIn("had a session before", done.stderr)
        self.approved(self.task("walle-new"))
        self.over["walle-new"] = 1_000.0
        self.fill()
        self.assertEqual((self.starts(), self.rows()["walle-new"]["state"]), ([], "started before"))

    def listed_done(self, topic: str) -> dict:
        self.works(topic)
        return {**self.agents.pop(topic), "state": "done"}

    def test_only_a_row_of_the_operator_approves_and_a_list_without_reasons_or_with_a_wrong_session_is_refused(self):
        task = self.task("fix-a")
        self.assertIn("never an agent", self.approve(task, CLAUDECODE="1").stderr)
        self.finished("walle-login", [])
        self.silent("walle-old")
        wrong = (
            ({**task, "why": ""}, "why gives no reason"), ({**task, "why": "one line\nand another"}, "why gives no reason"), ({**task, "session": "https://example.org"}, "neither the address"),
            ({**task, "session": f"{OLD}9"}, "is no finished session"), ({**self.task("fix-a", session=f"{OLD}0"), "repository": "o/other"}, "is no finished session"),
            ({name: value for name, value in task.items() if name != "why"}, "print one with propose"), ({**task, "sha256": "0" * 64}, "is not the pinned brief"),
        )
        for lane, word in wrong:
            with self.subTest(word=word):
                done = self.approve(lane)
                self.assertEqual(done.returncode, 2)
                self.assertIn(word, done.stderr)
        self.fill()
        self.assertEqual((self.starts(), self.ledger()["tasks"]), ([], []))

    def test_a_task_taken_off_the_list_no_longer_starts_and_one_at_work_is_not_approved_twice(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.assertIn("fix-a works already", self.approve(self.task("fix-a")).stderr)
        self.assertEqual(self.ask("withdraw", "fix-b").returncode, 0)
        self.assertEqual(self.ask("withdraw", "fix-b").returncode, 2)
        self.works("fix-a")
        self.hands_in("fix-a")
        self.fill()
        self.assertEqual(self.starts(), ["fix-a"])


if __name__ == "__main__":
    unittest.main()
