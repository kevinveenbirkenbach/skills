from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from kvb_org_queue.support import CHILD, QUEUE, Commands, _load, stored


class TestHoldOutput(Commands, unittest.TestCase):
    def test_hold_runs_the_command_on_its_grant_passes_its_exit_code_and_leaves(self):
        seen = self.base / "seen.json"
        result = self.run_queue(
            "hold", "--kind", "test", "--task", "work/a", "--hotfix", "fix-1", "--session", "s1", "--",
            sys.executable, "-c", CHILD, str(self.root / "queue.json"), str(seen),
        )
        self.assertEqual((result.returncode, result.stderr), (7, ""))
        [entry] = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual(
            [entry[k] for k in ("id", "status", "kind", "task", "need_gb", "hotfix", "workdir", "session")],
            ["test-1", "active", "test", "work/a", 0.001, "fix-1", str(self.base), "s1"],
        )
        signature = f"{self.base.name}: {Path(sys.executable).name} -c"
        self.assertEqual((entry["aliases"], entry["footprint"]), ([signature], None))
        self.assertTrue(0 < entry["granted_mem"] < 100, entry)
        self.assertEqual(self.entries(), [])
        self.assertGreaterEqual(json.loads((self.root / "queue.json").read_text(encoding="utf-8"))["granted_at"], entry["enqueued"])
        [row] = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [row[k] for k in ("kind", "signature", "workdir", "exit", "concurrent")],
            ["test", signature, str(self.base), 7, 0],
        )
        self.assertTrue(row["id"].startswith("test-1-"))
        self.assertLessEqual(row["start"], row["end"])
        self.assertAlmostEqual(row["disk_gb"], max(0.0, row["free_before_gb"] - row["min_free_gb"]), delta=0.011)
        self.assertLessEqual(row["mem_before"], row["mem_max"])

    def test_a_command_that_did_no_work_leaves_no_history_row(self):
        result = self.run_queue(
            "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", sys.executable, "-c",
            "import sys; sys.exit(75)",
        )
        self.assertEqual(result.returncode, 75)
        self.assertFalse(self.history_file.exists())
        self.assertEqual(self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "false").returncode, 1)
        self.assertEqual(len(self.history_file.read_text(encoding="utf-8").splitlines()), 1)

    def test_hold_runs_without_slot_limits_uncapped(self):
        del self.cfg["slot_limits"]
        self.write_config()
        result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_hold_writes_the_combined_output_to_a_job_log_of_mode_0600_while_the_caller_still_sees_it(self):
        speak = (
            "import sys, time; print('\\x1b[31mout one\\x1b[0m', flush=True); time.sleep(0.2); "
            "print('err two', file=sys.stderr, flush=True); print('out three'); sys.exit(5)"
        )
        result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", sys.executable, "-c", speak)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (5, "\x1b[31mout one\x1b[0m\nout three\n", "err two\n"))
        [row] = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual((row["task"], row["exit"]), ("work/a", 5))
        self.assertRegex(row["log"], r"^test-1-\d+$")
        log = self.root / "logs" / f"{row['log']}.log"
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertEqual(log.read_text(encoding="utf-8"), "\x1b[31mout one\x1b[0m\nerr two\nout three\n")
        self.assertEqual(self.entries(), [])

    def test_the_entry_names_its_log_while_the_job_runs_and_the_line_lands_there_before_the_end(self):
        seen = self.base / "seen.json"
        speak = (
            "import json, sys, time\n"
            "print('first line', flush=True)\n"
            "deadline = time.monotonic() + 20\n"
            "while time.monotonic() < deadline:\n"
            "    entries = json.load(open(sys.argv[1], encoding='utf-8'))['entries']\n"
            "    if entries and entries[0].get('log'):\n"
            "        break\n"
            "    time.sleep(0.05)\n"
            "log = sys.argv[2] + '/' + entries[0]['log'] + '.log'\n"
            "while time.monotonic() < deadline and 'first line' not in open(log, encoding='utf-8').read():\n"
            "    time.sleep(0.05)\n"
            "json.dump({'entry': entries[0], 'log': open(log, encoding='utf-8').read()}, open(sys.argv[3], 'w', encoding='utf-8'))\n"
        )
        result = self.run_queue(
            "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", sys.executable, "-c", speak,
            str(self.root / "queue.json"), str(self.root / "logs"), str(seen),
        )
        self.assertEqual((result.returncode, result.stdout), (0, "first line\n"), result.stderr)
        found = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual((found["entry"]["status"], found["log"]), ("active", "first line\n"))

    def test_a_job_log_past_its_cap_keeps_the_newest_whole_lines(self):
        queue = _load(QUEUE)
        log = queue.JobLog("test-9-1", 100)
        lines = [f"line {n:03d}\n".encode() for n in range(40)]
        for line in lines:
            log.write(line)
        log.close()
        kept = (self.root / "logs" / "test-9-1.log").read_bytes()
        self.assertLessEqual(len(kept), 100)
        self.assertTrue(kept.endswith(lines[-1]), kept)
        self.assertTrue(kept.startswith(b"line "), kept)
        self.assertEqual(kept, b"".join(lines)[-len(kept):])
        with self.assertRaises(FileExistsError):
            queue.JobLog("test-9-1", 100)
        (self.root / "logs" / "test-9-2.log").symlink_to(self.base / "elsewhere")
        with self.assertRaises(OSError):
            queue.JobLog("test-9-2", 100)
        self.assertFalse((self.base / "elsewhere").exists())

    def pumped(self, queue, sink: int, name: str) -> list[object]:
        source, writer = os.pipe()
        log = queue.JobLog(name, 1 << 24)
        payload = b"x" * 999 + b"\n"
        outcome: list[object] = []

        def feed() -> None:
            try:
                for _ in range(512):
                    os.write(writer, payload)
                outcome.append("all written")
            except BrokenPipeError:
                outcome.append("EPIPE")
            finally:
                os.close(writer)

        feeder = threading.Thread(target=feed)
        feeder.start()
        queue.pump({source: sink}, log, None, None)
        feeder.join(30)
        self.assertFalse(feeder.is_alive())
        return [*outcome, (self.root / "logs" / f"{name}.log").stat().st_size]

    def test_a_refusing_destination_hands_the_writer_epipe_as_if_it_wrote_there_itself(self):
        queue = _load(QUEUE)
        closed_read, closed_write = os.pipe()
        os.close(closed_read)
        self.addCleanup(os.close, closed_write)
        refused = self.pumped(queue, closed_write, "test-8-1")
        self.assertEqual(refused[0], "EPIPE")
        self.assertLess(refused[1], 1000 * 512)
        self.assertGreater(refused[1], 0)
        sink = os.open(os.devnull, os.O_WRONLY)
        self.addCleanup(os.close, sink)
        self.assertEqual(self.pumped(queue, sink, "test-8-2"), ["all written", 1000 * 512])

    def test_the_pump_answers_a_drain_request_with_what_a_still_open_channel_holds(self):
        queue = _load(QUEUE)
        source, writer = os.pipe()
        sink_read, sink_write = os.pipe()
        control_read, control = os.pipe()
        ack, ack_write = os.pipe()
        self.addCleanup(os.close, sink_read)
        self.addCleanup(os.close, sink_write)
        self.addCleanup(os.close, ack)
        log = queue.JobLog("test-7-1", 1 << 20)
        copier = threading.Thread(target=queue.pump, args=({source: sink_write}, log, control_read, ack_write))
        copier.start()
        os.write(writer, b"before the end\n")
        os.write(control, b"\n")
        self.assertEqual(select.select([ack], [], [], 10)[0], [ack])
        self.assertEqual(os.read(ack, 16), b"\n")
        self.assertEqual(os.read(sink_read, 1024), b"before the end\n")
        os.close(control)
        os.write(writer, b"after hold left\n")
        os.close(writer)
        copier.join(10)
        self.assertFalse(copier.is_alive())
        self.assertEqual(os.read(sink_read, 1024), b"after hold left\n")
        self.assertEqual((self.root / "logs" / "test-7-1.log").read_bytes(), b"before the end\nafter hold left\n")
        os.close(control_read)
        os.close(ack_write)

    def hold_popen(self, *command: str, stdout: object, stderr: object) -> subprocess.Popen:
        hold = subprocess.Popen(
            [sys.executable, str(QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", *command],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        for stream in (hold.stdout, hold.stderr):
            if stream is not None:
                self.addCleanup(stream.close)
        return hold

    def test_a_sigterm_while_the_copier_takes_the_terminal_starts_no_command(self):
        ran, slowed, release = self.base / "ran", self.base / "slowed", self.base / "release"
        self.addCleanup(release.touch)
        boot = "\n".join((
            "import fcntl, pathlib, runpy, sys, termios, time",
            "real = fcntl.ioctl",
            "def slow(fd, request, *args):",
            "    if request == termios.TIOCSCTTY:",
            f"        pathlib.Path({str(slowed)!r}).touch()",
            "        deadline = time.monotonic() + 30",
            f"        while not pathlib.Path({str(release)!r}).exists() and time.monotonic() < deadline:",
            "            time.sleep(0.05)",
            "    return real(fd, request, *args)",
            "fcntl.ioctl = slow",
            f"sys.argv = [{str(QUEUE)!r}, *sys.argv[1:]]",
            f"runpy.run_path({str(QUEUE)!r}, run_name='__main__')",
        ))
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        hold = subprocess.Popen(
            [sys.executable, "-c", boot, "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "touch", str(ran)],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=slave, stderr=subprocess.PIPE,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.addCleanup(hold.stderr.close)
        os.close(slave)
        deadline = time.monotonic() + 30
        while not slowed.exists() and hold.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(slowed.exists(), hold.stderr.read() if hold.poll() is not None else "no copier yet")
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        release.touch()
        self.assertFalse(ran.exists())
        self.assertFalse(self.history_file.exists())
        self.assertEqual(self.entries(), [])

    def job_log_text(self) -> str:
        [row] = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        return (self.root / "logs" / f"{row['log']}.log").read_text(encoding="utf-8")

    def test_hold_returns_when_its_command_exits_and_a_background_process_still_writes_to_the_caller_and_the_log(self):
        late = self.base / "late.txt"
        hold = self.hold_popen("sh", "-c", f"(sleep 3; echo late; echo survived > {late}) & echo early", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(hold.wait(timeout=30), 0)
        self.assertFalse(late.exists())
        out, err = hold.communicate(timeout=30)
        self.assertEqual((out, err), (b"early\nlate\n", b""))
        self.wait_for(late.exists)
        self.assertEqual(late.read_text(encoding="utf-8"), "survived\n")
        self.wait_for(lambda: self.job_log_text() == "early\nlate\n")

    def test_every_byte_of_a_burst_written_just_before_the_exit_reaches_the_caller_and_the_log(self):
        burst = "import sys\nsys.stdout.write('x' * 99 + '\\n' * 1 + 'y' * 4000000)\nsys.stderr.write('e' * 1000000)\n"
        hold = self.hold_popen(sys.executable, "-c", burst, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = hold.communicate(timeout=60)
        self.assertEqual((hold.returncode, len(out), len(err)), (0, 4000100, 1000000))
        self.wait_for(lambda: len(self.job_log_text()) == 5000100)

    def test_a_reader_too_slow_for_the_pump_window_still_gets_everything_after_hold_returned(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        queue = _load(QUEUE)
        hold = self.hold_popen(sys.executable, "-c", "import sys; sys.stdout.write('y' * 150000 + '\\nEND\\n')", stdout=writer, stderr=subprocess.PIPE)
        os.close(writer)
        self.assertEqual(hold.wait(timeout=queue.PUMP_SECONDS + 20), 0)
        got = b""
        while chunk := os.read(reader, 1 << 16):
            got += chunk
        self.assertEqual((len(got), got[-5:]), (150005, b"\nEND\n"))
        self.wait_for(lambda: len(self.job_log_text()) == 150005)

    def test_a_reader_that_leaves_stops_the_command_as_its_own_epipe_would_and_one_that_stays_does_not(self):
        ticks = "i=0; while [ $i -lt {count} ]; do echo tick; sleep 0.05; i=$((i+1)); done"
        stays = self.hold_popen("sh", "-c", ticks.format(count=20), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, _ = stays.communicate(timeout=60)
        self.assertEqual((stays.returncode, out), (0, b"tick\n" * 20))
        leaves = self.hold_popen("sh", "-c", ticks.format(count=400), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(leaves.stdout.readline(), b"tick\n")
        started = time.monotonic()
        leaves.stdout.close()
        self.assertEqual(leaves.wait(timeout=30), 128 + signal.SIGPIPE)
        self.assertLess(time.monotonic() - started, 10)

    def test_a_killed_hold_leaves_its_command_running_and_its_output_flowing_to_the_caller(self):
        alive = self.base / "alive.txt"
        hold = self.hold_popen("sh", "-c", f"echo first; sleep 1.5; echo after; echo alive > {alive}", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(hold.stdout.readline(), b"first\n")
        hold.kill()
        self.assertEqual(hold.wait(timeout=30), -signal.SIGKILL)
        self.assertFalse(alive.exists())
        self.assertEqual(hold.stdout.read(), b"after\n")
        self.wait_for(alive.exists)

    def test_sighup_reaches_the_command_like_sigint_and_sigterm(self):
        trap = "trap 'echo hup; exit 7' HUP; echo ready; while :; do sleep 0.1; done"
        for command, code, said in ((trap, 7, b"hup\n"), ("echo ready; exec sleep 30", 128 + signal.SIGHUP, b"")):
            with self.subTest(code=code):
                hold = self.hold_popen("sh", "-c", command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(hold.stdout.readline(), b"ready\n")
                hold.send_signal(signal.SIGHUP)
                self.assertEqual(hold.wait(timeout=30), code)
                self.assertEqual(hold.stdout.read(), said)

    def test_stdout_and_stderr_into_one_file_keep_the_order_the_command_wrote_them_in(self):
        speak = "import os\nfor n in range(3000):\n    os.write(1, b'o%d\\n' % n)\n    os.write(2, b'e%d\\n' % n)\n"
        expected = b"".join(b"o%d\ne%d\n" % (n, n) for n in range(3000))
        hold = self.hold_popen(sys.executable, "-c", speak, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, _ = hold.communicate(timeout=60)
        self.assertEqual((hold.returncode, out), (0, expected))
        self.wait_for(lambda: self.job_log_text().encode() == expected)

    def test_one_channel_serves_both_streams_only_when_both_go_to_the_same_file(self):
        queue = _load(QUEUE)
        first, second = os.pipe(), os.pipe()
        twin = os.dup(first[1])
        for fd in (*first, *second, twin):
            self.addCleanup(os.close, fd)
        for sinks, count in (((first[1], twin), 1), ((first[1], first[1]), 1), ((first[1], second[1]), 2), ((first[1], None), 2)):
            with self.subTest(sinks=sinks):
                sources, given = queue.channels(sinks)
                self.assertEqual((len(sources), len(set(given))), (count, count))
                for fd in {*sources, *given}:
                    os.close(fd)

    def test_a_hold_started_under_nohup_leaves_sighup_ignored_and_its_command_finishes(self):
        ignoring = "import os, signal, sys\nsignal.signal(signal.SIGHUP, signal.SIG_IGN)\nos.execv(sys.executable, [sys.executable, *sys.argv[1:]])\n"
        hold = subprocess.Popen(
            [sys.executable, "-c", ignoring, str(QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--",
             "sh", "-c", "echo ready; sleep 1; echo done"],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.addCleanup(hold.stdout.close)
        self.addCleanup(hold.stderr.close)
        self.assertEqual(hold.stdout.readline(), b"ready\n")
        hold.send_signal(signal.SIGHUP)
        self.assertEqual(hold.wait(timeout=30), 0)
        self.assertEqual(hold.stdout.read(), b"done\n")
        plain = self.hold_popen("sh", "-c", "echo ready; sleep 1; echo done", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(plain.stdout.readline(), b"ready\n")
        plain.send_signal(signal.SIGHUP)
        self.assertEqual(plain.wait(timeout=30), 128 + signal.SIGHUP)

    def test_the_pty_never_becomes_the_commands_controlling_terminal(self):
        probe = "exec 3<>/dev/stdout; if (exec 4</dev/tty) 2>/dev/null; then echo TTY-OPENED; else echo NO-TTY; fi"
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        hold = self.hold_popen("sh", "-c", probe, stdout=slave, stderr=subprocess.PIPE)
        self.assertEqual(hold.wait(timeout=60), 0)
        self.assertEqual(self.job_log_text(), "NO-TTY\n")
        # Trip-wire: inside the agent sandbox some parallel workers cannot hand any pty to a new session (4 of 8 full
        # runs, /dev/tty ENXIO on 3 fresh ptys); there the property is untestable, so the test skips with that reason.
        tries = []
        while len(tries) < 3 and (not tries or tries[-1] != (0, b"TTY-OPENED\r\n")):
            tries.append(self.bare_tty(probe))
        os.close(slave)
        if tries[-1] != (0, b"TTY-OPENED\r\n"):
            direct = self.bare_tty("exec 3<>/dev/stdout; exec 4</dev/tty")
            if b"No such device or address" in direct[1]:
                self.skipTest(f"here a new session gets no pty as its terminal (ENXIO), so NO-TTY in the job log proves nothing: {tries}")
            self.fail(f"{tries}; /dev/tty: {direct}")

    @staticmethod
    def bare_tty(probe: str) -> tuple[int, bytes]:
        """Args:
            probe: the sh script to run as the leader of a new session whose stdout is a fresh pty.

        Returns:
            (its exit code, what it wrote to the pty).
        """
        master, slave = os.openpty()
        try:
            done = subprocess.run(["sh", "-c", probe], stdin=subprocess.DEVNULL, stdout=slave, stderr=subprocess.STDOUT, start_new_session=True, timeout=30, check=False)
            return done.returncode, os.read(master, 1024) if select.select([master], [], [], 5)[0] else b""
        finally:
            os.close(slave)
            os.close(master)

    def test_a_second_different_terminal_gets_a_pipe_so_the_job_can_claim_no_terminal(self):
        probe = (
            "import os\nfd = os.open('/proc/self/fd/2', os.O_RDWR)\n"
            "try:\n    os.open('/dev/tty', os.O_RDWR)\n    said = 'TTY-OPENED'\n"
            "except OSError as error:\n    said = 'NO-TTY %d' % error.errno\n"
            "os.write(1, ('%s %s %s\\n' % (said, os.isatty(1), os.isatty(2))).encode())\n"
        )
        pairs = [os.openpty(), os.openpty()]
        for master, slave in pairs:
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
        hold = self.hold_popen(sys.executable, "-c", probe, stdout=pairs[0][1], stderr=pairs[1][1])
        self.assertEqual(hold.wait(timeout=60), 0)
        self.assertEqual(self.job_log_text(), "NO-TTY 6 True False\n")
        bare_master, bare_slave = os.openpty()
        self.addCleanup(os.close, bare_master)
        bare = subprocess.run([sys.executable, "-c", probe], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=bare_slave,
                              start_new_session=True, timeout=30, check=False)
        os.close(bare_slave)
        self.assertEqual((bare.returncode, bare.stdout), (0, b"TTY-OPENED False True\n"))

    def test_sweep_logs_drops_a_renewal_temp_file_a_killed_copier_left_once_it_is_old(self):
        queue = _load(QUEUE)
        logs = self.root / "logs"
        logs.mkdir()
        now = time.time()
        for name in (".test-1-1.0123456789abcdef", ".test-1-2.0123456789abcdef", ".notes", ".test-1-3.short"):
            (logs / name).write_text("x\n", encoding="utf-8")
        for name in (".test-1-1.0123456789abcdef", ".notes", ".test-1-3.short"):
            os.utime(logs / name, (now - queue.TEMP_SECONDS - 60, now - queue.TEMP_SECONDS - 60))
        self.assertEqual(queue.sweep_logs([], now), 1)
        self.assertEqual(sorted(path.name for path in logs.iterdir()), [".notes", ".test-1-2.0123456789abcdef", ".test-1-3.short"])

    def test_each_renewal_counts_the_log_generation_up(self):
        queue = _load(QUEUE)
        log = queue.JobLog("test-9-4", 100)
        path = self.root / "logs" / "test-9-4.log"
        try:
            os.setxattr(path, "user.kvb.probe", b"1")
        except OSError:
            log.close()
            self.skipTest("no user xattrs on this filesystem")
        seen = []
        for _ in range(3):
            log.write(b"line\n" * 30)
            seen.append(os.getxattr(path, queue.LOG_GENERATION))
        log.close()
        self.assertEqual(seen, [b"1", b"2", b"3"])

    def test_a_trimmed_job_log_is_a_new_file_so_a_reader_can_tell_bytes_were_dropped(self):
        queue = _load(QUEUE)
        log = queue.JobLog("test-9-3", 100)
        path = self.root / "logs" / "test-9-3.log"
        log.write(b"line 00\n" * 10)
        first = path.stat().st_ino
        log.write(b"line 01\n")
        self.assertEqual(path.stat().st_ino, first)
        log.write(b"line 02\n" * 5)
        self.assertNotEqual(path.stat().st_ino, first)
        self.assertTrue(path.read_bytes().endswith(b"line 02\n"))
        self.assertLessEqual(path.stat().st_size, 100)
        self.assertEqual([name.name for name in path.parent.iterdir()], ["test-9-3.log"])
        path.unlink()
        log.write(b"line 03\n" * 20)
        log.close()
        self.assertFalse(path.exists())

    def test_a_terminal_caller_gives_the_command_a_terminal_and_a_pipe_caller_a_pipe(self):
        probe = "import os, sys; print(os.isatty(1), os.isatty(2), sys.stdout.line_buffering, '\\x1b[32mgreen\\x1b[0m')"
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        for stderr, seen in ((subprocess.PIPE, "True False True"), (slave, "True True True")):
            with self.subTest(stderr=seen):
                hold = self.hold_popen(sys.executable, "-c", probe, stdout=slave, stderr=stderr)
                self.assertEqual(hold.wait(timeout=60), 0)
                shown = b""
                while select.select([master], [], [], 1)[0]:
                    shown += os.read(master, 4096)
                self.assertEqual(shown, f"{seen} \x1b[32mgreen\x1b[0m\r\n".encode())
                self.assertEqual(self.job_log_text(), f"{seen} \x1b[32mgreen\x1b[0m\n")
                self.history_file.unlink()
        os.close(slave)
        piped = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", sys.executable, "-c", probe)
        self.assertEqual((piped.returncode, piped.stdout), (0, "False False False \x1b[32mgreen\x1b[0m\n"))
        self.assertEqual(self.job_log_text(), "False False False \x1b[32mgreen\x1b[0m\n")

    def test_list_prunes_the_log_of_a_dead_job_and_keeps_a_living_one_and_any_path_outside_the_logs(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        me = os.getpid()
        queue = _load(QUEUE)
        logs = self.root / "logs"
        logs.mkdir()
        for name in ("test-1-5", "test-2-6"):
            (logs / f"{name}.log").write_text("x\n", encoding="utf-8")
        outside = self.root / "outside.log"
        outside.write_text("keep\n", encoding="utf-8")
        self.write_store([
            {**stored(1, "active", (gone.pid, "1"), (gone.pid, "1")), "log": "test-1-5"},
            {**stored(2, "waiting", (me, queue.identity(me)), (None, None)), "log": "test-2-6"},
            {**stored(3, "active", (gone.pid, "1"), (gone.pid, "1")), "log": "../outside"},
        ])
        self.assertEqual(self.run_queue("list").returncode, 0)
        self.assertEqual([e["id"] for e in self.entries()], ["test-2"])
        self.assertEqual(sorted(path.name for path in logs.iterdir()), ["test-2-6.log"])
        self.assertTrue(outside.exists())

    def test_sweep_logs_drops_only_unnamed_logs_older_than_the_window(self):
        queue = _load(QUEUE)
        logs = self.root / "logs"
        logs.mkdir()
        now = time.time()
        for name in ("old-1-1.log", "named-1-1.log", "fresh-1-1.log", "notes.txt"):
            (logs / name).write_text("x\n", encoding="utf-8")
        (logs / "link-1-1.log").symlink_to(self.base / "target")
        for name in ("old-1-1.log", "named-1-1.log", "notes.txt"):
            os.utime(logs / name, (now - queue.LOG_SECONDS - 60, now - queue.LOG_SECONDS - 60))
        self.assertEqual(queue.sweep_logs([{"id": "n", "log": "named-1-1"}], now), 1)
        self.assertEqual(sorted(path.name for path in logs.iterdir()), ["fresh-1-1.log", "link-1-1.log", "named-1-1.log", "notes.txt"])
        self.assertEqual(queue.sweep_logs([], now), 1)
        self.assertEqual(queue.sweep_logs([], now), 0)
