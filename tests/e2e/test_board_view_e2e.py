from __future__ import annotations

import json
import os
import shutil
import sys
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _board_demo
import _board_limits
import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import settings

SIZES = {"wide": (1920, 1310), "mid": (1366, 768), "phone": (390, 844)}
CARD = "running/task-000"
NEAREST = 16


@unittest.skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class BoardViewCase(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    theme = "light"

    def setUp(self):
        shade = unittest.mock.patch.dict(settings.SETTINGS, theme=self.theme)
        shade.start()
        self.addCleanup(shade.stop)
        self.listed = {}
        _board_limits.listed_at_each_read(self, self.listed)
        super().setUp()
        _board_limits.limited(self, _board_limits.LIMITS)
        base.OUT.mkdir(parents=True, exist_ok=True)

    def limits(self) -> dict[str, int | None]:
        return self.httpd.hub.board_store.limits()

    def walk(self, size: str, name: str, steps: list[dict]) -> list:
        """Args:
            size: a SIZES key.
            name: names the picture of the last step.
            steps: driver steps after the first, which opens the board.

        Returns:
            What each step's probe found, the first step's frame() in front.
        """
        width, height = SIZES[size]
        first = {"url": f"http://localhost:{self.port}/?{name}#tasks/board", "probe": "boardView.settled().then(boardView.frame)"}
        plan = [{"width": width, "height": height, **step} for step in (first, *steps)]
        plan[-1]["shot"] = str(base.OUT / f"board-{name}-{size}.png")
        data = self.drive(plan, self.authenticator(), init=_board_demo.VIEW)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, found in zip(plan, data["results"], strict=True):
            self.assertFalse(isinstance(found, dict) and "error" in found, (step, found))
        return data["results"]


class TestBoardRoom(BoardViewCase):
    def check_room(self, frame: dict) -> None:
        self.assertTrue(0 <= frame["above"] <= NEAREST and 0 <= frame["below"] <= NEAREST, frame)
        self.assertEqual((frame["broken"], frame["sideways"], frame["scrolls"], frame["cut"]), (0, 0, 0, 0), frame)
        self.assertLessEqual(frame["lines"], 2, frame)

    def test_the_board_of_300_tasks_reaches_from_bar_to_bar_at_three_sizes(self):
        _board_demo.fill(self, _board_demo.register(), _board_demo.REMOTE)
        for size in SIZES:
            with self.subTest(size=size):
                frame, theme = self.walk(size, f"full-{self.theme}", [{"probe": "document.documentElement.style.colorScheme"}])
                self.assertEqual(theme, self.theme)
                self.check_room(frame)
                if size == "wide":
                    self.assertGreaterEqual(frame["cards"], 40)

    def test_a_small_board_folds_its_empty_columns_and_still_fills_the_page(self):
        _board_demo.fill(self, {name: row for name, row in _board_demo.register().items() if name.startswith("running/")}, 0)
        frame, columns, opened = self.walk("wide", f"empty-{self.theme}", [{"probe": "boardView.columns()"}, {"probe": "boardView.press(boardView.column('done').querySelector('.column-fold')).then(boardView.columns)"}])
        self.check_room(frame)
        self.assertEqual({name: column["folded"] for name, column in columns.items()}, {"waits": True, "laptop": False, "remote": True, "done": True})
        self.assertEqual((columns["remote"]["name"], columns["remote"]["limit"]), ("Remote", "0 of 25"))
        self.assertFalse(opened["done"]["folded"])


    def test_why_nothing_starts_and_the_use_of_each_account_stand_above_a_board_that_still_ends_at_the_bar(self):
        _board_demo.fill(self, _board_demo.register(), _board_demo.REMOTE)
        _board_demo.queue(self)
        for size in SIZES:
            with self.subTest(size=size):
                frame, notes = self.walk(size, f"starts-{self.theme}", [{"probe": "[...document.querySelectorAll('.board-starts li')].map((node) => [node.dataset.tone || '', node.textContent, node.scrollWidth <= node.clientWidth])"}])
                self.assertTrue(0 <= frame["below"] <= NEAREST, frame)
                self.assertEqual((frame["broken"], frame["sideways"], frame["scrolls"], frame["cut"]), (0, 0, 0, 0), frame)
                self.assertEqual([(tone, fits) for tone, _, fits in notes], [("warn", True), ("", True), ("warn", True)])
                self.assertEqual([words.split(":")[0] for _, words, _ in notes][:1], ["No remote agent starts"])


class TestBoardRoomInTheDark(TestBoardRoom):
    theme = "dark"


class TestBoardByMouse(BoardViewCase):
    def setUp(self):
        super().setUp()
        _board_demo.fill(self, _board_demo.register(), _board_demo.REMOTE)

    def test_columns_lanes_and_cards_fold_and_stay_so_after_a_reload(self):
        fold = "boardView.press(boardView.column('queued').querySelector('.column-fold')).then(() => boardView.press(boardView.one('.lane-toggle')))"
        again = {"url": f"http://localhost:{self.port}/?again#tasks/board", "probe": "boardView.settled().then(() => [boardView.columns().queued, boardView.lanes(), boardView.opened('done/task-001').open])"}
        both = "boardView.press(boardView.card('done/task-001')).then(() => boardView.opened('done/task-001').open)"
        _, _, card, reloaded, shut = self.walk("wide", "folded", [{"probe": fold}, {"probe": both}, again, {"probe": both}])
        self.assertEqual((card, shut), ("true", "false"))
        self.assertEqual((reloaded[0]["folded"], reloaded[0]["name"], reloaded[0]["limit"], reloaded[2]), (True, "Waiting", "71 of ∞", "true"))
        self.assertEqual(reloaded[1], [["priority", False, "29"], ["regular", True, "271"]])

    def test_a_card_opens_in_its_place_with_its_facts_and_the_helpers_of_its_session(self):
        opened, helpers = self.walk("wide", "opened", [
            {"probe": f"boardView.press(boardView.card('{CARD}')).then(() => boardView.opened('{CARD}'))"},
            {"probe": "boardView.press(boardView.one('#kanban-helpers')).then(() => [boardView.all('.helper-card').map((node) => node.dataset.helperOf), boardView.columns().laptop.limit, boardView.heads()])"},
        ])[1:]
        self.assertEqual((opened["open"], opened["worker"], opened["sign"], opened["column"], opened["lane"]), ("true", "internal", "Internal", "laptop", "priority"))
        self.assertEqual((opened["facts"]["Task"], opened["facts"]["Worker"]), (CARD, "Main"))
        self.assertTrue(opened["facts"]["Last sign of life"].endswith("ago"), opened)
        self.assertEqual(opened["links"], ["Open task"])
        self.assertEqual(len(opened["helpers"]), 2, opened)
        self.assertEqual(sorted(helpers[0]), ["remote-topic-05", CARD, CARD])
        self.assertEqual(helpers[1], "110 of 100", "a helper counts in no column")
        self.assertEqual(helpers[2], 0, "the head holds no mark of a session")

    def test_a_drag_moves_a_task_to_the_other_lane_and_column(self):
        moved = self.walk("wide", "moved", [
            {"probe": "(boardView.drag('queued/task-000', 'regular', 'laptop'), boardView.pause(500).then(boardView.staged))"},
        ])[1]
        self.assertEqual(moved, ["rasci.py set queued/task-000 --status running", "rasci.py set queued/task-000 --unpin"])

    def test_a_limit_changes_in_its_place_and_a_refusal_shows_in_words(self):
        start = "boardView.press(boardView.column('{0}').querySelector('button.column-limit-word')).then(() => document.activeElement.value)"
        found = self.walk("wide", "limit", [
            {"probe": start.format("laptop")}, {"type": "120", "keys": []}, {"keys": ["Enter"], "probe": "boardView.until(() => boardView.columns().laptop.limit === '110 of 120').then(boardView.columns)"},
            {"probe": start.format("done")}, {"type": "5000"}, {"keys": ["Enter"], "probe": "boardView.until(() => boardView.toasts().some((text) => text.includes('whole number'))).then(() => [boardView.toasts(), boardView.columns().done.limit])"},
        ])
        self.assertEqual((found[1], found[3]["laptop"]["over"], self.limits()["laptop"]), ("100", False, 120))
        self.assertNotIn("done", self.limits())
        self.assertTrue(any(_board_limits.PROBLEM in text for text in found[6][0]), found[6])

    def test_a_board_drawn_again_keeps_the_place_in_a_limit_somebody_types(self):
        fresh = "[boardView.one('.column-limit-field')].map((old) => (boardView.later(120), window.dispatchEvent(new Event('focus')), boardView.until(() => !old.isConnected && document.activeElement.matches('.column-limit-field')).then((held) => boardView.pause(900).then(() => held))))[0]"
        found = self.walk("wide", "typed", [
            {"probe": "boardView.press(boardView.column('laptop').querySelector('button.column-limit-word'))"}, {"type": "1"}, {"probe": fresh}, {"type": "2"}, {"probe": "boardView.pause(300).then(() => document.activeElement.value)"},
        ])
        self.assertEqual((found[3], found[5]), (True, "12"))

    def test_a_card_moved_back_to_its_lane_leaves_nothing_to_apply(self):
        there = "boardView.pause(boardView.drag('queued/task-000', '{0}', 'queued') || 400).then(() => [boardView.opened('queued/task-000').lane, boardView.staged()])"
        found = self.walk("wide", "back", [{"probe": there.format("regular")}, {"probe": there.format("priority")}])
        self.assertEqual(found[1:], [["regular", ["rasci.py set queued/task-000 --unpin"]], ["priority", []]])

    def test_a_page_that_may_not_steer_reads_the_limits(self):
        hub = type(self.httpd.hub)
        reads = unittest.mock.patch.object(hub, "operator_board", lambda one: one.board_view(False))
        reads.start()
        self.addCleanup(reads.stop)
        found = self.walk("wide", "reads", [{"probe": "[boardView.columns().remote.limit, boardView.all('button.column-limit-word').length]"}])[1]
        self.assertEqual(found, ["37 of 25", 0])

    def test_the_filter_hides_a_kind_of_worker_with_its_columns(self):
        columns = self.walk("wide", "workers", [{"probe": "boardView.press(boardView.one('#worker-remote')).then(() => [boardView.columns(), boardView.all('.remote-card').length])"}])[1]
        self.assertEqual((columns[1], columns[0]["remote"]["folded"], "review" in columns[0]), (0, True, False))


class TestBoardByKeyboard(BoardViewCase):
    def setUp(self):
        super().setUp()
        _board_demo.fill(self, _board_demo.register(), _board_demo.REMOTE)

    def test_the_keyboard_alone_folds_opens_moves_and_changes_a_limit(self):
        focus = "boardView.pause(500).then(() => [boardView.focus(), {0}])"
        found = self.walk("mid", "keys", [
            {"tabTo": '[data-focus="column:queued"]', "keys": ["Enter"], "probe": focus.format("boardView.columns().queued.folded")},
            {"tabTo": 'button[data-focus="limit:laptop"]', "keys": ["Enter"], "probe": focus.format("document.activeElement.value")},
            {"type": "90"},
            {"keys": ["Enter"], "probe": "boardView.until(() => boardView.columns().laptop.limit === '110 of 90').then(() => " + focus.format("boardView.columns().laptop.limit") + ")"},
            {"tabTo": '[data-focus^="lane:"]', "keys": ["Enter"], "probe": focus.format("boardView.lanes()[0][1]")},
            {"keys": ["Enter"], "probe": focus.format("boardView.lanes()[0][1]")},
            {"tabTo": f'[data-focus="card:agent:{CARD}"]', "keys": ["Enter"], "probe": focus.format(f"boardView.opened('{CARD}').open")},
            {"tabTo": f'[data-focus="card:agent:{CARD}"] .kanban-menu > summary', "keys": ["Enter", "Tab", "Tab", "Tab", "Enter"], "probe": focus.format("boardView.staged()")},
        ])[1:]
        self.assertEqual(found[0], ["column:queued", True])
        self.assertEqual(found[1], ["limit:laptop", "100"])
        self.assertEqual((found[3], self.limits()["laptop"]), (["limit:laptop", "110 of 90"], 90))
        self.assertEqual(([found[4][1], found[5][1]], found[4][0]), ([False, True], found[5][0]))
        self.assertEqual(found[6], [f"card:agent:{CARD}", "true"])
        self.assertEqual(found[7][1], [f"rasci.py set {CARD} --status done"])

    def test_on_a_phone_one_column_is_open_and_the_keyboard_picks_another(self):
        columns, picked = self.walk("phone", "front", [
            {"probe": "boardView.columns()"}, {"tabTo": '[data-focus="column:laptop"]', "keys": ["Enter"], "probe": "boardView.pause(500).then(() => [boardView.columns(), boardView.frame()])"},
        ])[1:]
        self.assertEqual([name for name, column in columns.items() if not column["folded"]], ["waits"])
        self.assertEqual([name for name, column in picked[0].items() if not column["folded"]], ["laptop"])
        self.assertGreater(picked[1]["cards"], 4)


class TestRemoteAgents(BoardViewCase):
    def test_a_remote_agent_moves_by_itself_to_the_column_of_its_new_state(self):
        _board_demo.fill(self, {}, 6)
        later = _board_demo.remote_agents(6)
        later["lanes"][5] = {**later["lanes"][5], "state": "merged", "subagents": []}
        later["t"] += 60
        place = "boardView.all('.remote-card').map((node) => [node.dataset.remote, node.dataset.column])"
        self.listed["cloud"] = later
        before, after = self.walk("wide", "remote", [{"probe": place}, {"probe": f"(boardView.later(61), window.dispatchEvent(new Event('focus')), boardView.until(() => boardView.one('.remote-card[data-remote=\"remote-topic-05\"][data-column=\"done\"]')).then(() => {place}))"}])[1:]
        self.assertEqual([column for _, column in sorted(before)], ["waits", "review", "review", "done", "queued", "remote"])
        self.assertEqual(dict(after)["remote-topic-05"], "done")

    def test_a_column_shows_a_sign_in_its_name_that_would_turn_the_text_around(self):
        _board_demo.fill(self, {}, 1)
        turned = "On\u202esite"
        sent = _board_demo.remote_agents(6)
        sent["lanes"] = [{**sent["lanes"][5], "column": turned}]
        sent["t"] += 60
        _board_limits.limited(self, {**_board_limits.LIMITS, turned: 4})
        named = "Object.values(boardView.columns()).map(({name}) => name)"
        spoken = "boardView.all('#main .kanban *').flatMap((node) => [...node.attributes].filter(({name}) => ['title', 'aria-label', 'data-tip'].includes(name)).map(({value}) => value)).filter((words) => words.includes('site'))"
        names, words = self.walk("wide", "turned", [{"probe": f"(boardView.answer('/api/cloud-agents', {json.dumps(sent)}), boardView.later(61), boardView.press(boardView.one('#kanban-helpers')).then(() => boardView.pause(900)).then(() => {named}))"}, {"probe": spoken}])[1:]
        self.assertTrue(any(name.endswith("site") for name in names), names)
        self.assertTrue(words)
        self.assertEqual([word for word in [*names, *words] if "\u202e" in word], [])


del BoardViewCase

if __name__ == "__main__":
    unittest.main()
