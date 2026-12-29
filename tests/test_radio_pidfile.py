from __future__ import annotations

import unittest

import test_radio as base
from radio_support import hand_over


class TestRadioPidfile(unittest.TestCase):
    setUp = base.TestRadio.setUp
    _env = base.TestRadio._env
    _exec = base.TestRadio._exec
    _cli = base.TestRadio._cli
    _pidfile = base.TestRadio._pidfile
    _spawn = base.TestRadio._spawn
    _listen = base.TestRadio._listen
    _listening = base.TestRadio._listening
    _events = base.TestRadio._events
    _stop = base.TestRadio._stop
    _finish = base.TestRadio._finish

    def test_an_owner_written_into_an_emptied_pid_file_reaches_no_listener(self):
        proc = self._listen("s2")
        with self._pidfile("s2").open("w", encoding="utf-8") as emptied:
            self.assertEqual(self._events("s2", 2), ["start", "renewal: rewrote the pid file, which had vanished"])
            self._listening(proc, "s2")
            emptied.write("0")
        self.assertEqual(self._pidfile("s2").read_text(encoding="utf-8"), str(proc.pid))
        hand_over(self._pidfile("s2"), "0")
        self.assertEqual(self._finish(proc), (0, []))
        self.assertEqual(self._events("s2"), ["start", "renewal: rewrote the pid file, which had vanished", "exit 0: listener 0 took over"])


if __name__ == "__main__":
    unittest.main()
