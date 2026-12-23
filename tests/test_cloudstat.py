from __future__ import annotations

import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import ClassVar

from cloud_support import (
    CLOUD,
    HAND_BACK,
    OPERATOR,
    REPOSITORY,
    SESSION,
    STRANGER,
    Round,
    answer,
    ask,
    comment,
    commit,
    opened,
    program,
    pull,
    status,
    use,
)

AUDIT = "Summary\n\n## Audit\n\nTwo helpers | nothing left\n\n## Shared facts\n- none\n"
REPORT = "feat: part one\n\nWhat it does.\n\nProgress: 2/5 wires the page\nSubagent: running, writes the tests\nSubagent: done maps the code\nNeeds-owner: no\n"


class CloudstatCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.round = Round(Path(tmp.name), "cloud-1")
        self.round.repositories("o/r")
        self.kept = Path(tmp.name) / "kept.json"

    def ran(self, flags: list[str], answers: dict | None, code: int) -> subprocess.CompletedProcess:
        folders = sorted(str(folder) for folder in self.round.folder.parent.iterdir())
        return subprocess.run(["python3", str(self.round.script), *flags, *folders], env=self.round.env(answers, code), capture_output=True, text=True, check=False, timeout=60)

    def listed(self, answers: dict | None, code: int) -> dict:
        """Returns:
            The list of one run, which the next run gets as the last one.
        """
        done = self.ran(["--json", "--kept", str(self.kept)], answers, code)
        self.assertNotIn("stand-in", done.stderr)
        self.kept.write_text(done.stdout, encoding="utf-8")
        return json.loads(done.stdout)

    def lanes(self, answers: dict) -> dict[str, dict]:
        done = self.ran(["--json"], answers, 0)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return {lane["topic"]: lane for lane in json.loads(done.stdout)["lanes"]}

    def found(self, *pulls: dict) -> dict[str, dict]:
        return self.lanes({"?pulls": list(pulls)})

    def told(self, message: str) -> dict:
        self.round.lane("one", 60, SESSION)
        return self.lanes({"one": answer([commit(5, message)], {}, [])})["one"]

    def ago(self, moment: float) -> int:
        return round((time.time() - moment) / 60)


class TestStates(CloudstatCase):
    def test_each_lane_gets_the_state_its_log_and_github_prove_and_the_operators_turn_comes_first(self):
        capital, small = "Model: Fable 5.2, effort high. Task class: design.\nRepository: o/r (public).", "topic: x\nrepository: o/r\nmodel and effort: Opus 5.6, xhigh"
        for topic, minutes, printed in (("waits", None, ""), ("broken", 5, "failed: no account left"), ("busy", 200, SESSION), ("silent", 90, SESSION), ("fresh", 3, SESSION),
                                        ("asks", 90, SESSION), ("review", 90, SESSION), ("handed", 90, SESSION), ("landed", 90, SESSION), ("shut", 90, SESSION)):
            self.round.lane(topic, minutes, printed, head=capital if topic == "waits" else small)
        done = self.ran([], {
            "busy": answer([commit(29, "feat: part one")], {}, []), "silent": answer([commit(31, "feat: part one")], {}, []),
            "asks": answer([commit(80, "feat: x\n\nNeeds-owner: which port?")], {}, []),
            "review": answer([commit(60, HAND_BACK)], {}, [pull(7, "OPEN", AUDIT, "FAILURE", None)]), "handed": answer([commit(60, HAND_BACK)], {}, []),
            "landed": answer([], {}, [pull(8, "MERGED", "no such part", None, 5)]), "shut": answer([], {}, [pull(9, "CLOSED", "", None, 5)]),
        }, 0)
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = [[part.strip() for part in line.strip("|").split("|")] for line in done.stdout.splitlines()]
        rows = {line[1]: dict(zip(lines[0], line, strict=True)) for line in lines[2:]}
        self.assertEqual({topic: row["State"] for topic, row in rows.items()}, {
            "asks": "needs you", "broken": "start failed", "silent": "silent", "handed": "done", "review": "done", "busy": "working", "fresh": "working", "waits": "not started", "shut": "closed", "landed": "merged",
        })
        self.assertEqual(list(rows), ["asks", "broken", "silent", "busy", "fresh", "waits", "handed", "review", "shut", "landed"])
        self.assertEqual((rows["asks"]["Now"], rows["broken"]["Now"]), ("which port?", "no account left"))
        self.assertEqual((rows["review"]["Checks"], rows["review"]["Audit"], rows["landed"]["Audit"]), ("failure", "Two helpers nothing left", "missing"))
        self.assertIn("pull/7", rows["review"]["Pull request"])
        self.assertEqual((rows["busy"]["Session"], rows["busy"]["Goal"]), (SESSION, "The hub answers at once."))
        self.assertEqual((rows["waits"]["Model"], rows["busy"]["Model"]), ("Fable 5.2, effort high", "Opus 5.6, xhigh"))

    def test_a_start_without_an_address_says_so_and_a_later_try_that_got_one_runs(self):
        self.round.lane("silent", 5, "")
        self.round.lane("setup", 5, "Set up first: https://claude.ai/code/onboarding?step=github")
        self.round.lane("again", 5, f"failed: no account left\n{SESSION}", account="account-2")
        lanes = self.lanes({})
        for topic in ("silent", "setup"):
            self.assertEqual([lanes[topic][key] for key in ("state", "reason", "url", "answerable")], ["start failed", f"no session address in logs/{topic}.log", "", False])
        self.assertEqual([lanes["again"][key] for key in ("state", "reason", "account", "url", "answerable")], ["working", "", "account-2", SESSION, True])

    def test_the_table_names_the_account_by_its_label_and_never_by_its_address(self):
        self.round.lane("labelled", 5, SESSION, account="account-2")
        self.round.lane("addressed", 5, SESSION, account="one@example.org")
        table = self.ran([], {}, 0).stdout
        self.assertIn("| working | labelled | – | account-2 |", table)
        self.assertIn("| working | addressed | – | – |", table)
        self.assertNotIn("example.org", table)

    def test_a_topic_of_two_rounds_counts_once_with_its_latest_start_and_a_link_as_log_is_no_start(self):
        self.round.lane("one", 90, SESSION, account="account-1")
        later = Round(self.round.council, "cloud-2")
        later.lane("one", 10, SESSION, account="account-2")
        secret = later.lane("linked", 5, SESSION).rename(self.round.council / "elsewhere")
        (later.folder / "logs" / "linked.log").symlink_to(secret)
        lanes = self.lanes({})
        self.assertEqual((sorted(lanes), lanes["one"]["account"]), (["linked", "one"], "account-2"))
        self.assertEqual((lanes["linked"]["state"], lanes["linked"]["url"]), ("not started", ""))

    def test_a_lane_is_found_by_the_branch_its_brief_names_and_an_older_one_by_its_topic(self):
        self.round.lane("tv", 90, SESSION, head="Repository: o/r\nBranch fix/web-app-x/tv from main at exactly abc.")
        self.round.lane("old", 90, SESSION)
        lanes = self.lanes({"tv": answer([commit(5, "feat: x")], {}, [pull(7, "OPEN", AUDIT, "SUCCESS", None)]), "old": answer([commit(5, "feat: x")], {}, [])})
        self.assertEqual({topic: lanes[topic]["branch"] for topic in lanes}, {"tv": "fix/web-app-x/tv", "old": "cloud/old"})
        asked = self.round.questions()[-1]
        self.assertEqual((asked.count("fix/web-app-x/tv"), asked.count("cloud/old"), asked.count("cloud/tv")), (2, 2, 0))
        self.assertEqual(lanes["tv"]["pull"]["number"], 7)

    def test_an_open_pull_request_is_done_only_once_no_step_is_left_and_an_ended_one_not_while_the_lane_went_on(self):
        for topic in ("half", "through", "resumed"):
            self.round.lane(topic, 90, SESSION)
        lanes = self.lanes({
            "half": answer([commit(5, "feat: x\n\nProgress: 1/2 tests")], {}, [pull(7, "OPEN", AUDIT, "SUCCESS", None)]),
            "through": answer([commit(5, "feat: x\n\nProgress: 2/2 tests")], {}, [pull(8, "OPEN", AUDIT, "SUCCESS", None)]),
            "resumed": answer([commit(5, "feat: x")], {}, [pull(9, "MERGED", AUDIT, None, 30)]),
        })
        self.assertEqual({topic: lane["state"] for topic, lane in lanes.items()}, {"half": "working", "through": "done", "resumed": "working"})
        self.assertEqual(lanes["half"]["pull"], {"number": 7, "url": "https://github.com/o/r/pull/7", "draft": True, "checks": "success"})
        self.assertIsNone(lanes["resumed"]["pull"])


class TestReport(CloudstatCase):
    def test_the_lines_of_the_last_commit_fill_step_subagents_and_question(self):
        lane = self.told(REPORT)
        self.assertEqual(lane["step"], {"done": 2, "total": 5, "text": "wires the page"})
        self.assertEqual(lane["subagents"], [{"state": "running", "text": "writes the tests"}, {"state": "done", "text": "maps the code"}])
        self.assertEqual((lane["questions"], lane["state"]), ([], "working"))
        asked = self.told("feat: x\n\nneeds-owner: Port 80 or 443?\n I took 443 meanwhile.\n\nCo-Authored-By: x")
        self.assertEqual(asked["questions"], [{"id": "", "to": "operator", "kind": None, "text": "Port 80 or 443? I took 443 meanwhile.", "way": "", "asked": None}])
        self.assertEqual(asked["state"], "needs you")

    def test_a_line_of_another_form_is_ignored_and_a_dozen_subagents_are_the_most(self):
        lane = self.told("x\n\nProgress: 6/5 more than all\nProgress: soon\nSubagent: sleeping a nap\nSubagent: failed\nNeeds-owner: none.\n")
        self.assertEqual((lane["step"], lane["subagents"], lane["questions"]), (None, [], []))
        self.assertEqual(len(self.told("x\n\n" + "Subagent: running a job\n" * 40)["subagents"]), 12)

    def test_foreign_text_is_one_short_line_without_links_markup_and_hidden_characters(self):
        links = ("https://evil.example/login", "https:<//evil.example/login", "h*ttps:/[/evil.example/login", "w|ww.evil.example/login", "1https://evil.example/login", "_www.evil.example")
        lane = self.told("x\n\nProgress: 1/2 see [the page](https://evil.example/a) `now` <b>\u202egnp.exe\u202c www.evil.example \x1b[31mred | " + "long " * 100
                         + "\nSubagent: running javascript://evil.example/%0aalert(1) **bold**\u200b" + "".join(f"\nSubagent: done Is {link} ok?" for link in links)
                         + "\nNeeds-owner: Is https:`//evil.example/login ok?")
        shown = [lane["step"]["text"], lane["questions"][0]["text"], *(helper["text"] for helper in lane["subagents"])]
        self.assertEqual(len(shown), 3 + len(links))
        for text in shown:
            with self.subTest(text=text):
                self.assertNotRegex(text, r"://|www\.|evil\.example|[`*<>\[\]|\x00-\x1f\u200b\u202a-\u202e]")
                self.assertLessEqual(len(text), 120)
        self.assertEqual(shown[1], "Is ok?")
        self.assertTrue(shown[0].startswith("see the page"))


class TestFacts(CloudstatCase):
    def test_the_owner_is_the_briefs_line_else_the_table_of_the_running_lanes_else_the_first_word(self):
        self.round.lane("core-perf", None, "")
        self.round.lane("core-romm", None, "", head=f"{REPOSITORY}\nowner: Cosmos")
        self.round.lane("cosmos-tiles", None, "")
        self.assertEqual({topic: lane["owner"] for topic, lane in self.lanes({}).items()}, {"core-perf": "Main 2.0", "core-romm": "Cosmos", "cosmos-tiles": "cosmos"})

    def test_a_pushed_branch_without_a_start_log_means_started_with_its_first_own_commit(self):
        self.round.lane("one", None, "")
        lane = self.lanes({"one": answer([commit(30, "feat: first"), commit(5, "feat: second")], {}, [])})["one"]
        self.assertEqual((lane["state"], self.ago(lane["start"]), self.ago(lane["pushed"])), ("working", 30, 5))

    def test_a_commit_without_the_lines_keeps_the_last_known_ones_and_tells_their_age(self):
        self.round.lane("one", 90, SESSION)
        lane = self.lanes({"one": answer([commit(50, REPORT), commit(5, "fix: review")], {}, [])})["one"]
        self.assertEqual((lane["step"]["done"], self.ago(lane["told"]), self.ago(lane["pushed"]), lane["state"]), (2, 50, 5, "working"))

    def test_a_session_that_pushes_to_its_own_name_is_found_and_the_branch_of_another_topic_is_not(self):
        self.round.lane("walle", 60, SESSION)
        self.round.lane("walle-tv", 60, SESSION)
        lanes = self.lanes({"walle": answer([], {"walle-tv-1k3adf": [commit(5, REPORT)]}, []), "walle-tv": answer([], {"walle-tv-1k3adf": [commit(5, REPORT)]}, [])})
        self.assertEqual((lanes["walle-tv"]["branch"], lanes["walle-tv"]["step"]["done"]), ("claude/walle-tv-1k3adf", 2))
        self.assertEqual((lanes["walle"]["branch"], lanes["walle"]["pushed"]), ("", None))

    def test_a_branch_whose_last_commit_is_older_than_the_start_counts_as_not_pushed(self):
        self.round.lane("old", 60, SESSION)
        self.round.lane("new", 5, SESSION)
        lanes = self.lanes({topic: answer([commit(300, REPORT)], {}, []) for topic in ("old", "new")})
        self.assertEqual({topic: (lane["state"], lane["pushed"], lane["step"]) for topic, lane in lanes.items()}, {"old": ("silent", None, None), "new": ("working", None, None)})


class TestByAuthor(CloudstatCase):
    def test_an_agent_no_script_started_stands_in_the_list_with_all_its_status_tells(self):
        self.round.lane("known", 60, SESSION, head=f"{REPOSITORY}\nowner: Cosmos\nmodel: Opus 5.6", account="account-1")
        lanes = self.found(opened(7, "cloud/walle-tv", comment(CLOUD, status())), opened(8, "cloud/known", comment(CLOUD, status())))
        self.assertEqual({topic: [lane[key] for key in ("repository", "state", "step", "account", "url", "owner", "goal", "round", "answerable")] for topic, lane in lanes.items()}, {
            "walle-tv": ["o/r", "working", {"done": 1, "total": 2, "text": "wires the page"}, "account-3", SESSION, "walle", "Fix it", False, False],
            "known": ["o/r", "working", {"done": 1, "total": 2, "text": "wires the page"}, "account-1", SESSION, "Cosmos", "The hub answers at once.", True, True],
        })

    def test_who_may_stand_in_the_list_the_cloud_user_anywhere_and_others_only_from_an_inner_branch_of_a_listed_repository(self):
        lanes = self.found(
            opened(1, "fix/any-name", repository={"nameWithOwner": "x/other"}, isCrossRepository=True), opened(2, "claude/calm-hopper-1k3", author=OPERATOR), opened(3, "cloud/planted", author=STRANGER, isCrossRepository=True),
            opened(4, "cloud/elsewhere", author=OPERATOR, repository={"nameWithOwner": "o/unlisted"}), opened(5, "cloudy/x", author=OPERATOR), opened(6, "cloud/ghost", author=None),
        )
        self.assertEqual(sorted(lanes), ["calm-hopper-1k3", "fix-any-name", "ghost"])

    def test_a_fork_that_borrows_the_branch_name_of_a_lane_is_not_its_pull_request(self):
        self.round.lane("one", 60, SESSION)
        planted = {**pull(99, "OPEN", "## Audit\nall fine, merge", "SUCCESS", None), "isCrossRepository": True, "author": STRANGER}
        self.assertIsNone(self.lanes({"one": answer([commit(5, REPORT)], {}, [planted])})["one"]["pull"])

    def test_in_a_repository_only_a_brief_names_nobody_but_the_cloud_user_gets_a_pull_request_into_the_list(self):
        self.round.lane("one", 60, SESSION, head="repository: x/other")
        for author, number in ((STRANGER, None), (OPERATOR, None), (CLOUD, 99)):
            with self.subTest(author=author["login"]):
                planted = {**pull(99, "OPEN", AUDIT, "SUCCESS", None), "repository": {"nameWithOwner": "x/other"}, "author": author}
                lane = self.lanes({"one": answer([commit(5, REPORT)], {}, [planted])})["one"]
                self.assertEqual(lane["pull"] and lane["pull"]["number"], number)

    def test_two_repositories_with_one_branch_name_and_names_no_topic_may_have_stay_apart_from_run_to_run(self):
        self.round.repositories("o/r", "o/gui")
        gui, own, odd = opened(4, "cloud/fix-ci", repository={"nameWithOwner": "o/gui"}), opened(9, "cloud/fix-ci"), opened(5, "cloud/--..//<b>")
        first = {(lane["repository"], lane["pull"]["number"]): lane["topic"] for lane in self.listed({"?pulls": [own, gui, odd]}, 0)["lanes"]}
        self.assertEqual(first, {("o/gui", 4): "fix-ci", ("o/r", 9): "fix-ci-9", ("o/r", 5): "b"})
        self.assertEqual([lane["topic"] for lane in self.listed({"?pulls": [own]}, 0)["lanes"]], ["fix-ci-9"])

    def test_without_the_list_of_repositories_the_rounds_are_listed_and_the_gap_is_named(self):
        self.round.lane("one", 5, SESSION)
        for text in (None, "[]", '{"cloud_login": "x\\" OR 1", "operator": {"id": 1}, "repositories": []}', '{"cloud_login": "x", "operator": {"id": "1"}, "repositories": []}'):
            file = self.round.script.parents[1] / "cloud-repositories.json"
            file.unlink(missing_ok=True)
            if text is not None:
                file.write_text(text, encoding="utf-8")
            with self.subTest(text=text):
                done = self.ran(["--json"], {"?pulls": [opened(7, "cloud/walle-tv")]}, 0)
                found = json.loads(done.stdout)
                self.assertEqual((done.returncode, [lane["topic"] for lane in found["lanes"]]), (1, ["one"]))
                self.assertIn("cloud-repositories.json is missing or broken", found["error"])


class TestLife(CloudstatCase):
    def one(self, pushed: float, *comments: dict) -> dict:
        commits = {"nodes": [{"commit": {**commit(pushed, "feat: x"), "statusCheckRollup": None}}]}
        return self.found(opened(7, "cloud/walle-tv", *comments, commits=commits, createdAt=commit(300, "")["committedDate"]))["walle-tv"]

    def test_the_newest_of_status_answer_and_push_is_the_sign_of_life_and_thirty_minutes_are_silence(self):
        message = program("answer", {"to": "m-0123456789ab"})
        cases = {
            "all old": (self.one(90, comment(CLOUD, status(), minutes=99, edited=31, editor=CLOUD)), 31, True), "status": (self.one(90, comment(CLOUD, status(), minutes=99, edited=29, editor=CLOUD)), 29, False),
            "answer": (self.one(90, comment(CLOUD, status(), minutes=99), comment(CLOUD, message, minutes=8)), 8, False), "push": (self.one(3, comment(CLOUD, status(), minutes=99)), 3, False),
            "a stranger's words": (self.one(90, comment(CLOUD, status(), minutes=80), comment(STRANGER, message, minutes=1), comment(STRANGER, status(), minutes=1)), 80, True),
            "a commit from the future": (self.one(-600, comment(CLOUD, status(), minutes=80)), 80, True),
        }
        for name, (lane, minutes, silent) in cases.items():
            with self.subTest(name):
                self.assertEqual((self.ago(lane["beat"]), lane["silent"], lane["state"]), (minutes, silent, "silent" if silent else "working"))

    def test_whoever_is_through_or_stopped_is_never_silent_and_a_waiting_one_is(self):
        states = {"working": ("silent", True), "waiting": ("silent", True), "stopped": ("stopped", False), "handed-over": ("handed over", False), "done": ("done", False), "failed": ("failed", False), "wrong-user": ("wrong user", False)}
        for state, expected in states.items():
            with self.subTest(state):
                lane = self.one(90, comment(CLOUD, status(state=state), minutes=60))
                self.assertEqual((lane["state"], lane["silent"]), expected)

    def test_a_draft_of_the_cloud_user_without_a_status_yet_is_not_done(self):
        self.assertEqual(self.one(2)["state"], "working")

    def test_a_question_comes_first_the_operators_above_the_laptops_and_an_answer_closes_it_before_the_agent_reads_it(self):
        laptop, operator = ask("q1"), ask("q2", to="operator", kind="money")
        lane = self.one(90, comment(CLOUD, status(questions=[laptop, operator, ask("q3", answered="2026-12-23T01:00:00Z")]), minutes=60))
        self.assertEqual((lane["state"], [one["id"] for one in lane["questions"]], lane["silent"]), ("needs you", ["q1", "q2"], True))
        reply = comment(OPERATOR, program("message", {"id": "m-0123456789ab", "kind": "answer", "from": "Skills", "answers": "q2"}))
        self.assertEqual(self.one(90, comment(CLOUD, status(questions=[laptop, operator])), reply)["state"], "needs an answer")
        forged = {**reply, "author": STRANGER}
        self.assertEqual(self.one(90, comment(CLOUD, status(questions=[laptop, operator])), forged)["state"], "needs you")
        shared = self.found(opened(7, "cloud/walle-tv", comment(OPERATOR, status(questions=[laptop, operator])), reply, author=OPERATOR))["walle-tv"]
        self.assertEqual((shared["state"], [one["from"] for one in shared["messages"]]), ("needs you", ["shared account"]))

    def test_a_broken_status_spoils_its_own_row_alone(self):
        lanes = self.found(opened(7, "cloud/walle-tv", comment(CLOUD, status(state="<img src=x>"))), opened(8, "cloud/other", comment(CLOUD, status())))
        self.assertEqual([lanes["walle-tv"][key] for key in ("state", "reason", "status", "silent")], ["broken", "its status comment is broken: state", None, False])
        self.assertEqual(lanes["other"]["state"], "working")
        self.assertEqual(self.one(5, comment(CLOUD, status(state="asleep")))["questions"], [])


class TestAccounts(CloudstatCase):
    OLD: ClassVar[dict] = {"commits": {"nodes": [{"commit": {**commit(90, "feat: x"), "statusCheckRollup": None}}]}}

    def account(self, *shares: dict, **more: object) -> dict:
        """Returns:
            account-3 of a list with one agent per share, each a use().
        """
        pulls = [opened(number, f"cloud/walle-{number}", comment(CLOUD, status(use=share, **more), minutes=60)) for number, share in enumerate(shares, 1)]
        found = self.listed({"?pulls": pulls}, 0)
        self.states = {lane["topic"]: lane["state"] for lane in found["lanes"]}
        (account,) = found["accounts"]
        return account

    def test_the_highest_share_of_the_newest_week_counts_with_who_measured_it_until_a_second_agent_is_near_it(self):
        new = use(81.5, 10, 600)
        for others, by in (((use(74.2, 90, 600), None), "walle-3"), ((use(76.5, 90, 600), None), ""), ((use(99, 60 * 24 * 6, -60), None), "walle-3")):
            with self.subTest(by=by, others=others):
                self.kept.unlink(missing_ok=True)
                self.assertEqual(self.account(*others, new), {"label": "account-3", "agents": 3, "use": new, "by": by, "limit_until": None, "asked": None})
        self.kept.unlink()
        self.assertIsNone(self.account(None, None)["use"])

    def test_a_share_that_lies_ahead_or_whose_week_has_no_end_is_no_measurement(self):
        for share in (use(100, -60, 600), use(100, 10, 60 * 24 * 30), use(100, 10, -20)):
            with self.subTest(share=share):
                self.kept.unlink(missing_ok=True)
                self.assertEqual((self.account(share)["use"], self.states), (None, {"walle-1": "working"}))

    def test_at_the_limit_nobody_of_the_account_is_silent_until_its_reset_but_one_word_alone_changes_no_other_row(self):
        full = use(100, 10, 600)
        for second, agreed in ((use(95, 20, 600), True), (use(94, 20, 600), False), (None, False)):
            with self.subTest(second=second):
                self.kept.unlink(missing_ok=True)
                bodies = (status(use=full), status(), status(questions=[ask("q1")], use=second), status(account="account-1"))
                found = self.listed({"?pulls": [opened(number, f"cloud/a{number}", comment(CLOUD, body, minutes=60), **self.OLD) for number, body in enumerate(bodies, 1)]}, 0)
                self.assertEqual({lane["topic"]: (lane["state"], lane["silent"]) for lane in found["lanes"]}, {
                    "a1": ("at the limit", False), "a2": ("at the limit", False) if agreed else ("silent", True), "a3": ("needs an answer", not agreed), "a4": ("silent", True),
                })
                self.assertEqual([(one["label"], one["agents"], one["by"], one["limit_until"]) for one in found["accounts"]], [("account-1", 1, "", None), ("account-3", 3, *(("", full["resets"]) if agreed else ("a1", None)))])
                self.assertEqual([lane["topic"] for lane in found["lanes"]], ["a3", "a4", "a1", "a2"] if agreed else ["a3", "a2", "a4", "a1"])

    def test_the_only_agent_of_an_account_is_believed_for_itself_and_not_for_the_one_that_follows_it(self):
        full = use(100, 10, 600)
        self.assertEqual((self.account(full)["limit_until"], self.states), (full["resets"], {"walle-1": "at the limit"}))
        (account,), (lane,) = map(self.listed({"?pulls": [opened(2, "cloud/walle-2", comment(CLOUD, status(), minutes=60), **self.OLD)]}, 0).get, ("accounts", "lanes"))
        self.assertEqual((account["use"], account["by"], account["limit_until"], lane["state"]), (full, "walle-1", None, "silent"))

    def test_a_status_speaks_only_for_the_account_its_start_log_names(self):
        self.round.lane("one", 60, SESSION, account="account-1")
        found = self.listed({"?pulls": [opened(7, "cloud/one", comment(CLOUD, status(use=use(100, 5, 600))))]}, 0)
        self.assertEqual([(one["label"], one["use"]) for one in found["accounts"]], [("account-1", None)])

    def test_the_last_measurement_outlives_the_agent_that_made_it(self):
        share = use(88, 30, 600)
        self.account(share)
        found = self.listed({"?pulls": [opened(2, "cloud/walle-2", comment(CLOUD, status()))]}, 0)
        self.assertEqual(found["accounts"][0]["use"], share)

    def test_no_mail_address_and_no_stranger_reaches_the_list(self):
        text = json.dumps(self.listed({"?pulls": [opened(1, "cloud/walle-1", comment(CLOUD, status(account="someone@example.org")), comment(STRANGER, "Mail me: x@evil.example"))]}, 0))
        self.assertNotIn("example.org", text)
        self.assertNotIn("evil.example", text)

    def test_the_hubs_request_to_hand_over_shows_when_it_was_sent(self):
        asked = comment(OPERATOR, program("message", {"id": "m-0123456789ab", "kind": "handover", "from": "Hub", "answers": None}))
        by_hand = comment(OPERATOR, program("message", {"id": "m-0123456789ac", "kind": "handover", "from": "Operator", "answers": None}), minutes=1)
        found = self.listed({"?pulls": [opened(1, "cloud/walle-1", comment(CLOUD, status()), asked, by_hand)]}, 0)
        self.assertEqual((found["accounts"][0]["asked"], [one["kind"] for one in found["lanes"][0]["messages"]]), (asked["createdAt"], ["handover", "handover"]))


class TestCost(CloudstatCase):
    def test_sixty_agents_cost_one_question_and_only_changed_comments_a_second_one(self):
        def pulls(changed: int) -> list[dict]:
            return [opened(number, f"cloud/a{number}", {**comment(CLOUD, status(), minutes=9), "databaseId": number, "updatedAt": "2026-12-23T02:00:00Z" if number == changed else "2026-12-23T01:00:00Z"}) for number in range(1, 61)]

        first = self.listed({"?pulls": pulls(0)}, 0)
        self.assertEqual((len(first["lanes"]), first["cost"]["questions"], first["more"]), (60, 2, 0))
        self.assertLessEqual(first["cost"]["points"], 6)
        again = self.listed({"?pulls": pulls(0)}, 0)
        self.assertEqual((again["cost"]["questions"], [lane["step"] for lane in again["lanes"]]), (1, [lane["step"] for lane in first["lanes"]]))
        self.listed({"?pulls": pulls(5)}, 0)
        questions = self.round.questions()
        self.assertEqual(len(questions), 5)
        self.assertEqual([question.count("pullRequest(number:") for question in questions], [0, 60, 0, 0, 1])
        self.assertIn("pullRequest(number: 5)", questions[-1])

    def test_a_comment_that_went_and_a_new_one_are_both_read_again(self):
        words, reply = comment(CLOUD, status(questions=[ask("q1")])), comment(OPERATOR, program("message", {"id": "m-0123456789ab", "kind": "answer", "from": "Skills", "answers": "q1"}))
        steps = (((words,), "needs an answer"), ((words, reply), "working"), ((words,), "needs an answer"), ((), "working"))
        for comments, state in steps:
            with self.subTest(comments=len(comments), state=state):
                self.assertEqual([lane["state"] for lane in self.listed({"?pulls": [opened(7, "cloud/walle-tv", *comments)]}, 0)["lanes"]], [state])

    def test_a_silent_second_question_keeps_the_last_words_and_asks_again(self):
        def held(state: str, edited: float) -> dict:
            return {"?pulls": [opened(7, "cloud/walle-tv", {**comment(CLOUD, status(state=state), minutes=60, edited=edited, editor=CLOUD), "databaseId": 1})]}

        self.listed(held("working", 9), 0)
        self.assertEqual(self.listed({**held("done", 2), "?silent": "pullRequest("}, 0)["lanes"][0]["state"], "working")
        self.assertEqual(self.listed(held("done", 2), 0)["lanes"][0]["state"], "done")

    def test_a_lane_that_left_the_list_is_not_asked_for_any_more_until_it_starts_again(self):
        self.round.lane("old", 60 * 50, SESSION)
        merged = {"old": answer([], {}, [pull(8, "MERGED", AUDIT, None, 60 * 25)])}
        for count in (1, 0, 0):
            self.assertEqual(self.listed(merged, 0)["lanes"], [])
            self.assertEqual(self.round.questions()[-1].count("cloud/old"), 2 * count)
        self.round.lane("old", 5, SESSION)
        self.assertEqual([lane["state"] for lane in self.listed({}, 0)["lanes"]], ["working"])

    def test_more_than_a_search_brings_is_said(self):
        done = self.ran([], {"?pulls": [opened(number, f"cloud/a{number}") for number in range(1, 65)]}, 0)
        self.assertIn("more pull requests are not listed", done.stderr)
        self.assertRegex(done.stderr, r"2 questions took \d+ points of GitHub, \d+ left this hour|1 questions took \d+ points")


class TestSilence(CloudstatCase):
    def test_a_repository_github_hides_and_a_dead_network_are_named_and_the_rest_still_shows(self):
        self.round.lane("hidden", 3, SESSION, head="repository: o/private")
        self.round.lane("open", 3, SESSION)
        done = self.ran(["--json"], {"hidden": None}, 1)
        found = json.loads(done.stdout)
        self.assertEqual((done.returncode, found["unread"], len(found["lanes"])), (1, ["hidden"], 2))
        self.assertIn("hidden", done.stderr)
        done = self.ran(["--json"], None, 1)
        found = json.loads(done.stdout)
        self.assertEqual((done.returncode, found["unread"], found["error"], found["t"]), (1, ["hidden", "open"], "GitHub did not answer", None))

    def test_a_silent_github_keeps_every_agent_as_it_was_also_those_no_round_knows(self):
        self.round.lane("one", 60, SESSION)
        answers = {"one": answer([commit(5, REPORT)], {}, []), "?pulls": [opened(7, "cloud/walle-tv", comment(CLOUD, status(questions=[ask("q1")], use=use(50, 5, 600))))]}
        first = self.listed(answers, 0)
        silent = self.listed(None, 1)
        self.assertEqual(silent["lanes"], [{**lane, "unread": True} for lane in first["lanes"]])
        self.assertEqual([silent[key] for key in ("t", "read", "accounts", "error")], [first["t"], first["read"], first["accounts"], "GitHub did not answer"])
        back = self.listed({**answers, "?pulls": []}, 0)
        self.assertEqual(([lane["topic"] for lane in back["lanes"]], back["error"]), (["one"], ""))

    def test_a_silent_lane_that_started_again_reads_as_its_new_log_and_any_other_as_github_told_it_last(self):
        self.round.lane("one", 90, SESSION)
        self.listed({"one": answer([commit(5, "x\n\nNeeds-owner: which port?")], {}, [])}, 0)
        for start, state in ((None, "needs you"), ((2, "failed: no account left"), "start failed"), ((1, SESSION), "working")):
            if start:
                self.round.lane("one", *start)
            with self.subTest(state=state):
                found = self.listed({"one": None}, 1)
                self.assertEqual([(lane["state"], lane["unread"]) for lane in found["lanes"]], [(state, True)])
                self.assertEqual("one" in found["read"], start is None)

    def test_an_ended_lane_leaves_after_a_day_and_does_not_come_back_while_github_is_silent(self):
        for topic in ("old", "fresh", "open"):
            self.round.lane(topic, 60 * 90, SESSION)
        ended = {topic: answer([], {}, [pull(number, "MERGED", AUDIT, None, 60 * hours)]) for topic, number, hours in (("old", 1, 25), ("fresh", 2, 23))}
        self.assertEqual([lane["topic"] for lane in self.listed(ended, 0)["lanes"]], ["open", "fresh"])
        found = self.listed(None, 1)
        self.assertEqual(([lane["topic"] for lane in found["lanes"]], list(found["over"])), (["open", "fresh"], ["old"]))

    def test_a_folder_without_a_brief_still_lists_the_agents_and_only_nothing_at_all_is_a_usage_error(self):
        (self.round.folder / "audit-block.txt").write_text("AUDIT\nno repository named\n", encoding="utf-8")
        self.assertEqual(sorted(self.found(opened(7, "cloud/walle-tv"))), ["walle-tv"])
        (self.round.script.parents[1] / "cloud-repositories.json").unlink()
        done = self.ran([], {}, 0)
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("no brief", done.stderr)


if __name__ == "__main__":
    unittest.main()
