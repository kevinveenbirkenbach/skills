from __future__ import annotations

import itertools
import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _board_demo
import hub_e2e_kit as base
from _backlog_case import SECRET, SHOP, BacklogCase, iso, issue, requirement
from hub_case import HubCase
from hub_e2e_browser import needs_chromium
from kvb_orchestrator import cloudagents, skill_scripts

CHAIRMAN = "Cosmos"
HOUR = 3600
SMALL = ["good first issue"]
FREE = {"first": [], "next": []}


def name(number: int) -> str:
    return f"issue:{SHOP}:{number}"


SECRET_WISH = f"document:{SECRET}:300-wish"
NEARLY = f"document:{SHOP}:210-wish"


@needs_chromium
class TestBacklog(HubCase):
    """The look of the host at one public and one private repository, and three remote agents that ended."""

    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    theme = "light"

    def setUp(self) -> None:
        super().setUp()
        base.OUT.mkdir(parents=True, exist_ok=True)
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "theme": self.theme}, hub.settings.get())
        _board_demo.fill(self, {"work/plain": _board_demo.task(1, "queued")}, 0)
        self.now = int(time.time())
        self.host_side = BacklogCase()
        self.host_side.setUp()
        self.addCleanup(self.host_side.doCleanups)
        self.host_side.places = self.host_side.places._replace(out=self.kept / "github")
        self.host_side.github.add(SHOP, {f"{number}-wish.md": requirement(number, ticked, 10) for number, ticked in ((210, 8), (211, 5), (212, 0))}, notices=4)
        self.host_side.github.add(SECRET, {"300-wish.md": requirement(300, 9, 10)}, private=True)
        self.host_side.issues = [self.issue(number, SMALL if number in (3, 4) else ["area:cart"]) for number in range(1, 8)]
        self.host_side.package("lost", "done", "# Lost\n", home="")
        self.host_side.ci = {SHOP: {"state": "red"}}
        self.look(self.now - 600)
        self.write_council({"chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": CHAIRMAN, "since": iso(self.now - 7200), "beat": self.now, "work": "allocate"}})

    def issue(self, number: int, labels: list[str]) -> dict:
        return issue(number, 0, labels, title=f"The basket forgets its content after {number} minutes on a slow phone", created=iso(self.now - (90 - number) * 86400))

    def look(self, now: float) -> None:
        self.host_side.look(now)
        ended = [_board_demo.lane(index, {"state": "merged", "start": self.now - 9 * HOUR, "handed": None, "ended": self.now - 7 * HOUR}) for index in range(3)]
        listed = {"version": cloudagents.VERSION, "t": self.now, "checked": self.now, "error": "", "lanes": ended, "more": 0, "accounts": []}
        for file, data in ((cloudagents.CLOUD_FILE, listed), (cloudagents.QUEUE_FILE, {"at": self.now, "limit": 25, "places": 1, "tasks": [], "accounts": [{"label": "account-1", "week": 40, "level": "free"}]})):
            (self.kept / "github" / file).write_text(json.dumps(data), encoding="utf-8")

    def order(self) -> dict:
        return {"backlog": FREE, **json.loads(self.get("/api/view")[2])["kanban"]}["backlog"]

    def walk(self, size: tuple[int, int], shot: str, steps: list[dict]) -> list:
        """Args:
            size: width and height of the window.
            shot: names the picture of the last step.
            steps: driver steps after the first, which opens the board.

        Returns:
            What each step's probe found.
        """
        width, height = size
        first = {"url": f"http://localhost:{self.port}/?{shot}-{width}#tasks/board", "probe": "backlogView.settled()"}
        plan = [{"width": width, "height": height, **step} for step in (first, *steps)]
        plan[-1]["shot"] = str(base.OUT / f"backlog-{shot}-{self.theme}-{width}.png")
        data = self.drive(plan, self.authenticator(), init=_board_demo.BACKLOG)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, found in zip(plan, data["results"], strict=True):
            self.assertFalse(isinstance(found, dict) and "error" in found, (step, found))
        return data["results"][1:]

    def test_the_first_column_shows_eight_points_the_folded_groups_and_the_numbers(self):
        opened = "backlogView.click('[data-focus=\"column:backlog\"]').then(() => backlogView.settled())"
        for size in base.WIDTHS:
            narrow, paged = size[0] < 640, size[1] < 1000
            with self.subTest(size=size):
                columns, priority, first, note, pages, room, wish = self.walk(size, "column", [
                    {"probe": f"backlogView.until(() => backlogView.columns().includes('queued')).then(() => {'(' + opened + ').then(() => ' if narrow else '('} backlogView.columns()))"},
                    {"probe": "backlogView.lanes().priority"}, {"probe": f"backlogView.shown('{name(1)}')"}, {"probe": "backlogView.note()"}, {"probe": "backlogView.pages()"}, {"probe": "backlogView.room()"},
                    {"probe": f"backlogView.back('{SECRET_WISH}')"},
                ])
                self.assertEqual(columns[0], "backlog")
                self.assertLess(columns.index("backlog"), columns.index("queued"))
                self.assertEqual((priority, list(itertools.chain(*pages))), (["note"], [*(name(number) for number in range(1, 8)), SECRET_WISH, "Nearly done: 1", "Begun: 1", "Not begun: 1"]))
                self.assertEqual(len(pages) > 1, paged)
                self.assertEqual((first["place"], first["area"], first["name"], first["url"], first["boxes"], first["mark"]), ("1", "cart", f"#1 {SHOP}", f"https://github.com/{SHOP}/issues/1", None, None))
                self.assertEqual(first["tick"], [False, f"Take issue #1 of {SHOP} into a round"])
                self.assertEqual((wish["boxes"], wish["tick"], wish["mark"][:2]), ("9/10", None, ["Private", True]))
                self.assertIn("stays on the laptop", wish["mark"][2])
                self.assertEqual((note["scanners"], note["failed"], note["links"], note["stale"]), ("4", "1", 0, "false"))
                self.assertIn("10 minutes ago", note["text"])
                self.assertIn(", 1 not shown", note["text"])
                self.assertIn("name no repository are not shown: 1", note["tip"])
                self.assertFalse(note["cut"])
                self.assertEqual(room, {"sideways": False, "cut": 0, "outside": 0})

    def test_a_point_dragged_forward_stays_and_two_ticked_ones_open_the_card_of_one_round(self):
        ticks = [name(3), name(4), name(5)]
        dragged, kept, laid, *ticked, _, card = self.walk(base.WIDTHS[0], "round", [
            {"probe": f"backlogView.drag('{name(5)}', '{name(1)}')"}, {"probe": f"backlogView.drag('{name(4)}', '{name(2)}')"}, {"probe": f"backlogView.drag('{name(7)}', 'lane:priority')"},
            *({"probe": f"backlogView.tick('{point}')"} for point in ticks),
            {"probe": "backlogView.click('[data-focus=\"backlog-round\"]')"}, {"probe": "backlogView.round()"},
        ])
        self.assertEqual(dragged["priority"], ["note", name(5)])
        self.assertEqual(kept["regular"][:3], [name(1), name(4), name(2)])
        self.assertEqual(laid["priority"], ["note", name(5), name(7)])
        order = self.order()
        self.assertEqual((order["first"], [(trail["id"], trail["behind"]) for trail in order["next"]]), ([name(5), name(7)], [(name(4), [name(1)])]))
        self.assertEqual(ticked, ["1 point ticked", "2 points ticked", "3 points ticked"])
        self.assertEqual([[repository, [words.split(":")[0] for words in points]] for repository, points in card["tasks"]], [[SHOP, ["issue #5"]], [SHOP, ["issue #4", "issue #3"]]])
        self.assertEqual(card["facts"]["Cost"], "About 4.0 agent hours, by the median of the last 3 remote agents")
        self.assertRegex(card["facts"]["Probable end"], r"^\d+ \w+ \d{4}, \d\d:\d\d$")
        self.assertEqual((card["facts"]["Accounts"], card["send"]), ("account-1 at 40 % of its week", "Sign and send"))
        self.look(self.now + HOUR)
        self.reopen()
        again = self.walk(base.WIDTHS[1], "again", [{"probe": "backlogView.lanes()"}])[0]
        self.assertEqual((again["priority"], again["regular"][:3]), (["note", name(5), name(7)], [name(1), name(4), name(2)]))

    def test_the_card_of_a_round_fits_on_a_phone(self):
        *_, card, room = self.walk(base.WIDTHS[2], "round", [
            {"probe": "backlogView.click('[data-focus=\"column:backlog\"]').then(() => backlogView.settled())"}, {"probe": f"backlogView.tick('{name(1)}')"}, {"probe": f"backlogView.tick('{name(2)}')"},
            {"probe": "backlogView.click('[data-focus=\"backlog-round\"]')"}, {"probe": "backlogView.round()"}, {"probe": "backlogView.sheet()"},
        ])
        self.assertEqual([repository for repository, _ in card["tasks"]], [SHOP, SHOP])
        self.assertEqual(room, {"sideways": False, "cut": 0, "button": True})

    def test_an_issue_the_backlog_does_not_show_stays_a_card_of_github(self):
        body = json.dumps({"set": {"kanban.board": "github"}, "expect": {"kanban.board": "merged"}}).encode()
        self.assertEqual(self.call("PATCH", "/api/view", body, {**self.guard(self.host), "Content-Type": "application/json"})[0], 200)
        probe = "backlogView.until(() => backlogView.cardsIn('open').length === 7).then(() => [backlogView.cardsIn('open').length, backlogView.columns().includes('backlog')])"
        self.assertEqual(self.walk(base.WIDTHS[0], "github", [{"probe": probe}])[0], [7, False])

    def test_the_button_of_the_card_signs_one_call_and_starts_nothing(self):
        *_, toasts = self.walk(base.WIDTHS[1], "sent", [
            {"probe": f"backlogView.tick('{name(1)}')"}, {"probe": "backlogView.click('[data-focus=\"backlog-round\"]')"}, {"probe": "backlogView.click('#sheet [data-round-send]')"},
            {"probe": "backlogView.until(() => backlogView.toasts().some((text) => text.includes(': sent'))).then(backlogView.toasts)"},
        ])
        self.assertTrue(any(": sent" in text for text in toasts), toasts)
        (script, args), = self.scripts.calls
        self.assertEqual((script, args[:4]), (skill_scripts.RADIO, ["send", "call", "--to", CHAIRMAN]))
        self.assertIn(f"1. {SHOP}: issue #1 https://github.com/{SHOP}/issues/1", args[-1])

    def test_the_keyboard_alone_moves_a_point_and_ticks_it(self):
        menu = f'[data-focus="backlog-move:{name(2)}"]'
        found = self.walk(base.WIDTHS[1], "keys", [
            {"tabTo": f'[data-focus="tick:{name(2)}"]', "keys": ["Space"], "probe": "backlogView.pause(200).then(() => [backlogView.focused(), backlogView.text(backlogView.one('.backlog-bar [aria-live]'))])"},
            {"tabTo": menu, "keys": ["Enter", "Tab", "Enter"], "probe": "backlogView.pause(700).then(() => [backlogView.focused(), backlogView.lanes().priority])"},
            {"keys": ["Enter", "Tab", "Enter"], "probe": "backlogView.pause(700).then(() => [backlogView.focused(), backlogView.lanes()])"},
        ])
        self.assertEqual(found[0], [f"tick:{name(2)}", "1 point ticked"])
        self.assertEqual(found[1], [f"backlog-move:{name(2)}", ["note", name(2)]])
        self.assertEqual((found[2][0], found[2][1]["priority"], found[2][1]["regular"][:2]), (f"backlog-move:{name(2)}", ["note"], [name(1), name(2)]))
        order = self.order()
        self.assertEqual((order["first"], [(trail["id"], trail["behind"]) for trail in order["next"]]), ([], [(name(2), [name(1)])]))

    def test_a_group_opens_at_its_head_a_failed_look_shows_the_age_and_no_issue_stands_twice(self):
        self.host_side.github.error = "HTTP 502"
        self.look(self.now + HOUR)
        _, opened, note, columns = self.walk(base.WIDTHS[0], "stale", [
            {"probe": "backlogView.click('[data-focus=\"backlog-group:regular:nearly\"]')"}, {"probe": "backlogView.lanes().regular.slice(8)"}, {"probe": "backlogView.note()"},
            {"probe": "backlogView.until(() => document.body.textContent.includes('7 on GitHub')).then((there) => [there, backlogView.columns()])"},
        ])
        self.assertEqual(opened, ["Nearly done: 1", NEARLY, "Begun: 1", "Not begun: 1"])
        self.assertEqual(note["stale"], "true")
        self.assertIn("no look has worked since", note["text"])
        self.assertEqual(columns, [True, ["backlog", "waits", "queued", "laptop", "remote", "done"]])


class TestBacklogInTheDark(TestBacklog):
    theme = "dark"


if __name__ == "__main__":
    unittest.main()
