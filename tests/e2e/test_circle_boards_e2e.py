from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import threads
from test_circles_channels_e2e import HANDS, SIZES, WORDS, HandsCase, done, turned

OUT = shots("hub-375-shots")
LOOK = (HERE / "board_hands.js").read_text(encoding="utf-8")
URLS = {"default": "https://op.example.org", "business": "https://business.example.org"}


def looked(what: str, **given: object) -> str:
    return LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("ASKED_HERE", json.dumps([what, given]))


@needs_chromium
class TestCircleBoards(HandsCase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.people = {row["name"]: row["id"] for row in self.httpd.hub.humans.listed()}
        self.httpd.hub.humans.assign("openproject", "7@business", self.people["Carol"], None)
        folder = self.kept / "openproject"
        for name, projects, ticked in (("default", {1: "Hub", 2: "Ops"}, [1]), ("business", {3: "Shared flat"}, [3])):
            at = folder if name == "default" else folder / "instances" / name
            at.mkdir(parents=True, exist_ok=True)
            package = {"id": 123, "subject": f"A task on {name}", "url": f"{URLS[name]}/work_packages/123", "project": {"id": ticked[0], "name": projects[ticked[0]]}, "status": {"id": 1, "name": "New"}, "lock_version": 1}
            (at / "openproject.json").write_text(json.dumps({"version": 1, "t": int(time.time()), "checked": int(time.time()), "url": URLS[name], "config": {"projects": ticked, "boards": []}, "statuses": [{"id": 1, "name": "New", "default": True}],
                                                             "discovered": {"projects": [{"id": ident, "name": words} for ident, words in projects.items()], "boards": []}, "work_packages": [package]}), encoding="utf-8")
        (folder / "instances.json").write_text(json.dumps({"version": 1, "names": ["business"]}), encoding="utf-8")

    def boards(self, boards: dict) -> None:
        now = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**now, "task_boards": {**now["task_boards"], "boards": boards}}, now)

    def made(self) -> list[dict]:
        return [job["items"][0] for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"]) if job["kind"] == "source"]

    def shot(self, name: str, size: tuple[int, int], hand: str) -> dict:
        return {"shot": str(OUT / f"chromium-{size[0]}-{name}-{hand}.png")}

    def test_the_operator_gives_a_circle_its_project_on_a_further_instance(self):
        picker = '[data-task-board="circle:inner"]'
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    self.boards({})
                    (found,) = self.walked(size, "rules/circles", [turned(hand, "Tasks in OpenProject"), *([{"tabTo": picker, "keys": ["End"]}] if hand == "key" else []),
                                                                  {"probe": looked("boards", circle="inner", toast="inner", pick="business:3" if hand == "mouse" else ""), **self.shot("boards", size, hand)}])
                    self.assertEqual((found["options"], found["value"]), (["No project", "default: Hub", "default: Ops", "business: Shared flat"], "business:3"))
                    self.assertEqual(self.httpd.hub.settings.get()["task_boards"]["boards"], {"inner": "business:3"})

    def test_a_task_says_where_it_goes_before_the_passkey_and_lands_there(self):
        self.boards({"inner": "business:3"})
        carol, alice, send = self.people["Carol"], self.people["Alice"], 'form.person-task button[type="submit"]'
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    before = len(self.made())
                    title = {**done(hand, 'form.person-task input[name="title"]', "End"), "type": "Water the plants"}
                    found = self.walked(size, "rules/circles", [
                        turned(hand, "Task for a person"), {"probe": looked("task", circle="team", person=carol), **self.shot("refused", size, hand)}, {"probe": looked("task", circle="inner", person=alice)},
                        {"probe": looked("task", circle="inner", person=carol, own="1")}, {"probe": looked("task", own="")}, title, self.shot("task", size, hand), {**done(hand, send), "probe": looked("made")}])
                    self.assertEqual((found[0]["line"], found[0]["blocked"]), ("The circle Team has no project, nor has one around it.", True))
                    self.assertEqual(found[1]["line"], "Goes to business: Shared flat, the project of the circle Inner. Alice has no user there, so nobody is assigned.")
                    self.assertEqual(found[2]["line"], "Goes to default: Hub. Carol has no user there, so nobody is assigned.")
                    self.assertEqual((found[3]["line"], found[3]["blocked"]), ("Goes to business: Shared flat, the project of the circle Inner. Assigned to Carol.", False))
                    (one,) = self.made()[before:]
                    self.assertEqual((one["target"], one["changes"]), ({"id": 0, "project": 3, "instance": "business"}, {"subject": "Water the plants", "assignee": 7}))

    def test_a_channel_message_becomes_a_task_of_the_narrower_circle(self):
        self.boards({"team": 1, "inner": "business:3"})
        self.channel("release", ["team", "inner"], ["radio"])
        thread = threads.fresh_id()
        self.assertEqual(self.worded("release", thread, WORDS)[0], 200)
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    (found,) = self.walked(size, "rules/circles", [turned(hand, "Messages and answers"), done(hand, f'[data-thread-open="{thread}"]'),
                                                                  {**done(hand, f'[data-thread-task="{thread}"]'), "probe": looked("task", person=self.people["Carol"]), **self.shot("from-message", size, hand)}])
                    self.assertEqual((found["line"], found["circle"], found["text"]), ("Goes to business: Shared flat, the project of the circle Inner. Assigned to Carol.", False, WORDS))

    def test_the_board_shows_both_instances(self):
        for size in SIZES:
            with self.subTest(width=size[0]):
                (found,) = self.walked(size, "tasks/board", [{"probe": looked("cards", cards=2), **self.shot("board", size, "mouse")}])
                self.assertEqual(found["cards"], [["OP#123", "OP · default", True], ["OP@business#123", "OP · business", False]])

    def test_a_page_shows_each_instance_and_the_two_rows_that_add_one_more(self):
        for size in SIZES:
            for hand in HANDS:
                with self.subTest(width=size[0], hand=hand):
                    typed = [{**done(hand, f'input[aria-label="{label}"]', "End"), "type": words} for label, words in (("Name of the further instance", "flat"), ("Its address, https://", "https://flat.example.org/"))]
                    (menu,) = self.walked(size, "rules/circles", [turned(hand, "OpenProject instances"), done(hand, '[data-op-instance="business"] > summary'), *typed, {"probe": looked("menu"), **self.shot("instances", size, hand)}])
                    self.assertEqual((menu["summary"], menu["ticks"]), ("business: https://business.example.org 1 items", ["business:projects:3"]))
                    self.assertTrue(menu["pick"].endswith("--url https://business.example.org --projects 3 --name business"), menu["pick"])
                    self.assertTrue(menu["rows"][0].endswith("--url https://flat.example.org --name flat") and menu["rows"][1].endswith("url https://flat.example.org"), menu["rows"])


if __name__ == "__main__":
    unittest.main()
