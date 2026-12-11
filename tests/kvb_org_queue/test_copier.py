from __future__ import annotations

import fcntl
import importlib.util
import os
import resource
import subprocess
import termios
import threading
import time
import unittest
from unittest import mock

from kvb_org_queue.support import QUEUE

PROBE = "exec 3<>/dev/stdout; if (exec 4</dev/tty) 2>/dev/null; then echo TTY-OPENED >&{out}; else echo NO-TTY >&{out}; fi"


def load():
    spec = importlib.util.spec_from_file_location("queue_copier_under_test", QUEUE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def probe(stdout: int, stderr: int) -> bytes:
    """Args:
        stdout, stderr: the descriptors the probe's new session gets.

    Returns:
        TTY-OPENED or NO-TTY, as the probe saw /dev/tty.
    """
    read, write = os.pipe()
    try:
        child = subprocess.Popen(["sh", "-c", PROBE.format(out=write)], stdout=stdout, stderr=stderr, pass_fds=(write,), start_new_session=True)
    finally:
        os.close(write)
    child.wait(timeout=30)
    with os.fdopen(read, "rb") as answer:
        return answer.read()


class TestCopierTerminal(unittest.TestCase):
    def test_a_command_started_right_after_outlet_never_takes_a_slow_copiers_terminal(self):
        bare_master, bare_slave = os.openpty()
        self.addCleanup(os.close, bare_master)
        self.addCleanup(os.close, bare_slave)
        control = probe(bare_slave, bare_slave)
        if control != b"TTY-OPENED\n":
            self.skipTest(f"here a new session gets no pty as its terminal ({control!r}), so NO-TTY would prove nothing")
        queue = load()
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        real = fcntl.ioctl

        def slow(fd: int, request: int, *args: object) -> object:
            if request == termios.TIOCSCTTY:
                time.sleep(1)
            return real(fd, request, *args)

        with mock.patch.object(fcntl, "ioctl", slow):
            given, copier = queue.outlet((slave, slave), None)
        try:
            answer = probe(given[0], given[1])
        finally:
            for fd in set(given):
                os.close(fd)
        self.assertEqual(answer, b"NO-TTY\n")
        queue.flushed(copier)

    def test_flushed_skips_a_late_ready_and_waits_for_the_drain_reply(self):
        queue = load()
        control_read, control = os.pipe()
        ack, ack_write = os.pipe()
        self.addCleanup(os.close, control_read)
        self.addCleanup(os.close, ack_write)
        os.write(ack_write, queue.READY)
        flushing = threading.Thread(target=queue.flushed, args=((os.getpid(), control, ack),), daemon=True)
        flushing.start()
        self.assertEqual(os.read(control_read, 1), b"\n")
        flushing.join(0.3)
        self.assertTrue(flushing.is_alive(), "flushed() returned on the late READY")
        os.write(ack_write, b"\n")
        flushing.join(1)
        self.assertFalse(flushing.is_alive(), "flushed() ignored the drain reply")

    def test_the_ready_wait_takes_a_descriptor_above_fd_setsize(self):
        queue = load()
        soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft <= 1100:
            self.skipTest(f"the open-file limit {soft} leaves no descriptor above 1024")
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        self.addCleanup(os.close, write)
        high = os.dup2(read, 1100)
        self.addCleanup(os.close, high)
        os.write(write, queue.READY)
        queue.await_ready(high)
        self.assertFalse(queue.readable(high, 0))
