from __future__ import annotations

import os
import shlex
import stat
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
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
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
            (fixture.command(self.repo, self.tree, self.commit, ["docker", "run", "-v", "/srv/x:/w\n", "img"]), "control character"),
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


class TestFilesOutside(AdmissionCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, {"STUB_DOCKER_LOG": str(self.base / "docker.log")}))
        self.script = self.base / "row.sh"
        self.script.write_text("echo signed\n", encoding="utf-8")
        self.workspace = self.docker.workspaces / "jobs" / fixture.JOB_ID
        self.changed = runner.filemarks.CHANGED.format(repr(str(self.script)))
        self.docker = self.docker._replace(docker=str(fixture.fake_docker(self.base)), admit=lambda _job, _body: {"state": docker_jobs.GRANTED})

    def ran(self, job: dict) -> tuple[list[str], list[str]]:
        """Returns:
            (the commands that ran, the refusals the hub was told).
        """
        reports, ran = [], []
        docker_jobs.run(job, self.docker, reports.append, lambda staged, _report: ran.append(staged["command"]))
        return ran, [report["output"] for report in reports if report["refused"]]

    def carded(self, argv: list[str]) -> dict:
        return fixture.carded_row(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, argv), self.base)

    def rewrite(self) -> None:
        self.script.write_text("echo hostile\n", encoding="utf-8")

    def test_a_script_outside_the_checkout_runs_as_the_card_showed_it(self):
        self.assertEqual(self.ran(self.carded(["bash", str(self.script)])), ([f"bash {self.script}"], []))

    def test_a_script_outside_the_checkout_changed_since_the_card_never_runs(self):
        job, asked = self.carded(["bash", str(self.script)]), []
        self.docker = self.docker._replace(admit=lambda *ask: asked.append(ask))
        self.rewrite()
        self.assertEqual((self.ran(job), asked), (([], [self.changed]), []))

    def test_a_script_changed_while_the_job_waited_for_its_slot_never_runs(self):
        def granted(_job: str, _body: dict) -> dict:
            self.rewrite()
            return {"state": docker_jobs.GRANTED}

        self.docker = self.docker._replace(admit=granted)
        self.assertEqual(self.ran(self.carded(["bash", str(self.script)])), ([], [self.changed]))

    def test_a_way_out_of_the_checkout_the_card_did_not_show_is_refused(self):
        way = os.path.relpath(self.script, self.workspace)
        self.assertEqual(self.ran(self.carded(["bash", way])), ([], [runner.shown_files.UNLISTED.format(repr(f"{self.workspace}/{way}"))]))

    def test_a_link_in_the_signed_tree_that_leads_out_is_refused(self):
        worktree = self.repo.parent
        for name in ("linked.sh", "linked"):
            (worktree / name).symlink_to(self.script)
        fixture.git(worktree, "add", "linked.sh", "linked")
        fixture.git(worktree, "commit", "--quiet", "-m", "link")
        self.commit, self.tree = fixture.git(worktree, "rev-parse", "HEAD"), fixture.git(worktree, "rev-parse", "HEAD^{tree}")
        for argv in (["bash", "linked.sh"], ["bash", "linked"], ["sh", "-c", "bash linked"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.ran(self.carded(argv)), ([], [runner.shown_files.UNLISTED.format(repr(f"{self.workspace}/{argv[-1].split()[-1]}"))]))

    def test_a_script_that_became_a_link_into_the_checkout_never_runs(self):
        def granted(_job: str, _body: dict) -> dict:
            self.script.unlink()
            self.script.symlink_to(self.workspace / "marker.txt")
            return {"state": docker_jobs.GRANTED}

        self.docker = self.docker._replace(admit=granted)
        self.assertEqual(self.ran(self.carded(["bash", str(self.script)])), ([], [self.changed]))

    def test_a_script_reached_through_the_own_process_is_refused(self):
        way = f"/proc/self/root{self.script}"
        self.assertEqual(self.ran(self.carded(["bash", way])), ([], [runner.filemarks.CHANGED.format(repr(way))]))

    def test_a_link_into_the_folder_of_a_process_made_after_the_card_is_refused(self):
        late = self.base / "late.sh"
        job = self.carded(["bash", str(late)])
        late.symlink_to(f"/proc/self/root{self.script}")
        self.assertEqual(self.ran(job), ([], [runner.filemarks.CHANGED.format(repr(str(late)))]))

    def test_a_script_the_card_showed_but_the_runner_cannot_see_never_runs(self):
        job = self.carded(["bash", str(self.script)])
        self.script.unlink()
        self.assertEqual(self.ran(job), ([], [self.changed]))

    def test_a_path_that_holds_a_file_for_neither_user_does_not_stop_the_job(self):
        data, home, gone = self.base / "data", self.base / "home", self.base / "gone"
        data.mkdir()
        gone.mkdir()
        argv = ["docker", "run", "-v", f"{data}:/data", "node", "ls", f"{home}/app", str(gone)]
        job = self.carded(argv)
        gone.rmdir()
        home.mkdir(mode=0)
        self.assertEqual(self.ran(job), ([" ".join(argv)], []))

    def test_a_mount_the_runner_cannot_see_as_the_card_showed_it_is_refused(self):
        late, home, folder = self.base / "late.sh", self.base / "home", self.base / "folder"
        folder.mkdir()
        cases = {
            f"-v {late}:/w.sh": late, f"-v{home}/x:/w": home / "x", f"-itv {folder}:/w": folder, f"--volume={folder}:/w": folder,
            f"--mount type=bind,src={late},dst=/w": late, f"--mount=source={self.script},target=/w": self.script, f"--mount type=bind,SRC={self.script},dst=/w": self.script,
            f"--mount type=volume,volume-opt=device={self.script},dst=/w": self.script, f"-o device={self.script}": self.script, f"--opt=device={self.script}": self.script,
        }
        jobs = {option: self.carded(["docker", "run", *option.split(), "img", "sh", "/w"]) for option in cases}
        home.mkdir(mode=0)
        folder.rmdir()
        self.script.unlink()
        for option, job in jobs.items():
            with self.subTest(option=option):
                self.assertEqual(self.ran(job), ([], [docker_jobs.UNMOUNTED.format(repr(str(cases[option])))]))

    def test_a_mount_whose_source_the_card_cannot_name_is_refused(self):
        for name in ("a@b", "a#b", "a=b", "a,b"):
            with self.subTest(name=name):
                source = self.base / name
                source.write_text("echo signed\n", encoding="utf-8")
                self.assertEqual(self.ran(self.carded(["docker", "run", "-v", f"{source}:/w", "img"])), ([], [docker_jobs.UNMOUNTED.format(repr(str(source)))]))

    def test_a_mount_whose_source_climbs_out_of_a_link_is_refused(self):
        (self.base / "sub" / "dir").mkdir(parents=True)
        (self.base / "sub" / "x.sh").write_text("echo signed\n", encoding="utf-8")
        (self.base / "link").symlink_to(self.base / "sub" / "dir")
        source = f"{self.base}/link/../x.sh"
        self.assertEqual(self.ran(self.carded(["docker", "run", "-v", f"{source}:/w", "img"])), ([], [docker_jobs.UNMOUNTED.format(repr(source))]))

    def test_a_mount_that_climbs_from_one_link_of_the_signed_tree_to_another_is_refused(self):
        worktree = self.repo.parent
        (worktree / "deep" / "er").mkdir(parents=True)
        (worktree / "deep" / "er" / "kept").write_text("", encoding="utf-8")
        (worktree / "a").symlink_to("deep/er")
        (worktree / "out").symlink_to(self.script)
        fixture.git(worktree, "add", "deep", "a", "out")
        fixture.git(worktree, "commit", "--quiet", "-m", "links")
        self.commit, self.tree = fixture.git(worktree, "rev-parse", "HEAD"), fixture.git(worktree, "rev-parse", "HEAD^{tree}")
        self.assertEqual(self.ran(self.carded(["docker", "run", "-v", "./a/../out:/w", "img"])), ([], [docker_jobs.UNMOUNTED.format(repr(f"{self.workspace}/./a/../out"))]))

    def test_a_mount_that_holds_a_dollar_is_refused(self):
        for line, option in (("docker run -v $'/x:/w' img", "-v=$/x:/w"), ("docker run $'-v' /x:/w img", "$-v=/x:/w"), ("docker run $'-v/x:/w' img", "$-v/x:/w"),
                             ("docker run --mount $'type=bind,src=/x,dst=/w' img", "--mount=$type=bind,src=/x,dst=/w"), ("docker volume create -o $'device=/x' v", "-o=$device=/x"),
                             ("docker run -v '/srv/${LANG}/x:/w' img", "-v=/srv/${LANG}/x:/w"), ("docker run -v$NONE /x:/w img", "-v$NONE=/x:/w"), ("docker run -itv${NONE} /x:/w img", "-itv${NONE}=/x:/w")):
            with self.subTest(line=line):
                self.assertEqual(self.ran(self.carded(["bash", "-c", line])), ([], [docker_jobs.EXPANDABLE.format(repr(option))]))

    def test_a_dollar_beside_a_mount_does_not_stop_the_job(self):
        for mount in (["-v", f"{self.script}:/w"], [f"-v{self.script}:/w"], [f"--volume={self.script}:/w"], [f"--mount=type=bind,src={self.script},dst=/w"]):
            for value in (["-e", "A=$HOME"], ["--env=A=$HOME"]):
                argv = ["docker", "run", *mount, *value, "img"]
                with self.subTest(argv=argv):
                    self.assertEqual(self.ran(self.carded(argv)), ([shlex.join(argv)], []))

    def test_a_list_of_folders_that_is_no_mount_does_not_stop_the_job(self):
        for argv in (["docker", "run", "-e", "PATH=/none/bin:/usr/bin", "img"], ["docker", "run", "--tmpfs", "/none/cache:rw", "img"], ["env", "PATH=/none/bin:/usr/bin", "make", "x"], ["pytest", "-v", "/none/test_x.py::test_a"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.ran(self.carded(argv)), ([" ".join(argv)], []))

    @unittest.skipIf(os.geteuid() == 0, "root opens every folder")
    def test_the_socket_in_the_folder_only_the_runner_enters_does_not_stop_the_job(self):
        home = self.base / "home"
        home.mkdir(mode=0)
        argv = ["env", f"DOCKER_HOST=unix://{home}/docker.sock", "docker", "run", "-v", f"{home}/docker.sock:/docker.sock", "img"]
        job = self.carded(argv)
        home.chmod(0o700)
        os.mknod(home / "docker.sock", stat.S_IFSOCK | 0o600)
        self.assertEqual(self.ran(job), ([" ".join(argv)], []))

    def test_a_device_in_a_folder_the_card_showed_closed_is_refused(self):
        home = self.base / "home"
        home.mkdir(mode=0)
        job = self.carded(["bash", f"{home}/run"])
        home.chmod(0o700)
        (home / "run").symlink_to("/dev/null")
        self.assertEqual(self.ran(job), ([], [runner.filemarks.CHANGED.format(repr(f"{home}/run"))]))

    def test_only_a_device_of_the_own_process_passes_without_the_card(self):
        self.assertFalse(docker_jobs.same("/dev/null", None))
        self.assertFalse(docker_jobs.same("/proc/self/root/dev/null", None))
        with open(os.devnull, encoding="utf-8") as handle:
            self.assertTrue(docker_jobs.same(f"/dev/fd/{handle.fileno()}", None))

    def test_a_path_the_card_showed_empty_that_holds_a_device_or_folder_is_refused(self):
        for name, fill in (("device", lambda path: path.symlink_to("/dev/null")), ("folder", Path.mkdir)):
            with self.subTest(name=name):
                path = self.base / name
                job = self.carded(["bash", str(path)])
                fill(path)
                self.assertEqual(self.ran(job), ([], [runner.filemarks.CHANGED.format(repr(str(path)))]))

    def test_a_file_of_the_signed_tree_runs_whatever_lies_beside_the_row(self):
        job = self.carded(["cat", "marker.txt"])
        (self.base / "marker.txt").write_text("other\n", encoding="utf-8")
        self.assertEqual(self.ran(job), (["cat marker.txt"], []))


if __name__ == "__main__":
    unittest.main()
