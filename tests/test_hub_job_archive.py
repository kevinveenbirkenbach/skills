from __future__ import annotations

import contextlib
import io
import itertools
import json
import os
import stat
import tempfile
import threading
import time
from pathlib import Path
from typing import NoReturn
from unittest import TestCase, main, mock

from hub_case import HubCase
from kvb_orchestrator import audit, ledger
from kvb_orchestrator.frozen import frozen
from kvb_orchestrator.jobs import ARCHIVED_AFTER, long_ended
from kvb_orchestrator.ledger import Archived

CHANGES = {
    "an open job changed": lambda held: held.change("2", {"told": True}),
    "an archived job changed": lambda held: held.change("1", {"told": True}),
    "an archived job removed": lambda held: held.remove("1"),
    "jobs of both files removed": lambda held: held.keep(lambda row: row["id"] in {"2", "4"}),
}


def fail() -> NoReturn:
    raise OSError("no space left on device")


def job(ident: str, age: float | None, **fields: object) -> dict:
    """Args:
        ident: its id.
        age: how many seconds longer ago than ARCHIVED_AFTER it ended, None
            for one that still runs.
    """
    ended = None if age is None else time.time() - ARCHIVED_AFTER - age
    return {"id": ident, "created": f"2026-01-01T00:00:0{ident}+00:00", "created_ts": 1.0, "task": f"work/{ident}", "command": "make", "directory": "/", "sha256": "", "code": None, "started": 1.0, "status": "running" if age is None else "done", "output": f"out \n\r\u2028 {ident}", "finished": ended, **fields}


class TestArchive(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "jobs.json"
        self.archive = Path(tmp.name) / "jobs-archive.jsonl"

    def start(self, *jobs: dict) -> Archived:
        if jobs:
            self.file.write_text(json.dumps({row["id"]: row for row in jobs}), encoding="utf-8")
        return Archived(self.file, long_ended)

    def stored(self) -> tuple[list[str], list[str]]:
        """Returns:
            The ids jobs.json holds and those of the archive's lines.
        """
        lines = self.archive.read_text(encoding="utf-8").split("\n") if self.archive.exists() else [""]
        self.assertEqual(lines.pop(), "")
        return sorted(json.loads(self.file.read_text(encoding="utf-8"))), [json.loads(line)["id"] for line in lines]

    def test_only_a_job_that_ended_longer_ago_than_the_set_age_moves_and_every_reader_still_sees_it(self):
        jobs = [job("1", 60), job("2", -60), job("3", None), job("4", 60, status="queued"), job("5", 0, finished=None)]
        held = self.start(*jobs)
        before = held.listed()
        held.change("2", {"told": True})
        self.assertEqual(self.stored(), (["2", "3", "4", "5"], ["1"]))
        for reader in (held, self.start()):
            self.assertEqual(reader.listed(), [{**row, **({"told": True} if row["id"] == "2" else {})} for row in before])
            self.assertEqual(reader.get("1"), jobs[0])
            with self.assertRaises(TypeError):
                reader.items["1"].update(told=True)
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)

    def test_an_archived_job_is_not_written_again_when_another_one_changes(self):
        held = self.start(job("1", 60), job("2", None))
        held.change("2", {"told": 1})
        inode, size = self.archive.stat().st_ino, self.archive.stat().st_size
        with mock.patch.object(ledger, "lines_of", wraps=ledger.lines_of) as written:
            held.change("2", {"told": 2})
            written.assert_not_called()
            held.change("2", {"status": "done", "finished": 1.0})
            written.assert_not_called()
            held.write(held.items)
            self.assertEqual([row["id"] for row in written.call_args.args[0]], ["2"])
        held.write(held.items)
        self.assertEqual(self.archive.stat().st_ino, inode)
        self.assertEqual(self.archive.read_bytes()[:size].count(b"\n"), 1)
        self.assertEqual(self.stored(), ([], ["1", "2"]))

    def test_a_change_and_a_removal_of_an_archived_job_outlive_a_restart_and_leave_one_line_each(self):
        held = self.start(job("1", 60), job("2", 60), job("3", 60))
        held.change("3", {"told": True})
        held.change("1", {"dismissed": True})
        held.remove("2")
        held.write(held.items)
        self.assertEqual(self.stored(), ([], ["3", "1"]))
        self.assertEqual([(row["id"], row.get("dismissed")) for row in self.start().listed()], [("1", True), ("3", None)])

    def test_a_clock_set_back_leaves_an_archived_job_where_it_is(self):
        held = self.start(job("1", 60), job("2", None))
        held.change("2", {"told": 1})
        with mock.patch.object(ledger.time, "time", return_value=10.0):
            held.change("2", {"told": 2})
        self.assertEqual(self.stored(), (["2"], ["1"]))

    def test_a_job_that_opens_again_is_kept_in_the_job_file_alone(self):
        held = self.start(job("1", 60), job("2", None))
        held.change("2", {"told": 1})
        held.change("1", {"status": "queued"})
        self.assertEqual(self.stored(), (["1", "2"], []))

    def crashed(self, module: object, step: str, at: int, change: str) -> tuple[Archived, list[dict], bool]:
        """Args:
            module: where step, a function a write calls, is looked up.
            at: how many calls of step still work before each one fails.
            change: a name of CHANGES.

        Returns:
            (the ledger the change was tried on, its records before, whether
            the change went through).
        """
        self.archive.unlink(missing_ok=True)
        held = self.start(job("1", 60), job("2", None), job("3", 60), job("4", 60))
        held.write(held.items)
        held.write({**held.items, "5": frozen(job("5", 60))})
        old, works = held.listed(), [getattr(module, step)] * at
        with mock.patch.object(module, step, side_effect=lambda *args: works.pop()(*args) if works else fail()):
            try:
                CHANGES[change](held)
            except OSError:
                return held, old, False
        return held, old, True

    def test_a_write_that_fails_at_any_step_changes_nothing_and_one_that_ends_changes_all(self):
        for (module, step), change in itertools.product(((ledger, "write_atomic"), (os, "fsync")), CHANGES):
            outcomes = []
            for at in range(11):
                with self.subTest(step=step, at=at, change=change):
                    held, old, went = self.crashed(module, step, at, change)
                    outcomes.append(went)
                    self.assertEqual(held.listed() == old, not went)
                    self.assertEqual(self.start().listed(), held.listed())
                    CHANGES[change](held)
                    held.change("2", {"told": 3})
                    self.assertEqual(self.start().listed(), held.listed())
                    self.assertEqual(len(self.stored()[1]), len(set(self.stored()[1])))
            self.assertEqual((outcomes[0], outcomes[-1], outcomes), (False, True, sorted(outcomes)))

    def test_each_step_of_a_write_is_on_the_disk_before_the_next_one_starts(self):
        synced, waiting, named = {}, [], set()
        replace, fsync = os.replace, os.fsync

        def flushed(fd: int) -> None:
            fsync(fd)
            info = os.fstat(fd)
            synced[info.st_ino] = info.st_size
            if stat.S_ISDIR(info.st_mode):
                waiting.clear()
                named.update(self.file.parent.iterdir())

        def renamed(old: str, new: Path) -> None:
            self.assertLessEqual(set(waiting), {new.name})
            self.assertTrue(self.archive in named or not self.archive.exists())
            for file in (Path(old), self.archive):
                self.assertTrue(not file.exists() or synced.get(file.stat().st_ino) == file.stat().st_size, file.name)
            replace(old, new)
            waiting.append(new.name)

        held = self.start(job("1", 60), job("2", None), job("3", 60))
        with mock.patch.object(os, "replace", side_effect=renamed) as renames, mock.patch.object(os, "fsync", side_effect=flushed):
            for change in CHANGES.values():
                change(held)
        self.assertEqual([call.args[1].name for call in renames.call_args_list][:4], ["jobs.json", "jobs.json", "jobs-archive.jsonl", "jobs.json"])

    def test_a_rewrite_of_the_archive_leaves_the_old_file_whole_until_the_new_one_is(self):
        held = self.start(job("1", 60), job("2", None), job("3", 60))
        held.change("2", {"told": 1})
        before = self.archive.read_bytes()
        with self.archive.open("rb") as old:
            held.remove("1")
            self.assertEqual(old.read(), before)
        self.assertNotEqual(self.archive.read_bytes(), before)

    def test_an_archive_nobody_can_write_to_holds_up_no_job(self):
        other = self.file.with_name("other")
        other.write_text("", encoding="utf-8")
        for name, block in {"link": lambda: self.archive.symlink_to(other), "folder": self.archive.mkdir}.items():
            with self.subTest(archive=name):
                held = self.start(job("1", 60), job("2", None))
                block()
                with contextlib.redirect_stderr(io.StringIO()) as said:
                    held.change("2", {"told": name})
                self.assertIn("1 records stay in jobs.json", said.getvalue())
                self.assertEqual(self.start().listed(), held.listed())
                self.assertEqual((sorted(json.loads(self.file.read_text(encoding="utf-8"))), other.read_text(encoding="utf-8")), (["1", "2"], ""))
                self.archive.rename(self.file.with_name(name))

    def test_the_job_file_counts_over_a_line_an_earlier_crash_left_in_the_archive(self):
        self.archive.write_text(json.dumps(job("1", 60, output="old")) + "\n", encoding="utf-8")
        held = self.start(job("1", 60, output="new"), job("2", None))
        self.assertEqual(held.get("1")["output"], "new")
        held.change("2", {"told": 1})
        self.assertEqual(self.stored(), (["2"], ["1"]))
        self.assertEqual(self.start().get("1")["output"], "new")

    def test_a_note_and_a_batch_reach_an_archived_job(self):
        held = self.start(job("1", 60), job("2", None), job("3", 60))
        held.change("2", {"told": 1})
        held.note("1", {"dismissed": True})
        held.change("2", {"told": 2})
        self.assertEqual(self.start().get("1")["dismissed"], True)
        held.batch(len, {"3": {"told": 1}, "2": {"told": 3}}, [{"status": "queued", "finished": None}])
        self.assertEqual(self.start().listed(), held.listed())
        self.assertEqual((held.get("3")["told"], held.get("2")["told"], len(held.listed())), (1, 3, 4))

    def test_a_line_cut_off_while_it_was_written_is_replaced_by_the_whole_one(self):
        held = self.start(job("1", 60), job("2", None), job("3", None))
        held.change("2", {"told": 1})
        with self.archive.open("ab") as handle:
            handle.write(b'{"id": "2", "outp')
        held = self.start()
        self.assertEqual([row["id"] for row in held.listed()], ["1", "2", "3"])
        held.change("2", {"status": "done", "finished": 1.0})
        held.write(held.items)
        self.assertEqual(self.stored(), (["3"], ["1", "2"]))

    def test_an_archive_that_was_deleted_or_cut_while_the_hub_runs_is_whole_after_the_next_write(self):
        for name, harm in {"deleted": Path.unlink, "cut": lambda file: os.truncate(file, 20), "emptied": lambda file: os.truncate(file, 0)}.items():
            with self.subTest(harm=name):
                self.archive.unlink(missing_ok=True)
                held = self.start(job("1", 60), job("2", None), job("3", 60))
                held.change("2", {"told": 1})
                harm(self.archive)
                held.change("2", {"told": 2})
                self.assertEqual(self.stored(), (["2"], ["1", "3"]))
                self.assertEqual(self.start().listed(), held.listed())

    def test_a_broken_line_inside_the_archive_stops_the_start_like_a_broken_job_file(self):
        self.archive.write_text('{"id": "1"\n{"id": "2"}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.start()


class TestPages(HubCase):
    def new_hub(self) -> object:
        rows = [job("1", 60), job("2", -60), job("3", 60, dismissed=False)]
        (self.state / "jobs.json").write_text(json.dumps({row["id"]: row for row in rows}, indent=1, sort_keys=True), encoding="utf-8")
        return super().new_hub()

    def test_the_pages_show_an_archived_job_like_any_other(self):
        hub = self.httpd.hub

        def shown() -> list[object]:
            stores = {store["name"]: (store["file"], store["rows"]) for store in json.loads(self.get("/api/data")[2])["stores"]}
            state = self.snapshot()
            return [stores["jobs"], json.loads(self.get("/api/data?db=jobs")[2]), json.loads(self.get("/api/data?db=jobs&table=rows&key=1")[2]), state["jobs"], [item for item in state["inbox"] if item["id"] == "work/3"]]

        before = shown()
        self.assertEqual((before[0], len(before[3]), len(before[4])), (("jobs.json", 3), 3, 1))
        hub.jobs.write(hub.jobs.items)
        self.assertEqual(sorted(hub.jobs.moved), ["1", "3"])
        self.assertEqual(sorted(json.loads((self.state / "jobs.json").read_text(encoding="utf-8"))), ["2"])
        self.assertEqual(shown(), before)

    def test_the_data_view_shows_the_job_file_where_the_archive_holds_an_older_line(self):
        hub = self.httpd.hub
        with mock.patch.object(hub.jobs, "moved", {"2": job("2", 60, output="old")}):
            self.assertEqual(hub.records_of(hub.jobs.file)[1]["output"], hub.jobs.get("2")["output"])

    def test_the_data_view_shows_the_newest_job_first_whatever_its_id_is(self):
        hub = self.httpd.hub
        now = time.time()
        for number, item_id in enumerate(("f", "0", "8")):
            hub.jobs.items[item_id] = {**job(item_id, -60), "created_ts": now + number}
        hub.jobs.write(hub.jobs.items)
        self.assertEqual(json.loads(self.get("/api/data?db=jobs&table=rows")[2])["keys"][:3], ["8", "0", "f"])

    def test_the_data_view_shows_a_job_that_leaves_the_archive_while_it_reads(self):
        hub = self.httpd.hub
        hub.jobs.write(hub.jobs.items)
        writer = threading.Thread(target=hub.jobs.change, args=("1", {"dismissed": True}))
        real = audit.json_records

        def slow(file: Path) -> list[dict]:
            found = real(file)
            writer.start()
            writer.join(timeout=0.3)
            return found

        with mock.patch.object(audit, "json_records", side_effect=slow):
            found = hub.records_of(hub.jobs.file)
        writer.join()
        self.assertEqual([row["id"] for row in found], ["1", "2", "3"])
        self.assertEqual([row.get("dismissed") for row in hub.records_of(hub.jobs.file)], [True, None, False])


if __name__ == "__main__":
    main()
