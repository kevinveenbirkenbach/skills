from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import unittest.mock
from pathlib import Path

from council_root_support import Home, rows

mock = unittest.mock


class TestMigrate(Home):
    def setUp(self):
        super().setUp()
        self.legacy = self.base / "legacy"
        self.legacy.mkdir(mode=0o700)
        self.target = self.base / "state" / "agents-shared"

    def write(self, path: Path, text: str, mtime: int | None = None) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o600)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def migrate(self) -> list[str]:
        return self.councilroot.migrate(self.legacy, self.target)

    def test_every_file_moves_and_a_second_run_moves_nothing(self):
        self.write(self.legacy / "rasci.json", "{}\n", 1000)
        self.write(self.legacy / "work" / "a" / "claim.json", '{"session": "s1"}\n')
        self.write(self.legacy / "holds" / "1-2.lock", "")
        self.assertEqual(self.migrate(), [f"moved 3 files from {self.legacy} to {self.target}"])
        self.assertEqual((self.target / "rasci.json").read_text(encoding="utf-8"), "{}\n")
        self.assertEqual((self.target / "rasci.json").stat().st_mtime, 1000)
        self.assertEqual((self.target / "rasci.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.target / "work" / "a" / "claim.json").read_text(encoding="utf-8"), '{"session": "s1"}\n')
        self.assertTrue((self.target / "holds" / "1-2.lock").is_file())
        self.assertFalse(self.legacy.exists())
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), ["holds", "rasci.json", "work"])
        self.assertEqual(self.migrate(), [])

    def test_a_differing_whole_file_refuses_the_move_and_a_catch_up_keeps_it_beside(self):
        newer = self.write(self.target / "rasci.json", "durable\n", 2000)
        self.write(self.legacy / "rasci.json", "legacy\n", 1000)
        self.write(self.legacy / "queue.json", '{"seq": 1, "entries": []}\n')
        line = f"conflict {newer} differs from {self.legacy / 'rasci.json'}"
        with self.assertRaises(self.councilroot.Blocked) as blocked:
            self.migrate()
        self.assertEqual(blocked.exception.lines, [line])
        done = self.cli("migrate", "--legacy", str(self.legacy), AGENTS_COUNCIL_ROOT=str(self.target))
        self.assertEqual((done.returncode, done.stdout), (4, f"{line}\nnothing moved from {self.legacy}\n"), done.stderr)
        self.assertEqual(sorted(path.name for path in self.legacy.iterdir()), ["queue.json", "rasci.json"])
        self.assertFalse((self.target / "queue.json").exists())
        kept = self.target / f"rasci.json.legacy-{hashlib.sha256(b"legacy\n").hexdigest()[:12]}"
        for run in (1, 2):
            with self.subTest(run=run):
                if run == 2:
                    self.write(self.legacy / "rasci.json", "legacy\n")
                caught = self.cli("migrate", "--legacy", str(self.legacy), "--catch-up", AGENTS_COUNCIL_ROOT=str(self.target))
                self.assertEqual(caught.returncode, 3, caught.stderr)
                self.assertIn(f"kept {self.legacy / 'rasci.json'} beside {newer} as {kept}", caught.stdout)
                self.assertEqual((newer.read_text(encoding="utf-8"), kept.read_text(encoding="utf-8")), ("durable\n", "legacy\n"))
                self.assertFalse(self.legacy.exists())
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), ["queue.json", "rasci.json", kept.name])

    def test_a_file_it_cannot_move_refuses_the_whole_move_and_preflight_predicts_it(self):
        self.write(self.legacy / "rasci.json", '{"work/x": {}}\n')
        self.write(self.legacy / "queue.json", '{"seq": 9, "entries": []}\n')
        source = self.write(self.legacy / "late.json", "{}\n")
        os.link(source, self.base / "second-link")
        done = self.cli("migrate", "--legacy", str(self.legacy), AGENTS_COUNCIL_ROOT=str(self.target))
        line = f"unmoved {source}: not a regular file with a single link"
        self.assertEqual((done.returncode, done.stdout), (4, f"{line}\nnothing moved from {self.legacy}\n"), done.stderr)
        self.assertEqual(sorted(path.name for path in self.legacy.iterdir()), ["late.json", "queue.json", "rasci.json"])
        self.assertFalse(self.target.exists() and any(self.target.iterdir()))
        checked = self.cli("preflight", "--legacy", str(self.legacy), "--managed", str(self.base / "no-managed"), AGENTS_COUNCIL_ROOT=str(self.target))
        self.assertEqual(checked.returncode, 2)
        self.assertIn(line, checked.stderr)

    def test_a_move_failing_after_the_check_leaves_a_partial_state_with_exit_5(self):
        self.write(self.legacy / "rasci.json", "{}\n")
        late = self.write(self.legacy / "late.json", "{}\n")
        real = self.councilroot.copied

        def racing(helper, legacy, source, *rest):
            if source.name.startswith(late.name):
                raise OSError(errno.EBUSY, "raced", str(source))
            return real(helper, legacy, source, *rest)

        out = io.StringIO()
        with mock.patch.object(self.councilroot, "copied", racing), mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.target)}), contextlib.redirect_stdout(out):
            code = self.councilroot.main(["migrate", "--legacy", str(self.legacy)])
        self.assertEqual(code, 5)
        self.assertTrue(any(line.startswith(f"unmoved {late}") and line.endswith(": raced") for line in out.getvalue().splitlines()), out.getvalue())
        self.assertTrue((self.target / "rasci.json").is_file())
        self.assertEqual([path.name.startswith("late.json") for path in self.legacy.iterdir()], [True])

    def test_a_row_appended_while_its_journal_moves_reaches_the_root_through_the_catch_up(self):
        journal = self.write(self.legacy / "scores.jsonl", '{"time": 1, "digest": "a"}\n')
        late = '{"time": 2, "digest": "written between the copy and the unlink"}\n'
        real = self.councilroot.copied

        def racing(helper, legacy, source, *rest):
            done = real(helper, legacy, source, *rest)
            with open(journal, "a", encoding="utf-8") as writer:
                writer.write(late)
            return done

        with mock.patch.object(self.councilroot, "copied", racing):
            self.migrate()
        self.councilroot.migrate(self.legacy, self.target, True)
        self.assertEqual((self.target / "scores.jsonl").read_text(encoding="utf-8"), '{"time": 1, "digest": "a"}\n' + late)
        self.assertFalse(self.legacy.exists())

    def test_a_crash_mid_move_leaves_the_started_marker_until_a_run_completes_the_move(self):
        self.write(self.legacy / "a.json", "{}\n")
        self.write(self.legacy / "b.json", '{"b": 1}\n')
        real = self.councilroot.copied

        def crashing(helper, legacy, source, *rest):
            if source.name.startswith("b.json"):
                raise RuntimeError("boom")
            return real(helper, legacy, source, *rest)

        marker = self.durable / "migrate.started"
        with mock.patch.object(self.councilroot, "copied", crashing), self.assertRaises(RuntimeError):
            self.migrate()
        self.assertTrue(marker.is_file() and (self.target / "a.json").is_file())
        self.assertEqual(self.migrate(), [f"moved 1 files from {self.legacy} to {self.target}"])
        self.assertEqual((self.target / "b.json").read_text(encoding="utf-8"), '{"b": 1}\n')
        self.assertFalse(marker.exists() or self.legacy.exists())

    def test_identical_copies_are_one_and_leave_the_legacy_root(self):
        same = self.write(self.target / "rasci.json", "{}\n", 2000)
        self.write(self.legacy / "rasci.json", "{}\n", 1000)
        self.assertEqual(self.migrate(), [f"moved 1 files from {self.legacy} to {self.target}"])
        self.assertEqual((same.read_text(encoding="utf-8"), same.stat().st_mtime), ("{}\n", 2000))
        self.assertFalse(self.legacy.exists())

    def test_a_held_lock_or_a_queued_job_refuses_the_whole_move(self):
        hold = self.write(self.legacy / "holds" / "1-2.lock", "")
        self.write(self.legacy / "rasci.json", "{}\n")
        with open(hold, encoding="utf-8") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with self.assertRaises(ValueError) as raised:
                self.migrate()
        self.assertIn(f"{hold} is held", str(raised.exception))
        self.write(self.legacy / "queue.json", json.dumps({"seq": 3, "entries": [{"id": "test-3"}]}))
        with self.assertRaises(ValueError) as raised:
            self.migrate()
        self.assertIn(f"{self.legacy / 'queue.json'} holds 1 queue jobs", str(raised.exception))
        self.assertFalse(self.target.exists())
        self.assertEqual(sorted(path.name for path in self.legacy.iterdir()), ["holds", "queue.json", "rasci.json"])
        self.write(self.legacy / "queue.json", json.dumps({"seq": 3, "entries": []}))
        self.assertEqual(self.migrate(), [f"moved 3 files from {self.legacy} to {self.target}"])

    def test_an_id_journal_gets_only_the_rows_it_lacks(self):
        kept = self.write(self.target / "queue-history.jsonl", '{"id": "a"}\n{"id": "b"}\n')
        self.write(self.legacy / "queue-history.jsonl", '{"id": "b"}\n{"id": "c"}\n{"id": "c"}\n')
        self.assertEqual(self.migrate(), [f"merged 1 rows of {self.legacy / 'queue-history.jsonl'} into {kept}"])
        self.assertEqual(rows(kept), ["a", "b", "c"])
        self.assertFalse(self.legacy.exists())
        self.assertEqual(self.migrate(), [])
        self.assertEqual(rows(kept), ["a", "b", "c"])

    def test_a_merge_appends_after_a_row_another_writer_adds_meanwhile(self):
        self.write(self.legacy / "news.jsonl", '{"id": "L1"}\n')
        kept = self.write(self.target / "news.jsonl", '{"id": "T1"}\n')
        real, calls = self.councilroot.row_ids, []

        def racing(text: str):
            calls.append(text)
            if len(calls) == 2:
                with open(kept, "a", encoding="utf-8") as other:
                    other.write('{"id": "CONCURRENT"}\n')
            return real(text)

        with mock.patch.object(self.councilroot, "row_ids", racing):
            self.assertEqual(self.migrate(), [f"merged 1 rows of {self.legacy / 'news.jsonl'} into {kept}"])
        self.assertEqual(rows(kept), ["T1", "CONCURRENT", "L1"])

    def test_a_journal_without_ids_merges_each_line_as_often_as_the_legacy_side_has_it_more_in_ts_order(self):
        kept = self.write(self.target / "news.jsonl", '{"ts": 1.0, "text": "a"}\n{"ts": 3.0, "text": "c"}\n')
        self.write(self.legacy / "news.jsonl", '{"ts": 3.0, "text": "c"}\n{"ts": 2.0, "text": "b"}\n{"ts": 2.0, "text": "b"}\n')
        untimed = self.write(self.target / "scores.jsonl", '{"time": 1}\n')
        self.write(self.legacy / "scores.jsonl", '{"time": 2}\n{"time": 1}\n{"time": 1}\n{"time": 1}\n')
        self.assertEqual(self.migrate(), [
            f"merged 2 rows of {self.legacy / 'news.jsonl'} into {kept}",
            f"merged 3 rows of {self.legacy / 'scores.jsonl'} into {untimed}",
        ])
        self.assertEqual([json.loads(line)["text"] for line in kept.read_text(encoding="utf-8").splitlines()], ["a", "b", "b", "c"])
        self.assertEqual(untimed.read_text(encoding="utf-8"), '{"time": 1}\n{"time": 2}\n{"time": 1}\n{"time": 1}\n')
        self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.legacy.exists())

    def test_no_link_on_either_side_is_followed(self):
        secret = self.write(self.base / "secret.txt", "secret\n")
        outside = self.base / "outside"
        self.write(outside / "inner.txt", "inner\n")
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        (self.legacy / "evil").symlink_to(secret)
        (self.legacy / "linked").symlink_to(outside)
        self.write(self.legacy / "work" / "a" / "claim.json", "{}\n")
        self.target.mkdir(parents=True, mode=0o700)
        (self.target / "work").symlink_to(elsewhere)
        with self.assertRaises(self.councilroot.Blocked) as blocked:
            self.migrate()
        self.assertTrue(all(line.startswith(f"unmoved {self.legacy / 'work' / 'a' / 'claim.json'}: ") for line in blocked.exception.lines), blocked.exception.lines)
        report = self.councilroot.migrate(self.legacy, self.target, True)
        self.assertIn(f"skipped {self.legacy / 'evil'}: not a regular file", report)
        self.assertIn(f"skipped {self.legacy / 'linked'}: a link", report)
        self.assertTrue(any(re.match(rf"unmoved {re.escape(str(self.legacy / 'work' / 'a' / 'claim.json'))}\.[0-9a-f]{{16}}\.migrating: ", line) for line in report), report)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertFalse((self.target / "evil").exists() or (self.target / "linked").exists())
        self.assertEqual((secret.read_text(encoding="utf-8"), (outside / "inner.txt").read_text(encoding="utf-8")), ("secret\n", "inner\n"))

    def test_a_linked_or_shared_legacy_root_is_refused(self):
        linked = self.base / "linked-legacy"
        linked.symlink_to(self.legacy)
        with self.assertRaises(ValueError):
            self.councilroot.migrate(linked, self.target)
        self.legacy.chmod(0o777)
        self.addCleanup(self.legacy.chmod, 0o700)
        done = self.cli("migrate", "--legacy", str(self.legacy), AGENTS_COUNCIL_ROOT=str(self.target))
        self.assertEqual(done.returncode, 2)
        self.assertIn("group and others cannot write", done.stderr)

    def test_a_missing_legacy_root_moves_nothing(self):
        done = self.cli("migrate", "--legacy", str(self.base / "gone"), AGENTS_COUNCIL_ROOT=str(self.target))
        self.assertEqual((done.returncode, done.stdout), (0, f"nothing to move from {self.base / 'gone'}\n"))


if __name__ == "__main__":
    unittest.main()
