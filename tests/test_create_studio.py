"""Exercise studio.py of kvb-create-studio offline: keys, cache, budget and interactions, without a renderer."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-create-studio" / "scripts" / "studio.py"
RENDER, STOP, REFUSED, FLATTEN, UNMEASURED = 0, 1, 2, 3, 4
LOOK = {"renderer": "three-1", "width": 1920, "height": 1080, "fps": 1, "settings": {}}
WIDE = {
    "id": "wide", "class": "room", "inputs": {"scene": "room.glb"}, "camera": {"pose": 1}, "lighting": {}, "animation": {},
    "seed": 7, "first": 1, "last": 120, "priority": 2, "fallback": "still",
}
STILL = {
    "id": "still", "class": "room", "inputs": {"scene": "room.glb"}, "camera": {"pose": 2}, "lighting": {}, "animation": {},
    "seed": 7, "first": 1, "last": 60, "priority": 9, "loop_tolerance": 0.5,
}
EPISODE = {
    "episode": {"name": "one", "minutes": 45}, "station": "a", "render": LOOK, "shots": [WIDE, STILL],
    "cues": [{"start": 0, "end": 30, "shot": "wide", "overlays": []}],
    "chapters": [{"title": "Start", "at": 0}, {"title": "Answer", "at": 100}], "interactions": [],
}
AT_THE_LIMIT = 150


def poses(*pairs: tuple[int, int]) -> dict:
    return {"poses": [{"frame": frame, "pose": {"z": z}} for frame, z in pairs]}


class StudioCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "room.glb").write_bytes(b"room")
        (self.root / "ledger").touch()
        self.source = copy.deepcopy(EPISODE)
        self.wide, self.still = self.source["shots"]
        self.measure(1)

    def measure(self, per_frame: float, **changes) -> None:
        sample = {
            "class": "room", "station": "a", "render": LOOK, "frames": 48, "segments": 1,
            "render_seconds": 48 * per_frame, "failed_seconds": 0, "overhead_seconds": 0, **changes,
        }
        (self.root / "rates").write_text(json.dumps({"samples": [sample]}), encoding="utf-8")

    def call(self, command: str, *args: str) -> subprocess.CompletedProcess:
        manifest = self.root / "episode.json"
        manifest.write_text(json.dumps(self.source), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), command, "--manifest", str(manifest), *args], capture_output=True, text=True, check=False)

    def files(self, *names: str) -> list[str]:
        return [part for name in names for part in (f"--{name}", str(self.root / name))]

    def plan(self, code: int) -> dict:
        done = self.call("plan", *self.files("rates", "ledger", "cache"))
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        return json.loads(done.stdout)

    def ordered(self, group: str) -> list[str]:
        return [part["key"] for part in self.plan(RENDER)["render"][group]]

    def keep(self, key: str, *evidence: str) -> subprocess.CompletedProcess:
        (self.root / "file.mp4").write_bytes(b"picture")
        return self.call("keep", *self.files("cache"), "--file", str(self.root / "file.mp4"), "--segment", key, *evidence)

    def record(self, key: str, seconds: float, result: str) -> dict:
        done = self.call("record", *self.files("ledger"), "--segment", key, "--seconds", str(seconds), "--result", result)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def keep_still(self) -> str:
        cues = self.source["cues"]
        self.source["cues"] = [{**cues[0], "shot": "still"}]
        key = self.ordered("regular")[0]
        done = self.keep(key, "--frames", "60", "--seam", "0.1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.source["cues"] = cues
        return key

    def refuses(self, words: str) -> None:
        done = self.call("check")
        self.assertEqual(done.returncode, REFUSED, done.stdout)
        self.assertIn(words, done.stderr)


class TestKeys(StudioCase):
    def test_equal_content_under_two_names_is_rendered_once(self):
        self.source["shots"].append({**self.wide, "id": "again", "priority": 5})
        self.source["cues"].append({"start": 30, "end": 60, "shot": "again", "overlays": []})
        self.assertEqual(len(self.ordered("regular")), 2)

    def test_a_longer_shot_keeps_its_finished_minutes(self):
        before = self.ordered("regular")
        self.wide["last"] = 180
        self.assertEqual(self.ordered("regular")[:2], before)

    def test_every_render_parameter_and_input_byte_changes_the_key(self):
        before = set(self.ordered("regular"))
        for name, value in (("camera", {"pose": 3}), ("lighting", {"warm": 1}), ("animation", {"wave": 1}), ("seed", 8)):
            with self.subTest(name=name):
                kept, self.wide[name] = self.wide[name], value
                self.assertTrue(before.isdisjoint(self.ordered("regular")))
                self.wide[name] = kept
        (self.root / "room.glb").write_bytes(b"other")
        self.assertTrue(before.isdisjoint(self.ordered("regular")))


class TestCache(StudioCase):
    def test_a_kept_segment_is_reused_and_a_damaged_one_is_not(self):
        first, second = self.ordered("regular")
        self.assertEqual(self.keep(first, "--frames", "60").returncode, 0)
        self.assertEqual(self.ordered("regular"), [second])
        next((self.root / "cache" / first).glob("picture*")).write_bytes(b"broken")
        answer = self.plan(RENDER)
        self.assertEqual(answer["damaged_segments"], [first])
        self.assertEqual({part["key"] for part in answer["render"]["regular"]}, {first, second})
        self.assertEqual(self.keep(first, "--frames", "60").returncode, 0)
        self.assertEqual(self.ordered("regular"), [second])

    def test_a_short_file_and_an_open_loop_are_refused(self):
        self.assertEqual(self.keep(self.ordered("regular")[0], "--frames", "59").returncode, REFUSED)
        self.source["cues"][0]["shot"] = "still"
        key = self.ordered("regular")[0]
        self.assertEqual(self.keep(key, "--frames", "60").returncode, REFUSED)
        self.assertEqual(self.keep(key, "--frames", "60", "--seam", "0.6").returncode, REFUSED)
        self.assertEqual(self.keep(key, "--frames", "60", "--seam", "0.5").returncode, 0)


class TestBudget(StudioCase):
    def test_without_a_matching_sample_only_a_sample_is_ordered(self):
        for changes in ({"station": "b"}, {"class": "close"}, {"frames": 47}, {"render": {**LOOK, "width": 1280}}):
            with self.subTest(**changes):
                self.measure(1, **changes)
                answer = self.plan(UNMEASURED)
                sample = answer["samples"][0]
                self.assertEqual((len(answer["samples"]), sample["class"], sample["shot"], sample["frames"]), (1, "room", "wide", 48))
                self.assertEqual(self.call("record", *self.files("ledger"), "--segment", sample["segment"], "--seconds", "1", "--result", "sample").returncode, 0)
                self.assertNotIn("render", answer)

    def test_without_time_left_not_even_a_sample_is_ordered(self):
        self.record(self.ordered("regular")[0], 21600, "failed")
        self.measure(1, station="b")
        self.assertEqual(self.plan(STOP)["samples"], [])

    def test_the_limit_holds_to_the_second_and_failed_tries_count(self):
        self.measure(AT_THE_LIMIT)
        key = self.ordered("regular")[0]
        self.record(key, 1, "failed")
        answer = self.plan(STOP)
        self.assertEqual(answer["render"], {"baking": [], "regular": []})
        self.assertEqual(answer["regular_seconds"]["worker_stop_after"], 21599)

    def test_failed_samples_and_overhead_raise_the_forecast(self):
        self.measure(AT_THE_LIMIT, failed_seconds=1)
        self.plan(STOP)
        self.measure(AT_THE_LIMIT, overhead_seconds=1)
        self.plan(STOP)

    def test_a_short_episode_gets_its_share_and_a_long_one_no_more(self):
        for minutes, limit in ((15, 7200), (45, 21600), (90, 21600)):
            with self.subTest(minutes=minutes):
                self.source["episode"]["minutes"] = minutes
                self.assertEqual(self.plan(RENDER)["regular_seconds"]["limit"], limit)

    def test_over_budget_the_verified_fallback_replaces_the_shot(self):
        self.keep_still()
        self.measure(AT_THE_LIMIT + 1)
        answer = self.plan(FLATTEN)
        self.assertEqual(answer["swaps"], {"wide": "still"})
        self.assertEqual(answer["render"]["regular"], [])

    def test_a_missing_ledger_is_no_empty_ledger(self):
        (self.root / "ledger").unlink()
        self.assertEqual(self.call("plan", *self.files("rates", "ledger", "cache")).returncode, REFUSED)


class TestBaking(StudioCase):
    def setUp(self):
        super().setUp()
        self.source["baking"] = {"limit_hours": 10, "shots": ["wide"]}
        self.measure(AT_THE_LIMIT + 1)

    def test_the_first_baking_has_its_own_limit(self):
        self.assertEqual(len(self.ordered("baking")), 2)
        self.source["baking"]["limit_hours"] = 6
        self.plan(STOP)

    def test_a_second_baking_counts_against_the_episode(self):
        key = self.ordered("baking")[0]
        self.assertEqual(self.record(key, 100, "ok")["kind"], "baking")
        self.wide["seed"] = 8
        answer = self.plan(RENDER)
        self.assertEqual([len(answer["render"][group]) for group in ("baking", "regular")], [1, 1])
        self.assertEqual(self.record(answer["render"]["regular"][0]["key"], 50, "failed")["kind"], "regular")
        spent = self.plan(RENDER)
        self.assertEqual((spent["baking_seconds"]["spent"], spent["regular_seconds"]["spent"]), (100, 50))


class TestDirection(StudioCase):
    def test_a_private_overlay_never_goes_to_the_station(self):
        self.source["cues"][0]["overlays"] = [{"file": "room.glb", "private": True}]
        self.refuses("private overlay")

    def test_a_board_move_holds_the_detail_and_returns(self):
        self.wide["move"] = "board"
        self.wide["camera"] = poses((1, 5), (50, 2), (52, 2), (120, 5))
        self.assertEqual(self.call("check").returncode, 0)
        self.wide["camera"] = poses((1, 5), (50, 2), (51, 2), (120, 5))
        self.refuses("holds the detail")
        self.wide["camera"] = poses((1, 5), (50, 2), (60, 2), (120, 4))
        self.refuses("where it began")

    def test_interactions_lead_somewhere(self):
        good = [
            {"kind": "choice", "at": 50, "question": "Which one?", "chapter": "Answer"},
            {"kind": "question", "at": 60, "from": "guest", "question": "And you?", "answer_at": 62},
            {"kind": "link", "at": 70, "url": "https://example.org/", "verified": "2026-01-31"},
        ]
        self.source["interactions"] = good
        self.assertEqual(self.call("check").returncode, 0)
        for place, change, words in (
            (0, {"at": 100}, "a chapter after"), (1, {"answer_at": 60}, "no answer"),
            (2, {"url": "http://example.org/"}, "https"), (2, {"verified": "soon"}, "YYYY-MM-DD"),
        ):
            with self.subTest(**change):
                self.source["interactions"] = [{**good[place], **change}]
                self.refuses(words)


if __name__ == "__main__":
    unittest.main()
