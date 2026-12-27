from __future__ import annotations

import json
import os
import time
import unittest

from hub_case import HubCase
from kvb_orchestrator import joblogs

SECRET = "plain-secret-words"
RUNNING = "test-1-1700000000000000001"
FINISHED = "test-2-1700000000000000002"


class TestHubQueueLogTail(HubCase):
    def setUp(self):
        super().setUp()
        now = time.time()
        self.logs = self.council / "logs"
        self.logs.mkdir(parents=True)
        self.running = self.logs / f"{RUNNING}.log"
        self.running.write_text("".join(f"step {n}\n" for n in range(300)) + f"token={SECRET}\nAuthorization: Bearer {SECRET}\n", encoding="utf-8")
        (self.logs / f"{FINISHED}.log").write_text("built\nghp_" + "A" * 36 + "\n", encoding="utf-8")
        (self.council / "outside.log").write_text(f"token={SECRET}\n", encoding="utf-8")
        entry = {"id": "test-1", "kind": "test", "task": "work/a", "status": "active", "enqueued": now - 30, "granted": now - 20, "cmd": "make test", "session": "s1", "log": RUNNING}
        (self.council / "queue.json").write_text(json.dumps({"seq": 2, "entries": [entry]}), encoding="utf-8")
        rows = [
            {"id": "test-2-1", "kind": "test", "signature": "make lint", "task": "work/a", "log": FINISHED, "start": now - 300, "end": now - 200, "exit": 3},
            {"id": "test-3-1", "kind": "test", "signature": "x", "task": "work/a", "log": "../outside", "start": now - 300, "end": now - 100, "exit": 0},
        ]
        (self.council / "queue-history.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def tail(self, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/queue/log/tail", payload, self.guard(self.host))
        return status, body

    def test_the_tail_of_a_running_job_is_its_last_200_lines_each_masked_without_a_passkey(self):
        status, body = self.tail({"job": RUNNING})
        self.assertEqual(status, 200, body)
        self.assertNotIn(SECRET.encode(), body)
        found = json.loads(body)
        self.assertEqual((found["job"], found["done"], found["exit"], len(found["lines"])), (RUNNING, False, None, joblogs.SHEET_LINES))
        self.assertEqual(found["lines"][0], "step 102")
        self.assertEqual(found["lines"][-2:], ["token=***", "Authorization: Bearer ***"])

    def test_a_finished_job_shows_its_last_lines_and_exit_code_masked(self):
        found = json.loads(self.tail({"job": FINISHED})[1])
        self.assertEqual((found["done"], found["exit"], found["lines"]), (True, 3, ["built", "***"]))

    def test_the_tail_grows_with_the_log(self):
        with self.running.open("a", encoding="utf-8") as handle:
            handle.write("next line\n")
        self.assertEqual(json.loads(self.tail({"job": RUNNING})[1])["lines"][-1], "next line")

    def test_a_path_a_traversal_a_link_or_an_unlisted_log_is_refused_without_a_byte(self):
        os.symlink(self.council / "outside.log", self.logs / "test-9-1.log")
        linked = {"id": "test-9-1", "kind": "test", "signature": "y", "task": "work/a", "log": "test-9-1", "start": time.time() - 60, "end": time.time() - 30, "exit": 0}
        with (self.council / "queue-history.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(linked) + "\n")
        for job in ("../outside", "/etc/passwd", f"{RUNNING}/../../outside", "outside", "test-9-1", "", None, 7):
            with self.subTest(job=job):
                status, body = self.tail({"job": job})
                self.assertEqual(status, 400, body)
                self.assertNotIn(SECRET.encode(), body)
        self.assertEqual(self.tail({"job": RUNNING, "offset": 0})[0], 400)
        self.assertEqual(self.get("/api/queue/log/tail")[0], 405)


if __name__ == "__main__":
    unittest.main()
