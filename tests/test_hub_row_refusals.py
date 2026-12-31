from __future__ import annotations

import io
import json
import time
from contextlib import redirect_stderr
from unittest import main, mock

from hub_support import files_read, runner, signing
from kvb_orchestrator import handover, jobs
from kvb_orchestrator.register import REGISTER, read_register
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT
from test_hub_one_confirmation import OneConfirmationCase

TASK = "operator/push"
CARD = f"operator:{TASK}"


REFUSED = json.dumps({"output": f"refused: {signing.EXPIRED}", "code": None, "refused": True}).encode()


class RowCase(OneConfirmationCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.add()

    def add(self) -> None:
        added = self.real(OPERATOR_SCRIPT, ["add", "push", "--dir", str(self.pages), "--command", "git status", "--reason", "r", "--check", "manual", "--kind", handover.ROW_KIND, "--session", "Skills"])
        self.assertEqual(added["code"], 0, added["stderr"])

    def row(self) -> dict:
        return read_register(self.council / REGISTER)[TASK]

    def queued(self) -> dict:
        """Returns:
            The job of the row once its card was read and signed.
        """
        files_read(self)
        card = self.match_cards()[CARD]
        entry = {**self.entry("operator", TASK, "", card["sha256"]), "payload": card["hash"]}
        self.released([entry], self.signed([entry], self.signer), lambda: any(job["status"] == "queued" for job in self.httpd.hub.jobs.listed()))
        return self.job_of(TASK)

    def told(self) -> list[str]:
        news = self.council / "news.jsonl"
        return [message["text"] for message in map(json.loads, news.read_text(encoding="utf-8").splitlines()) if message["from"] == "Operator"] if news.exists() else []

    def cycle(self, clock: object) -> None:
        """Args:
            clock: stands for the time module in the runner.
        """
        host = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS)
        trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        with mock.patch.object(runner, "time", clock):
            runner.cycle(runner.hub_api.base_url(self.port), trust, runner.Scripts(None, None, None, None, None, None), host, runner.Forge(None, None, None, None, None))


class TestLateResults(RowCase):
    def test_a_late_failure_changes_no_row_added_again_since(self):
        job = self.queued()
        self.add()
        self.ended(TASK, 1, "too late")
        self.assertEqual((self.httpd.hub.jobs.get(job["id"])["status"], self.row()["status"], self.row().get("failed")), ("failed", "queued", None))
        self.assertEqual(self.told(), [])

    def test_a_late_success_closes_no_row_added_again_since(self):
        self.queued()
        self.add()
        self.ended(TASK, 0, "")
        self.assertEqual(self.row()["status"], "queued")

    def test_the_result_of_the_row_as_it_was_added_closes_it(self):
        self.queued()
        self.ended(TASK, 0, "")
        self.assertEqual(self.row()["status"], "done")


class TestLapsedWhileItWaited(RowCase):
    def test_a_row_whose_approval_ran_out_tells_its_owner_once_and_its_card_says_so(self):
        job = self.queued()
        self.cycle(mock.Mock(wraps=time, time=lambda: time.time() + signing.LIFETIME + 1))
        self.assertEqual(self.httpd.hub.jobs.get(job["id"])["status"], "refused")
        self.assertEqual(self.told(), [f"⛔ push did not start: {jobs.LAPSED}"])
        self.assertEqual(self.row()["status"], "queued")
        files_read(self)
        card = self.match_cards()[CARD]
        self.assertEqual((card["blocked"], card["refused"]), ("", jobs.LAPSED))

    def test_the_sentence_goes_once_the_row_is_added_again(self):
        self.queued()
        self.cycle(mock.Mock(wraps=time, time=lambda: time.time() + signing.LIFETIME + 1))
        self.assertIn("refused", self.row())
        self.add()
        self.assertNotIn("refused", self.row())


class TestJobOfAnOlderHub(RowCase):
    def test_a_row_approved_before_the_update_is_never_claimed_and_its_card_says_why(self):
        job = self.queued()
        with self.httpd.hub.jobs.changed:
            stored = dict(self.httpd.hub.jobs.items)
            stored[job["id"]] = {key: value for key, value in job.items() if key != "shown"}
            self.httpd.hub.jobs.write(stored)
        self.reopen()
        self.assertEqual(self.runner_jobs(), [])
        ended = self.httpd.hub.jobs.get(job["id"])
        self.assertEqual((ended["status"], ended["output"], ended["started"]), ("refused", jobs.UNSHOWN, None))
        files_read(self)
        card = self.match_cards()[CARD]
        self.assertEqual((card["blocked"], card["refused"]), ("", jobs.refused_why(jobs.UNSHOWN)))

    def test_a_restart_keeps_the_queued_rows_of_this_hub(self):
        job = self.queued()
        self.reopen()
        self.assertEqual([found["id"] for found in self.runner_jobs()], [job["id"]])


class TestStoppedBeforeTheMessage(RowCase):
    def stopped(self) -> dict:
        """Returns:
            The refused job of a hub that stopped before it told the owner.
        """
        job, hub = self.queued(), self.httpd.hub
        hub.jobs.transition(job["id"], "queued", {"status": "running"})
        with mock.patch.object(type(hub), "ended", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            hub.report(job["id"], REFUSED)
        self.assertEqual((hub.jobs.get(job["id"])["status"], self.told()), ("refused", []))
        return job

    def test_a_hub_that_stopped_after_the_mark_tells_the_owner_once_after_its_restart(self):
        self.stopped()
        for _ in range(2):
            self.reopen()
            self.assertEqual(self.told(), [f"⛔ push did not start: {jobs.LAPSED}"])
        self.assertEqual(self.row()["refused"], jobs.LAPSED)

    def test_a_hub_that_stopped_between_the_message_and_its_mark_sends_no_second_one(self):
        job, hub = self.queued(), self.httpd.hub
        hub.jobs.transition(job["id"], "queued", {"status": "running"})
        with mock.patch.object(hub.jobs, "change", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            hub.report(job["id"], REFUSED)
        said = [f"⛔ push did not start: {jobs.LAPSED}"]
        self.assertEqual((self.told(), hub.jobs.get(job["id"])[jobs.OWNER_TOLD]), (said, False))
        self.reopen()
        self.assertEqual((self.told(), self.httpd.hub.jobs.get(job["id"])[jobs.OWNER_TOLD]), (said, True))

    def test_an_owner_whose_row_was_approved_again_hears_only_of_that_approval(self):
        older = self.stopped()
        newer = self.queued()
        self.reopen()
        self.assertEqual((self.told(), self.httpd.hub.untold(), "refused" in self.row()), ([], [], False))
        self.assertTrue(self.httpd.hub.jobs.get(older["id"])[jobs.OWNER_TOLD])
        self.httpd.hub.refuse_lapsed(newer["proof"]["payload"]["expires"])
        self.assertEqual(self.told(), [f"⛔ push did not start: {jobs.LAPSED}"])

    def test_a_job_whose_owner_cannot_be_told_keeps_no_hub_from_starting_and_is_told_at_a_later_start(self):
        job = self.stopped()
        with mock.patch.object(type(self.httpd.hub), "close_row", side_effect=KeyError("command")), redirect_stderr(io.StringIO()) as said:
            self.reopen()
        self.assertRegex(said.getvalue(), rf"refused job {job['id']}: its owner is not told: KeyError")
        self.assertEqual(self.told(), [])
        self.reopen()
        self.assertEqual(self.told(), [f"⛔ push did not start: {jobs.LAPSED}"])

    def test_an_owner_the_operator_script_could_not_tell_is_told_at_the_next_start(self):
        job, hub = self.queued(), self.httpd.hub
        hub.jobs.transition(job["id"], "queued", {"status": "running"})
        with mock.patch.object(hub.scripts, "run", return_value={"command": "operator.py refused", "code": 2, "stdout": "", "stderr": "no such option"}), redirect_stderr(io.StringIO()) as said:
            hub.report(job["id"], REFUSED)
        self.assertRegex(said.getvalue(), rf"refused job {job['id']}: its owner is not told: operator.py ended with code 2")
        self.assertEqual((self.told(), hub.jobs.get(job["id"])[jobs.OWNER_TOLD]), ([], False))
        self.reopen()
        self.assertEqual((self.told(), self.httpd.hub.jobs.get(job["id"])[jobs.OWNER_TOLD]), ([f"⛔ push did not start: {jobs.LAPSED}"], True))


class TestUnreadCard(RowCase):
    def test_the_badge_counts_a_row_only_once_its_card_shows_its_files(self):
        self.assertEqual(self.httpd.hub.match_open([]), (0, 0))
        files_read(self)
        self.assertEqual(self.httpd.hub.match_open([]), (1, 0))


if __name__ == "__main__":
    main()
