from __future__ import annotations

import functools
import json
import subprocess
import unittest
from pathlib import Path

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", TEMPLATES / "radioset.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json",
           TEMPLATES / "page-constants.js", HARBOUR / "view" / "camera.js", HARBOUR / "motion" / "feed.js", HARBOUR / "motion" / "ship.js", HARBOUR / "motion" / "carriers.js",
           HARBOUR / "motion" / "engine.js", HARBOUR / "scene" / "captions.js", HARBOUR / "tour" / "legend.js", HARBOUR / "tour" / "day.js", HARBOUR / "tour" / "plan.js",
           HARBOUR / "tour" / "page.js", TEMPLATES / "review" / "runs.js", HARBOUR / "review" / "plan.js"]
PROBE = LAYOUT + (Path(__file__).resolve().parent / "probes" / "harbour_tours.js").read_text(encoding="utf-8")
EXPECTED = {
    "request-to-ship": ["station:goods-entrance", "station:design-office", "station:noticeboard", "agent:s-ann", "job:w1", "station:inspection-shed", "station:customs-gate", "operator:op", "repo:alpha", None],
    "error": [None, "job:w2", "station:inspection-shed", "hold:w1", "station:signal-mast", "station:lighthouse", "operator:op"],
    "who": ["operator:op", "person:p-eve", "agent:s-ann", "subagent:sub-1", "agent:s-cid", "agent:s-dee", "guest:ext-1", "station:lighthouse"],
}
SPARSE_WHO = {"operator": ("operator:op", 0), "agent": ("agent:s-ann", 1), "idle": ("station:break-room", 1), "night": ("station:bunkhouse", 1), "guest": ("station:guest-pier", 1), "talk": ("station:lighthouse", 0)}


def undrawable(rows: list[dict], drawable: dict, classes: dict) -> list[tuple[str, str]]:
    """Args:
        rows: legend rows {section, key, ...}.
        drawable: what the scene can draw: kinds and shifts of placed yards, the ship sprites of sprites.json, the
            carriers of HarbourCarriers.SECONDS and the marks over the picture, those the motion engine's view sets
            and those HarbourLayout paints.
        classes: the Radio page's RADIO_CLASSES, a class drawn by its carrier.

    Returns:
        (section, key) of every row whose thing the scene cannot draw, in row order.
    """
    things = {"yard": drawable["kinds"], "workers": drawable["shifts"], "ship": drawable["ship"], "marks": drawable["marks"]}

    def drawn(row: dict) -> bool:
        if row["section"] != "carriers":
            return row["key"] in things[row["section"]]
        carrier = classes[row["key"]]["carrier"] if row["key"] in classes else row["key"]
        return carrier in drawable["carriers"]

    return [(row["section"], row["key"]) for row in rows if not drawn(row)]


def unlisted(rows: list[dict], marks: list[str]) -> list[str]:
    """Args:
        rows: legend rows {section, key, ...}.
        marks: the marks the motion engine's view sets.

    Returns:
        Every mark without a row in the legend's marks section, in the order given.
    """
    listed = {row["key"] for row in rows if row["section"] == "marks"}
    return [mark for mark in marks if mark not in listed]


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourTours(unittest.TestCase):
    def test_each_tour_resolves_on_the_fixture_yard_to_every_step_with_a_target_and_its_own_caption(self):
        found = probed()
        plans, entities, stations = found["plans"]["full"], found["entities"]["full"], found["stationCaptions"]
        for tour in found["tours"]:
            with self.subTest(tour=tour["id"]):
                steps = plans[tour["id"]]
                self.assertTrue(steps)
                captions = [step["caption"] for step in steps]
                self.assertTrue(all(isinstance(caption, str) and caption.strip() for caption in captions), captions)
                self.assertEqual(len(set(captions)), len(captions), captions)
                for step in steps:
                    self.assertTrue((step["target"] is None and step["kind"] == "bay") or step["target"] in entities, step)
                if tour["day"]:
                    continue
                self.assertEqual([step["id"] for step in steps], [step["id"] for step in tour["steps"]])
                self.assertEqual([step["target"] for step in steps], EXPECTED[tour["id"]])
                for step, spec in zip(steps, tour["steps"], strict=True):
                    wording = spec["aims"][step["aim"]]["caption"]
                    if wording is None:
                        self.assertEqual(step["caption"], stations[step["target"]], step)
                    if wording and "{name}" in wording:
                        self.assertIn(entities[step["target"]]["label"], step["caption"], step)
                    if wording and "{station}" in wording:
                        self.assertTrue(step["caption"].startswith(stations[step["target"]]), step)

    def test_every_tour_runs_end_to_end_on_a_full_and_a_sparse_yard(self):
        found = probed()
        for name in ("full", "sparse"):
            for tour in found["tours"]:
                with self.subTest(yard=name, tour=tour["id"]):
                    walk = found["walks"][name][tour["id"]]
                    self.assertEqual(walk["seen"], [step["id"] for step in found["plans"][name][tour["id"]]])
                    self.assertTrue(walk["seen"])
                    self.assertTrue(walk["ended"])
                    self.assertIsNone(walk["current"])
                    self.assertEqual(walk["home"], {"x": 1, "y": 2, "scale": 3})

    def test_a_step_whose_target_is_missing_is_re_aimed_or_skipped(self):
        found = probed()
        steps = {step["id"]: step for step in found["plans"]["sparse"]["who"]}
        self.assertNotIn("apprentice", steps)
        self.assertEqual({key: (step["target"], step["aim"]) for key, step in steps.items()}, SPARSE_WHO)
        self.assertEqual(steps["idle"]["caption"], found["stationCaptions"]["station:break-room"])
        self.assertEqual(found["skip"]["full"], ["gone", "here"])
        self.assertEqual(found["skip"]["sparse"], ["here"])
        self.assertTrue(found["skip"]["lostSparse"])
        self.assertFalse(found["skip"]["lostFull"])

    def test_a_running_tour_planned_again_stays_on_its_step_or_moves_to_the_one_now_in_its_place(self):
        replan = probed()["replan"]
        self.assertEqual(replan["to"], "idle")
        self.assertFalse(replan["ended"])
        self.assertEqual(replan["kept"], "talk")
        self.assertEqual(replan["back"], 0)
        self.assertEqual((replan["movedDue"], replan["keptDue"]), (7500, 7000))
        self.assertEqual(replan["cut"], {"ended": True, "current": None, "due": None})

    def test_pause_then_resume_keeps_the_rest_of_the_step_and_the_replay_moment_follows_it(self):
        pace = probed()["pace"]
        self.assertAlmostEqual(pace["half"], 9699.5, places=3)
        self.assertEqual((pace["held"]["playing"], pace["held"]["spent"], pace["held"]["due"]), (False, 3000, None))
        self.assertAlmostEqual(pace["held"]["moment"], 8132.667, places=3)
        self.assertEqual(pace["again"]["due"], 16000)
        self.assertAlmostEqual(pace["again"]["moment"], 10221.778, places=3)
        self.assertAlmostEqual(pace["again"]["end"], 14400, places=3)
        self.assertAlmostEqual(pace["reshown"], 10221.778, places=3)

    def test_a_hidden_tab_only_pauses_a_playing_tour_and_a_left_harbour_does_not_return_to_the_replay(self):
        close = probed()["close"]
        self.assertEqual(close["before"], {"run": None, "clock": {"mode": "replay", "at": 20000, "playing": True}})
        for case, spent, at in (("hidden", 4500, 9699.5), ("twice", 4500, 9699.5), ("paused", 2000, 7088.111)):
            with self.subTest(case=case):
                self.assertEqual(close[case]["run"], {"id": "chapter-1", "playing": False, "spent": spent})
                self.assertEqual((close[case]["clock"]["mode"], close[case]["clock"]["playing"]), ("replay", False))
                self.assertAlmostEqual(close[case]["clock"]["at"], at, places=3)
        self.assertEqual(close["left"], {"run": None, "clock": {"mode": "live", "at": 0, "playing": False}})

    def test_reduced_motion_jumps_and_nothing_plays_by_itself(self):
        motion = probed()["motion"]
        calm, live = motion["calm"], motion["live"]
        self.assertEqual((calm["playing"], calm["due"], calm["toggled"], calm["dueToggled"]), (False, None, False, None))
        self.assertFalse(calm["shot"]["fly"])
        self.assertFalse(calm["leave"]["fly"])
        self.assertEqual(calm["shot"]["cam"], live["shot"]["cam"])
        self.assertTrue(live["playing"])
        self.assertEqual(live["due"], 100 + live["ms"])
        self.assertTrue(live["shot"]["fly"])
        self.assertTrue(live["leave"]["fly"])
        self.assertEqual(calm["leave"]["cam"], live["leave"]["cam"])
        self.assertIsNone(live["paused"])
        self.assertEqual(live["resumed"], 200 + live["ms"])

    def test_the_camera_frames_a_station_at_the_pier_level_a_worker_closer_and_the_bay_whole(self):
        found = probed()
        entities = found["entities"]["full"]
        for key, level in (("request", 1), ("agent", 2)):
            with self.subTest(step=key):
                shot = found["camera"][key]
                box = entities[shot["target"]]["box"]
                self.assertEqual(shot["level"], level)
                self.assertAlmostEqual(shot["cam"]["x"], box["x"] + box["w"] / 2)
                self.assertAlmostEqual(shot["cam"]["y"], box["y"] + box["h"] / 2)
        sail = found["camera"]["sail"]
        self.assertIsNone(sail["target"])
        self.assertEqual(sail["cam"], sail["fit"])

    def test_today_in_60_seconds_narrates_each_chapter_and_drives_the_replay(self):
        day = probed()["day"]
        plan = day["plan"]
        self.assertEqual([step["id"] for step in plan], ["start", *(f"chapter-{at}" for at in range(1, 7)), "now"])
        self.assertEqual(sum(step["ms"] for step in plan), 60000)
        self.assertEqual([step["target"] for step in plan], [None, "station:lighthouse", None, "agent:s-ann", "queue:railway", None, "repo:alpha", None])
        self.assertEqual(plan[0]["replay"], {"at": 0, "play": False})
        self.assertEqual(plan[-1]["replay"], {"live": True})
        chapters = plan[1:-1]
        self.assertTrue(all(step["replay"]["play"] for step in chapters))
        self.assertEqual(chapters[0]["replay"]["at"], 4999)
        self.assertEqual(chapters[1]["replay"]["at"], 14400)
        starts = [step["replay"]["at"] for step in chapters]
        self.assertEqual(starts, sorted(starts))
        for plans, ends in ((chapters, [14400, 28800, 43200, 57600, 72000, 86400]), (day["half"][1:-1], [7200, 14400, 21600, 28800, 36000, 43200])):
            reached = [step["replay"]["at"] + step["replay"]["speed"] * step["ms"] / 1000 for step in plans]
            for got, end in zip(reached, ends, strict=True):
                self.assertAlmostEqual(got, end, places=6)
        more = day["more"]
        for span in ("inverted", "empty"):
            self.assertEqual([(step["id"], step["replay"]) for step in day[span]], [("now", {"live": True})])
        changed = [step["id"] for step, again in zip(plan, more, strict=True) if step != again]
        self.assertEqual(changed, ["chapter-2"])
        self.assertEqual(more[2]["target"], "queue:railway")
        self.assertNotEqual(more[2]["caption"], plan[2]["caption"])

    def test_the_opening_names_the_span_and_each_step_in_minutes_below_an_hour_and_in_hours_from_one(self):
        self.assertEqual(probed()["day"]["opening"], {
            "halfHour": "The last 30 minutes, replayed in 60 seconds; each step covers about 5 minutes.",
            "hour": "The last 1 hour, replayed in 60 seconds; each step covers about 10 minutes.",
            "twoHours": "The last 2 hours, replayed in 60 seconds; each step covers about 20 minutes.",
            "day": "The last 24 hours, replayed in 60 seconds; each step covers about 4 hours.",
        })

    def test_a_chapter_with_a_mayday_aims_at_its_sender_else_at_its_most_frequent_kind_radio_first_on_a_tie(self):
        self.assertEqual(probed()["aimed"], {"mayday": "agent:s-ann", "stranger": "station:lighthouse", "tie": "station:lighthouse", "calm": "queue:railway"})

    def test_the_legend_lists_exactly_the_kinds_the_tables_hold(self):
        legend = probed()["legend"]
        rows, tables = legend["rows"], legend["tables"]

        def keys(found: list[dict], section: str) -> list[str]:
            return [row["key"] for row in found if row["section"] == section]

        radio = [cls for cls, row in tables["classes"].items() if row["carrier"]]
        drawn = {tables["classes"][cls]["carrier"] for cls in radio}
        self.assertEqual(keys(rows, "yard"), tables["kinds"])
        self.assertEqual(keys(rows, "workers"), tables["shifts"])
        self.assertEqual(keys(rows, "ship"), tables["ship"])
        self.assertEqual(keys(rows, "carriers"), [*radio, *(carrier for carrier in tables["carriers"] if carrier not in drawn)])
        self.assertEqual(keys(rows, "marks"), tables["marks"])
        self.assertTrue(all(row["label"].strip() and row["text"].strip() for row in rows), rows)
        for row in rows:
            if row["section"] == "carriers" and row["key"] in tables["classes"]:
                entry = tables["classes"][row["key"]]
                self.assertEqual((row["label"], row["icon"], row["tone"]), (entry["label"], entry["icon"], entry["tone"]))

    def test_every_legend_row_names_a_thing_the_scene_draws_and_a_row_of_nothing_drawn_is_named(self):
        found = probed()
        legend, marks = found["legend"], found["marks"]
        self.assertEqual(undrawable(legend["rows"], legend["drawable"], legend["tables"]["classes"]), [])
        self.assertEqual((marks["painted"], marks["known"]), (["query"], []))
        known = {**legend["drawable"], "marks": [*marks["drawn"], *marks["known"]]}
        self.assertEqual(undrawable(legend["rows"], known, legend["tables"]["classes"]), [("marks", "query")])
        self.assertEqual(undrawable(legend["grown"], legend["drawable"], legend["tables"]["classes"]),
                         [("yard", "lantern"), ("workers", "on-leave"), ("ship", "ship-figurehead"), ("carriers", "foghorn"), ("carriers", "kite"), ("marks", "fog")])

    def test_every_mark_the_motion_sets_has_a_legend_row_and_one_without_a_row_is_named(self):
        found = probed()
        legend, marks = found["legend"], found["marks"]
        self.assertEqual((marks["drawn"], marks["plain"]), (["unknown", "alarm"], []))
        self.assertEqual(unlisted(legend["rows"], marks["drawn"]), [])
        self.assertEqual(unlisted(legend["unmarked"], marks["drawn"]), ["unknown", "alarm"])

    def test_negative_control_a_row_added_to_a_table_appears_in_the_legend_and_a_carrier_taken_away_leaves(self):
        legend = probed()["legend"]
        grown = {(row["section"], row["key"]): row for row in legend["grown"]}
        for section, key in (("yard", "lantern"), ("workers", "on-leave"), ("ship", "ship-figurehead"), ("carriers", "foghorn"), ("carriers", "kite"), ("marks", "fog")):
            self.assertIn((section, key), grown)
        self.assertEqual((grown[("carriers", "foghorn")]["label"], grown[("carriers", "foghorn")]["icon"]), ("Foghorn", "bi-bell"))
        self.assertEqual(len(legend["grown"]), len(legend["rows"]) + 6)
        self.assertNotIn("post", [row["key"] for row in legend["silenced"] if row["section"] == "carriers"])
        self.assertIn("post", [row["key"] for row in legend["rows"] if row["section"] == "carriers"])

    def test_every_station_has_exactly_one_caption(self):
        self.assertEqual(probed()["captions"]["missing"], [])

    def test_negative_control_a_station_without_a_caption_or_a_caption_without_a_station_is_named(self):
        captions = probed()["captions"]
        self.assertEqual(captions["extra"], ["station:rope-walk"])
        self.assertEqual(captions["dropped"], ["caption:lighthouse"])


if __name__ == "__main__":
    unittest.main()
