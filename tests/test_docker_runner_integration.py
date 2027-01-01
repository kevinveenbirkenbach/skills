from __future__ import annotations

import contextlib
import http.server
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import docker_support as fixture
from docker_support import docker_jobs, docker_runner, docker_status
from hub_support import LOGIN_SHELL_STUB, runner, signing
from stubs import stub

PLAIN_ID = "aaaabbbbccccdddd"


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.server.seen.append(("GET", self.path, None))
        if self.path == "/api/runner/jobs":
            self.reply(200, {"jobs": self.server.jobs})
        elif self.path.startswith("/api/reviews/") and self.path.rsplit("/", 1)[1] in self.server.reviews:
            self.reply(200, self.server.reviews[self.path.rsplit("/", 1)[1]])
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append(("POST", self.path, body))
        if self.path.endswith("/claim"):
            self.reply(200, next(job for job in self.server.jobs if f"/{job['id']}/" in self.path))
        elif self.path.endswith("/admit"):
            self.reply(200, {"state": "granted"})
        else:
            self.reply(200, {})

    def reply(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args: object) -> None:
        return


class TestHub(http.server.ThreadingHTTPServer):
    def __init__(self, jobs: list[dict], reviews: dict[str, dict]) -> None:
        super().__init__(("127.0.0.1", 0), Answer)
        self.jobs = jobs
        self.reviews = reviews
        self.seen: list[tuple[str, str, dict | None]] = []

    def posts(self, path: str) -> list[dict]:
        return [body for method, seen, body in self.seen if method == "POST" and seen == path]

    def final(self, job_id: str) -> dict:
        return [body for body in self.posts(f"/api/runner/{job_id}/report") if body["code"] is not None or body["refused"]][-1]


class RunnerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.trust = fixture.pinned_trust(self.base)
        self.repo, self.commit, self.tree = fixture.agent_repo(self.base, fixture.compose(["@CWD@/data"], fixture.IMAGE))
        self.policy = fixture.write_policy(self.base / "etc" / "docker-policy.json", ["@workspace"], [fixture.IMAGE])
        self.docker_bin = fixture.fake_docker(self.base)
        self.log = self.base / "docker.log"
        self.socket = f"unix:///run/user/{os.getuid()}/docker.sock"
        path = f"{self.docker_bin.parent}{os.pathsep}{os.environ['PATH']}"
        self.enterContext(mock.patch.dict(os.environ, {"PATH": path, "DOCKER_HOST": self.socket, "STUB_DOCKER_LOG": str(self.log)}))
        self.workspaces = self.base / "workspaces"

    def hub(self, jobs: list[dict], reviews: dict[str, dict] | None = None) -> TestHub:
        hub = TestHub(jobs, reviews or {})
        threading.Thread(target=hub.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(hub.server_close)
        self.addCleanup(hub.shutdown)
        return hub

    def cycle(self, hub: TestHub) -> None:
        base = runner.hub_api.base_url(hub.server_address[1])
        docker = docker_jobs.Docker(workspaces=self.workspaces, policy=self.policy, review=lambda review_id: runner.call(base, f"/api/reviews/{review_id}", None), owner=os.getuid(), docker=str(self.docker_bin),
                                    admit=lambda job_id, payload: runner.call(base, f"/api/runner/{job_id}/admit", payload))
        host = runner.Host(shell=str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=None, markers=self.base / "state" / runner.MARKERS, session=dict, docker=docker)
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        forged = runner.Forge(sample=None, gh=None, audit=self.base / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        runner.cycle(base, self.trust, scripts, host, forged)

    def calls(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []


class TestSignedJob(RunnerCase):
    def test_a_signed_job_runs_in_the_runners_own_checkout_of_exactly_the_signed_tree(self):
        argv = ["sh", "-c", 'git rev-parse "HEAD^{tree}" && cat marker.txt && docker compose up -d']
        signed = fixture.signed_row(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, argv), self.base)
        hub = self.hub([signed])
        self.cycle(hub)
        final = hub.final(fixture.JOB_ID)
        self.assertEqual((final["code"], final["refused"]), (0, False), final)
        self.assertEqual(final["output"].splitlines()[:2], [self.tree, fixture.MARKER.strip()])
        self.assertNotIn(fixture.EDITED.strip(), final["output"])
        checkout = self.workspaces / "jobs" / fixture.JOB_ID
        self.assertEqual(fixture.git(checkout, "rev-parse", "HEAD^{tree}"), self.tree)
        self.assertEqual([(call["argv"], call["cwd"], call["docker_host"]) for call in self.calls()], [(["compose", "up", "-d"], str(checkout), self.socket)])

    def test_an_unsigned_job_is_refused_before_any_docker_call_and_a_plain_row_is_left_to_the_operators_runner(self):
        unsigned = fixture.signed_row(fixture.JOB_ID, fixture.command(self.repo, None, None, ["docker", "compose", "up", "-d"]), self.base)
        plain = fixture.signed_row(PLAIN_ID, "docker compose up -d", self.base)
        hub = self.hub([unsigned, plain])
        self.cycle(hub)
        final = hub.final(fixture.JOB_ID)
        self.assertTrue(final["refused"], final)
        self.assertIn("no operator-signed tree: the Docker job names no --tree and no --commit", final["output"])
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.workspaces.exists())
        self.assertEqual([seen for seen in hub.seen if seen[1] == f"/api/runner/{PLAIN_ID}/claim"], [])

    def test_a_review_card_signs_the_tree_of_a_job_whose_row_a_rule_approved(self):
        card = (fixture.REVIEW_ID, "/home/op/repo", "main")
        item = signing.review_item(fixture.REVIEW_ID, str(self.repo), card[1], card[2], self.tree, "d" * 64)
        reviews = {fixture.REVIEW_ID: {"id": fixture.REVIEW_ID, "status": "approved", "tree": self.tree, "diff_sha256": "d" * 64, "proof": fixture.approved([item])}}
        text = fixture.command(self.repo, self.tree, self.commit, ["docker", "compose", "up", "-d"], card)
        hub = self.hub([fixture.signed_row(fixture.JOB_ID, text, self.base)], reviews)
        self.cycle(hub)
        self.assertEqual(hub.final(fixture.JOB_ID)["code"], 0, hub.final(fixture.JOB_ID))


class TestRootlessServe(RunnerCase):
    def test_what_keeps_a_docker_job_or_the_containers_from_the_hub_is_told(self):
        hub = self.hub([{"command": "kvb-docker-job run"}])
        trust = fixture.trust_for(self.base, signing.origin_of(hub.server_address[1]))
        args = docker_runner.arguments(["--port", str(hub.server_address[1]), "--interval", "0", "--approvers", str(trust.approvers), "--replay", str(trust.replay),
                                        "--state", str(self.base / "state"), "--workspaces", str(self.workspaces), "--policy", str(self.policy), "--docker", str(self.docker_bin), "--once"])
        stderr = io.StringIO()
        with mock.patch.object(docker_status, "post", side_effect=OSError("the daemon is gone")), contextlib.redirect_stderr(stderr):
            docker_runner.serve(args, os.getuid())
        self.assertRegex(stderr.getvalue(), r"runner: the waiting Docker jobs are not run: KeyError: ")
        self.assertIn("runner: the hub gets no state of the containers: OSError: the daemon is gone", stderr.getvalue())

    def test_a_once_pass_restarts_only_docker_jobs_runs_its_job_and_posts_the_containers(self):
        hub = self.hub([])
        origin = signing.origin_of(hub.server_address[1])
        trust = fixture.trust_for(self.base, origin)
        hub.jobs.append(fixture.signed_for(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, ["docker", "compose", "up", "-d"]), self.base, origin))
        workdir = self.workspaces / "jobs" / fixture.JOB_ID
        listed = [{"ID": "1" * 64, "Names": "job-app-1", "Image": fixture.IMAGE, "State": "running", "Status": "Up 3 seconds", "Labels": f"com.docker.compose.project.working_dir={workdir},x=y"},
                  {"ID": "2" * 64, "Names": "other", "Image": "busybox", "State": "exited", "Status": "Exited (0)", "Labels": ""}]
        args = docker_runner.arguments(["--port", str(hub.server_address[1]), "--interval", "0", "--approvers", str(trust.approvers), "--replay", str(trust.replay),
                                        "--state", str(self.base / "state"), "--workspaces", str(self.workspaces), "--policy", str(self.policy), "--docker", str(self.docker_bin), "--once"])
        self.docker_bin.with_name("ps.jsonl").write_text("\n".join(json.dumps(row) for row in listed), encoding="utf-8")
        self.assertEqual(docker_runner.serve(args, os.getuid()), 0)
        self.assertEqual(hub.posts(runner.RESTART), [docker_jobs.SCOPE])
        self.assertEqual(hub.final(fixture.JOB_ID)["code"], 0)
        posted = hub.posts(docker_status.ROUTE)
        self.assertEqual(len(posted), 1)
        self.assertEqual([(entry["id"], entry["job"], entry["logs"]) for entry in posted[0]["containers"]],
                         [("1" * 12, fixture.JOB_ID, ["ready", "listening on 5432"]), ("2" * 12, "", [])])


if __name__ == "__main__":
    unittest.main()
