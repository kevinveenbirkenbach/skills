from __future__ import annotations

import json
import subprocess
import threading
import time
import unittest.mock
from pathlib import Path

from hub_support import files_read, runner, signing
from kvb_orchestrator import jobs, rowplaces
from test_hub_row_refusals import CARD, RowCase

RELEASE_STATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates" / "releasestates.js"
PROBE = Path(__file__).resolve().parent / "refused_row.js"
NONE_WAITS = {"count": 0, "since": None}


class PlacesCase(RowCase):
    def full(self) -> runner.Rows:
        """Returns:
            The places of a runner that runs a row in each until the test
            ends.
        """
        rows, end = runner.Rows(runner.ROWS), threading.Event()
        self.addCleanup(rows.join)
        self.addCleanup(end.set)
        for _ in range(runner.ROWS):
            rows.start(end.wait)
        return rows

    def cycle(self, rows: runner.Rows) -> None:
        host = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS)
        trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        runner.cycle(runner.hub_api.base_url(self.port), trust, runner.Scripts(None, None, None, None, None, None), host, runner.Forge(None, None, None, None, None), rows)

    def places(self) -> dict:
        return json.loads(self.get("/api/match")[2])["places"]


class TestEveryPlaceIsTaken(PlacesCase):
    def test_the_deck_says_how_many_rows_wait_and_since_when_until_one_gets_its_place(self):
        self.assertEqual(self.places(), NONE_WAITS)
        job = self.queued()
        self.cycle(self.full())
        self.assertEqual(self.places(), {"count": 1, "since": job["created_ts"]})
        free = runner.Rows(runner.ROWS)
        self.cycle(free)
        free.join()
        self.assertIsNotNone(self.httpd.hub.jobs.get(job["id"])["code"])
        self.assertEqual(self.places(), NONE_WAITS)

    def test_a_click_that_runs_out_there_is_refused_at_once_and_told_once(self):
        job, hub = self.queued(), self.httpd.hub
        self.cycle(self.full())
        expires = job["proof"]["payload"]["expires"]
        hub.refuse_lapsed(expires - 1)
        self.assertEqual((hub.jobs.get(job["id"])["status"], self.told()), ("queued", []))
        hub.refuse_lapsed(expires)
        hub.refuse_lapsed(expires + 1)
        ended = hub.jobs.get(job["id"])
        self.assertEqual((ended["status"], ended["started"], ended["finished"]), ("refused", None, expires))
        self.assertEqual((self.told(), self.places()), ([f"⛔ push did not start: {jobs.LAPSED}"], NONE_WAITS))
        files_read(self)
        card = self.match_cards()[CARD]
        self.assertEqual((card["blocked"], card["refused"]), ("", jobs.LAPSED))

    def test_a_runner_that_started_again_waits_for_no_place(self):
        self.queued()
        self.cycle(self.full())
        for scope, count in (({"scope": "docker"}, 1), ({}, 0)):
            with self.subTest(scope=scope):
                self.httpd.hub.restart_runner(json.dumps(scope).encode())
                self.assertEqual(self.places()["count"], count)

    def test_a_body_that_lists_no_job_ids_is_refused(self):
        for waiting in ("0" * 16, ["../x"], [7], None):
            with self.subTest(waiting=waiting):
                self.assertEqual(self.post_json(runner.PLACES, {"waiting": waiting}, self.client())[0], 400)


class TestLapses(PlacesCase):
    def test_the_watch_refuses_it_without_a_runner_and_goes_on_after_a_failed_pass(self):
        job, hub = self.queued(), self.httpd.hub
        stop, late = threading.Event(), unittest.mock.Mock(wraps=time, time=lambda: time.time() + signing.LIFETIME + 1)
        real = hub.jobs.copied
        with unittest.mock.patch.object(rowplaces, "LAPSE_SECONDS", 0.05), unittest.mock.patch.object(rowplaces, "time", late), unittest.mock.patch.object(hub.jobs, "copied", side_effect=[OSError("disk"), *[unittest.mock.DEFAULT] * 1000], wraps=real), unittest.mock.patch("sys.stderr") as said:
            watch = rowplaces.lapses(hub, stop)
            self.settle(lambda: hub.jobs.get(job["id"])["status"] == "refused")
            self.settle(lambda: self.told() != [])
            stop.set()
            watch.join()
        self.assertIn("OSError: disk", "".join(call.args[0] for call in said.write.call_args_list))


class TestRefusedRow(unittest.TestCase):
    def test_a_row_that_never_started_shows_no_exit_code_and_holds_no_release_card(self):
        done = subprocess.run(["node", str(PROBE), str(RELEASE_STATES)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), ["refused", "Not started", "Not started", "❌", False])


if __name__ == "__main__":
    unittest.main()
