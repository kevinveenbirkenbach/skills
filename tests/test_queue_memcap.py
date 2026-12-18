from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import everywhere

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts"
QUEUE = SCRIPTS / "queue.py"
MEMCAP = SCRIPTS / "memcap.py"
SAMPLE = {"free_gb": 100.0, "mem": 10.0, "cpu": 10.0}


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_memcap_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.memcap = _load(MEMCAP)

    def test_the_first_poll_past_the_cap_hits_once_and_names_the_peak(self):
        cap = self.memcap.Cap(2, None)
        self.assertFalse(cap.over(2 * self.memcap.GB))
        self.assertIsNone(cap.reason())
        self.assertTrue(cap.over(3 * self.memcap.GB))
        self.assertEqual(cap.hit, {"max_gb": 2, "rss": 3 * self.memcap.GB})
        self.assertFalse(cap.over(4 * self.memcap.GB))
        self.assertEqual(cap.hit["rss"], 3 * self.memcap.GB)
        self.assertIn("capped: the job's process tree held 3.0 GB resident, over --max-gb 2", cap.reason())

    def test_negative_control_a_hold_without_max_gb_never_caps(self):
        cap = self.memcap.Cap(None, None)
        self.assertFalse(cap.over(10**15))
        self.assertIsNone(cap.hit)

    def test_max_gb_must_be_above_zero(self):
        for value, refused in ((None, False), (0.5, False), (30, False), (0, True), (-1, True)):
            with self.subTest(value=value):
                self.assertIs(self.memcap.problem(value) is not None, refused)


class TestSupervisedCap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def supervised(self, cap_gb: float | None, held: int) -> tuple[tuple[int, dict | None], subprocess.Popen, list, str]:
        child = subprocess.Popen(["sleep", "3"], start_new_session=True)
        self.addCleanup(child.wait)
        marks: list = []
        cap = self.queue.memcap.Cap(cap_gb, None)
        with (everywhere(self.queue, "POLL_SECONDS", 0.2),
              mock.patch.object(self.queue.standstill, "KILL_GRACE_SECONDS", 0.5),
              everywhere(self.queue, "measure", return_value=SAMPLE),
              everywhere(self.queue, "tree_memory", return_value=(held, False)),
              mock.patch.object(self.queue.cores, "append"),
              everywhere(self.queue, "update", side_effect=lambda entry_id, **fields: marks.append((entry_id, fields))),
              contextlib.redirect_stderr(io.StringIO()) as err):
            result = self.queue.supervise({}, child, [], ("j1", [], Path("/nonexistent"), None), cap)
        return result, child, marks, err.getvalue()

    def test_a_tree_past_max_gb_is_ended_with_137_and_its_reason_in_the_entry(self):
        gb = self.queue.memcap.GB
        (code, probe), child, marks, err = self.supervised(1, 2 * gb)
        self.assertEqual((code, probe), (self.queue.memcap.CAPPED_EXIT, None))
        self.assertIsNotNone(child.poll())
        self.assertIn("capped:", err)
        capped = [fields for _, fields in marks if self.queue.memcap.CAPPED in fields]
        self.assertEqual(len(capped), 1)
        self.assertTrue(capped[0]["reason"].startswith("capped: "))
        self.assertEqual(capped[0][self.queue.memcap.CAPPED], {"max_gb": 1, "rss": 2 * gb})

    def test_negative_control_a_tree_below_max_gb_runs_to_its_end(self):
        (code, probe), _, marks, err = self.supervised(4, self.queue.memcap.GB)
        self.assertEqual((code, probe), (0, None))
        self.assertFalse(any(self.queue.memcap.CAPPED in fields for _, fields in marks))
        self.assertNotIn("capped", err)

    def test_the_capped_reason_is_appended_to_the_job_log(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "logs").mkdir()
        (root / "logs" / "test-1-5.log").write_text("output\n", encoding="utf-8")
        cap = self.queue.memcap.Cap(1, None)
        cap.over(2 * self.queue.memcap.GB)
        with mock.patch.object(self.queue.watch, "ROOT", root), everywhere(self.queue, "LOGS", root / "logs"):
            self.queue.log_capped("test-1-5", cap)
            self.queue.log_capped(None, cap)
        self.assertEqual((root / "logs" / "test-1-5.log").read_text(encoding="utf-8"), f"output\n\nqueue: {cap.reason()}\n")

    def test_negative_control_an_uncapped_job_log_stays_untouched(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "logs").mkdir()
        (root / "logs" / "test-1-5.log").write_text("output\n", encoding="utf-8")
        with mock.patch.object(self.queue.watch, "ROOT", root), everywhere(self.queue, "LOGS", root / "logs"):
            self.queue.log_capped("test-1-5", self.queue.memcap.Cap(1, None))
        self.assertEqual((root / "logs" / "test-1-5.log").read_text(encoding="utf-8"), "output\n")

    def test_hold_takes_max_gb(self):
        args = self.queue.cli().parse_args(["hold", "--kind", "test", "--task", "work/a", "--max-gb", "30", "--", "true"])
        self.assertEqual(args.max_gb, 30.0)
        self.assertIsNone(self.queue.cli().parse_args(["hold", "--kind", "test", "--task", "work/a", "--", "true"]).max_gb)


class TestScopeUnwrapped(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def name(self, argv: list[str]) -> str:
        return self.queue.history.signature(self.queue.signing.command_words(argv, self.queue.watch))

    def test_a_systemd_run_scope_is_named_by_the_command_it_starts(self):
        for argv in (
            ["systemd-run", "--user", "--scope", "-p", "MemoryMax=30G", "--", "make", "test"],
            ["systemd-run", "--user", "--scope", "-p", "MemoryMax=30G", "make", "test"],
            ["/usr/bin/systemd-run", "--user", "--scope", "--property=MemoryMax=30G", "--unit", "job", "make", "test"],
            ["nice", "-n", "10", "systemd-run", "--user", "--scope", "--", "timeout", "600", "make", "test"],
        ):
            with self.subTest(argv=argv):
                self.assertEqual(self.name(argv), "make test")

    def test_negative_control_a_bare_systemd_run_keeps_its_own_name(self):
        self.assertEqual(self.name(["systemd-run", "--user", "--scope"]), "systemd-run")
        self.assertIsNone(self.queue.signing.scope_tail(["make", "test"]))
