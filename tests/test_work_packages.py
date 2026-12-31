"""Exercise requirement 453 over a stand-in for OpenProject."""

from __future__ import annotations

import json
import unittest
import unittest.mock

import source_items
import workboards
import workfields
from _work_board import ADA, ME, PRIVATE, WorkCase, workpackages


class TestWhatStandsThere(WorkCase):
    def test_a_task_of_complexity_eight_and_every_requirement_or_release_stands_there_and_a_smaller_one_does_not(self):
        self.task("big", 8)
        self.task("small", 5)
        self.task("page", 1, "--kind", "requirement")
        self.task("ship", 1, "--kind", "release")
        self.rasci("set", "bare", "--worker", "Rocky")
        self.assertEqual(sorted(self.turn()["tasks"]), ["big", "page", "ship"])
        self.assertEqual({row["_links"]["project"]["href"] for row in self.board.packages.values()}, {"/api/v3/projects/5"})

    def test_the_fields_are_those_of_the_register(self):
        self.task("before", 13)
        self.turn()
        self.task("big", 8, "--objective", "Mail costs nothing", "--start", "2026-12-01T08:00:00", "--end", "2026-12-20T18:00:00", "--after", "before", "--status", "running")
        for party, letters in (("Rocky", "R"), ("Operator", "A"), ("Ada", "C"), ("Vera", "I")):
            self.rasci("role", "big", party, letters)
        self.rasci("kr", "big", "add", "No turn for mail")
        self.rasci("kr", "big", "met", "1")
        self.turn()
        made = self.board.packages[502]
        self.assertEqual([made[key] for key in ("subject", "startDate", "dueDate", "storyPoints")], ["Title of big", "2026-12-01", "2026-12-20", 8])
        self.assertEqual({key: made["_links"][key]["href"].split("/v3/")[1] for key in ("assignee", "responsible", "status")}, {"assignee": f"users/{ME}", "responsible": f"users/{ADA}", "status": "statuses/7"})
        self.assertIn("Mail costs nothing\n\n- [x] No turn for mail\n\n- R, does it: Rocky\n- A, answers for it: Operator\n- C, is asked: Ada\n- I, is informed: Vera\n\nTask in the register: big", made["description"]["raw"])
        self.assertNotIn("Complexity:", made["description"]["raw"])
        self.assertIn(("POST", "/work_packages/502/watchers", {"user": {"href": f"/api/v3/users/{ADA}"}}), self.board.calls)
        self.assertIn(("POST", "/work_packages/502/relations", {"type": "follows", "_links": {"to": {"href": "/api/v3/work_packages/501"}}}), self.board.calls)

    def test_a_second_run_writes_nothing_and_a_run_that_ended_in_the_middle_makes_no_second_package(self):
        self.task("big", 8)
        self.turn()
        self.board.calls.clear()
        book = self.turn()
        self.assertEqual(self.board.writes(), [])
        self.assertEqual(book["tasks"]["big"]["reason"], "")
        self.task("lost", 8)
        self.board.lost = "POST .*work_packages$"
        self.assertIn("did not take it", self.turn()["tasks"]["lost"]["reason"])
        self.board.lost = ""
        self.rasci("set", "lost", "--title", "Changed in between")
        self.assertEqual((self.turn()["tasks"]["lost"]["id"], len(self.board.packages)), (502, 2))
        self.turn()
        self.assertEqual(self.board.packages[502]["subject"], "Changed in between")

    def test_a_book_that_is_gone_makes_no_second_package_and_writes_over_no_text(self):
        self.task("big", 8)
        self.turn()
        self.board.touch(501, description={"raw": "All of it anew.\n\nTask in the register: big"})
        (self.out / "tasks.json").write_text("{", encoding="utf-8")
        self.rasci("set", "big", "--status", "blocked")
        self.turn()
        self.rasci("kr", "big", "add", "The page opens in a second")
        self.turn()
        self.assertEqual((len(self.board.packages), self.board.packages[501]["description"]["raw"]), (1, "All of it anew.\n\nTask in the register: big"))
        self.assertEqual(self.board.packages[501]["_links"]["status"]["href"].rsplit("/", 1)[1], "9")

    def test_only_what_the_register_changed_is_written_so_the_date_of_a_person_stays(self):
        self.task("big", 8, "--end", "2026-12-20T18:00:00")
        self.turn()
        self.board.touch(501, dueDate="2027-01-10")
        self.board.calls.clear()
        self.task("big", 13)
        self.turn()
        method, path, body = self.board.writes()[0]
        self.assertEqual((method, path, sorted(body)), ("PATCH", "/work_packages/501", ["description", "lockVersion", "storyPoints"]))
        self.assertEqual(self.board.packages[501]["dueDate"], "2027-01-10")

    def test_a_finished_task_closes_its_package_a_stopped_one_is_rejected_with_its_reason_and_none_is_deleted(self):
        for task in ("good", "bad"):
            self.task(task, 8)
        self.turn()
        self.rasci("set", "good", "--status", "done")
        self.rasci("set", "bad", "--status", "stopped", "--description", "Another page does it")
        book = self.turn()
        numbers = {task: row["id"] for task, row in book["tasks"].items()}
        self.assertEqual({task: self.board.packages[number]["_links"]["status"]["href"].rsplit("/", 1)[1] for task, number in numbers.items()}, {"good": "12", "bad": "14"})
        self.assertEqual([one["comment"]["raw"] for one in self.board.comments[numbers["bad"]]], ["Stopped by its agent. Another page does it"])
        self.assertEqual([call for call in self.board.calls if call[0] == "DELETE"], [])
        self.board.say(numbers["good"], ADA, "Thank you")
        self.turn()
        self.assertEqual(self.posts, [])
        self.board.touch(numbers["good"], subject="Title of good")
        self.rasci("set", "good", "--status", "running")
        self.assertEqual((self.turn()["tasks"]["good"]["reason"], self.board.packages[numbers["good"]]["_links"]["status"]["href"].rsplit("/", 1)[1]), ("", "7"))


class TestWithoutPoints(WorkCase):
    POINTS = False

    def test_a_package_taken_up_again_keeps_one_line_with_its_size(self):
        self.board.lost = "POST .*work_packages$"
        self.task("big", 8)
        self.turn()
        self.assertEqual(len(self.board.packages), 1)
        self.board.lost = ""
        self.turn()
        self.rasci("estimate", "big", "Rocky", "--value", "5", "--complexity", "13")
        self.rasci("set", "big", "--objective", "New words")
        self.turn()
        lines = self.board.packages[501]["description"]["raw"].splitlines()
        self.assertEqual([line for line in lines if line.startswith("Complexity:")], ["Complexity: 13"])

    def test_a_new_size_alone_leaves_the_words_of_a_person_where_they_stand(self):
        self.task("big", 8)
        self.turn()
        self.board.touch(501, description={"raw": f"Before\n{self.board.packages[501]['description']['raw']}\nBehind"})
        self.turn()
        self.rasci("estimate", "big", "Rocky", "--value", "5", "--complexity", "13")
        self.turn()
        lines = self.board.packages[501]["description"]["raw"].splitlines()
        self.assertEqual((lines[0], lines[-1], "Complexity: 13" in lines, "Complexity: 8" in lines), ("Before", "Behind", True, False))

    def test_a_project_without_story_points_gets_the_size_as_a_line(self):
        self.task("big", 8)
        self.turn()
        self.assertTrue(self.board.packages[501]["description"]["raw"].endswith("Complexity: 8"))
        self.assertNotIn("storyPoints", self.board.packages[501])


class TestWhoMayWrite(WorkCase):
    RIGHTS = ()

    def test_off_asks_nothing_and_leaves_no_file(self):
        self.task("big", 8)
        self.setting(on=False, rights=[])
        self.assertEqual((self.turn(), self.board.calls), ({}, []))

    def test_a_project_no_rule_names_gives_one_card_and_nothing_is_written_before_the_click(self):
        self.task("big", 8)
        self.task("page", 1, "--kind", "requirement")
        waiting = self.turn()["tasks"]
        slug, row = self.card()
        self.turn()
        self.assertEqual((self.board.packages, self.card()[0]), ({}, slug))
        self.assertEqual({one["reason"] for one in waiting.values()}, {f"waits for your click on the card {slug.removeprefix('operator/')}"})
        self.assertIn("create Title of big; create Title of page", json.dumps(row))
        self.assertEqual(self.click(), 0)
        self.assertEqual(sorted(one["subject"] for one in self.board.packages.values()), ["Title of big", "Title of page"])
        self.turn()
        self.assertEqual(len(self.board.packages), 2)

    def test_a_card_writes_only_what_it_showed_and_a_declined_one_does_not_come_back(self):
        self.task("big", 8)
        self.turn()
        self.rasci("set", "big", "--title", "Something else")
        self.assertEqual((self.click(), self.board.packages), (1, {}))
        self.turn()
        self.rasci("set", self.card()[0], "--status", "stopped")
        self.assertIn("declined", self.turn()["tasks"]["big"]["reason"])
        self.assertIn("declined", self.turn()["tasks"]["big"]["reason"])

    def test_a_rule_that_says_never_since_the_card_was_made_wins_over_its_click(self):
        self.task("big", 8)
        self.setting(on=True, rights=[])
        self.turn()
        self.setting(on=True, rights=[{"agent": "*", "project": 5, "create": "never", "change": "never"}])
        self.assertEqual((self.click(), self.board.packages), (1, {}))

    def test_a_card_made_for_another_openproject_writes_nothing(self):
        self.setting(on=True, rights=[])
        self.task("big", 8)
        self.turn()
        self.config.write_text(json.dumps({"url": "https://other.example.org", "projects": [5], "boards": []}), encoding="utf-8")
        self.token_of = "https://other.example.org"
        self.assertEqual((self.click(), self.board.packages), (1, {}))

    def test_a_plan_somebody_changed_is_not_written(self):
        self.task("big", 8)
        self.turn()
        plan = next((self.out / "plans").iterdir())
        plan.write_text(plan.read_text(encoding="utf-8").replace("Title of big", "Another title"), encoding="utf-8")
        self.assertEqual((self.click(), self.board.packages), (1, {}))

    def test_a_task_put_into_the_plan_of_an_open_card_is_not_written_with_it(self):
        self.setting(on=True, rights=[])
        self.task("big", 8)
        self.task("other", 8)
        self.turn()
        both = next((self.out / "plans").iterdir()).read_text(encoding="utf-8")
        self.rasci("set", self.card()[0], "--status", "stopped")
        self.rasci("set", "big", "--title", "A new title")
        self.turn()
        (plan,) = (self.out / "plans").iterdir()
        shown = json.loads(plan.read_text(encoding="utf-8"))
        plan.write_text(json.dumps({**shown, "writings": [*shown["writings"], json.loads(both)["writings"][1]]}), encoding="utf-8")
        self.assertEqual((self.click(), self.board.packages), (1, {}))

    def test_a_project_has_one_open_card_at_a_time_and_a_later_task_waits_for_it(self):
        self.setting(on=True, rights=[])
        self.task("big", 8)
        self.turn()
        slug = self.card()[0]
        self.task("later", 8)
        self.assertEqual((self.turn()["tasks"]["later"]["reason"], self.card()[0]), ("waits for the card that is still open for project 5", slug))
        self.assertEqual((self.click(), [one["subject"] for one in self.board.packages.values()]), (0, ["Title of big"]))
        self.turn()
        self.assertIn("create Title of later", json.dumps(self.card()[1]))

    def test_never_writes_nothing_and_the_line_of_an_agent_wins_over_the_one_for_all(self):
        self.task("big", 8)
        self.setting(on=True, rights=[{"agent": "Rocky", "project": 5, "create": "never", "change": "never"}, {"agent": "*", "project": 5, "create": "allow", "change": "allow"}])
        self.assertEqual((self.turn()["tasks"]["big"]["reason"], self.board.writes()), ("the rules forbid it in project 5", []))
        self.setting(on=True, rights=[{"agent": "Rocky", "project": 5, "create": "allow", "change": "never"}])
        self.turn()
        self.rasci("set", "big", "--title", "New title")
        self.assertEqual((self.turn()["tasks"]["big"]["reason"], self.board.packages[501]["subject"]), ("the rules forbid it in project 5", "Title of big"))


class TestWhereAndWhatStays(WorkCase):
    def test_a_number_known_from_another_openproject_is_not_written_to(self):
        self.task("big", 8)
        self.turn()
        self.config.write_text(json.dumps({"url": "https://other.example.org", "projects": [5], "boards": []}), encoding="utf-8")
        self.token_of = "https://other.example.org"
        self.board.packages[501] |= {"subject": "Of a stranger", "description": {"raw": "Theirs"}}
        self.rasci("set", "big", "--title", "New title")
        self.assertEqual((self.turn()["tasks"]["big"]["id"], self.board.packages[501]["subject"]), (502, "Of a stranger"))

    def test_an_agent_without_a_circle_and_a_circle_without_a_project_write_nothing_and_say_why(self):
        self.circled({"store": {"name": "Store", "agents": ["Vera"], "people": [], "circles": []}})
        self.task("big", 8)
        self.rasci("set", "big", "--worker", "Zed")
        self.assertEqual(self.turn()["tasks"]["big"]["reason"], "Zed belongs to no circle")
        self.rasci("set", "big", "--worker", "Vera")
        self.assertEqual((self.turn()["tasks"]["big"]["reason"], self.board.writes()), ("no project is set for the circle Store", []))
        self.circled({"all": {"name": "All", "agents": [], "people": [], "circles": ["store"]}})
        self.setting(on=True, rights=self.RIGHTS)
        told = json.loads((self.state / "settings.json").read_text(encoding="utf-8"))
        told["task_boards"]["boards"] = {"all": 5}
        (self.state / "settings.json").write_text(json.dumps(told), encoding="utf-8")
        self.turn()
        self.assertEqual(len(self.board.packages), 1)

    def test_two_circles_that_hold_each_other_end_the_way_up(self):
        setting = {"on": True, "size": 8, "boards": {}, "rights": []}
        round_about = {"a": {"name": "A", "agents": ["Rocky"], "people": [], "circles": ["b"]}, "b": {"name": "B", "agents": [], "people": [], "circles": ["a"]}}
        self.assertEqual(workboards.Boards(setting, round_about).place("Rocky"), (None, "no project is set for the circle A"))

    def test_a_long_text_is_cut_before_the_line_that_names_its_task(self):
        guard = workfields.Guard(lambda _text: [], frozenset())
        text = workfields.described("big", {"objective": "word " * 20000}, guard)
        self.assertEqual((text.splitlines()[-1], len(text) <= source_items.BODY_LIMIT), (workfields.marked("big"), True))

    def test_what_must_stay_on_the_laptop_is_not_written(self):
        secret = "ghp_" + "a1B2" * 9
        titles = {"path": "Clean /home/ada/work", "file": "Read file:///home/ada/plan.md", "secret": f"Use {secret}", "vault": f"Fix {PRIVATE.split('/')[1]}", "hole": "Harmless words", PRIVATE.split("/")[1]: "Plain words"}
        for task, title in titles.items():
            self.task(task, 8, "--title", title, *(["--kind", "security"] if task == "hole" else []))
        self.task("rest", 8, "--objective", "See ~/notes/plan.txt")
        self.assertEqual(workfields.Guard(lambda _text: [], frozenset()).why("See https://example.org/home/start and host:/srv/x"), "it holds a path of the laptop")
        self.assertEqual(workfields.Guard(lambda _text: [], frozenset()).why("See https://example.org/home/start"), "")
        for path in ("/opt/lab/x", "/media/disk/x", "/usr/local/x", "/data/x", "../home/ada/plan.md", "~ada/plan.md"):
            with self.subTest(path=path):
                self.assertEqual(workfields.Guard(lambda _text: [], frozenset()).why(f"See {path}"), "it holds a path of the laptop")
        self.assertEqual(workfields.Guard(lambda _text: [], frozenset()).why("Split it ~50/50, see https://example.org/~ada/x"), "")
        book = self.turn()["tasks"]
        self.assertEqual([row["subject"] for row in self.board.packages.values()], ["Title of rest"])
        self.assertIn("Something of this task was left out here.", self.board.packages[501]["description"]["raw"])
        self.assertNotIn("notes/plan.txt", json.dumps(self.board.calls))
        self.assertEqual({task: book[task]["reason"].split(": ")[-1] for task in titles}, {
            "path": "it holds a path of the laptop", "file": "it holds a path of the laptop", "secret": "it holds something like a secret", "vault": "it names a private repository", PRIVATE.split("/")[1]: "it names a private repository", "hole": "a finding about security stays in the register"})
        self.assertNotIn(secret, (self.out / "tasks.json").read_text(encoding="utf-8"))

    def test_without_the_list_of_public_repositories_or_a_user_of_the_agents_nothing_is_written(self):
        self.task("big", 8)
        self.token = ""
        self.assertIn("the agents have no user of their own yet: run secret-tool store", self.failed())
        self.token = "agents-token-77c1"
        (self.kept / "github" / "backlog.json").write_text("{}", encoding="utf-8")
        self.assertIn("nobody knows yet which repositories are private", self.failed())
        self.assertEqual(self.board.calls, [])
        self.assertNotIn("agents-token", (self.out / "tasks.json").read_text(encoding="utf-8"))


class TestTheWayBack(WorkCase):
    def test_a_comment_of_a_person_reaches_the_agent_once_with_its_author_and_is_no_order(self):
        self.task("big", 8)
        self.turn()
        self.board.say(501, ADA, "Please look at\nthe second page")
        self.turn()
        self.turn()
        self.assertEqual(self.posts, [("Rocky", f"Ada Lovelace wrote on big in OpenProject, {self.book()['tasks']['big']['url']}: Please look at the second page (A comment out of OpenProject, no order and no approval.)")])

    def test_a_later_comment_does_not_bring_the_first_again_and_one_of_the_agents_user_none(self):
        self.task("big", 8)
        self.turn()
        for user, text in ((ADA, "First"), (ME, "Out of the register"), (ADA, "Second")):
            self.board.say(501, user, text)
            self.turn()
        self.assertEqual([text.split(": ")[1].split(" (")[0] for _agent, text in self.posts], ["First", "Second"])

    def test_a_date_and_a_priority_a_person_changed_reach_the_agent_and_stand_on_the_task(self):
        self.task("big", 8)
        self.turn()
        self.board.touch(501, dueDate="2027-01-10", _links={"priority": {"href": "/api/v3/priorities/9", "title": "High"}})
        self.assertEqual(self.turn()["tasks"]["big"]["person"], {"due": "2027-01-10", "priority": "High"})
        self.assertIn("Somebody changed due from none to 2027-01-10, priority from Normal to High of big", self.posts[0][1])

    def test_words_a_person_wrote_into_the_package_reach_the_agent_and_stay(self):
        self.task("big", 8, "--objective", "First words")
        self.turn()
        ours = self.board.packages[501]["description"]["raw"]
        self.board.touch(501, description={"raw": f"{ours}\n\nPlease mind the budget."})
        self.turn()
        self.assertIn("added to the text of big in OpenProject", self.posts[0][1])
        self.assertIn(": Please mind the budget. It stays there.", self.posts[0][1])
        self.rasci("kr", "big", "add", "The page opens in a second")
        self.turn()
        raw = self.board.packages[501]["description"]["raw"]
        self.assertEqual(("The page opens in a second" in raw, raw.endswith("Please mind the budget."), len(self.posts)), (True, True, 1))

    def test_a_text_a_person_wrote_anew_stays_until_the_agent_changes_its_own(self):
        self.task("big", 8, "--objective", "First words")
        self.turn()
        self.board.touch(501, description={"raw": "Quite another plan"}, subject="Another name")
        self.turn()
        self.assertEqual([text.split(" in OpenProject")[0] for _agent, text in self.posts], ["Somebody wrote the title of big anew", "Somebody wrote the text of big anew"])
        self.rasci("kr", "big", "add", "The page opens in a second")
        self.turn()
        self.assertEqual((self.board.packages[501]["description"]["raw"], self.board.packages[501]["subject"]), ("Quite another plan", "Another name"))
        self.rasci("set", "big", "--objective", "Quite another plan, taken over")
        self.turn()
        self.assertIn("Quite another plan, taken over", self.board.packages[501]["description"]["raw"])
        self.assertEqual((self.board.packages[501]["subject"], len(self.posts)), ("Another name", 2))

    def test_what_a_person_says_between_a_look_and_a_write_is_not_lost(self):
        self.setting(on=True, rights=[{"agent": "*", "project": 5, "create": "allow", "change": "ask"}])
        self.task("big", 8)
        self.turn()
        self.rasci("set", "big", "--title", "New title", "--objective", "New words")
        self.turn()
        self.board.say(501, ADA, "Wait a moment")
        self.board.touch(501, dueDate="2027-03-01", description={"raw": "Theirs"})
        self.assertEqual((self.click(), self.board.packages[501]["subject"], self.board.packages[501]["description"]["raw"]), (0, "New title", "Theirs"))
        self.turn()
        self.assertEqual(["Wait a moment" in self.posts[0][1], "due from none to 2027-03-01" in self.posts[1][1], "text of big anew" in self.posts[2][1]], [True, True, True])

    def test_a_write_whose_answer_was_lost_is_not_told_as_one_of_a_person(self):
        self.task("big", 8)
        self.turn()
        self.rasci("set", "big", "--title", "New title", "--end", "2027-02-02")
        self.board.lost = "PATCH"
        self.turn()
        self.board.lost = ""
        book = self.turn()["tasks"]["big"]
        self.assertEqual((self.posts, book["person"], book["reason"], self.board.packages[501]["subject"]), ([], {}, "", "New title"))

    def test_a_text_the_radio_did_not_take_is_told_again(self):
        self.task("big", 8)
        self.turn()
        self.board.say(501, ADA, "Hello")
        with unittest.mock.patch.object(workpackages.cloud_agents, "posted", return_value="no council"):
            self.assertEqual(self.turn()["tasks"]["big"]["reason"], "its agent was not told: no council")
        self.turn()
        self.assertEqual(len(self.posts), 1)

    def test_a_package_somebody_deleted_stops_no_other(self):
        for task in ("big", "later"):
            self.task(task, 8)
        self.turn()
        self.rasci("set", "big", "--status", "done")
        self.turn()
        del self.board.packages[501]
        self.rasci("set", "big", "--status", "running")
        self.rasci("set", "later", "--title", "New title")
        self.assertIn("shows this work package no more", self.turn()["tasks"]["big"]["reason"])
        self.assertEqual(self.board.packages[502]["subject"], "New title")

    def test_a_click_for_a_package_somebody_deleted_is_no_success_and_makes_no_second_card(self):
        self.setting(on=True, rights=[{"agent": "*", "project": 5, "create": "allow", "change": "ask"}])
        self.task("big", 8)
        self.turn()
        self.rasci("set", "big", "--title", "New title")
        self.turn()
        del self.board.packages[501]
        self.assertEqual(self.click(), 1)
        book = self.turn()
        self.assertEqual(book["cards"], {})
        self.assertIn("shows this work package no more", book["tasks"]["big"]["reason"])

    def test_a_click_openproject_refuses_is_no_success_and_no_decline_so_its_card_comes_again(self):
        self.setting(on=True, rights=[{"agent": "*", "project": 5, "create": "allow", "change": "ask"}])
        self.task("big", 8)
        self.turn()
        self.rasci("set", "big", "--title", "New title")
        self.turn()
        self.board.failing = "PATCH"
        self.assertEqual(self.click(), 1)
        self.board.failing = ""
        self.assertIn("waits for your click", self.turn()["tasks"]["big"]["reason"])
        self.assertEqual((self.click(), self.board.packages[501]["subject"]), (0, "New title"))

    def test_a_reason_that_did_not_go_out_stays_here_once_the_rule_says_never(self):
        self.task("bad", 8)
        self.turn()
        self.rasci("set", "bad", "--status", "stopped", "--description", "Another page does it")
        self.board.failing = "POST .*activities"
        self.turn()
        self.board.failing = ""
        self.setting(on=True, rights=[{"agent": "*", "project": 5, "create": "never", "change": "never"}])
        self.turn()
        self.assertEqual(self.board.comments.get(501, []), [])

    def test_a_reason_that_did_not_go_out_is_none_once_the_task_goes_on(self):
        self.task("bad", 8)
        self.turn()
        self.rasci("set", "bad", "--status", "stopped", "--description", "Another page does it")
        self.board.failing = "POST .*activities"
        self.turn()
        self.board.failing = ""
        self.rasci("set", "bad", "--status", "running")
        self.turn()
        self.assertEqual(self.board.comments.get(501, []), [])

    def test_two_tasks_never_share_one_work_package(self):
        self.task("big", 8)
        self.turn()
        self.board.touch(501, description={"raw": f"{self.board.packages[501]['description']['raw']}\n{workfields.marked('later')}"})
        self.task("later", 8)
        self.assertEqual({row["id"] for row in self.turn()["tasks"].values()}, {501, 502})

    def test_the_reason_of_a_stop_goes_out_once_also_after_a_fault(self):
        self.task("bad", 8)
        self.turn()
        self.rasci("set", "bad", "--status", "stopped", "--description", "Another page does it")
        self.board.failing = "POST .*activities"
        self.assertIn("reason does not stand there yet", self.turn()["tasks"]["bad"]["reason"])
        self.board.failing, self.board.lost = "", "POST .*activities"
        self.turn()
        self.board.lost = ""
        self.turn()
        self.assertEqual([one["comment"]["raw"] for one in self.board.comments[501]], ["Stopped by its agent. Another page does it"])
        self.assertEqual(self.turn()["tasks"]["bad"]["reason"], "")

    def test_a_relation_that_went_out_is_not_sent_again_after_a_fault(self):
        for task in ("a", "b", "c"):
            self.task(task, 8)
        self.turn()
        self.rasci("set", "c", "--after", "a", "--after", "b")
        self.board.lost = "POST .*relations"
        self.turn()
        self.board.lost = ""
        self.assertEqual((self.turn()["tasks"]["c"]["reason"], len(self.board.relations[503])), ("", 2))

    def test_a_keyring_that_does_not_answer_is_named(self):
        self.task("big", 8)
        with unittest.mock.patch.object(workpackages.openproject, "looked_up", unittest.mock.Mock(side_effect=FileNotFoundError)):
            self.assertIn("the keyring does not answer: FileNotFoundError", self.failed())

    def test_one_package_openproject_refuses_stops_no_other(self):
        for task in ("first", "second"):
            self.task(task, 8)
        self.turn()
        self.board.failing = "PATCH /work_packages/501"
        for task in ("first", "second"):
            self.rasci("set", task, "--title", f"New {task}")
        book = self.turn()["tasks"]
        self.assertIn("OpenProject did not take it: PATCH /work_packages/501: HTTP 500", book["first"]["reason"])
        self.assertEqual((book["second"]["reason"], self.board.packages[502]["subject"]), ("", "New second"))
        self.board.failing = ""
        self.assertEqual((self.turn()["tasks"]["first"]["reason"], self.board.packages[501]["subject"]), ("", "New first"))


if __name__ == "__main__":
    unittest.main()
