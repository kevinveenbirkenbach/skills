from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import docker_support as fixture
from docker_support import docker_jobs, docker_runner, docker_workspace
from hub_support import runner, signing

ARGV = ["make", "compose-up"]
WORKTREE = "/home/op/repo"
BRANCH = "feature/x"


class AdmissionCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.trust = fixture.pinned_trust(self.base)
        self.repo, self.commit, self.tree = fixture.agent_repo(self.base, fixture.compose(["@CWD@/data"], fixture.IMAGE))
        self.policy = fixture.write_policy(self.base / "etc" / "docker-policy.json", ["@workspace"], [fixture.IMAGE])
        self.reviews: dict[str, dict] = {}
        self.docker = docker_jobs.Docker(workspaces=self.base / "workspaces", policy=self.policy, review=self.reviews.__getitem__, owner=os.getuid())

    def signed(self, text: str) -> dict:
        return fixture.signed_row(fixture.JOB_ID, text, self.base)

    def admit(self, job: dict) -> str | None:
        return docker_jobs.refusal(job, self.trust, self.docker, time.time())


class TestAdmission(AdmissionCase):
    def test_unsigned_signed_mismatched_and_vm_only_jobs_against_the_old_runner_which_admits_all_four(self):
        jobs = {
            "unsigned": self.signed(fixture.command(self.repo, None, None, ARGV)),
            "signed": self.signed(fixture.command(self.repo, self.tree, self.commit, ARGV)),
            "mismatch": self.signed(fixture.command(self.repo, "f" * 40, self.commit, ARGV)),
            "vm-only": self.signed(fixture.command(self.repo, self.tree, self.commit, ["make", "swarm-zombie", "app=web-app-matomo"])),
        }
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None)
        forged = runner.Forge(sample=None, gh=None, audit=self.base / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        old = {name: runner.refused(job, fixture.pinned_trust(self.base / name), scripts, forged) for name, job in jobs.items()}
        self.assertEqual(old, dict.fromkeys(jobs))
        found = {name: self.admit(job) for name, job in jobs.items()}
        self.assertIn("no operator-signed tree: the Docker job names no --tree and no --commit", found["unsigned"])
        self.assertIsNone(found["signed"])
        self.assertIsNone(found["mismatch"])
        with self.assertRaisesRegex(signing.Refused, f"tree mismatch: commit {self.commit} holds tree {self.tree}, not the signed tree {'f' * 40}"):
            docker_workspace.checkout(str(self.repo), self.commit, "f" * 40, self.docker.workspaces, fixture.JOB_ID)
        self.assertIn("runs only in the VM profile", found["vm-only"])
        self.assertIn("swarm", found["vm-only"])

    def test_a_row_a_rule_approved_carries_no_signed_tree(self):
        job = {**fixture.row(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, ARGV), self.base, fixture.ruled())}
        self.assertIn(f"tree {self.tree} carries no operator signature: a rule approved this row", self.admit(job))
        self.assertIn("carries no operator signature", self.admit({**job, "proof": None}))

    def test_a_review_card_signs_the_tree_once_and_only_its_own_tree(self):
        card = (fixture.REVIEW_ID, WORKTREE, BRANCH)
        item = signing.review_item(fixture.REVIEW_ID, str(self.repo), WORKTREE, BRANCH, self.tree, "d" * 64)
        self.reviews[fixture.REVIEW_ID] = {"id": fixture.REVIEW_ID, "status": "approved", "tree": self.tree, "diff_sha256": "d" * 64, "proof": fixture.approved([item])}
        job = fixture.row(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, ARGV, card), self.base, fixture.ruled())
        self.assertIsNone(self.admit(job))
        self.assertIn("refused", self.admit(job))
        other = fixture.row(fixture.JOB_ID, fixture.command(self.repo, "e" * 40, self.commit, ARGV, card), self.base, None)
        self.assertIn(f"tree mismatch: review {fixture.REVIEW_ID} signed tree {self.tree}", self.admit(other))
        self.reviews[fixture.REVIEW_ID] = {**self.reviews[fixture.REVIEW_ID], "status": "pending"}
        self.assertIn(f"review {fixture.REVIEW_ID} is not approved", self.admit(job))

    def test_every_vm_only_job_names_the_vm_profile(self):
        for argv in (["make", "swarm-zombie"], ["make", "roundtrip"], ["bash", "scripts/nfs-mount.sh"], ["cryptsetup", "luksOpen"],
                     ["make", "compose-deploy", "filesystem=btrfs"], ["docker", "compose", "-f", "compose/gpu.override.yml", "up"]):
            with self.subTest(argv=argv):
                self.assertIn("the VM profile", docker_jobs.vm_refusal(argv))
        for argv in (ARGV, ["make", "compose-deploy", "apps=web-app-matomo"], ["make", "test"]):
            with self.subTest(argv=argv):
                self.assertIsNone(docker_jobs.vm_refusal(argv))

    def test_a_missing_policy_refuses_a_signed_job_before_any_checkout(self):
        self.policy.unlink()
        reason = self.admit(self.signed(fixture.command(self.repo, self.tree, self.commit, ARGV)))
        self.assertIn(f"Quality's Docker policy {self.policy} cannot be read", reason)
        self.assertFalse(self.docker.workspaces.exists())

    def test_malformed_jobs_are_refused_with_the_part_named(self):
        for text, words in (
            (f"{signing.DOCKER_JOB} --repo {self.repo} --tree {self.tree} --commit {self.commit}", "<options> -- <argv>"),
            (fixture.command("relative/repo", self.tree, self.commit, ARGV), "is no absolute path"),
            (fixture.command(self.repo, self.tree, self.commit, []), "names no argv"),
            (fixture.command(self.repo, "abc", self.commit, ARGV), "no full object ids"),
            (f"{signing.DOCKER_JOB} --repo {self.repo} --repo {self.repo} --tree {self.tree} --commit {self.commit} -- make", "twice"),
            (f"{fixture.command(self.repo, self.tree, self.commit, ARGV)[: -len(' -- make compose-up')]} --review {fixture.REVIEW_ID} -- make", "together"),
        ):
            with self.subTest(text=text):
                self.assertIn(words, self.admit(self.signed(text)))


class TestOwnership(unittest.TestCase):
    def test_the_operators_runner_leaves_docker_jobs_and_the_rootless_runner_takes_only_them(self):
        docker = docker_jobs.Docker(workspaces=Path("/w"), policy=Path("/p"), review=dict)
        listed = {"docker": {"command": f"{signing.DOCKER_JOB} --repo /r -- make"}, "row": {"command": "make test"}, "task": {"kind": "task", "command": f"{signing.DOCKER_JOB} x"}}
        self.assertEqual({name: docker_jobs.ours(job, None) for name, job in listed.items()}, {"docker": False, "row": True, "task": True})
        self.assertEqual({name: docker_jobs.ours(job, docker) for name, job in listed.items()}, {"docker": True, "row": False, "task": False})

    def test_the_rootless_runner_refuses_to_start_as_root_in_the_docker_group_or_on_another_socket(self):
        own = {"DOCKER_HOST": "unix:///run/user/990/docker.sock"}
        self.assertIsNone(docker_runner.startup_problem(own, 990, ["kvb-runner"]))
        self.assertIn("runs as root", docker_runner.startup_problem({"DOCKER_HOST": "unix:///run/user/0/docker.sock"}, 0, []))
        self.assertIn("docker group", docker_runner.startup_problem(own, 990, ["kvb-runner", "docker"]))
        for host in ("unix:///var/run/docker.sock", "unix:///run/user/1000/docker.sock", ""):
            with self.subTest(host=host):
                self.assertIn("is not unix:///run/user/990/docker.sock", docker_runner.startup_problem({"DOCKER_HOST": host}, 990, []))


class TestRun(AdmissionCase):
    def test_a_policy_break_in_the_checkout_is_refused_with_the_entry_named_and_nothing_executes(self):
        repo, commit, tree = fixture.agent_repo(self.base / "outside", fixture.compose(["/etc"], fixture.IMAGE))
        docker = self.docker._replace(docker=str(fixture.fake_docker(self.base)))
        reports, ran = [], []
        job = self.signed(fixture.command(repo, tree, commit, ARGV))
        with mock.patch.dict(os.environ, {"STUB_DOCKER_LOG": str(self.base / "docker.log")}):
            self.assertIsNone(docker_jobs.run(job, docker, reports.append, ran.append))
        self.assertEqual(ran, [])
        self.assertEqual(reports, [{"output": f"refused: service app: bind source /etc lies outside Quality's allowlist in {self.policy}", "code": None, "refused": True}])


if __name__ == "__main__":
    unittest.main()
