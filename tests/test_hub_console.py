from __future__ import annotations

import hashlib
import json
import re
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import batches, jobs, skill_scripts

TEMPLATES = HUB / "templates"
MARKUP_SINK = re.compile(r"\.(?:inner|outer)HTML\s*\+?=(?!=)|\binsertAdjacentHTML\(|\bdocument\.write(?:ln)?\(")
COMMAND = "echo hi"
DIGEST = hashlib.sha256(COMMAND.encode()).hexdigest()


class TestHubConsole(HubCase):
    def item(self, item_id: str) -> dict | None:
        return next((item for item in self.snapshot()["inbox"] if item["id"] == item_id), None)

    def register(self, status: str) -> None:
        row = {"title": COMMAND, "workdir": str(self.outside), "description": "say hi", "check": "manual", "status": status, "roles": {"Operator": "R", "Skills session": "A"}}
        self.write_council({"rasci.json": {"operator/greet": row}})

    def runner(self, path: str, payload: dict) -> tuple[int, dict]:
        status, _, body = self.call("POST", path, json.dumps(payload).encode(), {**self.client(), "Content-Type": "application/json"})
        return status, json.loads(body) if status < 300 else {}

    def dismiss(self, payload: object, headers: dict[str, str]) -> int:
        return self.post_json("/api/inbox/dismiss", payload, headers)[0]

    def test_a_commit_row_lists_the_reviews_it_verifies_and_queues_its_job_only_after_them(self):
        self.claim("s1", "Skills session")
        review = self.request("feat: x", "notes")
        command = f"python3 approval.py verify --port 8737 --review {review} --gate pass && python3 approval.py commit --port 8737 --review {'f' * 16} --gate pass"
        row = {"title": command, "workdir": str(self.outside), "description": "commit", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills session": "A"}}
        self.write_council({"rasci.json": {"operator/commit": row}})
        self.assertEqual(self.item("operator/commit")["reviews"], [{"id": review, "status": "pending", "gate": "pass"}, {"id": "f" * 16, "status": "unknown", "gate": ""}])
        self.assertEqual(self.item(review)["reviews"], [])
        seen = []
        queue = jobs.Jobs.queue_job

        def spy(hub, item, proof):
            seen.append(hub.reviews.get(review)["status"])
            return queue(hub, item, proof)

        signer = self.pin()
        entries = [self.entry("operator", "operator/commit", "", hashlib.sha256(command.encode()).hexdigest()), self.entry("review", review, "", "")]
        with mock.patch.object(batches, "UNDO", 0.05), mock.patch.object(jobs.Jobs, "queue_job", spy):
            self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
            self.settle(lambda: self.item("operator/commit")["job"] is not None)
        self.assertEqual(seen, ["approved"])
        self.assertEqual(self.item("operator/commit")["reviews"][0]["status"], "approved")

    def test_the_job_console_stays_under_the_command_until_the_row_is_dismissed(self):
        self.claim("s1", "Skills session")
        self.register("queued")
        row = self.item("operator/greet")
        self.assertEqual((row["job"], row["runnable"], row["deniable"], row["agent"], row["sha256"]), (None, True, True, "Skills", DIGEST))
        signer = self.pin()
        entries = [self.entry("operator", "operator/greet", "", DIGEST)]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
            self.settle(lambda: self.item("operator/greet")["job"] is not None)
        row = self.item("operator/greet")
        job = row["job"]
        self.assertEqual((job["status"], job["output"], job["code"], job["started"], row["runnable"], row["deniable"]), ("queued", "", None, None, False, False))
        self.assertEqual(self.approve(entries, None)[0], 409)
        self.assertEqual(self.dismiss({"id": job["id"]}, self.guard(self.host)), 409)
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/claim", {})[0], 200)
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": "line 1\n", "code": None, "refused": False})[0], 200)
        running = self.item("operator/greet")["job"]
        self.assertEqual((running["status"], running["output"]), ("running", "line 1\n"))
        self.assertLessEqual(running["started"], time.time())
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": "line 1\nline 2\n", "code": 0, "refused": False})[0], 200)
        row = self.item("operator/greet")
        self.assertEqual((row["job"]["status"], row["job"]["code"], row["job"]["output"], row["runnable"]), ("done", 0, "line 1\nline 2\n", True))
        self.assertGreaterEqual(row["job"]["finished"], row["job"]["started"])
        self.register("done")
        kept = self.item("operator/greet")
        self.assertEqual((kept["kind"], kept["title"], kept["command"], kept["directory"], kept["runnable"], kept["deniable"]), ("operator", COMMAND, COMMAND, str(self.outside), False, False))
        self.assertEqual((kept["job"]["output"], kept["settled"]), ("line 1\nline 2\n", True))
        self.assertEqual(self.snapshot()["badges"]["tasks"], 0)
        self.assertIn("<title>Orchestrator</title>", self.index())
        for payload in ({"id": "nope"}, {"id": job["id"], "extra": 1}, {}, [job["id"]]):
            with self.subTest(payload=payload):
                self.assertEqual(self.dismiss(payload, self.guard(self.host)), 400)
        self.assertEqual(self.dismiss({"id": "0123456789abcdef"}, self.guard(self.host)), 404)
        self.assertEqual(self.dismiss({"id": job["id"]}, self.client()), 403)
        self.assertEqual(self.get("/api/inbox/dismiss")[0], 405)
        self.assertEqual(self.dismiss({"id": job["id"]}, self.guard(self.host)), 200)
        self.assertIsNone(self.item("operator/greet"))
        self.assertEqual(self.snapshot()["jobs"], [])
        self.assertEqual(json.loads((self.state / "jobs.json").read_text(encoding="utf-8")), {})

    def test_a_running_job_keeps_its_output_in_memory_and_writes_the_ledger_only_on_its_end(self):
        self.register("queued")
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "queued", "proof": None}
        job = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": False})
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/claim", {})[0], 200)
        ledger = self.state / "jobs.json"
        claimed = ledger.read_bytes()
        for lines in range(1, 4):
            output = "".join(f"line {n}\n" for n in range(lines))
            self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": output, "code": None, "refused": False})[0], 200)
            self.assertEqual(self.item("operator/greet")["job"]["output"], output)
        self.assertEqual(ledger.read_bytes(), claimed)
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": "done\n", "code": 0, "refused": False})[0], 200)
        stored = json.loads(ledger.read_text(encoding="utf-8"))[job["id"]]
        self.assertEqual((stored["status"], stored["output"]), ("done", "done\n"))

    def test_dismissing_a_console_prunes_the_finished_command_jobs_of_its_task_and_keeps_task_changes(self):
        self.register("queued")
        now = time.time()
        base = {"command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "proof": None, "code": 0, "output": "", "started": now, "finished": now, "dismissed": False}
        older = self.httpd.hub.jobs.add({**base, "task": "operator/greet", "status": "failed", "created_ts": now - 20})
        newer = self.httpd.hub.jobs.add({**base, "task": "operator/greet", "status": "done", "created_ts": now - 10})
        gone = self.httpd.hub.jobs.add({**base, "task": "operator/other", "status": "done", "created_ts": now - 30, "dismissed": True})
        other = self.httpd.hub.jobs.add({**base, "task": "operator/other", "status": "done", "created_ts": now - 5})
        change = self.httpd.hub.jobs.add({**base, "task": "operator/greet", "status": "done", "created_ts": now - 15, "kind": "task", "argv": []})
        self.assertEqual(self.dismiss({"id": newer["id"]}, self.guard(self.host)), 200)
        left = {job["id"] for job in self.httpd.hub.jobs.listed()}
        self.assertEqual(left, {other["id"], change["id"]})
        self.assertNotIn(older["id"], left)
        self.assertNotIn(gone["id"], left)
        self.assertEqual(self.dismiss({"id": change["id"]}, self.guard(self.host)), 200)
        self.assertIs(self.httpd.hub.jobs.get(change["id"])["dismissed"], True)

    def test_the_console_carries_only_the_tail_the_job_list_shows(self):
        self.register("queued")
        output = "".join(f"line {number}\n" for number in range(3000))
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "running", "proof": None}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": output, "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})
        snapshot = self.snapshot()
        console = next(item for item in snapshot["inbox"] if item["id"] == "operator/greet")["job"]["output"]
        self.assertEqual(console, output[-skill_scripts.OUTPUT_LIMIT :])
        self.assertEqual(console, snapshot["jobs"][-1]["output"])

    def test_only_an_ended_command_job_reports_the_command_and_directory_it_ran(self):
        self.register("queued")
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "running", "proof": None}
        jobs = [
            self.httpd.hub.jobs.add({**fields, **extra, "code": None, "output": "", "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})
            for extra in ({}, {}, {}, {}, {}, {}, {}, {"kind": "gate", "argv": []})
        ]
        reports = (
            {"output": "token-42\n", "code": 0, "refused": False, "checked": True}, {"output": "", "code": 0, "refused": False, "checked": False},
            {"output": "", "code": 0, "refused": False}, {"output": "token-42\n", "code": 3, "refused": False},
            {"output": "", "code": -9, "refused": False}, {"output": "", "code": 130, "refused": False},
            {"output": "refused: the merge moved\ntoken-42\n", "code": None, "refused": True}, {"output": "", "code": 1, "refused": False},
        )
        answers = [self.runner(f"/api/runner/{job['id']}/report", report) for job, report in zip(jobs, reports)]
        self.assertEqual([(status, body["status"], len(body["runs"])) for status, body in answers], [
            (200, "done", 1), (200, "done", 1), (200, "done", 1), (200, "failed", 1), (200, "failed", 1), (200, "failed", 1), (200, "refused", 1), (200, "failed", 0),
        ])
        shown = ["greet", f"--command={COMMAND}", f"--dir={self.outside}"]
        where = [f"--where=the console of hub job {job['id']} under the row in Waits on Operator" for job in jobs[3:6]]
        self.assertEqual(self.scripts.calls, [
            (skill_scripts.OPERATOR_SCRIPT, ["ran", *shown]),
            (skill_scripts.OPERATOR_SCRIPT, ["ran", *shown, "--check-failed"]),
            (skill_scripts.OPERATOR_SCRIPT, ["ran", *shown, "--check-failed"]),
            (skill_scripts.OPERATOR_SCRIPT, ["failed", *shown, "--why", "exit 3", where[0]]),
            (skill_scripts.OPERATOR_SCRIPT, ["failed", *shown, "--why", "killed by signal 9", where[1]]),
            (skill_scripts.OPERATOR_SCRIPT, ["failed", *shown, "--why", "exit 130", where[2]]),
            (skill_scripts.OPERATOR_SCRIPT, ["refused", *shown, "--why=the merge moved"]),
        ])
        self.assertNotIn("token-42", json.dumps(self.scripts.calls))

    def test_a_runner_restart_fails_every_running_job_and_closes_its_row_like_a_failed_run(self):
        self.register("queued")
        now = time.time()
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "proof": None, "code": None, "output": "line 1\n", "created_ts": now, "finished": None, "dismissed": False}
        command = self.httpd.hub.jobs.add({**fields, "status": "running", "started": now})
        gate = self.httpd.hub.jobs.add({**fields, "status": "running", "started": now, "kind": "gate", "argv": []})
        queued = self.httpd.hub.jobs.add({**fields, "status": "queued", "started": None})
        done = self.httpd.hub.jobs.add({**fields, "status": "done", "code": 0, "started": now, "finished": now})
        self.assertEqual(self.post_json("/api/runner/restart", {}, self.guard(self.host))[0], 403)
        self.assertEqual(self.post_json("/api/runner/restart", {}, {"Host": self.host})[0], 403)
        self.assertEqual(self.scripts.calls, [])
        status, answer = self.runner("/api/runner/restart", {})
        self.assertEqual((status, sorted(answer["failed"])), (200, sorted([command["id"], gate["id"]])))
        for job in (command, gate):
            with self.subTest(job=job["id"]):
                stored = self.httpd.hub.jobs.get(job["id"])
                self.assertEqual((stored["status"], stored["code"], stored["output"]), ("failed", None, jobs.RESTARTED))
                self.assertGreaterEqual(stored["finished"], now)
        self.assertEqual([self.httpd.hub.jobs.get(job["id"])["status"] for job in (queued, done)], ["queued", "done"])
        shown = ["greet", f"--command={COMMAND}", f"--dir={self.outside}"]
        where = f"--where=the console of hub job {command['id']} under the row in Waits on Operator"
        self.assertEqual(self.scripts.calls, [(skill_scripts.OPERATOR_SCRIPT, ["failed", *shown, "--why", jobs.RESTARTED, where])])
        stored = json.loads((self.state / "jobs.json").read_text(encoding="utf-8"))
        self.assertEqual({stored[job["id"]]["status"] for job in (command, gate)}, {"failed"})
        self.assertEqual(self.runner("/api/runner/restart", {}), (200, {"failed": []}))
        self.assertEqual(len(self.scripts.calls), 1)

    def test_a_ran_the_installed_operator_refuses_never_falls_back_to_done(self):
        self.register("queued")
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "running", "proof": None}
        job = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})
        self.scripts.code = 2
        done = self.runner(f"/api/runner/{job['id']}/report", {"output": "", "code": 0, "refused": False, "checked": False})[1]
        shown = ["greet", f"--command={COMMAND}", f"--dir={self.outside}"]
        self.assertEqual(self.scripts.calls, [(skill_scripts.OPERATOR_SCRIPT, ["ran", *shown, "--check-failed"])])
        self.assertEqual(len(done["runs"]), 1)

    def test_a_report_with_a_checked_other_than_true_false_or_null_is_refused(self):
        self.register("queued")
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "running", "proof": None}
        job = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})
        for checked in ("yes", 1, [True]):
            with self.subTest(checked=checked):
                self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": "", "code": 0, "refused": False, "checked": checked})[0], 400)
        self.assertEqual(self.runner(f"/api/runner/{job['id']}/report", {"output": "", "code": 0, "refused": False, "checked": None})[1]["status"], "done")
        self.assertEqual(self.scripts.calls[-1][1][-1], "--check-failed")

    def test_jobs_from_before_the_console_stay_out_of_the_inbox(self):
        self.register("done")
        fields = {"task": "operator/greet", "command": COMMAND, "directory": str(self.outside), "sha256": DIGEST, "status": "done", "proof": None}
        self.httpd.hub.jobs.add({**fields, "code": 0, "output": "old\n", "created_ts": time.time(), "started": time.time(), "finished": time.time()})
        self.assertIsNone(self.item("operator/greet"))

    def test_the_page_draws_the_console_as_text_and_follows_its_end(self):
        html = self.loaded()
        for text in ('"/api/inbox/dismiss"', "console-out", "waiting for the runner", "Exit code", "textContent", "scrollHeight"):
            with self.subTest(text=text):
                self.assertIn(text, html)


class TestNoMarkupSinks(unittest.TestCase):
    def test_no_template_writes_markup_through_an_html_sink(self):
        found = [f"{path.relative_to(TEMPLATES)}:{number}" for path in sorted(TEMPLATES.rglob("*")) if path.suffix in (".js", ".j2", ".html")
                 for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if MARKUP_SINK.search(line)]
        self.assertEqual(found, [])

    def test_negative_control_an_assignment_is_a_sink_and_a_comparison_is_not(self):
        for line in ("box.innerHTML = text;", "box.innerHTML += text;", "row.outerHTML = text;", 'box.insertAdjacentHTML("beforeend", text);'):
            with self.subTest(line=line):
                self.assertTrue(MARKUP_SINK.search(line))
        for line in ("if (box.innerHTML !== fresh.innerHTML) {", "same = a.innerHTML === b.innerHTML;"):
            with self.subTest(line=line):
                self.assertIsNone(MARKUP_SINK.search(line))


if __name__ == "__main__":
    unittest.main()
