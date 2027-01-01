from __future__ import annotations

import fcntl
import json
import os
import sys
import time
import unittest
import unittest.mock
import zipfile
from pathlib import Path

from _cloud_waiting_case import WAITING, number_of
from cloud_support import listed
from hub_support import HUB
from test_cloud_calls import PATCH, TimerCase, listing, sealed
from test_cloud_round import DOOR

sys.path[:0] = [str(HUB / "client")]
import cloudlines
import cloudpart_shelf
import cloudpart_store
import cloudparts
import cloudquick
import cloudshelf
import cloudunpack

FOUND = "s3cr3tV4lu3Xy7Qz9Lm2Kp8"
LEAK = f'password = "{FOUND}"'
ORDER = {"owner": "Cosmos", "repository": "o/r", "branch": "feature/walle-tv", "base": "1" * 40, "skills": "2" * 40}
REPORT = {"tests": {"passed": 9, "failed": 1, "failed_before": 1, "skipped": 0}, "checks": {"static": "passed", "quality": "not run"}, "e2e": "line", "private": True}


class ShelfCase(TimerCase):
    """The timer with the shelf between the store and the calls."""

    def setUp(self):
        super().setUp()
        kept = unittest.mock.patch.dict(cloudparts.PARTS, {cloudpart_store.STORE: cloudpart_store.run, cloudpart_shelf.SHELF: cloudpart_shelf.run, "cloud-calls.json": cloudparts.PARTS["cloud-calls.json"]}, clear=True)
        kept.start()
        self.addCleanup(kept.stop)
        self.agents["walle-tv"] = listed("walle-tv", owner="Cosmos")
        self.said("walle-tv", "Do it.")

    def order(self, **more: str) -> None:
        (self.folder / "walle-tv.json").write_text(json.dumps({"topic": "walle-tv", "number": number_of("walle-tv"), **ORDER, **more}), encoding="utf-8")

    def handed(self, version: int, parts: dict[str, str], **more: object) -> Path:
        """Returns:
            The package that lies in the store, with parts beside its profile and its seal.
        """
        whole = {"commits.patch": PATCH, **parts}
        profile = json.dumps({"norm": 2, "topic": "walle-tv", "version": version, "state": "ready", "questions": 0, "files": listing(whole), **ORDER, **REPORT, **more})
        return self.pack(f"walle-tv-20261225-{version:04}.zip", {"package.json": profile, "package.mac": sealed(profile, number_of("walle-tv")), **whole})

    def shelf(self) -> dict:
        return self.held(cloudpart_shelf.SHELF)

    def texts(self) -> dict:
        return json.loads((self.home / DOOR / cloudpart_shelf.FOLDER / "walle-tv.json").read_text(encoding="utf-8"))

    def released(self, *fingerprints: str) -> None:
        (self.board.parent / cloudlines.LINES).write_text(json.dumps({"stopped": False, "released": dict.fromkeys(fingerprints, "d-1"), "standing": {}, "answers": []}), encoding="utf-8")


class TestQuick(ShelfCase):
    """The light run between two runs of the timer."""

    def run_quick(self) -> None:
        self.assertEqual(cloudquick.main(["--out", str(self.home / DOOR), "--council", str(self.council), "--cloudstat", str(WAITING.with_name("cloudstat.py"))]), 0)

    def test_it_fetches_a_finished_package_and_calls_its_line_and_nothing_else_runs(self):
        self.handed(1, {"HANDOVER.md": "fine"})
        others = unittest.mock.Mock(side_effect=AssertionError)
        with unittest.mock.patch.dict(cloudparts.PARTS, {"cloud-rules.json": others}):
            self.run_quick()
        self.assertEqual((self.shelf()["packages"]["walle-tv"]["version"], len(self.posts()), others.call_count), (1, 1, 0))

    def test_it_leaves_the_turn_to_whatever_holds_the_parts_already(self):
        self.handed(1, {"HANDOVER.md": "fine"})
        for how in (fcntl.LOCK_EX, fcntl.LOCK_SH):
            with cloudparts.alone(self.home / DOOR, how):
                self.run_quick()
            self.assertEqual(((self.home / DOOR / cloudpart_shelf.SHELF).exists(), self.posts()), (False, []))
        self.run_quick()
        self.assertEqual(len(self.posts()), 1)

    def test_its_timer_leaves_a_package_no_three_minutes(self):
        units = HUB / "client" / "units"
        timer = (units / "packages.timer").read_text(encoding="utf-8")
        self.assertIn("OnCalendar=*-*-* *:00/2:00\n", timer)
        self.assertIn("client/cloudquick.py --out ", (units / "packages.service").read_text(encoding="utf-8"))


class TestShelf(ShelfCase):
    def test_a_private_part_too_large_to_compare_an_answer_with_is_not_kept_and_reads_like_too_many_questions(self):
        name = self.handed(1, {"PRIVATE.md": "a" * (cloudshelf.READ + 1)}).name
        asked = self.handed(2, {"QUESTIONS.md": "a" * (cloudshelf.SHOWN + 1)}).name
        self.turn()
        held = self.held(cloudpart_store.STORE)
        self.assertEqual((held["packages"], held["names"][name]["proven"], held["names"][asked]["proven"]), ({}, True, True))
        self.assertEqual(held["names"][name]["trouble"], held["names"][asked]["trouble"])

    def test_other_files_under_the_seal_of_a_package_the_operator_let_through_count_as_no_package(self):
        first = self.handed(1, {"HANDOVER.md": LEAK})
        self.turn()
        self.released(self.shelf()["packages"]["walle-tv"]["fingerprint"])
        with zipfile.ZipFile(first) as package:
            parts = {name: package.read(name).decode("utf-8") for name in package.namelist()}
        changes = ({"HANDOVER.md": f"{LEAK} and one more"}, {"notes/run.md": "one more"}, {"notes/": "one more"}, {"HANDOVER.md": ""})
        names = [self.pack(f"walle-tv-20261225-{number}.zip", {**parts, **changed}).name for number, changed in enumerate(changes, 1301)]
        self.turn()
        said = self.held(cloudpart_store.STORE)["names"]
        self.assertEqual([bool(said[name]["trouble"]) for name in (*names, first.name)], [True, True, True, True, False])
        self.assertEqual([said[name]["proven"] for name in names], [False] * 4)
        self.assertEqual(self.texts()["handover"], LEAK)

    def test_the_shelf_holds_the_report_the_handover_the_questions_and_the_files_and_never_the_private_part(self):
        patch = f"{PATCH}@@ -1 +1,2 @@\n-old\n+new\n+++ more\n-- \n2.1\n"
        self.handed(3, {"HANDOVER.md": "# Done\nThe login.", "QUESTIONS.md": "# Asked\n## Port 80 or 443?\nI took 443.\n\n## Which colour?\n", "PRIVATE.md": "the hole is in login.py", "commits.patch": patch})
        self.turn()
        row, texts = self.shelf()["packages"]["walle-tv"], self.texts()
        self.assertEqual({name: row[name] for name in ("version", "state", "owner", "repository", "branch", "held", *REPORT)}, {"version": 3, "state": "ready", **{name: ORDER[name] for name in ("owner", "repository", "branch")}, "held": [], **REPORT})
        self.assertEqual(texts["handover"], "# Done\nThe login.")
        self.assertEqual(texts["questions"], [{"title": "Port 80 or 443?", "text": "I took 443."}, {"title": "Which colour?", "text": ""}])
        self.assertEqual((texts["files"], texts["patch"], texts["more"]), ([{"path": "src/login.py", "added": 2, "removed": 1}], patch, []))
        self.assertNotIn("the hole", json.dumps([self.shelf(), texts]))

    def test_a_report_in_other_words_than_those_of_the_norm_is_left_out(self):
        self.handed(1, {}, e2e=LEAK, checks={"static": LEAK, "quality": "failed", "medusa": ["passed"], "lenses": "not run"})
        self.turn()
        row = self.shelf()["packages"]["walle-tv"]
        self.assertEqual((row["e2e"], row["checks"]), ("", {"quality": "failed", "lenses": "not run"}))

    def test_a_package_of_the_old_shape_and_a_refused_one_are_listed_with_their_reason(self):
        self.pack("walle-tv-20261225-0100.zip", {"HANDOVER.md": "as before"})
        self.pack("walle-tv-20261225-0101.zip", {"package.json": "{}", "package.mac": "no"})
        self.turn()
        rows = {row["name"]: row for row in self.shelf()["refused"]}
        self.assertEqual({name: (row["topic"], row["old"]) for name, row in rows.items()}, {"walle-tv-20261225-0100.zip": ("walle-tv", True), "walle-tv-20261225-0101.zip": ("walle-tv", False)})
        self.assertIn("before the norm", rows["walle-tv-20261225-0100.zip"]["reason"])
        self.assertIn("does not prove", rows["walle-tv-20261225-0101.zip"]["reason"])
        self.assertEqual(self.shelf()["packages"], {})

    def test_a_package_that_names_another_owner_repository_branch_or_base_than_its_order_is_broken(self):
        self.order()
        for version, name in enumerate(ORDER, 1):
            self.handed(version, {}, **{name: "3" * 40})
        self.turn()
        reasons = [row["reason"] for row in reversed(self.shelf()["refused"])]
        self.assertEqual(sorted(reasons), sorted(f"package.json names another {name} than its order" for name in ORDER))
        self.assertEqual(self.posts(), [])
        self.handed(9, {})
        self.turn()
        self.assertEqual(self.shelf()["packages"]["walle-tv"]["version"], 9)

    def test_a_package_with_a_secret_is_held_the_place_is_named_and_its_line_is_called_once_it_is_lifted(self):
        self.handed(1, {"HANDOVER.md": "fine", "QUESTIONS.md": "## Port?\n", "notes/run.md": f"one\n{LEAK}\n", "commits.patch": f"{PATCH}@@ -1,2 +1,2 @@\n {LEAK}\n-old\n+{LEAK}\n"})
        self.turn()
        row = self.shelf()["packages"]["walle-tv"]
        self.assertEqual((sorted(row["held"]), row["lifted"]), (["commits.patch line 7: assigned-secret", "notes/run.md line 2: assigned-secret"], False))
        self.assertEqual((self.texts(), self.posts()), (cloudpart_shelf.EMPTY, []))
        self.assertFalse(Path(row["file"]).with_suffix(".questions.md").exists())
        self.assertNotIn(FOUND, json.dumps([self.held(name) for name in cloudparts.PARTS]))
        self.released(row["fingerprint"])
        self.turn()
        self.assertEqual((self.texts()["handover"], len(self.posts()), self.shelf()["packages"]["walle-tv"]["lifted"]), ("fine", 1, True))

    def test_a_secret_in_the_message_of_a_commit_is_found_and_one_the_repository_has_already_is_not(self):
        hunk = f"@@ -1,2 +1,2 @@\n {LEAK}\n-{LEAK}\n+new\n"
        for version, (message, held) in enumerate(((f"Subject: fix\n\n{LEAK}\n", True), (f"Subject: fix\n\n@@ see\n{LEAK}\n", True), (f"Subject: fix\n\n@@ -1 see\n {LEAK}\n", True), ("Subject: fix\n\nfine\n", False)), 1):
            self.handed(version, {"HANDOVER.md": "fine", "commits.patch": f"{message}{PATCH}{hunk}-- \n2.1\n"})
            self.turn()
            with self.subTest(message=message.partition(LEAK)[0]):
                self.assertEqual(bool(self.shelf()["packages"]["walle-tv"]["held"]), held)

    def test_without_the_program_that_looks_for_secrets_every_package_is_held(self):
        self.handed(1, {"HANDOVER.md": "fine"})
        with unittest.mock.patch.object(cloudshelf, "SCANNER", Path("gone.py")):
            self.turn()
        self.assertEqual((self.shelf()["packages"]["walle-tv"]["held"], self.posts()), ([cloudshelf.NO_SCANNER], []))

    def test_a_secret_on_a_long_line_is_found_and_one_behind_or_between_zero_bytes_too(self):
        file = self.home / "long.zip"
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("long.md", "x " * (cloudshelf.LINE_BYTES // 2 - 9) + LEAK)
            package.writestr("shot.png", b"\x89PNG\0\nmore\n" + LEAK.encode())
            package.writestr("wide.md", f"one\n{LEAK}\n".encode("utf-16"))
            package.writestr("commits.patch", f"Subject: x\0y\n\n{PATCH}@@ -1 +1,2 @@\n-a\0b\n+{LEAK}\n+{'x ' * cloudshelf.LINE_BYTES}{LEAK}\n {'x ' * cloudshelf.LINE_BYTES}{LEAK}\n")
            package.writestr("gap.bin", LEAK[:4].encode() + b"\0" * 3 * cloudshelf.LINE_BYTES + LEAK[4:].encode())
        with zipfile.ZipFile(file) as package:
            self.assertEqual(cloudshelf.leaking(package, Path(cloudpart_store.__file__).resolve().parents[2] / "skills"), [f"{place}: assigned-secret" for place in ("long.md line 1", "shot.png line 3", "wide.md line 2", "commits.patch line 8", "commits.patch line 9", "gap.bin line 1")])

    def test_a_secret_in_the_message_of_a_second_commit_without_a_signature_and_one_behind_an_empty_piece_are_found(self):
        file = self.home / "bare.zip"
        mail = f"From {'1' * 40} Mon Sep 17 00:00:00 2001\nSubject: [PATCH] two\n\n{LEAK}\n---\n"
        added = b"\0" * cloudshelf.LINE_BYTES + f"+{LEAK}\n".encode()
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("commits.patch", f"{PATCH}@@ -1 +1 @@\n-a\n+b\n{mail}{PATCH}@@ -1 +1 @@\n".encode() + added)
        with zipfile.ZipFile(file) as package:
            found = cloudshelf.leaking(package, Path(cloudpart_store.__file__).resolve().parents[2] / "skills")
        self.assertEqual(len(found), 2, found)

    def test_a_topic_with_more_versions_than_this_host_takes_loads_the_newest_ones_alone(self):
        with unittest.mock.patch.object(cloudpart_store, "VERSIONS", 2):
            for version in (1, 2, 3):
                os.utime(self.handed(version, {}), (time.time() + version,) * 2)
            self.turn()
        self.assertEqual([(row["name"], row["reason"]) for row in self.shelf()["refused"]], [("walle-tv-20261225-0001.zip", "the store holds 2 newer versions of its topic")])
        self.assertEqual(self.shelf()["packages"]["walle-tv"]["version"], 3)

    def test_a_path_that_leads_outside_a_link_and_a_package_that_grows_too_large_are_refused_and_named(self):
        link = zipfile.ZipInfo("notes/link")
        link.external_attr = 0o120777 << 16
        for version, (entry, words) in enumerate((("../over.md", "'../over.md', which leads outside"), ("/etc/over.md", "'/etc/over.md', which leads outside"), (link, "'notes/link', which leads outside, is a link"), ("notes/large.md", "it grows over ")), 1):
            file = self.handed(version, {"HANDOVER.md": "fine"})
            with zipfile.ZipFile(file, "a", zipfile.ZIP_DEFLATED) as package:
                package.writestr(entry, "x" * 9000)
            with self.subTest(words=words), unittest.mock.patch.object(cloudunpack, "LIMIT", 8000 if version == 4 else cloudunpack.LIMIT):
                self.turn()
                self.assertEqual((self.shelf()["packages"], self.posts()), ({}, []))
                (reason,) = (row["reason"] for row in self.shelf()["refused"] if row["name"] == file.name)
                self.assertIn(words, reason)

    def test_a_part_that_does_not_read_behind_twenty_places_and_questions_no_card_can_show_are_refused(self):
        torn = self.handed(1, {"HANDOVER.md": f"{LEAK}\n" * 21, "PRIVATE.md": "inner words"})
        torn.write_bytes(torn.read_bytes().replace(b"inner words", b"other words"))
        os.utime(torn, (time.time() + 1,) * 2)
        self.handed(2, {"HANDOVER.md": "fine", "QUESTIONS.md": f"## Which?\n{'a' * cloudshelf.SHOWN}"})
        self.turn()
        self.assertEqual(self.shelf()["packages"], {})
        self.assertEqual({row["name"][-8:-4]: row["reason"] for row in self.shelf()["refused"]}, {"0001": "the zip cannot be read", "0002": "QUESTIONS.md may hold 64 KB and PRIVATE.md 1 MB, and one of them is larger"})

    def test_a_package_over_the_limit_is_not_loaded(self):
        self.handed(1, {"HANDOVER.md": "fine"})
        with unittest.mock.patch.object(cloudunpack, "LIMIT", 300):
            self.turn()
        self.assertEqual((self.shelf()["packages"], [row["reason"] for row in self.shelf()["refused"]]), ({}, ["it holds more than 100 MB"]))

    def test_long_texts_are_cut_and_named_and_an_unchanged_package_is_not_read_again(self):
        self.handed(1, {"HANDOVER.md": "a" * (cloudshelf.SHOWN + 5)})
        self.turn()
        self.assertEqual((len(self.texts()["handover"]), self.texts()["more"]), (cloudshelf.SHOWN, ["HANDOVER.md"]))
        with unittest.mock.patch.object(cloudshelf, "shown", side_effect=AssertionError("read again")):
            self.turn()
        self.assertEqual(self.shelf()["error"], "")

    def test_a_file_of_the_hub_that_does_not_read_lifts_nothing_and_is_named(self):
        self.handed(1, {"notes/run.md": LEAK})
        (self.board.parent / cloudlines.LINES).write_text("{", encoding="utf-8")
        self.turn()
        self.assertEqual((self.posts(), self.shelf()["packages"]), ([], {}))
        self.assertIn("walle-tv: ", self.shelf()["error"])


if __name__ == "__main__":
    unittest.main()
