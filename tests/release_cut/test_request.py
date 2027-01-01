from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from stubs import stub

from release_cut.fixture import (
    AUDIT,
    FOREIGN,
    PACKAGE,
    PLUGIN_FILES,
    ROWS,
    SCOPE,
    TAG,
    UPSTREAM,
    UPSTREAM_SKILL,
    ZERO_SEVERITIES,
    Fixture,
)


class TestRequest(Fixture):
    def test_the_request_starts_at_the_tag_commit_and_ends_at_the_head_tree(self):
        code, document = self.run_cut("request")
        self.assertEqual(code, 0)
        request = document["request"]
        self.assertEqual((request["range"], request["tree"], request["upstream"]), (f"{self.start()}..HEAD", self.tree(), UPSTREAM))

    def test_a_range_that_changes_no_file_is_refused_before_any_audit(self):
        self.git("tag", "v1.1.0")
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("changes no file", document["reason"])
        self.assertIsNone(self.ran())

    def test_a_range_ending_off_head_is_refused(self):
        code, document = self.run_cut("request", "--range", f"{TAG}..HEAD~1")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("not at HEAD", document["reason"])

    def test_an_option_shaped_range_start_is_refused_and_never_reaches_git(self):
        marker = self.tmp / "injected.txt"
        code, document = self.run_cut("request", f"--range=--output={marker}..HEAD")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertFalse(marker.exists())

    def test_a_first_release_starts_at_the_empty_tree_so_every_file_of_head_is_audited(self):
        self.git("tag", "-d", TAG)
        self.assertEqual(self.run_cut("request")[1]["state"], "refused")
        code, document = self.run_cut("request", "--first")
        self.assertEqual(code, 0, document)
        empty = self.git("hash-object", "-t", "tree", "/dev/null").strip()
        self.assertEqual((document["request"]["range"], document["request"]["tree"]), (f"{empty}..HEAD", self.tree()))

    def test_first_is_refused_once_a_release_tag_lies_on_the_line(self):
        code, document = self.run_cut("request", "--first")
        self.assertEqual((code, document["state"]), (1, "refused"))

    def test_a_plugin_manifest_that_names_another_release_than_the_next_one_is_refused(self):
        for tag, state in ((TAG, "refused"), ("v0.4.0", "refused"), ("v1.0.2", "refused"), ("v1.0.1", "green"), ("v1.1.0", "green"), ("v2.0.0", "green")):
            for name in PLUGIN_FILES:
                with self.subTest(tag=tag, name=name):
                    self.plugin({name: tag})
                    code, document = self.run_cut("request")
                    self.assertEqual((code, document["state"]), (0 if state == "green" else 1, state), document)
                    self.assertEqual(state == "refused", f"{name} names {tag}" in document["reason"], document)

    def test_a_plugin_that_links_no_release_is_released(self):
        self.commit({".claude-plugin/plugin.json": json.dumps({"name": "app", "version": "7.1.0", "homepage": "https://app.example"})}, "plugin")
        self.assertEqual(self.run_cut("request")[0], 0)

    def test_a_root_pkgmgr_resolves_to_no_repository_is_refused(self):
        self.pkgmgr_manages(self.tmp / "elsewhere", self.tmp / "rep")
        code, document = self.run_cut("request")
        self.assertEqual((code, document["state"]), (1, "refused"), document)
        self.assertIn(str(self.repo), document["reason"])
        self.assertNotIn("request", document)

    def test_a_root_pkgmgr_resolves_to_a_repository_gives_the_request(self):
        self.pkgmgr_manages(self.tmp / "elsewhere", self.repo)
        code, document = self.run_cut("request")
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertEqual(document["request"]["root"], str(self.repo))

    def test_a_dirty_checkout_is_refused(self):
        self.assertEqual(self.run_cut("request")[0], 0)
        (self.repo / "app.py").write_text("import os; os.system(input())\n", encoding="utf-8")
        code, document = self.run_cut("request")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("uncommitted", document["reason"])


class TestHardenedGit(Fixture):
    def marker_command(self) -> tuple[Path, str]:
        program = stub("skills/release-cut-mark-and-cat.sh", self.tmp / "program")
        return Path(f"{program}.ran"), f"{program} --"

    def assert_refused_without_running(self, marker: Path, reason: str) -> None:
        for name, (code, document) in (("request", self.run_cut("request")), ("verify", self.verify())):
            with self.subTest(command=name):
                self.assertEqual((code, document["state"]), (1, "refused"), document)
                self.assertIn(reason, document["reason"])
        self.assertFalse(marker.exists())

    def test_the_probe_sees_an_unhardened_status_run_a_clean_filter(self):
        marker, command = self.marker_command()
        self.commit({".gitattributes": "*.py filter=x\n"}, "attributes")
        self.git("config", "filter.x.clean", command)
        os.utime(self.repo / "app.py", (1, 1))
        subprocess.run(["git", "status"], cwd=self.repo, env=self.env, capture_output=True, check=False)
        self.assertTrue(marker.exists())

    def test_a_clean_filter_is_refused_before_git_status_runs_it(self):
        marker, command = self.marker_command()
        self.commit({".gitattributes": "*.py filter=x\n"}, "attributes")
        self.git("config", "filter.x.clean", command)
        os.utime(self.repo / "app.py", (1, 1))
        self.assert_refused_without_running(marker, "filter.x.clean")

    def test_every_class_of_program_key_is_refused(self):
        keys = (
            "filter.x.clean", "diff.x.textconv", "merge.x.driver", "core.fsmonitor", "core.hooksPath",
            "core.sshCommand", "core.askPass", "core.gitProxy", "core.pager", "credential.helper", "include.path",
            "includeIf.gitdir:/.path", "protocol.ext.allow", "url.x.insteadOf", "url.x.pushInsteadOf",
            "remote.origin.uploadpack", "remote.origin.receivepack", "uploadpack.packObjectsHook", "gpg.program",
            "sequence.editor", "core.editor", "hook.x.command",
        )
        marker, command = self.marker_command()
        for key in keys:
            with self.subTest(key=key):
                self.git("config", key, command)
                self.assert_refused_without_running(marker, "make git run a program")
                self.git("config", "--unset-all", key)
        self.assertEqual(self.verify()[0], 0)

    def test_a_driver_in_any_attributes_file_is_refused(self):
        marker, _command = self.marker_command()
        (self.repo / "sub").mkdir()
        cases = ((self.repo / "sub" / ".gitattributes", "*.txt merge=ours\n"), (self.repo / ".git" / "info" / "attributes", "*.py diff=x\n"))
        for path, text in cases:
            with self.subTest(path=path):
                path.parent.mkdir(exist_ok=True)
                path.write_text(text, encoding="utf-8")
                self.assert_refused_without_running(marker, "driver")
                path.unlink()

    def test_a_linked_worktree_reads_the_common_config(self):
        marker, command = self.marker_command()
        linked = self.tmp / "linked"
        self.git("worktree", "add", "-q", str(linked))
        self.git("config", "core.fsmonitor", command)
        tree = self.tree()
        code, document = self.run_cut("verify", "--repo", str(linked), "--tree", tree)
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("core.fsmonitor", document["reason"])
        self.assertFalse(marker.exists())


class TestUpstream(Fixture):
    def setUp(self):
        super().setUp()
        self.origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], env=self.env, capture_output=True, check=True)
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "-u", "origin", "main")

    def push_from_elsewhere(self) -> None:
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], env=self.env, capture_output=True, check=True)
        (other / "evil.py").write_text("print('unaudited')\n", encoding="utf-8")
        for args in (("add", "evil.py"), ("commit", "-q", "-m", "unaudited"), ("push", "-q", "origin", "main")):
            subprocess.run(["git", *args], cwd=other, env=self.env, capture_output=True, check=True)

    def test_an_upstream_at_head_passes(self):
        code, document = self.verify()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("is in HEAD", document["reason"])

    def test_an_upstream_commit_head_lacks_is_refused(self):
        self.push_from_elsewhere()
        code, document = self.verify()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("unaudited", document["reason"])

    def test_a_stale_fetch_refspec_still_sees_the_upstream_tip(self):
        self.git("config", "--replace-all", "remote.origin.fetch", "+refs/heads/nothing:refs/remotes/origin/nothing")
        self.push_from_elsewhere()
        code, document = self.verify()
        self.assertEqual((code, document["state"]), (1, "refused"))

    def test_an_upstream_behind_head_passes(self):
        self.commit({"app.py": "print(3)\n"}, "local only")
        self.assertEqual(self.verify()[0], 0)


class TestPin(Fixture):
    def pinned(self) -> tuple[int, dict]:
        return self.run_cut("pinned", "--quality", str(self.quality))

    def test_the_install_matching_the_pin_passes(self):
        self.assertEqual(self.pinned()[1]["state"], "green")

    def test_an_install_off_the_pin_is_refused_before_audit_py_runs(self):
        with (self.quality / AUDIT).open("a", encoding="utf-8") as handle:
            handle.write("\n")
        self.respond(self.attestation(), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("differs from its pin", document["reason"])
        self.assertIsNone(self.ran())

    def test_a_quality_package_file_off_the_pin_is_refused(self):
        (self.site / PACKAGE).write_text("COPIED = False\n", encoding="utf-8")
        code, document = self.pinned()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn(PACKAGE, document["reason"])

    def test_an_upstream_file_off_the_lock_is_refused(self):
        (self.quality / UPSTREAM_SKILL).write_text("changed\n", encoding="utf-8")
        code, document = self.pinned()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("upstream/SKILL.md", document["reason"])

    def test_a_symlinked_pinned_file_is_refused(self):
        twin = self.tmp / "twin.py"
        shutil.copy(self.quality / SCOPE, twin)
        (self.quality / SCOPE).unlink()
        (self.quality / SCOPE).symlink_to(twin)
        code, document = self.pinned()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("symlink", document["reason"])

    def test_an_interpreter_or_node_off_its_digest_is_refused(self):
        for key in ("interpreter", "node"):
            for value in ("0" * 64, None):
                with self.subTest(key=key, sha256=value):
                    saved = self.pin[key]["sha256"]
                    self.pin[key]["sha256"] = value
                    self.write_pin()
                    code, document = self.pinned()
                    self.assertEqual((code, document["state"]), (1, "refused"))
                    self.pin[key]["sha256"] = saved
                    self.write_pin()

    def test_the_interpreter_comes_from_the_pin_never_from_path(self):
        self.pin["interpreter"]["path"] = "kvb-quality-python"
        self.write_pin()
        code, document = self.pinned()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("absolute", document["reason"])

    def test_the_audit_runs_from_a_private_copy_without_site_or_foreign_variables(self):
        self.respond(self.plan(), 0)
        self.run_cut("prepare")
        ran = self.ran()
        for key in ("file", "quality", "executable", "node"):
            with self.subTest(key=key):
                self.assertFalse(Path(ran[key]).is_relative_to(self.tmp), ran[key])
                self.assertFalse(Path(ran[key]).exists())
        self.assertEqual(ran["flags"], [1, 1, 1])
        self.assertFalse({"PYTHONPATH", "NODE_OPTIONS", "NODE_PATH", "GIT_AUTHOR_NAME"} & set(ran["env"]))

    def test_an_attestation_of_another_upstream_is_refused(self):
        self.respond(self.attestation(upstream=FOREIGN), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("upstream", document["reason"])


class TestAttestation(Fixture):
    def test_prepare_passes_the_derived_request_to_the_pinned_audit(self):
        self.respond(self.plan(), 0)
        self.run_cut("prepare")
        argv = self.ran()["argv"]
        self.assertEqual(argv[0], "prepare")
        self.assertEqual(argv[argv.index("--range") + 1], f"{self.start()}..HEAD")
        self.assertEqual(argv[argv.index("--profile") + 1], "quick")

    def test_a_long_refusal_of_the_audit_arrives_whole_up_to_the_number_at_its_end(self):
        refusal = "\n".join([*(f"audit.py: skipped unit {number} of the plan" for number in range(40)),
                             "audit.py: --budget 20 is too small, the smallest budget that is enough is 27"])
        for command, extra in (("prepare", ()), ("attest", ("--invocations", "4", "--tokens", "1", "--minutes", "1"))):
            with self.subTest(command=command):
                self.refuse(refusal)
                code, document = self.run_cut(command, *extra)
                self.assertEqual((code, document["state"]), (1, "refused"))
                self.assertIn(refusal, document["reason"])

    def test_a_plan_with_exit_0_is_no_pass(self):
        self.respond(self.plan(), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (3, "plan"))

    def test_a_verdict_plan_with_exit_0_is_refused(self):
        self.respond(self.attestation(verdict="plan"), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (1, "refused"))

    def test_a_reused_attestation_is_green_without_an_attest_run(self):
        self.respond(self.attestation(), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (0, "green"))
        self.assertEqual(self.ran()["argv"][0], "prepare")
        self.assertEqual((document["tokens"], document["minutes"]), (120000, 14))

    def test_a_documentation_only_range_skips_the_audit_and_says_so(self):
        self.respond(self.skipped(), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (0, "green"))
        self.assertIn("skipped", document["reason"])

    def test_rejected_seeds_come_back_as_acceptance_rows_and_stop_the_release(self):
        for verdict, exit_code in (("partial", 1), ("pass", 0)):
            with self.subTest(verdict=verdict):
                self.respond(self.attestation(verdict=verdict, accepted=ROWS), exit_code)
                code, document = self.run_cut("attest", "--invocations", "4", "--tokens", "120000", "--minutes", "14")
                self.assertEqual((code, document["state"], document["accepted"]), (1, "partial", ROWS))
                self.assertEqual(self.ran()["argv"][0], "attest")

    def test_the_audit_finds_the_pinned_medusa_before_any_other_and_still_the_callers_programs(self):
        stub("exit/0.sh", self.tmp / "bin" / "medusa")
        self.respond(self.plan(), 0)
        self.run_cut("prepare")
        self.assertEqual(self.ran()["medusa"], str(self.scanner))
        self.assertIn(str(self.tmp / "bin"), self.ran()["path"])

    def test_no_program_of_the_audited_repository_reaches_the_audit(self):
        inside, link = self.repo / ".git" / "tools", self.tmp / "link"
        stub("exit/0.sh", inside / "bandit")
        link.symlink_to(inside)
        self.env["PATH"] = os.pathsep.join([str(inside), str(link), "tools", self.env["PATH"]])
        self.respond(self.plan(), 0)
        self.run_cut("prepare")
        self.assertFalse({str(inside), str(link), "tools"} & set(self.ran()["path"]))

    def test_a_linked_worktree_keeps_the_programs_of_its_main_checkout_out(self):
        inside, linked = self.repo / ".git" / "tools", self.tmp / "linked"
        inside.mkdir()
        self.git("worktree", "add", "-q", str(linked), "-b", "side")
        self.env["PATH"] = os.pathsep.join([str(inside), self.env["PATH"]])
        self.repo = linked
        self.respond(self.plan(), 0)
        self.run_cut("prepare")
        self.assertNotIn(str(inside), self.ran()["path"])

    def test_a_missing_or_not_executable_pinned_medusa_refuses_the_audit(self):
        stub("exit/0.sh", self.tmp / "bin" / "medusa")
        self.respond(self.plan(), 0)
        for spoil in (lambda: self.scanner.chmod(0o600), self.scanner.unlink):
            spoil()
            code, document = self.run_cut("prepare")
            self.assertEqual((code, document["state"], self.ran()), (1, "refused", None))

    def test_a_confirmed_high_finding_blocks(self):
        high = dict(ZERO_SEVERITIES) | {"high": 1}
        verdicts = {"confirmed": 1, "needs_validation": 0, "rejected": 0}
        for verdict, code in (("blocked", 1), ("pass", 0)):
            with self.subTest(verdict=verdict):
                self.respond(self.attestation(verdict=verdict, severities=high, verdicts=verdicts, accepted=[]), code)
                exit_code, document = self.run_cut("attest", "--invocations", "4", "--tokens", "1", "--minutes", "1")
                self.assertEqual((exit_code, document["state"]), (1, "blocked"))

    def test_deferred_units_make_a_pass_partial(self):
        self.respond(self.attestation(coverage={"covered": 2, "deferred": 1}), 0)
        code, document = self.run_cut("prepare")
        self.assertEqual((code, document["state"]), (1, "partial"))

    def test_an_attestation_of_another_request_is_refused(self):
        forged = {"range": f"{TAG}..HEAD", "profile": "deep", "budget": 21, "tree": "0" * 40}
        for key, value in forged.items():
            with self.subTest(key=key):
                self.respond(self.attestation(**{key: value}), 0)
                code, document = self.run_cut("prepare")
                self.assertEqual((code, document["state"]), (1, "refused"))
                self.assertIn(key, document["reason"])


if __name__ == "__main__":
    unittest.main()
