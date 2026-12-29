from __future__ import annotations

import fcntl
import json
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

import test_watch as base


class TestWatchAlertFile(unittest.TestCase):
    setUp = base.TestWatchCommands.setUp
    _write_config = base.TestWatchCommands._write_config
    _env = base.TestWatchCommands._env

    def test_the_watch_hook_waits_for_an_alert_file_that_is_being_written_anew(self):
        self.root.mkdir()
        (self.root / "watch.json").write_text(json.dumps({"stage": "ok", "checked": time.time()}), encoding="utf-8")
        alerts = self.root / "alerts.jsonl"
        payload = json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit"})
        with alerts.open("w", encoding="utf-8") as writer:
            fcntl.flock(writer, fcntl.LOCK_EX)
            hook = subprocess.Popen([sys.executable, str(base.WATCH), "watch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self._env())
            self.addCleanup(hook.kill)
            hook.stdin.write(payload)
            hook.stdin.close()
            waits = re.compile(rf"-> FLOCK +ADVISORY +READ +{hook.pid} ")
            while hook.poll() is None and not waits.search(Path("/proc/locks").read_text(encoding="ascii")):
                time.sleep(0.01)
            writer.write(json.dumps({"id": time.time_ns(), "stage": "critical", "text": "RESOURCE CRITICAL: full"}) + "\n")
        shown, said = hook.stdout.read(), hook.stderr.read()
        self.assertEqual(hook.wait(timeout=30), 0, said)
        self.assertIn("RESOURCE CRITICAL", shown)


if __name__ == "__main__":
    unittest.main()
