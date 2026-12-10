"""Exercise cut.py of kvb-release-cut against a fake pinned audit, a fake pkgmgr and fixture repositories."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-release-cut"
CUT = SKILL / "scripts" / "cut.py"
UPSTREAM = "c" * 40
FOREIGN = "f" * 40
TAG = "v1.0.0"
AUDIT = "kvb-quality-audit/scripts/audit.py"
SCOPE = "kvb-quality-audit/scripts/scope.py"
SECURITY = "kvb-quality-security/scripts/security.py"
LOCK = "kvb-quality-audit/lock.json"
UPSTREAM_SKILL = "kvb-quality-audit/upstream/SKILL.md"
PACKAGE = "quality/__init__.py"
SLOT = re.compile(r"<[A-Za-z][^<>@:/]*>")
FAKE_AUDIT = """import json, os, pathlib, shutil, sys
state = pathlib.Path(os.environ["HOME"]) / "state"
import quality
(state / "ran.json").write_text(json.dumps({
    "argv": sys.argv[1:],
    "file": str(pathlib.Path(__file__).resolve()),
    "quality": str(pathlib.Path(quality.__file__).resolve()),
    "flags": [sys.flags.ignore_environment, sys.flags.no_user_site, sys.flags.no_site],
    "executable": sys.executable,
    "node": shutil.which("node"),
    "env": sorted(os.environ),
}))
response = json.loads((state / "response.json").read_text())
print(json.dumps(response["document"]))
sys.exit(response["exit"])
"""
FAKE_PKGMGR = """#!{python}
import pathlib, sys
version = pathlib.Path(__file__).with_name("version.txt").read_text().strip()
print("pkgmgr version info")
print("Installed (Python env):  " + version + " (dist: kpmx)")
print("Installed (Nix profile): <not installed>")
"""
ROWS = [{"rule": "FAKE-HIGH", "path": "app.py", "line": 1, "sha1": "a" * 40}]
ZERO_SEVERITIES = dict.fromkeys(("critical", "high", "medium", "low", "informational"), 0)
NASTY = "Fixed:\n\n- CLI: it's a \\ back\\nslash, \"quoted\", $(touch {mark}) and `touch {mark}` !! ~ $HOME\ttab Vec<T> <b> <https://x.example>"


def load(path: Path):
    spec = importlib.util.spec_from_file_location("cut_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@functools.cache
def interpreter() -> Path | None:
    """Returns:
        The first of this Python and the system one that cut.py's owner and
        write rule accepts, or None.
    """
    cut = load(CUT)
    for candidate in (sys.executable, "/usr/bin/python3"):
        path = Path(os.path.realpath(candidate))
        if path.is_file() and path.stat().st_uid in cut.owners() and not path.stat().st_mode & cut.SHARED_WRITE:
            return path
    return None


class Fixture(unittest.TestCase):
    def setUp(self):
        if interpreter() is None:
            self.skipTest("no Python that cut.py would trust as its pinned interpreter")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.state = self.tmp / "state"
        self.state.mkdir()
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "PYTHONPATH": str(self.tmp / "poison"),
            "NODE_OPTIONS": "--require=/poison.js",
            "NODE_PATH": str(self.tmp / "poison"),
        }
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit({"app.py": "print(1)\n"}, "first")
        self.git("tag", TAG)
        self.commit({"app.py": "print(2)\n", "README.md": "# app\n"}, "second")
        self.quality = self.tmp / "installed"
        self.install(self.quality, {AUDIT: FAKE_AUDIT, SCOPE: "", SECURITY: "", UPSTREAM_SKILL: "upstream\n"})
        lock = {"commit": UPSTREAM, "files": [{"name": "SKILL.md", "sha256": digest(self.quality / UPSTREAM_SKILL)}]}
        self.install(self.quality, {LOCK: json.dumps(lock)})
        self.site = self.tmp / "site"
        self.install(self.site, {PACKAGE: "COPIED = True\n"})
        self.node = self.tmp / "node-bin" / "node"
        self.install(self.node.parent, {"node": "#!/bin/sh\nexit 0\n"})
        self.node.chmod(0o755)
        skill = self.tmp / ".agents" / "skills" / "kvb-release-cut"
        (skill / "scripts").mkdir(parents=True)
        shutil.copy(CUT, skill / "scripts" / "cut.py")
        self.cut = skill / "scripts" / "cut.py"
        self.pin_file = skill / "pin.json"
        self.pin = json.loads((SKILL / "pin.json").read_text(encoding="utf-8"))
        self.pin.update(
            upstream=UPSTREAM,
            interpreter={"path": str(interpreter()), "sha256": digest(interpreter())},
            node={"path": str(self.node), "sha256": digest(self.node)},
            package={"root": str(self.site), "files": {PACKAGE: digest(self.site / PACKAGE)}},
            files={name: digest(self.quality / name) for name in (LOCK, AUDIT, SCOPE, SECURITY)},
        )
        self.write_pin()
        self.minimum = self.pin["pkgmgr"]["minimum"]
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.medusa = self.tmp / "medusa.json"
        self.medusa.write_text('{"findings": []}', encoding="utf-8")
        self.message = self.tmp / "message.md"
        self.message.write_text("Fixed:\n\n- App: prints two\n", encoding="utf-8")
        self.pkgmgr = self.tmp / "bin" / "pkgmgr"
        self.pkgmgr.parent.mkdir()
        self.pkgmgr.write_text(FAKE_PKGMGR.format(python=sys.executable), encoding="utf-8")
        self.pkgmgr.chmod(0o755)
        self.pkgmgr_reports(self.minimum)

    def install(self, root: Path, files: dict) -> None:
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def write_pin(self) -> None:
        self.pin_file.write_text(json.dumps(self.pin), encoding="utf-8")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self, files: dict, message: str) -> None:
        for name, text in files.items():
            (self.repo / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def tree(self) -> str:
        return self.git("rev-parse", "HEAD^{tree}").strip()

    def start(self) -> str:
        return self.git("rev-parse", f"{TAG}^{{commit}}").strip()

    def pkgmgr_reports(self, version: str) -> None:
        self.pkgmgr.with_name("version.txt").write_text(version, encoding="utf-8")

    def attestation(self, **changes) -> dict:
        document = {
            "tree": self.tree(),
            "range": f"{self.start()}..HEAD",
            "upstream": UPSTREAM,
            "profile": "quick",
            "budget": 20,
            "invocations": 4,
            "verdicts": {"confirmed": 0, "needs_validation": 0, "rejected": 1},
            "severities": dict(ZERO_SEVERITIES),
            "coverage": {"covered": 3},
            "accepted": ROWS,
            "tokens": 120000,
            "minutes": 14,
            "verdict": "pass",
        }
        document.update(changes)
        return document

    def skipped(self) -> dict:
        verdicts = dict.fromkeys(("confirmed", "needs_validation", "rejected"), 0)
        return self.attestation(verdict="skipped: docs-only", verdicts=verdicts, coverage={}, accepted=[], invocations=0, tokens=0, minutes=0)

    def plan(self) -> dict:
        document = self.attestation()
        for key in ("invocations", "verdicts", "severities", "coverage", "accepted", "tokens", "minutes", "verdict"):
            del document[key]
        return {**document, "files": ["README.md", "app.py"], "seeds": [], "out": str(self.out), "skill": "SKILL.md"}

    def respond(self, document: dict, code: int) -> None:
        (self.state / "response.json").write_text(json.dumps({"document": document, "exit": code}), encoding="utf-8")

    def ran(self) -> dict | None:
        marker = self.state / "ran.json"
        return json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else None

    def cut_at(self, script: Path, command: str, *extra: str) -> tuple[int, dict]:
        argv = [sys.executable, str(script), command]
        if command not in ("verify", "pinned"):
            argv += ["--repo", str(self.repo), "--budget", "20", "--profile", "quick"]
        if command not in ("request", "verify", "pinned"):
            argv += ["--out", str(self.out), "--medusa", str(self.medusa), "--quality", str(self.quality)]
        result = subprocess.run([*argv, *extra], env=self.env, capture_output=True, text=True, check=False)
        return result.returncode, json.loads(result.stdout)

    def run_cut(self, command: str, *extra: str) -> tuple[int, dict]:
        return self.cut_at(self.cut, command, *extra)

    def verify(self) -> tuple[int, dict]:
        return self.run_cut("verify", "--repo", str(self.repo), "--tree", self.tree())

    def row(self, *extra: str) -> tuple[int, dict]:
        return self.run_cut("row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr), *extra)

    def row_command(self) -> str:
        self.respond(self.attestation(), 0)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        words = shlex.split(document["row"])
        return words[words.index("--command") + 1]

    def bash(self, script: str) -> int:
        return subprocess.run(["bash", "-c", script], env=self.env, capture_output=True, check=False).returncode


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

    def test_a_dirty_checkout_is_refused(self):
        self.assertEqual(self.run_cut("request")[0], 0)
        (self.repo / "app.py").write_text("import os; os.system(input())\n", encoding="utf-8")
        code, document = self.run_cut("request")
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("uncommitted", document["reason"])


class TestHardenedGit(Fixture):
    def marker_command(self) -> tuple[Path, str]:
        marker = self.tmp / "program-ran"
        return marker, f"sh -c 'touch {marker}; cat'"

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
            "sequence.editor", "core.editor",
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

    def test_rejected_seeds_come_back_as_acceptance_rows(self):
        self.respond(self.attestation(), 0)
        code, document = self.run_cut("attest", "--invocations", "4", "--tokens", "120000", "--minutes", "14")
        self.assertEqual((code, document["state"], document["accepted"]), (0, "green", ROWS))
        self.assertEqual(self.ran()["argv"][0], "attest")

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


class TestRow(Fixture):
    def test_a_green_attestation_gives_one_release_row(self):
        command = self.row_command()
        self.assertTrue(command.startswith(f"printf '%s  %s\\n' {digest(self.cut)} {self.cut} | "))
        self.assertIn(f" -I {self.cut} verify --repo {self.repo} --tree {self.tree()} && ", command)
        self.assertTrue(command.endswith(f"&& {self.pkgmgr} release minor -m $'Fixed:\\n\\n- App: prints two'"))
        self.assertNotIn("cat ", command)
        self.assertTrue(command.isprintable())

    def test_the_row_names_the_slug_dir_tree_and_message_digest(self):
        self.respond(self.attestation(), 0)
        words = shlex.split(self.row()[1]["row"])
        self.assertEqual(words[2:4], ["add", f"release-repo-{self.tree()[:12]}"])
        self.assertEqual(words[words.index("--dir") + 1], str(self.repo))
        reason = words[words.index("--reason") + 1]
        self.assertIn(self.tree(), reason)
        self.assertIn(hashlib.sha256(b"Fixed:\n\n- App: prints two").hexdigest(), reason)

    def test_the_row_guard_passes_on_the_attested_tree_only(self):
        guard = " && ".join(self.row_command().split(" && ")[:2])
        self.assertEqual(self.bash(guard), 0)
        (self.repo / "app.py").write_text("print(3)\n", encoding="utf-8")
        self.assertEqual(self.bash(guard), 1)
        self.git("commit", "-q", "-am", "after the audit")
        self.assertEqual(self.bash(guard), 1)

    def test_the_row_guard_refuses_a_changed_installed_cut(self):
        guard = " && ".join(self.row_command().split(" && ")[:2])
        with self.cut.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertEqual(self.bash(guard), 1)

    def test_a_cut_outside_the_installed_skill_gives_no_row(self):
        alien = self.tmp / "worktree" / "kvb-release-cut"
        (alien / "scripts").mkdir(parents=True)
        (alien / "scripts" / "cut.py").write_text(self.cut.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        shutil.copy(self.pin_file, alien / "pin.json")
        self.respond(self.attestation(), 0)
        code, document = self.cut_at(alien / "scripts" / "cut.py", "row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr))
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("install the skills", document["reason"])

    def test_a_pkgmgr_without_the_fix_stops_before_the_row_and_names_the_version(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr_reports("2.5.0")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn(self.minimum, document["reason"])
        self.assertIn(str(self.pkgmgr), document["reason"])
        self.assertNotIn("row", document)

    def test_a_pkgmgr_printing_a_plain_version_gives_the_row(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr.write_text(f"#!{sys.executable}\nprint({self.minimum!r})\n", encoding="utf-8")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("row", document)

    def test_no_row_without_a_green_attestation(self):
        self.respond(self.attestation(coverage={"covered": 2, "deferred": 1}), 0)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "partial"))
        self.assertNotIn("row", document)


class TestMessage(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.mark = self.tmp / "executed"
        self.text = NASTY.format(mark=self.mark)

    def shell(self, flags: list[str], word: str) -> bytes:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp)}
        return subprocess.run(["bash", "--norc", "--noprofile", *flags, f"printf %s {word}"], env=env, capture_output=True, check=True).stdout

    def test_the_message_round_trips_byte_exact_and_never_runs(self):
        for flags in (["-c"], ["-ic"]):
            with self.subTest(flags=flags):
                self.assertEqual(self.shell(flags, self.cut.ansi_c(self.text)), self.text.encode("utf-8"))
                self.assertFalse(self.mark.exists())

    def test_the_probe_sees_execution_under_double_quotes(self):
        self.shell(["-c"], json.dumps(self.text))
        self.assertTrue(self.mark.exists())

    def test_no_word_in_angle_brackets_reaches_operator_py(self):
        self.assertTrue(SLOT.search(self.text))
        self.assertIsNone(SLOT.search(self.cut.ansi_c(self.text)))

    def test_a_control_character_is_refused(self):
        with self.assertRaises(self.cut.Refused):
            self.cut.ansi_c("Fixed:\x07")


class TestJudge(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        self.request = {"tree": "t" * 40, "range": f"{'a' * 40}..HEAD", "profile": "quick", "budget": 20, "upstream": UPSTREAM}
        self.base = {
            **self.request,
            "invocations": 2,
            "verdicts": {"confirmed": 0, "needs_validation": 0, "rejected": 0},
            "severities": dict(ZERO_SEVERITIES),
            "coverage": {"covered": 1},
            "accepted": [],
            "tokens": 10,
            "minutes": 1,
            "verdict": "pass",
        }

    def state(self, **changes) -> str:
        try:
            return self.cut.judged({**self.base, **changes}, self.request)["state"]
        except self.cut.Refused:
            return "refused"

    def test_a_matching_pass_is_green(self):
        self.assertEqual(self.state(), "green")

    def test_a_forged_or_retagged_range_is_refused(self):
        for value in ("b" * 40 + "..HEAD", f"{TAG}..HEAD"):
            with self.subTest(range=value):
                self.assertEqual(self.state(range=value), "refused")

    def test_a_budget_of_another_type_is_refused(self):
        for value in (True, "20", 20.0):
            with self.subTest(budget=value):
                self.assertEqual(self.state(budget=value), "refused")

    def test_a_plan_without_verdict_is_no_pass(self):
        document = {key: self.base[key] for key in ("tree", "range", "profile", "budget", "upstream")}
        plan = {**document, "out": "/x", "files": [], "seeds": [], "skill": "SKILL.md"}
        self.assertEqual(self.cut.judged(plan, self.request)["state"], "plan")

    def test_deferred_units_are_partial(self):
        self.assertEqual(self.state(coverage={"covered": 1, "deferred": 2}), "partial")

    def test_an_upstream_mismatch_is_refused(self):
        for value in (FOREIGN, None):
            with self.subTest(upstream=value):
                self.assertEqual(self.state(upstream=value), "refused")

    def test_needs_validation_under_a_pass_blocks(self):
        self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": 1, "rejected": 0}), "blocked")

    def test_a_count_that_is_no_whole_number_is_refused(self):
        for value in ("", None, False, 0.0, "2", -1):
            with self.subTest(value=value):
                self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": value, "rejected": 0}), "refused")
                self.assertEqual(self.state(severities=dict(ZERO_SEVERITIES) | {"critical": value}), "refused")
                self.assertEqual(self.state(coverage={"covered": 1, "deferred": value}), "refused")

    def test_coverage_states_are_whitelisted(self):
        cases = {"blocked": "blocked", "planned": "refused", "in_progress": "refused", "Deferred": "refused", "not_applicable": "green"}
        for status, expected in cases.items():
            with self.subTest(status=status):
                self.assertEqual(self.state(coverage={"covered": 1, status: 2}), expected)
        self.assertEqual(self.state(coverage={}), "refused")

    def test_a_verdict_spelled_otherwise_is_refused(self):
        for value in ("PASS", "pass ", None):
            with self.subTest(verdict=value):
                self.assertEqual(self.state(verdict=value), "refused")

    def test_unknown_or_missing_keys_are_refused(self):
        self.assertEqual(self.state(**{"verdict ": "blocked"}), "refused")
        document = {key: value for key, value in self.base.items() if key != "verdicts"}
        with self.assertRaises(self.cut.Refused):
            self.cut.judged(document, self.request)

    def test_a_docs_only_skip_is_green_only_with_every_count_zero(self):
        skipped = {"verdict": "skipped: docs-only", "coverage": {}, "invocations": 0, "tokens": 0, "minutes": 0}
        self.assertEqual(self.state(**skipped), "green")
        dirty = (
            {"verdicts": {"confirmed": 0, "needs_validation": 5, "rejected": 0}},
            {"severities": dict(ZERO_SEVERITIES) | {"critical": 9}},
            {"coverage": {"deferred": 4}},
            {"invocations": 1},
            {"tokens": 5},
            {"accepted": ROWS},
        )
        for changes in dirty:
            with self.subTest(changes=changes):
                self.assertEqual(self.state(**{**skipped, **changes}), "refused")


if __name__ == "__main__":
    unittest.main()
