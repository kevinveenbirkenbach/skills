from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from cloud_support import SESSION, listed
from hub_support import HUB
from test_hub_cloud_agents import CloudCase

PULL = {"number": 7, "url": "https://github.com/o/r/pull/7", "draft": True, "checks": "success"}
CARD = ("task", "worker", "column", "lane", "title", "session", "pull", "seen")


class QueueCase(CloudCase):
    def queue(self, **data: object) -> None:
        self.put("cloud-queue.json", {"v": 1, "at": time.time(), "limit": 25, "places": 23, "reason": "", "tasks": [], "accounts": [], "lanes": {}, **data})

    def put(self, name: str, data: dict) -> None:
        folder = self.kept / "github"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(json.dumps(data), encoding="utf-8")

    def task(self, topic: str, state: str, **fields: object) -> dict:
        """Returns:
            A row as cloud_waiting.py writes it.
        """
        return {
            "topic": topic, "task": "", "repository": "o/r", "account": "account-1", "session": "", "why": "Nobody worked on this before.", "owner": "walle", "goal": "It works.", "place": 1, "lane": "regular",
            "state": state, "reason": "", "holds": False, **fields,
        }

    def answer(self) -> dict:
        status, _, body = self.get("/api/cloud-agents")
        self.assertEqual(status, 200, body)
        return json.loads(body)


class TestCards(QueueCase):
    def test_an_agent_stands_in_the_column_of_its_state_without_anybody_moving_it(self):
        now = time.time()
        said, ready = {"state": "working"}, {**PULL, "draft": False}
        states = (
            ("works", listed("works"), "remote"), ("silent", listed("silent", state="silent"), "remote"), ("asks-you", listed("asks-you", state="needs you"), "waits"), ("draft", listed("draft", pull=PULL), "remote"),
            ("working-pull", listed("working-pull", pull=ready, status=said), "remote"), ("open-pull", listed("open-pull", pull=ready), "review"), ("handed", listed("handed"), "review"),
            ("handed-long-ago", listed("handed-long-ago"), "remote"), ("back", listed("back", state="done"), "review"),
            ("asks-in-review", listed("asks-in-review", state="needs you", pull=ready), "waits"), ("broken-in-review", listed("broken-in-review", state="broken", pull=ready), "waits"),
            ("question-in-review", listed("question-in-review", state="needs an answer", pull=ready), "remote"), ("asks-handed", listed("asks-handed", state="needs you"), "waits"),
            ("merged", listed("merged", state="merged", pull=PULL), "done"), ("queued", listed("queued", state="not started", url=""), "queued"),
        )
        self.write(*(lane for _, lane, _ in states))
        self.put("cloud-store.json", {"packages": {"handed": {"finished": True, "at": now}, "asks-handed": {"finished": True, "at": now}, "handed-long-ago": {"finished": True, "at": now - 86400}, "works": {"finished": False, "at": now}}})
        self.assertEqual({topic: lane["column"] for topic, lane in self.served().items()}, {topic: column for topic, _, column in states})

    def test_a_start_without_a_sign_of_life_waits_for_somebody_and_names_its_session(self):
        url = "https://claude.ai/code/session_start0000"
        self.write(listed("listed", state="silent", silent=True))
        self.queue(tasks=[self.task(topic, "no sign of life", url=url, reason="look for the session", holds=True) for topic in ("listed", "unlisted")])
        served = json.loads(self.get("/api/cloud-agents")[2])
        listed_card, unlisted_card = served["lanes"][0], served["waiting"][0]
        self.assertEqual((listed_card["column"], unlisted_card["column"], unlisted_card["session"]), ("waits", "waits", url))
        self.assertEqual({(card["queue"]["reason"], card["queue"]["holds"]) for card in (listed_card, unlisted_card)}, {("look for the session", True)})

    def test_an_agent_that_starts_again_stands_in_remote_while_the_host_still_calls_it_over(self):
        self.write(listed("again", state="done"), listed("back", state="done"))
        self.queue(tasks=[self.task("again", "starting"), self.task("back", "over")])
        self.assertEqual({topic: lane["column"] for topic, lane in self.served().items()}, {"again": "remote", "back": "review"})

    def test_each_agent_and_each_waiting_task_is_a_card_with_every_field_the_board_draws(self):
        self.write(listed("walle-tv", goal="The page answers.", beat=5.0, pull=PULL), listed("walle-next", state="not started", url=""))
        self.queue(lanes={"walle-tv": "priority"}, tasks=[
            self.task("walle-next", "waiting", task="walle/next", session=SESSION, lane="priority", why="It knows the page."), self.task("walle-new", "changed", reason="its text is not the approved one", place=2),
        ])
        found = self.answer()
        lanes = {lane["topic"]: lane for lane in found["lanes"]}
        self.assertEqual({name: lanes["walle-tv"][name] for name in CARD}, {"task": "walle-tv", "worker": "remote", "column": "remote", "lane": "priority", "title": "The page answers.", "session": SESSION, "pull": PULL, "seen": 5.0})
        nearby = lanes["walle-next"]
        self.assertEqual((nearby["task"], nearby["column"], nearby["lane"], nearby["session"], nearby["queue"]["why"]), ("walle/next", "queued", "priority", SESSION, "It knows the page."))
        (waiting,) = found["waiting"]
        self.assertEqual({name: waiting[name] for name in CARD}, {"task": "walle-new", "worker": "remote", "column": "waits", "lane": "regular", "title": "It works.", "session": "", "pull": None, "seen": None})
        self.assertEqual(waiting["queue"], {"state": "changed", "reason": "its text is not the approved one", "why": "Nobody worked on this before.", "place": 2, "holds": False})

    def drawn(self, data: dict, tasks: list[dict], pulls: list[dict]) -> dict:
        """Args:
            data: an answer about the remote agents.
            tasks: the rows of the register.
            pulls: the pull requests the board shows, as github.json holds them.

        Returns:
            {cards, links}: the words on each remote card and on the links of each opened task.
        """
        return self.harness("board_card.js", {"data": data, "tasks": tasks, "column": "queued", "pulls": pulls})

    def harness(self, script: str, asked: dict) -> dict:
        """Returns:
            What the node script beside this file answers to asked.
        """
        done = subprocess.run(["node", str(Path(__file__).resolve().parent / script), str(HUB / "templates")], input=json.dumps(asked), capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_an_opened_task_links_the_pull_requests_it_names_and_the_one_of_its_branch(self):
        pulls = [{"kind": "pr", "repo": "o/r", "number": number, "url": f"https://github.com/o/r/pull/{number}", "head": head} for number, head in ((5, "a"), (6, "fix/x"), (7, "b"))]
        task = {"task": "work/one", "refs": ["github:o/r#5"], "branch": "fix/x"}
        self.assertEqual(self.drawn({"lanes": []}, [task], pulls)["links"], [["Open task", "o/r#5", "o/r#6"]])

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_waiting_task_is_drawn_with_what_it_waits_for_and_no_way_to_an_agent_that_is_none_yet(self):
        self.write(listed("walle-tv"))
        self.queue(tasks=[self.task("walle-new", "waiting", reason="no place is free", session=SESSION, why="It knows the page.")])
        agent, waiting = self.drawn(self.answer(), [], [])["cards"]
        self.assertIn("On page Agents", agent)
        self.assertNotIn("Waits for: no place is free", agent)
        self.assertTrue({"walle-new", "waiting", "Waits for: no place is free", "Session: It knows the page.", "Open session"} <= set(waiting), waiting)
        self.assertNotIn("On page Agents", waiting)

    def test_the_use_of_each_account_its_end_and_why_nothing_starts_are_served(self):
        self.queue(reason="the emergency stop is on", accounts=[
            {"label": "account-1", "week": 86.5, "measured": 1.0, "resets": 9.0, "out": 5.0, "level": "warning", "reason": "account-1 has used 86 percent"},
            {"label": "account-2", "week": None, "measured": None, "resets": None, "out": None, "level": "unknown", "reason": "nobody measured the use of account-2, so nothing new starts on it"}, {"label": "somebody@example.org"},
        ])
        found = self.answer()
        self.assertEqual([(row["label"], row["week"], row["out"], row["level"]) for row in found["use"]], [("account-1", 86.5, 5.0, "warning"), ("account-2", None, None, "unknown")])
        self.assertIn("nobody measured", found["use"][1]["reason"])
        self.assertEqual((found["queue"]["reason"], found["queue"]["limit"], found["queue"]["places"], found["lanes"]), ("the emergency stop is on", 25, 23, None))

    def polled(self, answers: list[dict], screen: str) -> dict:
        """Args:
            answers: what the hub says about the remote agents, one per look.
            screen: the page the operator looks at.

        Returns:
            {drawn, notes}: the remote cards of each time the board drew again
            by itself, and what stands above the board after the last look.
        """
        return self.harness("board_starts.js", {"answers": answers, "screen": screen, "now": 1000.0})

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_new_waiting_task_is_on_the_board_with_the_next_answer_although_the_list_of_agents_is_the_same(self):
        self.write(listed("walle-tv"))
        before = self.answer()
        self.queue(tasks=[self.task("walle-new", "waiting")])
        after = self.answer()
        self.assertEqual(before["t"], after["t"])
        self.assertEqual(self.polled([before, before, after, after], "tasks")["drawn"], [["walle-tv", "walle-new"]])

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_board_says_why_nothing_starts_and_how_much_of_its_week_each_account_used(self):
        self.write(listed("walle-tv"))
        self.queue(reason="the emergency stop is on", accounts=[
            {"label": "account-1", "week": 41.9, "measured": 1.0, "resets": 9000.0, "out": 8200.0, "level": "open", "reason": ""}, {"label": "account-2", "week": 12.0, "measured": 1.0, "resets": 9000.0, "out": None, "level": "open", "reason": ""},
            {"label": "account-3", "week": 86.5, "measured": 1.0, "resets": 9000.0, "out": 2800.0, "level": "warning", "reason": "account-3 has used 86 percent of its week; from 85 percent on the Regular lane starts nothing new"},
            {"label": "account-4", "week": None, "measured": None, "resets": None, "out": None, "level": "unknown", "reason": ""},
        ])
        found = self.answer()
        self.assertEqual(self.polled([found], "tasks")["notes"], [
            "No remote agent starts: the emergency stop is on", "account-1 has used 41 percent of its week; used up in 2 h at this pace", "account-2 has used 12 percent of its week",
            "account-3 has used 86 percent of its week; from 85 percent on the Regular lane starts nothing new; used up in 30 min at this pace", "nobody measured the use of account-4",
        ])
        self.assertEqual(self.polled([found], "home")["notes"], [])
        used = {"label": "account-1", "week": 100.0, "measured": 1.0, "resets": 9000.0, "out": 990.0, "level": "stopped", "reason": "account-1 has used 100 percent of its week"}
        for at, notes in ((400.0, ["No remote agent starts: no place", used["reason"]]), (1.0, ["Nothing looked at the waiting list for 16 min, so it starts no remote agent"])):
            with self.subTest(at=at):
                self.queue(at=at, reason="no place", accounts=[used])
                self.assertEqual(self.polled([self.answer()], "tasks")["notes"], notes)
        self.queue()
        self.assertEqual(self.polled([self.answer()], "tasks")["notes"], [])

    def test_a_missing_or_broken_queue_leaves_the_list_as_it_is(self):
        self.write(listed("walle-tv"))
        for data in (None, [], {"tasks": 5, "accounts": "x", "lanes": 3, "at": "now"}, {"tasks": [{"topic": "<b>", "state": "waiting"}, {"topic": "a", "state": "flying"}]}):
            with self.subTest(data=data):
                self.put("cloud-queue.json", data)
                found = self.answer()
                self.assertEqual(([lane["lane"] for lane in found["lanes"]], found["waiting"], found["use"], found["queue"]["at"]), (["regular"], [], [], None))


if __name__ == "__main__":
    unittest.main()
