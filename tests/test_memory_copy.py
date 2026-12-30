from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import unittest.mock
from pathlib import Path
from types import ModuleType

from test_memory_history import REPO_ROOT, HistoryCase

BACKUP = REPO_ROOT / "skills" / "kvb-dream" / "scripts" / "backup.py"
STUB = REPO_ROOT / "tests" / "fixtures" / "stubs" / "notes" / "secret-tool.sh"
DAY = 24 * 3600
SET = ("set", "--hours", "24", "--daily", "7", "--weekly", "4", "--monthly", "12")


def backup_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_test_backup", BACKUP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def named(targets: tuple[Path | str, ...]) -> list[str]:
    return [part for target in targets for part in ("--target", str(target))]


@unittest.skipUnless(shutil.which("restic"), "no restic")
class CopyCase(HistoryCase):
    def setUp(self):
        super().setUp()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.path = f"{self.bin}:{os.environ['PATH']}"
        (self.bin / "secret-tool").symlink_to(STUB)
        self.target = self.home / "disk" / "notes"
        self.target.parent.mkdir()
        self.folder = self.state / "agents-council"

    def run_backup(self, *args: str) -> None:
        self.backup_ended(0, self.path, *args)

    def backup_ended(self, code: int, path: str, *args: str) -> str:
        """Args:
            path: the PATH it is started with.

        Returns:
            What backup.py says when it ends with code.
        """
        env = {"HOME": str(self.home), "XDG_STATE_HOME": str(self.state), "PATH": path}
        done = subprocess.run([sys.executable, "-I", str(BACKUP), *args], env=env, capture_output=True, text=True, timeout=110, check=False)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stderr

    def set_copy(self, *targets: Path | str, more: tuple[str, ...] = ()) -> None:
        self.run_backup(*SET, *more, *named(targets))

    def refused_copy(self, *targets: Path | str) -> str:
        return self.backup_ended(2, self.path, *SET, *named(targets))

    def row(self, target: Path | None = None) -> dict:
        return json.loads((self.folder / "memory-copy.json").read_text(encoding="utf-8"))[str(target or self.target)]

    def later(self, seconds: int, *keys: str) -> None:
        """Args:
            seconds: how far.
            keys: the times of every status row to move into the past.
        """
        file = self.folder / "memory-copy.json"
        rows = json.loads(file.read_text(encoding="utf-8"))
        for row in rows.values():
            row |= {key: row[key] - seconds for key in keys if key in row}
        file.write_text(json.dumps(rows), encoding="utf-8")

    def size(self) -> int:
        return sum(path.stat().st_size for path in self.target.rglob("*") if path.is_file())

    def restic(self, *args: str) -> bytes:
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "RESTIC_PASSWORD_FILE": str(self.home / "keyring")}
        return subprocess.run(["restic", "--repo", str(self.target), "--no-cache", *args], env=env, capture_output=True, check=True).stdout


class TestLedgers(CopyCase):
    def test_the_circles_and_releases_come_back_from_the_copy_and_a_circle_that_is_gone_is_gone_there(self):
        self.note("one.md", "one\n")
        self.run_history("run")
        circles = {"core": {"name": "Core", "agents": ["Ada"], "people": [], "circles": []}}
        (self.folder / "memory-circles.json").write_text(json.dumps(circles), encoding="utf-8")
        self.set_copy(self.target)
        self.run_backup("run")
        self.assertEqual(json.loads(self.restic("dump", "latest", "/memory-circles.json")), circles)
        (self.folder / "memory-circles.json").unlink()
        (self.folder / "memory-releases.json").write_text("{}", encoding="utf-8")
        self.later(DAY, "copied")
        self.run_backup("run")
        names = self.restic("ls", "latest").decode().split()
        self.assertEqual(("/memory-circles.json" in names, "/memory-releases.json" in names), (False, True))


    def test_a_good_copy_passes_whichever_of_its_notes_is_compared(self):
        self.note("one.md", "one\n")
        self.run_history("run")
        for name in ("memory-circles.json", "memory-releases.json"):
            (self.folder / name).write_text("{}", encoding="utf-8")
        self.set_copy(self.target)
        self.run_backup("run")
        backup = backup_module()
        copies = backup.Copies(backup.loaded_history().History(self.home, self.folder), DAY)
        for pick in (min, max):
            with self.subTest(pick=pick.__name__), unittest.mock.patch.dict(os.environ, {"HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}"}), unittest.mock.patch.object(backup.random, "choice", pick):
                self.assertEqual(copies.problem(str(self.target)), "")


class TestSilentTarget(HistoryCase):
    def setUp(self):
        super().setUp()
        (self.home / "restic").symlink_to(STUB.with_name("restic-hangs.sh"))
        self.backup = backup_module()
        folder = self.home / "state"
        folder.mkdir()
        self.copies = self.backup.Copies(self.backup.loaded_history().History(self.home, folder), DAY)

    def test_a_silent_target_is_asked_once_when_it_is_set_and_said_at_the_next_run(self):
        target = "sftp:backup.example:/notes"
        self.copies.history.keep("memory-backup.json", {"hours": 24, "paused": False, "targets": [{"target": target, "since": 0}, {"target": f"{target}2", "since": 0}]})
        started = time.monotonic()
        with unittest.mock.patch.dict(os.environ, {"PATH": f"{self.home}:{os.environ['PATH']}"}), unittest.mock.patch.object(self.backup, "ANSWER", 1):
            with self.assertRaisesRegex(ChildProcessError, "no answer within 1 seconds"), unittest.mock.patch.object(self.copies, "restic", side_effect=self.copies.restic) as asked:
                self.copies.opened(target)
            self.copies.run()
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(asked.call_count, 1)
        self.assertEqual({row["away"] for row in self.copies.history.read("memory-copy.json").values()}, {"no answer within 1 seconds"})

    def test_a_target_that_drops_out_during_its_check_is_away_and_one_that_answers_is_damaged(self):
        lost = ChildProcessError("connection lost")
        for answer, found in ((lost, {"away": "connection lost"}), (b"", {"tried": DAY, "problem": "the check failed: connection lost"})):
            with self.subTest(found=found), unittest.mock.patch.object(self.copies, "restic", side_effect=[b"", lost, answer]):
                self.assertEqual(self.copies.served("/disk", {"copied": DAY}, {"hours": 24}, self.copies.stage), found)

    def test_a_target_whose_copy_ends_without_a_summary_costs_no_other_target_its_copy(self):
        def answered(target: str, command: str, *_args: str, **_limit: float) -> bytes:
            return {"/odd": b"odd\n", "/silent": b"", "/disk": b'{"data_added": 3}\n'}[target] if command == "backup" else b""

        targets, history = ("/odd", "/silent", "/disk"), self.copies.history
        history.keep("memory-backup.json", {"hours": 24, "daily": 7, "weekly": 4, "monthly": 12, "paused": False, "targets": [{"target": target, "since": 0} for target in targets]})
        history.keep("memory-copy.json", {target: {"tried": DAY} for target in targets})
        with unittest.mock.patch.object(self.copies, "restic", side_effect=answered):
            self.copies.run()
        rows = history.read("memory-copy.json")
        self.assertEqual((rows["/disk"]["copied"], rows["/disk"]["added"]), (DAY, 3))
        for target in ("/odd", "/silent"):
            self.assertIn("no summary of the copy", rows[target]["away"])
            self.assertNotIn("copied", rows[target])

    def test_a_target_that_gives_no_answer_is_said_and_nothing_of_the_try_runs_on(self):
        copies, started = self.copies, time.monotonic()
        with unittest.mock.patch.dict(os.environ, {"PATH": f"{self.home}:{os.environ['PATH']}"}), self.assertRaisesRegex(ChildProcessError, "no answer within 1 seconds"):
            copies.restic("sftp:backup.example:/notes", "cat", "config", limit=1)
        self.assertLess(time.monotonic() - started, 20)


class TestCopy(CopyCase):
    def test_the_copy_holds_neither_text_nor_names_in_the_clear_and_the_key_brings_the_note_back(self):
        path = self.note("Café-plan.md", "The train leaves at seven.\n" * 40)
        self.run_history("run")
        self.set_copy(self.target)
        self.run_backup("run")
        written = b"".join(file.read_bytes() for file in self.target.rglob("*") if file.is_file())
        names = "".join(str(file.relative_to(self.target)) for file in self.target.rglob("*"))
        for clear in ("Café", "The train", "-home-ada-app", ".claude"):
            with self.subTest(clear=clear):
                self.assertNotIn(clear.encode(), written)
                self.assertNotIn(clear, names)
        row = self.row()
        self.assertEqual((row["away"], row["problem"], row["copied"] == row["checked"]), ("", "", True))
        self.assertEqual(self.restic("dump", "latest", f"/{path.relative_to(self.home)}"), path.read_bytes())

    def test_a_note_with_a_path_too_long_for_the_copy_stops_no_copy_of_the_others(self):
        room = 4080 - len(os.fsencode(self.memory))
        self.note(f"{'/'.join(['d' * 250] * (room // 251))}/{'n' * (room % 251)}.md", "far\n")
        self.note("trip.md", "text\n")
        self.run_history("run")
        self.set_copy(self.target)
        self.run_backup("run")
        self.assertEqual((self.row()["away"], b"trip.md" in self.restic("ls", "latest")), ("", True))

    def test_a_copy_after_one_changed_note_writes_less_than_a_tenth_of_the_first(self):
        notes = [self.note(f"note-{number}.md", "".join(f"{number} {line} {os.urandom(24).hex()}\n" for line in range(150))) for number in range(40)]
        self.run_history("run")
        self.set_copy(self.target)
        empty = self.size()
        self.run_backup("run")
        first = self.size()
        notes[3].write_text("changed\n", encoding="utf-8")
        self.run_history("run")
        self.later(DAY, "copied")
        self.run_backup("run")
        self.assertGreater(self.size(), first)
        self.assertLess(self.size() - first, (first - empty) / 10)
        self.assertEqual(self.row()["commit"], self.status()["commit"])

    def test_a_note_with_a_secret_or_one_the_check_cannot_read_never_reaches_the_copy_even_once_it_was_there(self):
        fine, bad = self.note("fine.md", "fine\n"), self.note("bad.md", "fine\n")
        self.note("picture.md", "a\0b")
        self.run_history("run")
        self.set_copy(self.target)
        self.run_backup("run")
        bad.write_text("token ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8\n", encoding="utf-8")
        self.run_history("run")
        self.later(DAY, "copied")
        self.run_backup("run")
        listed = [Path(line).name for line in self.restic("ls", "latest").decode().splitlines()]
        self.assertIn(fine.name, listed)
        self.assertNotIn(bad.name, listed)
        self.assertNotIn("picture.md", listed)
        self.assertEqual([Path(row["note"]).name for row in self.status()["held"]], ["bad.md", "picture.md"])

    def test_a_flipped_byte_in_the_copy_is_found_and_said_until_the_copy_is_whole_again(self):
        self.note("a.md", os.urandom(4000).hex())
        self.run_history("run")
        self.set_copy(self.target)
        self.run_backup("run")
        pack = max((self.target / "data").rglob("*"), key=lambda path: path.stat().st_size if path.is_file() else 0)
        whole = pack.read_bytes()
        pack.chmod(0o600)
        pack.write_bytes(whole[:60] + bytes([whole[60] ^ 1]) + whole[61:])
        self.run_backup("run")
        self.assertEqual(self.row()["problem"], "")
        self.later(7 * DAY, "tried", "checked")
        checked = self.row()["checked"]
        self.run_backup("run")
        self.assertIn("the check failed", self.row()["problem"])
        self.assertEqual(self.row()["checked"], checked)
        pack.write_bytes(whole)
        self.later(DAY, "tried")
        self.run_backup("run")
        self.assertEqual(self.row()["problem"], "")

    def test_only_the_states_the_operator_keeps_stay(self):
        path = self.note("a.md", "0\n")
        self.run_history("run")
        self.run_backup("set", "--hours", "1", "--daily", "1", "--weekly", "1", "--monthly", "1", "--target", str(self.target))
        for number in range(3):
            path.write_text(f"{number}\n", encoding="utf-8")
            self.run_history("run")
            self.run_backup("run")
            self.later(DAY, "copied")
        self.assertEqual(len(json.loads(self.restic("snapshots", "--json"))), 1)


class TestSetting(CopyCase):
    def test_a_target_that_cannot_be_written_is_refused_with_the_reason_and_nothing_is_stored(self):
        file = self.home / "file"
        file.touch()
        for target, reason in ((self.home / "unplugged" / "notes", "is the disk mounted"), (file, "not a directory")):
            with self.subTest(target=target.name):
                self.assertIn(reason, self.refused_copy(self.target, target))
                self.assertFalse((self.folder / "memory-backup.json").exists())
        self.assertFalse((self.home / "unplugged").exists())

    def test_without_a_target_the_history_goes_on_and_nothing_is_copied(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        self.run_backup("run")
        self.set_copy()
        self.run_backup("run")
        self.assertEqual((len(self.versions(path)), (self.home / "keyring").exists()), (1, False))

    def test_the_settings_hold_for_the_next_run_and_a_pause_copies_nothing(self):
        self.note("a.md", "one\n")
        self.run_history("run")
        self.set_copy(self.target, more=("--paused",))
        self.run_backup("run")
        self.assertFalse((self.folder / "memory-copy.json").exists())
        self.set_copy(self.target)
        self.run_backup("run")
        self.assertTrue(self.row()["copied"])

    def test_a_disk_that_is_not_plugged_in_is_no_fault_and_gets_its_copy_at_the_next_run(self):
        self.note("a.md", "one\n")
        self.run_history("run")
        self.set_copy(self.target)
        away = self.target.rename(self.home / "away")
        self.run_backup("run")
        self.assertTrue(self.row()["away"])
        self.assertNotIn("copied", self.row())
        self.assertFalse(self.target.exists())
        away.rename(self.target)
        self.run_backup("run")
        self.assertEqual((self.row()["away"], self.row()["problem"]), ("", ""))

    def test_a_key_that_is_gone_is_never_replaced_by_a_new_one(self):
        self.set_copy(self.target)
        (self.home / "keyring").unlink()
        self.assertIn("does not give the key", self.refused_copy(self.target, self.home / "disk" / "second"))
        self.assertFalse((self.home / "keyring").exists())

    def test_a_machine_without_restic_is_told_so(self):
        for tool in ("bash", "cat", "env"):
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.assertIn("restic is not installed", self.backup_ended(2, str(self.bin), *SET, *named((self.target,))))


if __name__ == "__main__":
    unittest.main()
