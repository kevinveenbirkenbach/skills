from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest.mock
from pathlib import Path

from _security_support import HAND, SECURITY, SecurityCase, security_module

mock = unittest.mock
LOADING = Path(__file__).resolve().parent / "fixtures" / "stubs" / "skills" / "loading-package.py"
FOREIGN = ("kvb-security-cloud-abcdefgh", "kvb-security-abcdefgh", "kvb-security-notes", "kvb-security-scan-notes")


def gone(pid: int, wait: float = 5.0) -> bool:
    until = time.monotonic() + wait
    while True:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        if state in "ZX":
            return True
        if time.monotonic() >= until:
            return False
        time.sleep(0.05)


def ended(pids: list[int]) -> None:
    for pid in pids:
        if not gone(pid, 0):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


class TestScanWorkers(unittest.TestCase):
    def test_medusa_takes_the_queues_85_percent_of_the_physical_cores_and_leaves_one_free(self):
        security = security_module()
        for cores, workers in ((1, 1), (2, 1), (4, 3), (14, 11), (20, 17), (40, 34), (100, 85)):
            with self.subTest(cores=cores):
                self.assertEqual(security.scan_workers(cores), workers)

    def test_physical_cores_count_core_ids_per_socket_and_skip_hyperthreads(self):
        security = security_module()
        block = "processor\t: {n}\nphysical id\t: {socket}\ncore id\t\t: {core}\n\n"
        cpuinfo = "".join(block.format(n=n, socket=n // 4, core=n % 2) for n in range(8))
        self.assertEqual(security.physical_cores(cpuinfo), 4)
        self.assertEqual(security.physical_cores(""), os.cpu_count())

    @unittest.skipUnless(len(os.sched_getaffinity(0)) > 1, "one CPU leaves nothing to keep free")
    def test_medusa_and_every_process_it_forks_keep_one_cpu_free(self):
        security = security_module()
        grandchild = "import os, subprocess, sys; print(len(os.sched_getaffinity(0))); sys.stdout.flush(); subprocess.run([sys.executable, '-c', 'import os; print(len(os.sched_getaffinity(0)))'], check=True)"
        pinned = subprocess.run([sys.executable, "-c", grandchild], preexec_fn=security.confined(), capture_output=True, text=True, check=True)
        free = subprocess.run([sys.executable, "-c", grandchild], capture_output=True, text=True, check=True)
        total = len(os.sched_getaffinity(0))
        self.assertEqual(pinned.stdout.split(), [str(security.scan_workers(total))] * 2)
        self.assertEqual(free.stdout.split(), [str(total)] * 2)

    def test_medusa_runs_niced_below_the_caller(self):
        security = security_module()
        niced = subprocess.run([sys.executable, "-c", "import os; print(os.nice(0))"], preexec_fn=security.confined(), capture_output=True, text=True, check=True)
        self.assertEqual(int(niced.stdout), min(19, os.nice(0) + security.SCAN_NICE))


class TestAwaitBand(unittest.TestCase):
    def band(self, samples: list[float], cpus: int) -> tuple[int, str]:
        """Args:
            samples: the host CPU percent each watch.load() call returns, in order.
            cpus: the CPUs this process may use.

        Returns:
            How many load samples await_band() took and what it printed.
        """
        security = security_module()
        calls = iter(samples)
        loaded = mock.Mock(load_config=lambda: {"load_limits": {"cpu_percent": 90}}, load=mock.Mock(side_effect=lambda cfg: (next(calls), 0.0)))
        with mock.patch.object(security, "watch", return_value=loaded), mock.patch.object(security.os, "sched_getaffinity", return_value=set(range(cpus))), mock.patch.object(security.os, "cpu_count", return_value=20), mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            security.await_band()
        return loaded.load.call_count, err.getvalue()

    def test_medusa_waits_while_the_host_is_at_or_above_the_band_and_says_so_once(self):
        taken, said = self.band([99.0, 90.0, 85.0], 20)
        self.assertEqual(taken, 3)
        self.assertEqual(said.count("medusa waits"), 1)

    def test_a_run_the_queue_pinned_starts_at_once(self):
        self.assertEqual(self.band([99.0], 17), (0, ""))


class TestSecurity(SecurityCase):
    def started(self, *names: str) -> list[int]:
        """Returns:
            the pids the fake medusa writes to names (default: its own and its
            child's), once all are written; all are killed on cleanup.
        """
        markers = [self.bin / name for name in names or ("pid.txt", "child.txt")]
        until = time.monotonic() + 20
        while not all(m.exists() and m.read_text() for m in markers) and time.monotonic() < until:
            time.sleep(0.05)
        pids = [int(m.read_text()) for m in markers]
        self.addCleanup(ended, pids)
        return pids

    def test_a_rescan_of_unchanged_files_reads_the_cache_and_any_edit_runs_medusa_again(self):
        self.write("app.py", "print(1)\nx = 1  # MARK-HIGH\n")
        argv = self.bin / "argv.json"
        first = self.scan("--json", env=self.env)
        self.assertTrue(argv.exists())
        argv.unlink()
        again = self.scan("--json", env=self.env)
        self.assertEqual((again.stdout, again.returncode), (first.stdout, first.returncode))
        self.assertFalse(argv.exists())
        self.assertEqual(len(self.scans()), 1)
        self.write("app.py", "print(1)\nx = 2  # MARK-HIGH\n")
        edited = self.scan("--json", env=self.env)
        self.assertTrue(argv.exists())
        self.assertNotEqual(json.loads(edited.stdout)["findings"][0]["sha1"], json.loads(first.stdout)["findings"][0]["sha1"])
        argv.unlink()
        (self.repo / "app.py").chmod(0o755)
        self.scan(env=self.env)
        self.assertTrue(argv.exists())
        argv.unlink()
        (self.package / "rules").mkdir()
        (self.package / "rules/new.yaml").write_text("- id: NEW\n", encoding="utf-8")
        self.scan(env=self.env)
        self.assertTrue(argv.exists())
        argv.unlink()
        self.scan(env={**self.env, "MEDUSA_TRACE_RULES": "1"})
        self.assertTrue(argv.exists())

    def test_an_expired_or_tampered_cache_entry_runs_medusa(self):
        self.write("app.py", "print(2)\n")
        argv = self.bin / "argv.json"
        self.scan(env=self.env)
        [(key, _, _)] = self.scans()
        self.stored("UPDATE records SET at = 0 WHERE section = 'scans'")
        argv.unlink()
        self.scan(env=self.env)
        self.assertTrue(argv.exists())
        [(again, _, at)] = self.scans()
        self.assertEqual((again, at > 0), (key, True))
        self.stored("UPDATE records SET value = '[{\"severity\": \"none\"}]' WHERE section = 'scans'")
        argv.unlink()
        result = self.scan(env=self.env)
        self.assertTrue(argv.exists())
        self.assertEqual(result.stdout, "🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n")

    def test_an_incomplete_run_is_never_cached_and_never_scored(self):
        self.write("app.py", "print(2)\n")
        argv = self.bin / "argv.json"
        warn = "⚠️  "
        rerun = "medusa run incomplete, nothing cached, rerun once the host is idle"
        cases = (
            ({"FAKE_MEDUSA_STDOUT": f"Found 1 scannable files\n{warn}1 scanner error(s)/timeout(s) during scan: "
              "OWASPLLMScanner (1)\n"}, f"{rerun}: 1 scanner error(s)/timeout(s) during scan: OWASPLLMScanner (1)"),
            ({"FAKE_MEDUSA_STDOUT": f"{warn}1 director(ies) could not be read and were skipped (e.g. TREE/locked)\n"},
             f"{rerun}: 1 director(ies) could not be read and were skipped (e.g. locked)"),
            ({"FAKE_MEDUSA_EXIT": "3"}, f"{rerun}: medusa exit 3"),
            ({"FAKE_MEDUSA_FILE_LIMIT": "4"}, f"{rerun}: medusa counted 0 of 2 lines"),
            ({"FAKE_MEDUSA_SHAPE": "nocounts"},
             ("medusa report unreadable: medusa-scan-20261104-120000.json holds no files_scanned and lines_scanned "
              "counts (medusa exit 0)")),
        )
        for extra, problem in cases:
            with self.subTest(problem=problem):
                result = self.scan(env={**self.env, **extra})
                self.assertEqual((result.stdout, result.returncode), (f"🛡️ security – ({problem}: {HAND})\n", 4))
                self.assertEqual(self.scans(), [])
        result = self.scan("--json", env={**self.env, "FAKE_MEDUSA_EXIT": "3"})
        self.assertEqual(json.loads(result.stdout), {"security": None, "problem": f"{rerun}: medusa exit 3"})
        argv.unlink()
        complete = self.scan(env=self.env)
        self.assertEqual((complete.stdout, complete.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n", 0))
        self.assertTrue(argv.exists())
        self.assertEqual(len(self.scans()), 1)
        argv.unlink()
        again = self.scan(env=self.env)
        self.assertEqual((again.stdout, again.returncode), (complete.stdout, complete.returncode))
        self.assertFalse(argv.exists())

    def test_the_scanner_timeout_reaches_medusa_in_place_of_the_callers_and_takes_whole_seconds_only(self):
        spec = importlib.util.spec_from_file_location("kvb_check_security", SECURITY)
        security = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(security)
        knob = self.bin / "timeout.txt"
        cases = (((), str(security.TIMEOUT)), (("--timeout", "86400"), "86400"))
        for number, (extra, handed) in enumerate(cases, 2):
            with self.subTest(handed=handed):
                self.write("app.py", f"print({number})\n")
                result = self.scan(*extra, env={**self.env, "MEDUSA_SCANNER_TIMEOUT": "5"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(knob.read_text(encoding="utf-8"), handed)
        for flag in ("--timeout", "--deadline"):
            for value in ("0", "-1", "1.5", "x", "86401"):
                with self.subTest(flag=flag, value=value):
                    result = self.scan(flag, value, env=self.env)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"want whole seconds from 1 to 86400, got {value!r}", result.stderr)

    def test_a_scanner_fault_claims_no_cause_medusa_cannot_tell_apart(self):
        self.write("app.py", "print(2)\n")
        timed = "1 scanner error(s)/timeout(s) during scan: ModelAttackScanner (1)"
        unread = "1 director(ies) could not be read and were skipped (e.g. locked)"
        capped = (
            "a scanner crashed or hit medusa's fixed 2 s cap (medusa counts both together): rerun when idle; "
            "if it repeats, give medusa the MEDUSA_SCANNER_TIMEOUT knob"
        )
        erred = "scanner error (no scanner reached the 2 s cap): rerun when idle"
        rerun = "rerun once the host is idle"
        cases = (
            ("2", "2.2", timed, capped),
            ("2", "0", timed, erred),
            ("2", "2.2", unread, rerun),
            ("config.scanner_timeout()", "2.2", timed, rerun),
        )
        for timeout, sleep, line, advice in cases:
            with self.subTest(timeout=timeout, sleep=sleep, line=line):
                self.limits(timeout=timeout)
                result = self.scan(env={**self.env, "FAKE_MEDUSA_STDOUT": f"⚠️  {line}\n", "FAKE_MEDUSA_SLEEP": sleep})
                problem = f"medusa run incomplete, nothing cached, {advice}: {line}"
                self.assertEqual((result.stdout, result.returncode), (f"🛡️ security – ({problem}: {HAND})\n", 4))

    def test_a_medusa_run_past_the_deadline_takes_its_whole_group_and_names_the_flag_to_raise(self):
        self.write("app.py", "print(2)\n")
        start = time.monotonic()
        result = self.scan("--deadline", "1", env={**self.env, "FAKE_MEDUSA_SLEEP": "30", "FAKE_MEDUSA_CHILD": "1"})
        self.assertLess(time.monotonic() - start, 8)
        problem = (
            "medusa run incomplete, nothing cached, medusa ran past its 1 s --deadline: "
            "rerun it in the background with --deadline raised, up to 86400"
        )
        self.assertEqual((result.stdout, result.returncode), (f"🛡️ security – ({problem}: {HAND})\n", 4))
        self.assertTrue(all(gone(pid) for pid in self.started()))
        self.assertEqual(self.scans(), [])

    def test_a_stop_signal_to_security_py_takes_medusa_and_its_child_along(self):
        self.write("app.py", "print(2)\n")
        env = {**self.env, "FAKE_MEDUSA_SLEEP": "30", "FAKE_MEDUSA_CHILD": "1"}
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGKILL):
            with self.subTest(signal=number.name):
                for name in ("pid.txt", "child.txt"):
                    (self.bin / name).unlink(missing_ok=True)
                security = subprocess.Popen(
                    [sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base,
                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                )
                medusa, child = self.started()
                os.killpg(security.pid, number)
                self.assertEqual(security.wait(timeout=20), -number)
                self.assertTrue(gone(medusa))
                if number != signal.SIGKILL:
                    self.assertTrue(gone(child))

    def stopped(self, number: int) -> list[str]:
        """Args:
            number: the signal that ends a scan whose medusa already started
                or, for a medusa whose package never loads, one before that.

        Returns:
            The entries of the temporary folder after its end.
        """
        security = subprocess.Popen([sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.started("pid.txt")
        self.assertEqual(len(self.left()), 1)
        security.send_signal(number)
        self.assertEqual(security.wait(timeout=20), -number)
        (self.bin / "pid.txt").unlink()
        return self.left()

    def left(self) -> list[str]:
        return sorted(path.name for path in Path(self.env["TMPDIR"]).iterdir())

    def test_a_stopped_scan_leaves_no_folder_whatever_it_does_at_that_moment(self):
        self.write("app.py", "print(2)\n")
        scratch = self.base / "scratch"
        scratch.mkdir()
        self.env |= {"TMPDIR": str(scratch), "FAKE_MEDUSA_SLEEP": "30"}
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(during="medusa", signal=number.name):
                self.assertEqual(self.stopped(number), [])
        shutil.copy(LOADING, self.package / "__init__.py")
        with self.subTest(during="the look for the package of medusa"):
            self.assertEqual(self.stopped(signal.SIGTERM), [])

    def test_a_new_scan_clears_the_folder_of_a_killed_one_and_no_other(self):
        self.write("app.py", "print(2)\n")
        scratch = self.base / "scratch"
        self.env |= {"TMPDIR": str(scratch), "FAKE_MEDUSA_SLEEP": "30"}
        for foreign in FOREIGN:
            (scratch / foreign).mkdir(parents=True)
        security = [subprocess.Popen([sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(2)]
        for process in security:
            self.addCleanup(process.wait, 20)
            self.addCleanup(process.kill)
        until = time.monotonic() + 20
        while len(self.left()) < len(FOREIGN) + 2 and time.monotonic() < until:
            time.sleep(0.05)
        self.started("pid.txt")
        running = self.left()
        security[0].kill()
        security[0].wait(20)
        self.assertEqual(self.left(), running)
        result = subprocess.run([sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base, env={**self.env, "FAKE_MEDUSA_SLEEP": "0"}, capture_output=True, text=True, timeout=60, check=False)
        self.assertIn("security 100 %", result.stdout)
        kept = self.left()
        self.assertEqual((len(kept), set(FOREIGN) < set(kept) < set(running), security[1].poll()), (len(FOREIGN) + 1, True, None))

    def test_the_cache_key_holds_the_timeout_medusa_got_not_the_callers(self):
        self.write("app.py", "print(2)\n")
        argv = self.bin / "argv.json"
        self.scan(env={**self.env, "MEDUSA_SCANNER_TIMEOUT": "5"})
        argv.unlink()
        self.scan(env={**self.env, "MEDUSA_SCANNER_TIMEOUT": "6"})
        self.assertFalse(argv.exists())
        self.scan("--timeout", "7", env=self.env)
        self.assertTrue(argv.exists())

    def test_signals_the_caller_ignores_stay_ignored_and_the_scan_scores(self):
        self.write("app.py", "print(2)\n")
        ignored = (signal.SIGHUP, signal.SIGINT)
        previous = {number: signal.signal(number, signal.SIG_IGN) for number in ignored}
        try:
            security = subprocess.Popen(
                [sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base,
                env={**self.env, "FAKE_MEDUSA_SLEEP": "2"}, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, start_new_session=True,
            )
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)
        self.started("pid.txt")
        for number in ignored:
            os.killpg(security.pid, number)
        out, _ = security.communicate(timeout=20)
        self.assertEqual((out, security.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n", 0))

    def test_the_first_stop_signal_ignores_the_others_and_kills_the_group(self):
        spec = importlib.util.spec_from_file_location("kvb_check_security_halt", SECURITY)
        security = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(security)
        for number in security.STOPS:
            self.addCleanup(signal.signal, number, signal.signal(number, signal.default_int_handler))
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        self.addCleanup(ended, [sleeper.pid])
        security.halt([sleeper.pid], security.STOPS)
        self.assertEqual([signal.getsignal(number) for number in security.STOPS], [signal.SIG_IGN] * len(security.STOPS))
        self.assertEqual(sleeper.wait(timeout=10), -signal.SIGKILL)

    def test_a_libc_without_prctl_only_loses_the_parent_death_signal(self):
        self.write("app.py", "print(2)\n")
        wrap = (
            "import ctypes, runpy, sys; ctypes.CDLL = lambda *args, **kwargs: object(); "
            "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        result = subprocess.run(
            [sys.executable, "-c", wrap, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD"],
            cwd=self.base, env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(
            (result.stdout, result.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n", 0), result.stderr,
        )


if __name__ == "__main__":
    unittest.main()
