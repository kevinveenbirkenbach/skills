from __future__ import annotations

import contextlib
import io
import json
import threading
import time
import urllib.error
from pathlib import Path
from unittest import TestCase, main, mock

from hub_case import HubCase, hostkey
from hub_support import own_scratch, runner
from kvb_orchestrator.containers import CONTAINERS_POST
from kvb_orchestrator.runnerdoor import PREVIEWS_ROUTE, RESTART_ROUTE
from stubs import stub

runnercall = runner.runnercall
UNKNOWN = "0123456789abcdef"
CLAIM = {"shown": True}
DONE = {"output": "ok", "code": 0, "refused": False, "checked": None}
ROW = "git push"
DOCKER = "kvb-docker-job " + "a" * 16


class RunnerCase(HubCase):
    def setUp(self):
        super().setUp()
        door = mock.patch.object(runnercall, "DOOR", runnercall.Door())
        door.start()
        self.addCleanup(door.stop)
        own_scratch(self)

    def job(self, command: str, status: str) -> str:
        now = time.time()
        fields = {"task": "operator/x", "command": command, "directory": str(self.outside), "sha256": "", "shown": None, "proof": None, "code": None, "output": "", "created_ts": now, "finished": None, "dismissed": False, "head": ""}
        return self.httpd.hub.jobs.add({**fields, "status": status, "started": now if status == "running" else None})["id"]

    def state_of(self, job_id: str) -> str:
        return self.httpd.hub.jobs.get(job_id)["status"]

    def unsigned(self, path: str, payload: dict) -> int:
        return self.post_json(path, payload, self.client())[0]

    def tool(self, text: str) -> str:
        path = stub("hub/host-secret-tool.sh", self.outside / "secret-tool")
        (self.outside / "stored").write_text(text, encoding="utf-8")
        return str(path)

    def asked(self) -> bool:
        return (self.outside / "asked").exists()

    def base(self) -> str:
        return runner.hub_api.base_url(self.port)

    def serve(self, tool: str, *flags: str) -> tuple[int, str]:
        argv = ["--port", str(self.port), "--interval", "0.05", "--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state), "--secret-tool", tool, *flags]
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            code = runner.serve(runner.arguments(argv), None)
        return code, printed.getvalue()


class TestLinkedHub(RunnerCase):
    def paths(self) -> dict[str, dict]:
        admission = f"/api/runner/admissions/{UNKNOWN}"
        job = f"/api/runner/{UNKNOWN}"
        return {f"{job}/claim": CLAIM, f"{job}/report": DONE, f"{job}/admit": {}, f"{admission}/hold": {}, f"{admission}/beat": {}, f"{admission}/end": {}, RESTART_ROUTE: {}, PREVIEWS_ROUTE: {}, "/api/runner/harnesses": {}, "/api/runner/places": {}, "/api/sources/details": {}, "/api/runner/checks": {}}

    def test_a_linked_hub_takes_no_unsigned_call_of_the_runner_and_an_unlinked_one_takes_each(self):
        before = {path: self.unsigned(path, payload) for path, payload in self.paths().items()}
        self.assertNotIn(403, before.values())
        self.pair_host(self.pin())
        after = {path: self.unsigned(path, payload) for path, payload in self.paths().items()}
        self.assertEqual(set(after.values()), {403}, after)

    def test_a_job_stays_as_it_is_until_the_linked_computer_signs(self):
        key = self.pair_host(self.pin())
        waiting, running = self.job(ROW, "queued"), self.job(ROW, "running")
        self.assertEqual([self.unsigned(f"/api/runner/{waiting}/claim", CLAIM), self.unsigned(f"/api/runner/{running}/report", DONE), self.unsigned(RESTART_ROUTE, {})], [403, 403, 403])
        self.assertEqual((self.state_of(waiting), self.state_of(running)), ("queued", "running"))
        self.assertEqual(self.host_call(hostkey.generated(), "POST", f"/api/runner/{waiting}/claim", CLAIM)[0], 403)
        self.assertEqual(self.state_of(waiting), "queued")
        self.assertEqual(self.host_call(key, "POST", f"/api/runner/{running}/report", DONE)[0], 200)
        self.assertEqual(self.host_call(key, "POST", f"/api/runner/{waiting}/claim", CLAIM)[0], 200)
        self.assertEqual((self.state_of(waiting), self.state_of(running)), ("running", "done"))

    def test_the_docker_runner_without_a_key_reaches_only_docker_jobs(self):
        self.pair_host(self.pin())
        docker, other = self.job(DOCKER, "queued"), self.job(ROW, "running")
        self.assertEqual(self.unsigned(f"/api/runner/{docker}/claim", CLAIM), 200)
        self.assertEqual(self.unsigned(CONTAINERS_POST, {"containers": []}), 200)
        self.assertEqual(self.unsigned(RESTART_ROUTE, {"scope": "docker"}), 200)
        self.assertEqual((self.state_of(docker), self.state_of(other)), ("failed", "running"))


class TestRunnerSigns(RunnerCase):
    def test_the_runner_of_a_linked_computer_claims_and_ends_a_job(self):
        tool = self.tool(hostkey.exported(self.pair_host(self.pin())))
        job = self.job(ROW, "queued")
        code, printed = self.serve(tool, "--once")
        self.assertEqual((code, printed), (0, ""))
        self.assertEqual(self.state_of(job), "refused")

    def test_the_runner_signs_with_a_library_that_cannot_load_the_post_quantum_key(self):
        stored = json.loads(hostkey.exported(self.pair_host(self.pin())))
        tool = self.tool(json.dumps({**stored, "mlkem": "AA", "x25519": "AA"}))
        job = self.job(ROW, "queued")
        with mock.patch.object(hostkey.hostkem, "mlkem", None):
            self.assertRaises(OSError, hostkey.looked_up, tool)
            code, printed = self.serve(tool, "--once")
        self.assertEqual((code, printed, self.state_of(job)), (0, "", "refused"))

    def test_a_malformed_entry_is_no_key(self):
        for text in ("", "no json", "[]", "{}", json.dumps({"sign": "x", "seal": "x"})):
            with self.subTest(text=text):
                self.assertIsNone(hostkey.signer(self.tool(text)))

    def test_a_computer_that_is_not_linked_never_asks_the_secret_service(self):
        job = self.job(ROW, "queued")
        self.assertEqual(self.serve(self.tool(""), "--once")[0], 0)
        self.assertEqual((self.state_of(job), self.asked()), ("refused", False))

    def test_a_key_linked_anew_is_read_again(self):
        signer = self.pin()
        runnercall.DOOR.secret_tool = self.tool(hostkey.exported(self.pair_host(signer)))
        runner.call(self.base(), RESTART_ROUTE, {})
        self.tool(hostkey.exported(self.pair_host(signer)))
        with mock.patch.object(runnercall, "LOOK_SECONDS", 0.0):
            self.assertEqual(runner.call(self.base(), RESTART_ROUTE, {}), {"failed": []})

    def test_the_end_of_a_job_outlasts_the_seconds_after_a_start_of_the_hub(self):
        runnercall.DOOR.secret_tool = self.tool(hostkey.exported(self.pair_host(self.pin())))
        job, desk = self.job(ROW, "running"), self.httpd.hub.host_desk
        started, desk.started = desk.started, int(time.time())
        opens = threading.Timer(0.5, setattr, (desk, "started", started))
        opens.start()
        self.addCleanup(opens.join)
        with mock.patch.object(runnercall, "PAUSE", 0.05):
            self.assertEqual(runner.sender(self.base(), job)({**DONE, "code": None}), {})
            self.assertEqual(runner.sender(self.base(), job)(DONE)["status"], "done")

    def test_a_runner_without_its_key_says_so_once_and_ends(self):
        self.pair_host(self.pin())
        job = self.job(ROW, "queued")
        with mock.patch.multiple(runnercall, PATIENCE=0.0, PAUSE=0.0, LOOK_SECONDS=0.0):
            code, printed = self.serve(self.tool(""))
        self.assertEqual((code, self.state_of(job)), (1, "queued"))
        self.assertEqual([printed.count(text) for text in (runnercall.NO_KEY, runnercall.SHUT)], [1, 1])

    def test_a_secret_service_that_cannot_be_asked_leaves_the_refusal(self):
        self.pair_host(self.pin())
        runnercall.DOOR.secret_tool = str(Path(self.outside) / "missing")
        with contextlib.redirect_stderr(io.StringIO()) as printed, self.assertRaises(urllib.error.HTTPError) as refused:
            runner.call(self.base(), RESTART_ROUTE, {})
        self.assertEqual(refused.exception.code, 403)
        self.assertIn("FileNotFoundError", printed.getvalue())
        self.assertNotIn("missing", printed.getvalue())


class TestPatience(TestCase):
    def test_only_a_refusal_is_tried_again(self):
        answers = [urllib.error.HTTPError("http://hub", code, "", None, None) for code in (403, 403, 409)]
        send = mock.Mock(side_effect=answers)
        with mock.patch.object(runnercall, "PAUSE", 0.0), self.assertRaises(urllib.error.HTTPError) as last:
            runnercall.patient(send)
        self.assertEqual((last.exception.code, send.call_count), (409, 3))

    def test_a_hub_that_is_away_gets_the_call_once_it_is_back(self):
        send = mock.Mock(side_effect=[urllib.error.URLError("refused"), ConnectionResetError(), {"status": "done"}])
        with mock.patch.object(runnercall, "PAUSE", 0.0):
            self.assertEqual(runnercall.patient(send), {"status": "done"})

    def test_a_hub_that_stays_away_ends_the_patience(self):
        send = mock.Mock(side_effect=urllib.error.URLError("refused"))
        with mock.patch.multiple(runnercall, PAUSE=0.0, PATIENCE=0.0), self.assertRaises(urllib.error.URLError):
            runnercall.patient(send)
        self.assertEqual(send.call_count, 1)


class TestDoor(TestCase):
    def test_a_slow_secret_service_holds_up_no_other_thread(self):
        door, asked, free = runnercall.Door(), threading.Event(), threading.Event()
        door.secret_tool = "secret-tool"

        def slow(_tool: str) -> None:
            asked.set()
            free.wait(30)

        with mock.patch.object(hostkey, "signer", slow), contextlib.redirect_stderr(io.StringIO()):
            look = threading.Thread(target=door.renewed)
            look.start()
            self.assertTrue(asked.wait(10))
            other = threading.Thread(target=lambda: (door.answered(False), door.shut()))
            other.start()
            other.join(5)
            held = other.is_alive()
            free.set()
            look.join()
            other.join()
        self.assertFalse(held)


if __name__ == "__main__":
    main()
