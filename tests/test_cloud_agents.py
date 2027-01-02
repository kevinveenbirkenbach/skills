from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import ClassVar

from cloud_support import (
    CLOUD,
    OPERATOR,
    SESSION,
    SKILLS,
    Round,
    answer,
    ask,
    asks,
    comment,
    commit,
    listed,
    opened,
    program,
    pull,
    stamp,
    status,
    use,
)
from github_support import SAMPLER
from hub_support import HUB
from kvb_orchestrator import cloudagents

sys.path.insert(0, str(HUB / "client"))
import cloud_agents

NOW = 1_800_000_000.0
DAY = 86400
REPORT = "feat: x\n\nProgress: 2/5 wires the page\nSubagent: running writes the tests\nNeeds-owner: which port?"


class TimerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "kept" / "github"
        self.council = self.root / "council"
        self.round = Round(self.council, "cloud-1")
        self.round.repositories("o/r")

    def timer(self, answers: dict | None, code: int, script: Path | None = None) -> dict:
        """Returns:
            What the GitHub timer's program left in cloud-agents.json.
        """
        argv = [sys.executable, str(SAMPLER), "--out", str(self.out), "--sources", str(self.root / "none.json"), "--council", str(self.council), "--cloudstat", str(script or self.round.script)]
        done = subprocess.run(argv, env=self.round.env(answers, code), capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads((self.out / cloud_agents.OUTPUT).read_text(encoding="utf-8"))


class TestTimer(TimerCase):
    def test_the_timer_lists_rounds_and_agents_without_one_and_the_hub_serves_each_field_as_written(self):
        self.round.lane("one", 60, SESSION, head="repository: o/r\nmodel: Opus 5.6\nowner: Cosmos", account="account-2")
        Round(self.council, "cloud-2").lane("two", 5, "failed: no account left")
        sent = comment(OPERATOR, program("message", {"id": "m-0123456789ab", "kind": "handover", "from": "Hub", "answers": None}))
        told = comment(CLOUD, status(use=use(74.2, 5, 600), questions=[ask("q1")], read=["m-0123456789ab"]))
        written = self.timer({"one": answer([commit(30, "feat: a"), commit(5, REPORT)], {}, [pull(7, "OPEN", "## Audit\nnothing left", "SUCCESS", None)]), "?pulls": [opened(9, "cloud/walle-tv", told, sent)]}, 0)
        self.assertEqual((written["error"], abs(written["t"] - written["checked"]) < 60), ("", True))
        self.assertEqual({lane["topic"]: lane["state"] for lane in written["lanes"]}, {"one": "needs you", "walle-tv": "needs an answer", "two": "start failed"})
        served = cloudagents.served(self.out)
        self.assertEqual({key: served[key] for key in ("t", "checked", "error", "accounts", "more")}, {key: written[key] for key in ("t", "checked", "error", "accounts", "more")})
        for lane, shown in zip(written["lanes"], served["lanes"], strict=True):
            with self.subTest(lane["topic"]):
                same = (lane.keys() & shown.keys()) - {"status", "questions", "messages", "package"}
                self.assertEqual({key: shown[key] for key in same}, {key: lane[key] for key in same})
        shown = {lane["topic"]: lane for lane in served["lanes"]}["walle-tv"]
        self.assertEqual((shown["status"], shown["package"], shown["questions"]), ({"state": "working"}, {"state": "asked", "reason": ""}, [{"id": "q1", "to": "laptop", "kind": "", "text": "Port 80 or 443?", "way": "I took 443."}]))
        self.assertEqual(shown["messages"], [{"id": "m-0123456789ab", "kind": "handover", "from": "Hub", "at": sent["createdAt"], "read": True, "answered": False}])

    def test_a_silent_github_keeps_the_last_list_and_its_age_and_a_single_silent_repository_only_its_lane(self):
        for topic in ("one", "two"):
            self.round.lane(topic, 60, SESSION)
        answers = {topic: answer([commit(5, REPORT)], {}, []) for topic in ("one", "two")}
        first = self.timer(answers, 0)
        silent = self.timer(None, 1)
        self.assertEqual((silent["t"], silent["error"]), (first["t"], "GitHub did not answer"))
        self.assertGreater(silent["checked"], first["checked"])
        self.assertEqual(silent["lanes"], [{**lane, "unread": True} for lane in first["lanes"]])
        self.assertEqual(silent["read"], {"one": first["t"], "two": first["t"]})
        partly = self.timer({**answers, "one": None}, 1)
        self.assertEqual((partly["t"] > first["t"], partly["error"]), (True, ""))
        self.assertEqual({lane["topic"]: (lane["unread"], lane["questions"][0]["text"]) for lane in partly["lanes"]}, {"one": (True, "which port?"), "two": (False, "which port?")})
        self.assertEqual(partly["read"], {"one": first["t"], "two": partly["t"]})

    def test_a_script_that_prints_no_list_keeps_the_last_one_and_names_the_error(self):
        self.round.lane("one", 60, SESSION)
        first = self.timer({}, 0)
        broken = self.timer({}, 0, self.root / "gone.py")
        self.assertEqual((broken["t"], broken["lanes"]), (first["t"], first["lanes"]))
        self.assertIn("gone.py printed no list", broken["error"])

    def test_without_a_round_and_a_pull_request_the_list_is_empty_and_no_error(self):
        self.round.folder.rename(self.root / "removed")
        written = self.timer({}, 0)
        self.assertEqual((written["lanes"], written["error"]), ([], ""))


class TestPosts(TimerCase):
    def setUp(self):
        super().setUp()
        self.council.chmod(0o700)
        self.people("Walle Support", "Walle Support 2")

    def people(self, *names: str) -> None:
        folder = self.council / ".claude" / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            (folder / f"{name}.json").write_text(json.dumps({"name": name, "sessionId": name}), encoding="utf-8")

    def radio(self) -> None:
        for skill in ("kvb-org-radio", "kvb-org-organize"):
            shutil.copytree(SKILLS / skill / "scripts", self.round.skills / skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))

    def posts(self) -> list[dict]:
        file = self.council / "news.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def asked(self, topic: str, *questions: dict) -> dict:
        return {"?pulls": [opened(7, f"cloud/{topic}", comment(CLOUD, status(questions=list(questions))))]}

    def test_a_question_to_the_laptop_reaches_the_owner_through_the_real_radio_once_and_one_to_the_operator_never(self):
        self.radio()
        answers = self.asked("walle-tv", ask("q1"), ask("q2", to="operator", kind="money", text="Buy it?"))
        self.timer(answers, 0)
        self.timer(answers, 0)
        (post,) = self.posts()
        self.assertEqual((post["class"], post["from"], post["to"]), ("post", "cloud/walle-tv", ["Walle Support"]))
        for part in ("walle-tv", "Port 80 or 443?", "I took 443.", "https://github.com/o/r/pull/7", "answers q1"):
            self.assertIn(part, post["text"])
        self.timer(self.asked("walle-tv", ask("q3")), 0)
        self.assertEqual([part in self.posts()[1]["text"] for part in ("(q3)", "(q1)")], [True, False])

    def chair(self, **claim: str) -> None:
        file = self.council / cloud_agents.CHAIR
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"session": "s9", "work": "leads", **claim}), encoding="utf-8")

    def test_a_question_of_an_agent_whose_owner_is_not_here_goes_to_who_holds_the_chair_now(self):
        self.radio()
        self.chair(name="Cosmos")
        self.timer(self.asked("core-perf-2", ask("q1")), 0)
        self.chair(name="Stage")
        self.timer(self.asked("core-perf-2", ask("q1"), ask("q2")), 0)
        self.assertEqual([post["to"] for post in self.posts()], [["Cosmos"], ["Stage"]])

    def test_a_chair_whose_session_has_ended_counts_as_vacant(self):
        self.chair(name="Cosmos", runtime="claude-code")
        sessions = self.root / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        with unittest.mock.patch.object(cloud_agents.Path, "home", return_value=self.root):
            found = [cloud_agents.chairman(self.council, lambda path: json.loads(path.read_text(encoding="utf-8")))]
            (sessions / "9.json").write_text(json.dumps({"sessionId": "s9", "name": "Cosmos"}), encoding="utf-8")
            found.append(cloud_agents.chairman(self.council, lambda path: json.loads(path.read_text(encoding="utf-8"))))
        self.assertEqual(found, ["", "Cosmos"])

    def test_a_question_to_a_vacant_chair_names_the_next_step_and_goes_out_once_it_is_held(self):
        self.radio()
        asked = self.asked("core-perf-2", ask("q1"))
        self.timer(asked, 0)
        ledger = json.loads((self.out / cloud_agents.ASKED).read_text(encoding="utf-8"))
        self.assertEqual((self.posts(), ledger["told"]), ([], {}))
        self.assertIn("appoint one on the hub's page Agents", ledger["error"])
        self.chair(name="Cosmos")
        self.timer(asked, 0)
        self.assertEqual([post["to"] for post in self.posts()], [["Cosmos"]])

    def test_a_post_the_radio_did_not_take_goes_out_with_the_next_run_and_the_list_stands_meanwhile(self):
        written = self.timer(self.asked("walle-tv", ask("q1")), 0)
        self.assertEqual([lane["topic"] for lane in written["lanes"]], ["walle-tv"])
        self.assertIn("walle-tv: ", json.loads((self.out / cloud_agents.ASKED).read_text(encoding="utf-8"))["error"])
        self.radio()
        self.timer(self.asked("walle-tv", ask("q1")), 0)
        self.assertEqual((len(self.posts()), json.loads((self.out / cloud_agents.ASKED).read_text(encoding="utf-8"))["error"]), (1, ""))

    def quiet(self, minutes: float) -> dict:
        """Returns:
            What GitHub holds of an agent whose last sign of life is minutes old.
        """
        old = {"commits": {"nodes": [{"commit": {**commit(minutes, "feat: x"), "statusCheckRollup": None}}]}, "createdAt": stamp(minutes)}
        return {"?pulls": [opened(7, "cloud/walle-tv", {**comment(CLOUD, status(beat=stamp(minutes))), "createdAt": stamp(minutes), "updatedAt": stamp(minutes)}, **old)]}

    def test_an_hour_of_silence_calls_the_coordinator_once_and_again_only_after_a_new_sign(self):
        self.radio()
        self.chair(name="Cosmos")
        self.assertEqual(self.timer(self.quiet(45), 0)["lanes"][0]["state"], "silent")
        self.assertEqual(self.posts(), [])
        mute = self.quiet(75)
        for _ in range(2):
            self.timer(mute, 0)
        (post,) = self.posts()
        self.assertEqual((post["from"], post["to"]), ("cloud/walle-tv", ["Cosmos"]))
        self.assertIn("walle-tv gives no sign of life for 75 minutes. Pull request: https://github.com/o/r/pull/7", post["text"])
        self.timer(self.quiet(5), 0)
        self.timer(self.quiet(65), 0)
        self.assertEqual(len(self.posts()), 2)

    def test_nobody_is_called_for_an_agent_that_may_have_given_a_sign_ended_or_never_started(self):
        with unittest.mock.patch.object(cloud_agents, "posted", return_value="") as posted:
            for lane in (listed("one", silent=True, unread=True, beat=NOW - DAY), listed("two", silent=False, beat=NOW - DAY), listed("three", silent=True, beat=None)):
                cloud_agents.tell_coordinator((self.out, self.council, self.round.script), [lane], NOW, lambda _file: None, lambda _file, _text: None)
        posted.assert_not_called()

    def test_an_agent_that_asks_without_end_is_posted_only_so_often_a_day(self):
        kept: dict[Path, object] = {self.council / cloud_agents.CHAIR: {"name": "Cosmos"}}
        questions = [asks(f"question {number}", id=f"q{number}", to="laptop") for number in range(cloud_agents.POSTS_A_DAY + 5)]
        loud = listed("loud", questions=questions, pull={"number": 7, "url": "https://github.com/o/r/pull/7"})
        calm = {**loud, "topic": "calm", "questions": questions[:1]}
        with unittest.mock.patch.object(cloud_agents, "posted", return_value="") as posted:
            for moment in (NOW, NOW + 300, NOW + DAY + 1):
                cloud_agents.tell_owners((self.out, self.council, self.round.script), [loud, calm], moment, kept.get, lambda file, text: kept.update({file: json.loads(text)}))
                senders = [call.args[2] for call in posted.call_args_list]
                expected = cloud_agents.POSTS_A_DAY + (5 if moment > NOW + DAY else 0)
                self.assertEqual((senders.count("cloud/loud"), senders.count("cloud/calm")), (expected, 1))


class TestServed(unittest.TestCase):
    GOOD: ClassVar[dict] = {
        **listed("one", subagents=[{"state": "running", "text": "y"}], pull={"number": 7, "url": "https://github.com/o/r/pull/7", "draft": True, "checks": "success"}, status={"state": "waiting"}),
        "questions": [{"id": "q1", "to": "operator", "kind": "money", "text": "Buy it?", "way": "I took the free one."}], "package": {"state": "refused", "reason": "PRIVATE.md is missing"},
        "messages": [{"id": "m-0123456789ab", "kind": "say", "from": "Skills", "at": "2026-12-23T01:00:00Z", "read": True, "answered": False}],
    }

    def served(self, name: str, text: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / name).write_text(text, encoding="utf-8")
            return cloudagents.served(Path(tmp))

    def whole(self, **top: object) -> dict:
        return self.served(cloudagents.CLOUD_FILE, json.dumps({"version": 2, "t": NOW, "checked": NOW, "error": "", "lanes": [self.GOOD], **top}))

    def test_a_missing_broken_or_foreign_file_serves_no_list(self):
        none = {"t": None, "checked": None, "error": "", "lanes": None, "more": 0, "accounts": [], "rules": None, "postbox": None, "step": "one", "waiting": [], "use": [], "queue": {"at": None, "limit": None, "places": None, "reason": ""}}
        self.assertEqual(cloudagents.served(Path("/nowhere")), none)
        for text in ("", "{", "[]", json.dumps({"version": 1, "lanes": []}), json.dumps({"version": 2, "lanes": {}})):
            with self.subTest(text=text):
                self.assertEqual(self.served(cloudagents.CLOUD_FILE, text), none)

    def test_a_field_of_another_form_is_empty_and_a_lane_without_topic_or_state_is_gone(self):
        card = {"task": self.GOOD["topic"], "worker": "remote", "column": "remote", "lane": "regular", "title": self.GOOD["goal"], "session": self.GOOD["url"], "seen": self.GOOD["beat"], "queue": None, "handed": False}
        self.assertEqual(self.whole()["lanes"], [{**self.GOOD, **card}])
        cases = {
            "url": ("javascript:alert(1)", ""), "account": ("someone@example.org", ""), "repository": ("o/r/../../x", ""), "goal": ("a\nb", ""), "branch": ("x" * 121, ""),
            "start": ("soon", None), "pushed": (True, None), "beat": (-1, None), "silent": ("yes", False), "answerable": (1, False), "step": ({"done": 3, "total": 2, "text": ""}, None),
            "subagents": ([{"state": "asleep", "text": "x"}, {"state": ["done"], "text": "x"}, 5], []), "questions": ([{"to": "everybody", "text": "x"}, {"to": "operator", "text": "\u202egnp"}, None], []),
            "messages": ([{"id": "../x", "kind": "say"}, {"id": "c1", "kind": "order"}, "x"], []), "package": ({"state": "green", "reason": "x"}, {"state": "none", "reason": ""}),
            "status": ({"broken": "state"}, None), "pull": ({"number": 7, "url": "https://evil.example/pull/7"}, None), "unread": ("yes", False),
        }
        for name, (value, shown) in cases.items():
            with self.subTest(field=name):
                self.assertEqual(cloudagents.lane_of({**self.GOOD, name: value}), {**self.GOOD, name: shown})
        for raw in (None, "one", {**self.GOOD, "topic": "../x"}, {**self.GOOD, "state": "<b>"}, {**self.GOOD, "state": ["done"]}):
            with self.subTest(raw=str(raw)[:40]):
                self.assertIsNone(cloudagents.lane_of(raw))

    def test_an_account_shows_only_a_share_that_is_one_and_never_a_mail_address(self):
        share = {"week": 74.2, "resets": "2026-12-25T02:00:00Z", "measured": "2026-12-23T01:25:00Z"}
        good = {"label": "account-3", "agents": 12, "use": share, "by": "walle-tv", "limit_until": None, "asked": None}
        self.assertEqual(self.whole(accounts=[good, {**good, "label": "one@example.org"}, 5])["accounts"], [good])
        for changes in ({"week": "74"}, {"week": True}, {"week": 10**9}, {"resets": "soon"}, {"measured": None}):
            with self.subTest(changes=changes):
                self.assertEqual(self.whole(accounts=[{**good, "use": {**share, **changes}}])["accounts"], [{**good, "use": None}])

    def test_an_error_that_is_no_short_line_still_shows_as_one(self):
        for error in ("x" * 301, "a\nb", ["x"]):
            with self.subTest(error=str(error)[:9]):
                self.assertEqual(self.whole(error=error)["error"], "an error the page cannot show")

    def test_the_rules_name_each_repository_whose_main_is_not_closed_and_what_nobody_can_tell_is_none(self):
        rows = [{"name": "o/a", "main": "locked"}, {"name": "o/b", "main": "open", "note": "the rule is missing"}, {"name": "o/c", "main": "weaker", "note": ""}, {"name": "o/d", "main": 5}, {"name": "<b>", "main": "open"}, None]
        found = self.served(cloudagents.RULES_FILE, json.dumps({"v": 1, "at": "2026-12-23T01:00:00Z", "stop": "off", "error": "", "repositories": rows}))["rules"]
        self.assertEqual((found["closed"], [(row["name"], row["main"], row["note"]) for row in found["gaps"]]), (1, [("o/b", "open", "the rule is missing"), ("o/c", "weaker", ""), ("o/d", "unknown", "")]))
        self.assertEqual(self.served(cloudagents.RULES_FILE, '{"error": "GitHub did not answer"}')["rules"], {"at": None, "error": "GitHub did not answer", "closed": 0, "gaps": []})

    def test_the_step_of_the_opening_is_one_until_the_operator_says_another(self):
        for text, step in (('{"step": "five"}', "five"), ('{"step": "all"}', "all"), ('{"step": "ten"}', "one"), ('{"step": ["all"]}', "one"), ("{", "one"), ("[]", "one")):
            with self.subTest(text=text):
                self.assertEqual(self.served(cloudagents.STEP_FILE, text)["step"], step)

    def test_a_list_longer_than_the_limit_is_cut(self):
        lanes = [{**self.GOOD, "topic": f"t{index}"} for index in range(cloudagents.LANES_LIMIT + 1)]
        self.assertEqual(len(self.whole(lanes=lanes)["lanes"]), cloudagents.LANES_LIMIT)


if __name__ == "__main__":
    unittest.main()
