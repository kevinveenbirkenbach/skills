"""What one agent can do to the history of the others (requirement 452)."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import time
import unittest.mock
from pathlib import Path

from test_memory_history import ADA, BO, HISTORY, PROJECT, HistoryCase

OTHER = Path(".claude/projects/-home-bo-app/memory/bo.md")
BODY = base64.b64encode(hashlib.sha512(b"no key").digest() * 2).decode()[:128]
KEY = "\n".join(("-----BEGIN " + "PRIVATE KEY-----", BODY[:64], BODY[64:], "-----END " + "PRIVATE KEY-----", ""))


def module() -> object:
    spec = importlib.util.spec_from_file_location("kvb_test_history", HISTORY)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class LimitCase(HistoryCase):
    def setUp(self):
        super().setUp()
        self.history = module()
        self.nofollow = self.history.loaded(self.history.ORGANIZE / "nofollow.py")
        folder = self.state / "agents-council"
        folder.mkdir(parents=True)
        self.notes = self.history.History(self.home, folder)
        self.other = self.home / OTHER
        self.other.parent.mkdir(parents=True)

    def reasons(self) -> dict[str, str]:
        return {row["note"]: row["reason"] for row in self.status()["unread"]}

    def kept(self) -> set[str]:
        return set(self.notes.tree(self.notes.head()))


class TestLimits(LimitCase):
    def test_the_transcripts_of_a_project_are_read_once_for_all_its_changed_notes(self):
        self.run_history("run")
        paths = [self.note(f"n{number}.md", "one\n") for number in range(5)]
        self.run_history("run")
        for path in paths:
            path.write_text("two\n", encoding="utf-8")
        self.call(ADA, "Bash", command=f"cd memory && touch {' '.join(path.name for path in paths[1:])}")
        self.call(BO, "Write", file_path=str(paths[0]))
        with unittest.mock.patch.object(self.nofollow, "read_tail", side_effect=self.nofollow.read_tail) as reads, self.notes.locked():
            self.notes.keep("memory-history.json", self.notes.round({}))
        self.assertEqual(reads.call_count, 2)
        self.assertEqual([self.versions(path)[0][1] for path in paths], [BO, ADA, ADA, ADA, ADA])

    def test_a_round_cut_short_keeps_the_projects_it_came_to(self):
        self.note("trip.md", "text\n")
        self.other.write_text("other\n", encoding="utf-8")
        opened = self.nofollow.open_below

        def cut(root: Path, path: Path, *rest: int) -> int:
            if path == self.other:
                raise KeyboardInterrupt
            return opened(root, path, *rest)

        with unittest.mock.patch.object(self.nofollow, "open_below", side_effect=cut), self.assertRaises(KeyboardInterrupt), self.notes.locked():
            self.notes.round({})
        self.assertEqual(self.kept(), {str(PROJECT / "memory" / "trip.md")})

    def test_a_folder_with_too_many_notes_is_named_and_costs_neither_its_kept_notes_nor_the_others(self):
        self.note("z.md", "text\n")
        self.other.write_text("other\n", encoding="utf-8")
        self.run_history("run")
        for number in range(2100):
            self.note(f"n{number:04}.md", "x")
        self.other.write_text("newer\n", encoding="utf-8")
        self.run_history("run")
        folder = str(PROJECT / "memory")
        self.assertEqual(self.reasons(), {folder: "this memory folder holds more than the history takes"})
        self.assertEqual((f"{folder}/z.md" in self.kept(), len(self.versions(self.other)), len(self.kept())), (True, 2, 2002))

    def test_large_empty_files_cost_no_time_and_are_named(self):
        for number in range(12):
            with self.note(f"big{number}.md", "").open("r+b") as file:
                file.truncate(60_000_000)
        self.note("trip.md", "text\n")
        self.run_history("run")
        self.assertEqual((len(self.reasons()), self.kept()), (12, {str(PROJECT / "memory" / "trip.md")}))

    def test_a_path_too_long_for_the_copies_is_named_and_the_other_notes_are_kept(self):
        deep = "/".join(["d" * 250] * 5)
        self.note(f"{deep}/a.md", "text\n")
        self.note("trip.md", "text\n")
        self.run_history("run")
        folder = str(PROJECT / "memory" / "/".join(["d" * 250] * 4))
        self.assertEqual((self.reasons(), self.kept()), ({folder: "the path is too long"}, {str(PROJECT / "memory" / "trip.md")}))

    def test_a_folder_nobody_can_read_deletes_no_note(self):
        self.note("d/a.md", "text\n")
        self.run_history("run")
        shut, listed = self.memory / "d", os.scandir
        with unittest.mock.patch.object(os, "scandir", side_effect=lambda path: listed(path) if Path(path) != shut else self.fail_to_read(path)), self.notes.locked():
            status = self.notes.round({})
        self.assertEqual([(row["note"], row["reason"]) for row in status["unread"]], [(str(PROJECT / "memory" / "d"), "Permission denied")])
        self.assertEqual(self.kept(), {str(PROJECT / "memory" / "d" / "a.md")})

    @staticmethod
    def fail_to_read(path: str) -> None:
        raise PermissionError(13, "Permission denied", str(path))


class TestFindings(LimitCase):
    def test_a_status_from_before_a_cut_round_hides_no_finding(self):
        self.note("trip.md", "text\n")
        self.run_history("run")
        file = self.state / "agents-council" / "memory-history.json"
        older = file.read_text(encoding="utf-8")
        self.note("trip.md", KEY)
        self.run_history("run")
        held = self.status()["held"]
        file.write_text(older, encoding="utf-8")
        self.run_history("run")
        self.assertEqual((self.status()["held"], {row["name"] for row in held}), (held, {"private-key"}))

    def test_an_unchanged_note_is_judged_once_until_the_rules_change(self):
        self.note("trip.md", KEY)
        self.note("plain.md", "text\n")
        self.run_history("run")
        self.note("plain.md", "newer\n")
        with unittest.mock.patch.object(self.notes, "held", side_effect=self.notes.held) as judged, self.notes.locked():
            first = self.notes.round({})
        self.assertEqual(([call.args[0] for call in judged.call_args_list], len(first["held"])), ([str(PROJECT / "memory" / "plain.md")], 4))
        self.notes.keep("memory-history.json", {**first, "rules": "older", "held": []})
        with self.notes.locked():
            self.assertEqual(self.notes.round({})["held"], first["held"])

    def test_the_body_of_a_key_counts_without_its_first_and_last_line_and_a_public_key_or_a_digest_does_not(self):
        body = KEY.splitlines()[1]
        public = f"ssh-ed25519 AAAA{BODY[:64]} ada@laptop"
        for text, names in ((body, ["private-key"]), (f"> {body}", ["private-key"]), (public, []), ("a1" * 32, []), (f"sha384-{body}", [])):
            with self.subTest(text=text):
                self.assertEqual([row["name"] for row in self.notes.held("n.md", text.encode())], names)

    def test_one_long_line_is_judged_in_time(self):
        for word, size in (("token", 60_000), ("eyJ", 300_000), ("secret" + "=" * 9, 300_000), ("x://", 300_000)):
            with self.subTest(word=word):
                started = time.monotonic()
                self.notes.held("n.md", (word * size)[:size].encode())
                self.assertLess(time.monotonic() - started, 3)


class TestStatus(LimitCase):
    def test_a_damaged_status_is_built_anew_by_the_next_round(self):
        self.note("trip.md", KEY)
        self.run_history("run")
        held = self.status()["held"]
        for text in ("{", "[]", ""):
            with self.subTest(text=text):
                (self.state / "agents-council" / "memory-history.json").write_text(text, encoding="utf-8")
                self.run_history("run")
                self.assertEqual((self.status()["held"], self.status()["notes"]), (held, 1))

    def test_a_status_that_does_not_reach_the_disk_replaces_nothing(self):
        self.notes.keep("memory-history.json", {"at": 1})
        before = sorted((self.state / "agents-council").iterdir())
        with unittest.mock.patch.object(os, "fsync", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            self.notes.keep("memory-history.json", {"at": 2})
        self.assertEqual((self.status(), sorted((self.state / "agents-council").iterdir())), ({"at": 1}, before))


class TestUnkept(LimitCase):
    NAME = str(PROJECT / "memory" / "trip.md")

    def test_a_note_too_large_for_the_history_stays_and_is_named_while_the_others_come_back(self):
        path, other = self.note("trip.md", "right\n"), self.note("other.md", "right\n")
        self.run_history("run")
        commit = self.notes.head()
        files = self.history.loaded(self.history.FILES)
        for size, reason in ((self.nofollow.READ_LIMIT + 1, "File too large; "), (files.FOLDER_BYTES + 1, "")):
            with self.subTest(size=size):
                other.write_text("wrong\n", encoding="utf-8")
                with path.open("wb") as file:
                    file.truncate(size)
                for given in ((commit,), (commit, str(path))):
                    said = self.refused_history("back", *given)
                    self.assertIn(f"trip.md' stays as it is: {reason}the history does not hold what stands there", said)
                    self.assertEqual((path.stat().st_size, len(said.splitlines())), (size, 1))
                self.assertEqual(other.read_text(encoding="utf-8"), "right\n")

    def test_a_text_written_between_the_round_and_the_write_stays_and_is_kept(self):
        path, new = self.note("trip.md", "right\n"), self.memory / "new.md"
        self.run_history("run")
        commit = self.notes.head()
        path.write_text("wrong\n", encoding="utf-8")
        new.write_text("new\n", encoding="utf-8")
        keep, late = self.notes.keep, ["late\n"]

        def kept(name: str, content: dict) -> None:
            keep(name, content)
            if late:
                text = late.pop()
                path.write_text(text, encoding="utf-8")
                new.write_text(text, encoding="utf-8")

        with unittest.mock.patch.object(self.notes, "keep", side_effect=kept), self.notes.locked():
            written, failed = self.notes.back(commit, None)
        self.assertEqual((written, sorted(failed)), ([], [str(PROJECT / "memory" / "new.md"), self.NAME]))
        self.assertEqual((path.read_text(encoding="utf-8"), new.read_text(encoding="utf-8")), ("late\n", "late\n"))
        self.assertEqual(self.run_history("show", self.notes.head(), str(path)), "late\n")

    def test_a_note_of_a_crowded_folder_that_differs_is_named_and_one_that_stands_is_not_written_again(self):
        path, same = self.note("trip.md", "right\n"), self.note("same.md", "right\n")
        self.run_history("run")
        commit, before = self.notes.head(), same.stat().st_ino
        path.write_text("wrong\n", encoding="utf-8")
        with unittest.mock.patch.object(self.history.loaded(self.history.FILES), "FOLDER_FILES", 0), self.notes.locked():
            written, failed = self.notes.back(commit, None)
        self.assertEqual((written, list(failed)), ([], [self.NAME]))
        self.assertEqual((path.read_text(encoding="utf-8"), same.stat().st_ino), ("wrong\n", before))


class TestComingBack(LimitCase):
    def test_what_another_process_writes_over_a_note_just_brought_back_does_not_count_as_brought_back(self):
        path = self.note("trip.md", "right\n")
        self.run_history("run")
        commit = self.notes.head()
        self.note("trip.md", "wrong\n")
        replace = self.nofollow.replace

        def raced(*args: object) -> None:
            replace(*args)
            path.write_text("other\n", encoding="utf-8")

        with unittest.mock.patch.object(self.nofollow, "replace", side_effect=raced), self.notes.locked():
            self.notes.back(commit, str(PROJECT / "memory" / "trip.md"))
        self.assertEqual([agent for _, agent in self.versions(path)], ["unknown", "unknown", "as found"])

    def test_a_note_in_the_place_of_a_folder_is_a_living_note_with_its_own_versions_only(self):
        self.note("x.md/b.md", "inner\n")
        self.run_history("run")
        (self.memory / "x.md" / "b.md").unlink()
        (self.memory / "x.md").rmdir()
        self.note("x.md", "outer\n")
        self.run_history("run")
        rows = self.notes.versions(str(PROJECT / "memory" / "x.md"))
        self.assertEqual([row["gone"] for row in rows], [False])
        self.assertEqual([row["gone"] for row in self.notes.versions(str(PROJECT / "memory" / "x.md" / "b.md"))], [True, False])

    def test_a_note_comes_back_into_the_place_of_an_empty_folder_and_under_the_longest_name(self):
        names = ("a.md", f"{'n' * 252}.md", "b.md")
        for name in names:
            self.note(name, "text\n")
        self.run_history("run")
        commit = self.notes.head()
        for name in names:
            (self.memory / name).unlink()
        (self.memory / "a.md").mkdir()
        self.note("b.md/inner.md", "kept\n")
        said = self.refused_history("back", commit)
        self.assertEqual([(self.memory / name).is_file() for name in names], [True, True, False])
        self.assertIn("b.md' stays as it is: Directory not empty", said)
        self.assertEqual(json.loads(json.dumps(self.reasons())), {})


if __name__ == "__main__":
    unittest.main()
