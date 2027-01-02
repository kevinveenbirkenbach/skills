from __future__ import annotations

import json
import time

from hub_support import REPO_ROOT, key
from kvb_orchestrator.agentsettings import DAY, DAYS_ROUTE, LINES_ROUTE, day_of
from kvb_orchestrator.signed import agentlines
from test_hub_notes import NotesCase

KIND = agentlines.KIND
LINE = ["set", "agent", "Ada", "--model", "opus", "--effort", "high", "--compact", "300000"]


def row(day: str, session: str, **more: object) -> dict:
    return {"day": day, "session": session, "folder": "/work", "steps": 4, "tokens": {"input": 1, "cache_read": 100, "cache_write": 10, "output": 9}, "cost": 0.5, "unpriced": 0, "pauses": 1, "paused": 30, "stood": 60, "failures": 2, "model": "claude-opus-9",
            "effort": "high", "size": 5000, **more}


class LinesCase(NotesCase):
    def setUp(self):
        super().setUp()
        self.file = self.kept / agentlines.FILE
        self.today = day_of(time.time())
        self.yesterday = day_of(time.time() - DAY)

    def sent(self, *changes: list[str], proof: object = None) -> int:
        items = [{"kind": KIND, "argv": argv} for argv in changes]
        return self.route(LINES_ROUTE, {"items": items, "proof": proof or self.signed(items, self.pin())})[0]

    def asked(self, *changes: list[str]) -> tuple[int, str]:
        status, found = self.route("/api/sign", {"items": [{"kind": KIND, "argv": argv} for argv in changes]})
        return status, found.get("text", "")

    def run_line(self) -> dict:
        return self.run_notes_runner("--council", str(self.council), "--kept", str(self.kept), "--rasci", str(REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"))

    def measured(self, *rows: dict, until: str | None = None, **beaten: dict) -> None:
        path = self.kept / "resources" / "daily.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"norm": 1, "at": time.time(), "until": until or self.today, "prices": "2026-01-01", "beaten": {"": beaten.get("anywhere"), "/work": beaten.get("work")}, "rows": list(rows)}), encoding="utf-8")

    def named(self, session: str, name: str) -> None:
        self.httpd.hub.names.observe([(session, name, 0.0, "test")], time.time())


class TestSigned(LinesCase):
    def test_a_signed_line_reaches_the_file_through_the_runner_alone_and_the_way_back_removes_it(self):
        self.assertEqual(self.sent(LINE), 200)
        self.assertFalse(self.file.exists())
        job = self.run_line()
        self.assertEqual((job["status"], job["code"], job["output"]), ("done", 0, "agent Ada: model opus, effort high, compact 300000"))
        self.assertEqual(self.read(LINES_ROUTE)["lines"]["agent"], {"Ada": {"model": "opus", "effort": "high", "compact": 300000}})
        self.assertEqual(self.sent(["clear", "agent", "Ada"]), 200)
        self.assertEqual(self.run_line()["code"], 0)
        self.assertEqual(self.read(LINES_ROUTE)["lines"], agentlines.empty())

    def test_a_line_more_than_the_file_takes_asks_for_no_passkey_and_ends_no_runner(self):
        full = {"agent": {f"a{at}": {"effort": "low"} for at in range(agentlines.NAMES - 1)}, "hub": {}, "cloud": {}}
        self.file.write_text(json.dumps(full), encoding="utf-8")
        other = [*LINE[:2], "Cy", *LINE[3:]]
        self.assertEqual(self.asked(LINE, other)[0], 400)
        self.assertEqual(self.asked(["clear", "agent", "a1"], LINE, other)[0], 200)
        self.assertEqual((self.sent(LINE), self.sent(other)), (200, 200))
        jobs = self.httpd.hub.jobs.listed
        while any(job["status"] == "queued" for job in jobs()):
            self.run_line()
        self.assertEqual(sorted((job["status"], job["code"]) for job in jobs()), [("done", 0), ("failed", 1)])
        self.assertIn("nothing changed: at most", " ".join(job["output"] for job in jobs()))

    def test_without_the_passkey_or_with_one_changed_sign_nothing_is_queued(self):
        items = [{"kind": KIND, "argv": LINE}]
        proof = self.signed(items, self.pin())
        for changed in ([*LINE[:-1], "300001"], [*LINE[:2], "Ade", *LINE[3:]], ["clear", "agent", "Ada"]):
            with self.subTest(changed=changed):
                self.assertEqual(self.sent(changed, proof=proof), 400)
        self.assertEqual(self.sent(LINE, proof={"payload": ""}), 400)
        self.assertEqual(self.sent(LINE, proof=self.signed(items, key(-7, "stranger"))), 400)
        self.assertEqual(self.httpd.hub.jobs.listed(), [])

    def test_the_runner_writes_nothing_for_a_line_changed_after_the_signature(self):
        self.sent(LINE)
        (job,) = self.httpd.hub.jobs.listed()
        self.httpd.hub.jobs.change(job["id"], {"argv": [*LINE[:-1], "999999"]})
        self.assertEqual(self.run_line()["status"], "refused")
        self.assertFalse(self.file.exists())

    def test_the_runner_writes_nothing_through_a_link_in_place_of_the_folder_of_the_lines(self):
        folder = self.kept
        self.sent(LINE)
        self.kept = folder.with_name("linked")
        self.kept.symlink_to(folder, target_is_directory=True)
        job = self.run_line()
        self.assertEqual((job["status"], self.file.exists()), ("refused", False))
        self.assertIn(f"{self.kept} is a symlink", job["output"])

    def test_a_model_no_table_names_and_values_claude_code_refuses_are_refused_before_the_passkey_asks(self):
        for argv, words in ((["set", "agent", "Ada", "--model", "gpt-9"], "Controls › Models"), (["set", "agent", "Ada", "--effort", "ultra"], "effort is one of"), (["set", "agent", "Ada", "--compact", "99999"], "from 100000 to 1000000")):
            with self.subTest(argv=argv):
                status, text = self.asked(argv)
                self.assertEqual(status, 400)
                self.assertIn(words, text)

    def test_two_changes_of_one_line_are_refused(self):
        status, text = self.asked(LINE, ["clear", "agent", "Ada"])
        self.assertEqual(status, 400)
        self.assertIn("two changes of one line", text)

    def test_a_broken_file_is_named_on_the_page_and_the_runner_leaves_it(self):
        self.file.write_text("{", encoding="utf-8")
        view = self.read(LINES_ROUTE)
        self.assertEqual(view["lines"], agentlines.empty())
        self.assertIn("agent-settings.json cannot be read", view["problem"])
        self.sent(LINE)
        self.assertEqual(self.run_line()["code"], 1)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{")


class TestFacts(LinesCase):
    def test_the_page_gets_what_an_agent_ran_with_last_and_the_file_that_beats_its_line(self):
        size = {"compact": {"file": "/home/ada/.claude/settings.json", "value": "250000", "read": True}, "effort": None}
        self.named("s-ada", "Ada")
        self.measured(row(self.yesterday, "s-ada", model="claude-sonnet-9"), row(self.today, "s-ada"), work=size, anywhere=size)
        view = self.read(LINES_ROUTE)
        self.assertEqual((view["agents"]["Ada"]["day"], view["agents"]["Ada"]["model"], view["agents"]["Ada"]["beaten"], view["beaten"]), (self.today, "claude-opus-9", size, size))
        self.assertIn("opus", view["models"])
        self.assertEqual((view["efforts"], view["sizes"]), (["low", "medium", "high", "xhigh", "max"], [100000, 1000000]))

    def test_without_a_measurement_the_page_names_the_unit_that_makes_one(self):
        self.assertIn("kvb-orchestrator-tokens.timer", self.read(LINES_ROUTE)["measured"]["problem"])
        self.measured()
        (self.kept / "resources" / "daily.json").write_text("[]", encoding="utf-8")
        self.assertIn("move it away", self.read(DAYS_ROUTE)["problem"])


class TestDays(LinesCase):
    def days(self) -> dict[str, list | None]:
        return {entry["day"]: entry["agents"] for entry in self.read(DAYS_ROUTE)["days"]}

    def test_the_sessions_of_one_agent_on_one_day_are_one_row_with_its_finished_work(self):
        self.named("s1", "Ada")
        self.named("s2", "Ada")
        self.write_council({"rasci.json": {"skills/a": {"worker": "Ada", "status": "done", "created": f"{self.today}T00:00:01Z", "end": f"{self.today}T00:00:02Z"}, "skills/b": {"worker": "Bob", "status": "done", "created": f"{self.today}T00:00:01Z", "end": f"{self.today}T00:00:02Z"},
                                            "skills/c": {"worker": "Ada", "status": "working", "created": f"{self.today}T00:00:01Z"}}})
        self.measured(row(self.today, "s1"), row(self.today, "s2", steps=6, model="claude-sonnet-9"))
        ada, bob = self.days()[self.today]
        self.assertEqual((ada["agent"], ada["finished"], ada["measured"]["steps"], ada["measured"]["tokens"], ada["measured"]["cost"], ada["measured"]["pauses"], ada["measured"]["stood"], ada["measured"]["failures"]), ("Ada", 1, 10, 240, 1.0, 2, 120, 4))
        self.assertEqual(ada["measured"]["model"], "claude-sonnet-9")
        self.assertEqual((bob["agent"], bob["finished"], bob["measured"]), ("Bob", 1, None))

    def test_a_day_no_measurement_reached_says_nothing_instead_of_zero(self):
        self.measured(row(self.yesterday, "s1"), until=self.yesterday)
        days = self.days()
        self.assertEqual(len(days), 7)
        self.assertIsNone(days[self.today])
        self.assertEqual([one["agent"] for one in days[self.yesterday]], ["s1"])
        self.assertIsNone(days[day_of(time.time() - 2 * DAY)])
