from __future__ import annotations

import fcntl
import importlib.util
import os
import subprocess
import termios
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


class TestCopierTerminal(unittest.TestCase):
    def test_a_command_started_right_after_outlet_never_takes_a_slow_copiers_terminal(self):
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
        read, write = os.pipe()
        try:
            child = subprocess.Popen(["sh", "-c", PROBE.format(out=write)], stdout=given[0], stderr=given[1], pass_fds=(write,), start_new_session=True)
        finally:
            os.close(write)
            for fd in set(given):
                os.close(fd)
        self.assertEqual(child.wait(timeout=30), 0)
        with os.fdopen(read, "rb") as answer:
            self.assertEqual(answer.read(), b"NO-TTY\n")
        queue.flushed(copier)


if __name__ == "__main__":
    unittest.main()
