from __future__ import annotations

import json
import time
from unittest import mock

from hub_case import HubCase
from hub_support import bare_proof, key, runner
from kvb_orchestrator.needsyou import ANSWER_ROUTE, ANSWER_SIGN_ROUTE, NEEDS_YOU
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT

DEVICE_JOB = "printf '! First copy your one-time code: ABCD-1234\\nOpen this URL to continue in your web browser: https://github.com/login/device\\n'; sleep 30"
CONFIRM_JOB = "printf 'Continue? [y/N] '; read answer; echo \"got $answer\""
SECRET_JOB = "printf 'Password:\\nleaked-%s\\n' after; sleep 30"
TTY_JOB = "printf 'Pseudo-terminal will not be allocated because stdin is not a terminal.\\n' >&2; sleep 30"
PARK = 3.0
CONFIRM = {"kind": "confirm", "prompt": "Continue? [y/N]", "code": None, "url": None, "enter": False, "until": None}


class Answering(HubCase):
    def answer_proof(self, job_id: str, answer: str, signer) -> dict:
        status, _, body = self.post_json(ANSWER_SIGN_ROUTE, {"id": job_id, "answer": answer}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return signer.proof(json.loads(body)["payload"], self.origin)

    def answer(self, job_id: str, answer: str, signed: dict) -> tuple[int, bytes]:
        """Args:
            signed: {} for a body without a proof, else {"proof": ...}.
        """
        status, _, body = self.post_json(ANSWER_ROUTE, {"id": job_id, "answer": answer, **signed}, self.guard(self.host))
        return status, body


class TestSignedAnswers(Answering):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        now = time.time()
        fields = {"command": "docker image prune", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": "", NEEDS_YOU: CONFIRM, "code": None, "output": "", "started": now, "finished": None, "dismissed": False}
        self.first, self.second = (self.httpd.hub.jobs.add({**fields, "task": f"operator/{name}", "created_ts": now + index})["id"] for index, name in enumerate(("a", "b")))

    def test_a_signed_answer_waits_for_the_runner(self):
        status, body = self.answer(self.first, "yes", {"proof": self.answer_proof(self.first, "yes", self.signer)})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.httpd.hub.prompt_answers.take(self.first), "y")

    def test_negative_control_an_unsigned_replayed_or_mismatched_answer_is_refused(self):
        stranger = key(-7, "stranger")
        used = self.answer_proof(self.first, "yes", self.signer)
        self.assertEqual(self.answer(self.first, "yes", {"proof": used})[0], 200)
        self.httpd.hub.prompt_answers.take(self.first)
        for name, job_id, signed in (
            ("no proof", self.second, {}),
            ("null proof", self.second, {"proof": None}),
            ("signed for job A, sent for job B", self.second, {"proof": self.answer_proof(self.first, "yes", self.signer)}),
            ("signed for No, sent as Yes", self.second, {"proof": self.answer_proof(self.second, "no", self.signer)}),
            ("unpinned key", self.second, {"proof": self.answer_proof(self.second, "yes", stranger)}),
            ("replayed", self.first, {"proof": used}),
        ):
            with self.subTest(name):
                status, body = self.answer(job_id, "yes", signed)
                self.assertEqual(status, 403, body)
                self.assertIsNone(self.httpd.hub.prompt_answers.take(job_id))

    def test_a_job_that_no_longer_runs_stays_a_conflict(self):
        self.httpd.hub.jobs.change(self.second, {"status": "done"})
        for route, payload in ((ANSWER_SIGN_ROUTE, {"id": self.second, "answer": "yes"}), (ANSWER_ROUTE, {"id": self.second, "answer": "yes", "proof": None})):
            with self.subTest(route):
                status, _, body = self.post_json(route, payload, self.guard(self.host))
                self.assertEqual(status, 409, body)


class TestNeedsYouRunner(Answering):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(runner, "BEAT", 0.2), mock.patch.object(runner, "PARK_SECONDS", PARK), mock.patch.object(runner, "refusal", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.host_runner = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS, session=dict)
        self.trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        self.seq = 0

    def queued(self, slug: str, command: str) -> str:
        self.seq += 1
        fields = {"task": f"operator/{slug}", "command": command, "directory": str(self.outside), "sha256": "", "status": "queued", "proof": bare_proof(f"operator/{slug}"), "head": "", "shown": None}
        return self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time() + self.seq, "started": None, "finished": None, "dismissed": False})["id"]

    def cycle(self, rows: runner.Rows) -> None:
        forged = runner.Forge(sample=None, gh=None, audit=self.state / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        runner.cycle(runner.hub_api.base_url(self.port), self.trust, scripts, self.host_runner, forged, rows)

    def job(self, job_id: str) -> dict:
        return self.httpd.hub.jobs.get(job_id)

    def needs(self, job_id: str, kind: str) -> bool:
        return (self.job(job_id).get("needs_you") or {}).get("kind") == kind

    def cli_calls(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == OPERATOR_SCRIPT and args[0] == "cli"]

    def test_a_device_job_parks_the_next_job_runs_and_the_timeout_hands_it_to_the_cli(self):
        row = {"title": DEVICE_JOB, "workdir": str(self.outside), "description": "refresh the token", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}}
        self.write_council({"rasci.json": {"operator/token": row}})
        rows = runner.Rows(1)
        self.addCleanup(rows.join)
        parked, lint = self.queued("token", DEVICE_JOB), self.queued("lint", "echo second")
        self.cycle(rows)
        self.settle(lambda: self.needs(parked, "device"))
        found = self.job(parked)["needs_you"]
        self.assertEqual((found["code"], found["url"], found["prompt"]), ("ABCD-1234", "https://github.com/login/device", "! First copy your one-time code: ABCD-1234"))
        self.assertEqual([(row["job"], row["kind"]) for row in self.snapshot()["needs_you"]], [(parked, "device")])
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        card = next(card for card in json.loads(body)["cards"] if card["id"] == "operator:operator/token")
        self.assertEqual(card["blocked_kind"], "needs_you")
        self.assertTrue(card["blocked"].startswith("Needs you: the command waits for a browser or device login"), card["blocked"])
        refused, _, _ = self.post_json(ANSWER_ROUTE, {"id": parked, "answer": "yes"}, self.guard(self.host))
        self.assertEqual(refused, 409)
        self.cycle(rows)
        self.settle(lambda: self.job(lint)["status"] == "done")
        self.assertEqual(self.job(parked)["status"], "running")
        self.settle(lambda: self.job(parked)["status"] == "failed")
        ended = self.job(parked)
        self.assertEqual(ended["cli"], runner.PARKED_CLI.format(minutes=round(PARK / 60)))
        self.assertEqual(self.cli_calls(), [["cli", "token", f"--command={DEVICE_JOB}", f"--dir={self.outside}", f"--why={ended['cli']}"]])
        self.assertEqual(self.snapshot()["needs_you"], [])

    def test_a_job_that_says_it_waits_frees_its_place_without_a_time_limit_until_its_next_line(self):
        go, end = self.outside / "go", self.outside / "end"
        until = "until [ -e {} ]; do sleep 0.1; done"
        waits = f"echo '{runner.prompts.WAITS}green main, open https://github.com/o/r'; {until.format(go)}; echo working; {until.format(end)}"
        rows = runner.Rows(1)
        self.addCleanup(rows.join)
        self.addCleanup(end.touch)
        first, second = self.queued("upload", waits), self.queued("lint", "echo second")
        self.cycle(rows)
        self.settle(lambda: self.job(first)["output"] != "")
        self.settle(rows.free)
        self.cycle(rows)
        self.settle(lambda: self.job(second)["status"] == "done")
        time.sleep(PARK)
        self.assertEqual((self.job(first)["status"], self.job(first).get("needs_you"), self.cli_calls()), ("running", None, []))
        go.touch()
        self.settle(lambda: not rows.free())
        end.touch()
        self.settle(lambda: self.job(first)["status"] == "done")

    def test_rows_that_only_wait_in_every_place_leave_the_places_free_for_one_more(self):
        end = self.outside / "end"
        waits = f"echo '{runner.prompts.WAITS}green main, open https://github.com/o/r'; until [ -e {end} ]; do sleep 0.1; done"
        rows = runner.Rows(runner.ROWS)
        self.addCleanup(rows.join)
        self.addCleanup(end.touch)
        waiting = [self.queued(f"upload-{number}", waits) for number in range(runner.ROWS)]
        self.cycle(rows)
        self.settle(lambda: len(rows.parked) == runner.ROWS)
        last = self.queued("lint", "echo last")
        self.cycle(rows)
        self.settle(lambda: self.job(last)["status"] == "done")
        self.assertEqual({self.job(job)["status"] for job in waiting}, {"running"})

    def test_a_confirm_job_gets_the_signed_yes_through_the_hub(self):
        signer = self.pin()
        rows = runner.Rows(2)
        self.addCleanup(rows.join)
        asked = self.queued("prune", CONFIRM_JOB)
        self.cycle(rows)
        self.settle(lambda: self.needs(asked, "confirm"))
        self.assertEqual(self.answer(asked, "yes", {})[0], 403)
        status, body = self.answer(asked, "yes", {"proof": self.answer_proof(asked, "yes", signer)})
        self.assertEqual(status, 200, body)
        self.settle(lambda: self.job(asked)["status"] == "done")
        self.assertIn("got y", self.job(asked)["output"])
        self.assertEqual(self.cli_calls(), [])

    def test_a_password_prompt_cancels_the_job_for_the_cli_and_keeps_no_line_after_it(self):
        rows = runner.Rows(2)
        self.addCleanup(rows.join)
        secret = self.queued("rotate", SECRET_JOB)
        self.cycle(rows)
        self.settle(lambda: self.job(secret)["status"] == "failed")
        ended = self.job(secret)
        self.assertEqual((ended["output"], ended["cli"], ended["needs_you"]["kind"]), ("Password:\n", runner.SECRET_CLI, "secret"))
        self.assertNotIn("leaked-after", json.dumps(self.httpd.hub.jobs.listed()))
        self.assertEqual([args[-1] for args in self.cli_calls()], [f"--why={runner.SECRET_CLI}"])

    def test_a_job_without_the_terminal_it_needs_is_cancelled_for_the_cli_at_once(self):
        rows = runner.Rows(2)
        self.addCleanup(rows.join)
        tty = self.queued("unlock", TTY_JOB)
        self.cycle(rows)
        self.settle(lambda: self.job(tty)["status"] == "failed")
        ended = self.job(tty)
        self.assertEqual((ended["cli"], ended["needs_you"]["kind"]), (runner.TERMINAL_CLI, "terminal"))
        self.assertEqual([args[-1] for args in self.cli_calls()], [f"--why={runner.TERMINAL_CLI}"])
