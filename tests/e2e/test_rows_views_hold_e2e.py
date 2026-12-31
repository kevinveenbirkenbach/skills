from __future__ import annotations

import itertools
import json
import sys
import time
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files as probe_files
import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_case import PAGE
from hub_e2e_browser import needs_chromium
from hub_support import ASK
from kvb_orchestrator import batches

NAMES = ["Lines", "List and content", "Cards", "Grouped", "Columns", "Timeline"]
LINE = ["time", "face", "sender", "recipient", "kind", "text"]
CARD, GAP = 420, 8
DAY = 86400
TICKS = 240
GROUP = "Skills"
PICKED = [["all", "cards"], ["funk", "columns"], ["audit", "timeline"]]
KIT = "all, name, text, until, rest, rowView, pickView, wholeEntry, footPager, turnOf, rewound, viewKeys, openTaskMenu"
WORD, SPAN = "rebase", 90 * 60
DENIES = ["Deny", "Deny via …"]
ACTIONS = {"radio": [], "review": ["Grant", *DENIES], "ask": ["Grant", *DENIES], "operator": ["Run", *DENIES]}
ENDS = {"ask": ("allowed", "denied"), "review": ("approved", "rejected"), "operator": ("ran", "stopped")}


def probe(name: str, **args: object) -> str:
    return f"(async () => {{{base.HELPERS}{rows.ROWS_JS}return ({probe_files.source(name)})({json.dumps({'views': rows.VIEWS, **args})}, {{{KIT}}});}})()"


@needs_chromium
class TestRowsViewsHold(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        rows.seed_rows(self, 150, 150)

    def found(self, label: str, signer: dict | None, *steps: dict) -> list:
        data = self.drive([{**step, "url": f"http://localhost:{self.port}/?{label}{at}{step['url']}", "shot": self.shot(f"{step['width']}-rows-{label}-{at}")} for at, step in enumerate(steps)], signer)
        (base.OUT / f"chromium-rows-{label}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        for result in data["results"]:
            self.assertNotIn("error", result, result)
        return data["results"]

    def tours(self, name: str) -> list:
        route, _ = rows.PAGES[name]
        source = probe("rows_tour", stream=name == "stream", group=GROUP if name == "audit" else None)
        return self.found(f"tour-{name}", None, *({"width": width, "height": height, "url": route, "probe": source} for width, height in rows.SIZES))

    def hold(self, name: str, width: int, tour: dict) -> None:
        with self.subTest(page=name, width=width, part="the switch names its six views"):
            self.assertEqual([label for label, _ in tour["switched"]], NAMES, tour["switched"])
            self.assertTrue(all(tip.startswith(label) for label, tip in tour["switched"]), tour["switched"])
        with self.subTest(page=name, width=width, part="the arrows stay"):
            self.assertGreater(tour["places"]["lines"]["pages"], 1, tour["places"])
            if width < 1920:
                self.assertGreaterEqual(tour["places"]["cards"]["pages"], 10, tour["places"])
            self.assertEqual({view: len(seen["stood"]) for view, seen in tour["places"].items()}, dict.fromkeys(tour["places"], 1), tour["places"])
        cards = tour["cards"]
        with self.subTest(page=name, width=width, part="the cards"):
            self.assertEqual(cards["columns"], max(1, int((cards["room"] + GAP) // (CARD + GAP))), cards)
            self.assertGreaterEqual(min(cards["wide"]), min(CARD, int(cards["room"])), cards)
        with self.subTest(page=name, width=width, part="the columns"):
            self.assertGreater(len(tour["columns"]), cards["columns"], tour["columns"])
            self.assertEqual(tour["columns"], sorted(tour["columns"], reverse=True))

    def test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow(self):
        for (width, _), tour in zip(rows.SIZES, self.tours("stream"), strict=True):
            self.hold("stream", width, tour)
            if width >= CARD:
                with self.subTest(width=width, part="one line"):
                    self.assertEqual(tour["line"], LINE, tour)

    def test_chromium_each_view_of_the_audit_shows_what_its_name_promises_and_a_group_shows_its_newest_text(self):
        for (width, _), tour in zip(rows.SIZES, self.tours("audit"), strict=True):
            self.hold("audit", width, tour)
            with self.subTest(width=width, part="a group shows its newest text"):
                self.assertTrue(tour["group"]["newest"].startswith("item-"), tour["group"])
                self.assertEqual(tour["group"]["newest"], tour["group"]["first"], tour["group"])

    def test_chromium_a_reload_opens_each_sub_view_in_the_view_picked_there_last(self):
        for width, height in rows.SIZES:
            with self.subTest(width=width):
                size = {"width": width, "height": height, "url": "#stream"}
                picked, kept = self.found(f"memory-{width}", None, {**size, "probe": probe("rows_memory", picks=PICKED)}, {**size, "probe": probe("rows_memory", picks=[[sub, None] for sub, _ in PICKED])})
                self.assertEqual(picked, {sub: [view, view] for sub, view in PICKED})
                self.assertEqual(kept, picked)

    def test_chromium_the_timeline_covers_the_picked_time_and_another_pick_moves_its_marks(self):
        (day, week), = self.found("range", None, {"width": 1366, "height": 768, "url": "#stream", "probe": probe("rows_range", keys=["p"])})
        for seconds, seen in ((DAY, day), (7 * DAY, week)):
            with self.subTest(seconds=seconds):
                step = seconds / TICKS
                until = -(-seen["now"] // step) * step
                self.assertGreater(len(seen["marks"]), 3, seen)
                for mark in seen["marks"]:
                    self.assertAlmostEqual(mark["x"], (mark["ts"] - until + seconds) / seconds * mark["reach"], delta=2 + mark["reach"] / TICKS, msg=str(seen))
        self.assertGreater(min(mark["x"] for mark in week["marks"]), max(mark["reach"] for mark in week["marks"]) * 0.9, week)

    def test_chromium_an_entry_that_waits_offers_the_same_actions_in_reach_in_all_six_views(self):
        tasks = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.write_council({"rasci.json": {**tasks, "operator/tag": {"title": "make tag", "workdir": "/repo", "status": "queued", "check": "manual", "roles": {"Docs": "A", "Operator": "R"}}}})
        waiting, = self.found("waiting", None, {"width": 1366, "height": 768, "url": "#stream", "probe": probe("rows_waiting")})
        self.assertEqual({one["kind"] for one in waiting.values()}, {"radio", "review", "ask", "operator"}, waiting)
        for one in waiting.values():
            for view in rows.VIEWS:
                with self.subTest(kind=one["kind"], view=view):
                    self.assertGreater(len(one["lines"]), 0, one)
                    self.assertEqual(one[view], one["lines"], one)
                    self.assertEqual({state for _, state in one[view]}, {"in reach"}, one)
                    self.assertEqual([action for action, _ in one[view] if action in {"Grant", "Run", *DENIES}], ACTIONS[one["kind"]], one)

    def laid(self, kind: str, mark: str) -> str:
        """Args:
            kind: ask, review or operator.
            mark: a word of its own for the entry's branch, command or task.

        Returns:
            The id the hub gives a new entry of that kind, which waits.
        """
        if kind == "ask":
            return self.create_ask({**ASK, "command": f"make {mark}", "timeout": 3600})
        if kind == "review":
            asked = self.tool("review_request", {**self.arguments(f"Ship {mark}", "one line", self.page("bundle.html", PAGE)), **self.branched(f"feature/{mark}"), "diff": base.SHIPPED})
            self.assertFalse(asked["isError"], asked)
            return asked["structuredContent"]["id"]
        tasks = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.write_council({"rasci.json": {**tasks, f"operator/{mark}": {"title": f"make {mark}", "workdir": "/repo", "status": "queued", "check": "manual", "roles": {"Docs": "A", "Operator": "R"}}}})
        return f"operator/{mark}"

    def became(self, kind: str, ident: str) -> str:
        if kind == "ask":
            return self.ask_status(ident, "0")
        if kind == "review":
            return self.status(ident)
        ran = ident in [job["task"] for job in self.httpd.hub.jobs.listed()]
        return "ran" if ran else json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))[ident]["status"]

    def stopping(self, script: str, args: list[str]) -> dict:
        if args[:1] == ["set"] and args[2:] == ["--status", "stopped"]:
            tasks = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
            self.write_council({"rasci.json": {**tasks, args[1]: {**tasks[args[1]], "status": "stopped"}}})
        return type(self.scripts).run(self.scripts, script, args)

    def pressing(self, kind: str, entries: dict) -> dict:
        presses = [[view, f"{kind}:{ident}", action] for (view, action), ident in entries.items()]
        return {"width": 1366, "height": 768, "url": "#stream", "probe": probe("rows_waiting", presses=presses)}

    def test_chromium_in_each_view_one_entry_of_each_kind_is_granted_and_another_denied_by_a_click(self):
        laid = {kind: {(view, action): self.laid(kind, f"{view}-{action.lower()}") for view, action in itertools.product(rows.VIEWS, (ACTIONS[kind][0], "Deny"))} for kind in ENDS}
        with unittest.mock.patch.object(batches, "UNDO", 0.3), unittest.mock.patch.object(self.scripts, "run", self.stopping):
            seen = self.found("presses", self.authenticator(), *(self.pressing(kind, entries) for kind, entries in laid.items()))
        for (kind, entries), left in zip(laid.items(), seen, strict=True):
            with self.subTest(kind=kind):
                self.assertEqual(left, [[view, action, False] for view, action in entries])
                self.assertEqual({press: self.became(kind, ident) for press, ident in entries.items()}, {press: ENDS[kind][press[1] == "Deny"] for press in entries})

    def said(self) -> list[float]:
        news = [json.loads(line) for line in (self.council / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        return sorted(row["ts"] for row in news if WORD in row["text"])

    def check_views(self, way: str, seen: dict, times: list[float]) -> None:
        for view in rows.VIEWS:
            with self.subTest(way=way, view=view):
                self.assertEqual(sorted(float(key.split("/")[0]) for key in seen[view]), times, seen[view])
                self.assertEqual({key.split("/")[1].split(":")[0] for key in seen[view]}, {"radio"}, seen[view])

    def test_chromium_the_six_views_hold_the_same_entries_under_one_search_one_kind_and_one_time_range(self):
        ask = self.create_ask({**ASK, "command": f"git {WORD} main", "timeout": 3600})
        said = self.said()
        want = [ts for ts in said if ts >= time.time() - SPAN]
        half = [ts for ts in said if ts >= time.time() - SPAN / 2]
        since = (half[0] + said[said.index(half[0]) - 1]) / 2
        searched, typed, picked = self.found("filtered", None, *({"width": 1366, "height": 768, "url": "#stream", "probe": source} for source in (
            probe("rows_filtered", query=WORD, views=["lines"]),
            probe("rows_filtered", query=f"{WORD} kind:radio since:{SPAN // 60}m"),
            probe("rows_filtered", query=WORD, picked={"kind": "Radio", "since": since}))))
        self.assertIn(f"ask:{ask}", [key.split("/", 1)[1] for key in searched["lines"]], searched["lines"])
        self.assertEqual(len(searched["lines"]), len(said) + 1, searched["lines"])
        self.assertGreater(min(len(want) - len(half), len(half)), 5)
        self.check_views("typed", typed, want)
        self.check_views("picked", picked, half)


if __name__ == "__main__":
    unittest.main()
