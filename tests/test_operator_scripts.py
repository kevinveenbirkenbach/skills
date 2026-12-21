from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml
from hub_support import ORIGIN, key, runner, signing
from kvb_orchestrator import jobs, register, skill_scripts

opscripts = runner.opscripts
REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE = REPO_ROOT / "operator-scripts"
WRAPPER = SOURCE / "kvb-opscript"
OPERATOR = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py"
CLIENT = REPO_ROOT / "orchestrator" / "client"
TASK = "operator/epp"
ECHO = "#!/usr/bin/env bash\nset -euo pipefail\necho \"ran $*\" >>\"@LOG@\"\necho \"ran $*\"\n"
FAKE_SUDO = """#!@PYTHON@ -I
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, @CLIENT@)
import opscripts

if sys.argv[1:3] != ["-n", @WRAPPER@]:
    print("fake sudo: no such sudoers entry", file=sys.stderr)
    raise SystemExit(1)
try:
    argv, env = opscripts.admitted(sys.argv[3:], sys.stdin.buffer.read(), opscripts.Layout(Path(@FOLDER@), Path(@CONFIG@)), os.getuid(), time.time())
except (ValueError, OSError) as error:
    print(f"kvb-opscript: refused: {error}", file=sys.stderr)
    raise SystemExit(2)
os.execve(argv[0], argv, env)
"""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry(name: str, file: str, data: bytes, needs_root: bool, properties: dict) -> dict:
    return {"name": name, "description": f"{name} for tests", "file": file, "params": {"type": "object", "properties": properties, "required": list(properties)}, "needs_root": needs_root, "sha256": sha(data)}


EPP = {"epp": {"type": "string", "enum": ["default", "performance", "power"]}}


class Installed:
    def __init__(self, base: Path) -> None:
        self.folder, self.config, self.log = base / "scripts", base / "config", base / "ran.log"
        self.folder.mkdir(mode=0o755)
        self.config.mkdir(mode=0o755)
        self.echo = ECHO.replace("@LOG@", str(self.log)).encode()
        self.files = {"set_epp.sh": self.echo, "slow_diag.sh": self.echo}
        self.scripts = [entry("set_epp", "set_epp.sh", self.echo, True, EPP), entry("slow_diag", "slow_diag.sh", self.echo, False, {})]
        self.write()
        self.signer = key(-7, "opscripts")
        self.signer.pin(self.config / opscripts.APPROVERS, ORIGIN)
        os.chmod(self.config / opscripts.APPROVERS, 0o644)
        (self.config / opscripts.SETTINGS).write_text(json.dumps({"origin": ORIGIN}), encoding="utf-8")
        os.chmod(self.config / opscripts.SETTINGS, 0o644)

    def write(self) -> None:
        for name, data in self.files.items():
            (self.folder / name).write_bytes(data)
            os.chmod(self.folder / name, 0o755)
        (self.folder / opscripts.MANIFEST).write_text(json.dumps({"scripts": self.scripts}), encoding="utf-8")
        os.chmod(self.folder / opscripts.MANIFEST, 0o644)

    def layout(self) -> opscripts.Layout:
        return opscripts.Layout(self.folder, self.config)

    def command(self, *pairs: str) -> str:
        script = opscripts.read_manifest(self.folder)["set_epp"]
        return opscripts.shown(script, self.folder, [pair.partition("=")[2] for pair in pairs])

    def proof(self, command: str, kind: str = "approve") -> dict:
        item = signing.operator_item(TASK, command, "/")
        payload = {"v": signing.VERSION, "kind": kind, "items": [signing.item_hash(item)], "nonce": secrets.token_hex(16), "expires": int(time.time()) + 600}
        return self.signer.proof(payload, ORIGIN)

    def request(self, proof: dict) -> bytes:
        return json.dumps({"task": TASK, "directory": "/", "proof": proof}).encode()

    def runs(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


class TestRepoManifest(unittest.TestCase):
    def test_the_repo_manifest_lists_the_migrated_scripts_with_matching_sha256(self):
        files = opscripts.tree(REPO_ROOT)
        scripts = opscripts.load(files[opscripts.MANIFEST])
        self.assertLessEqual({"swap_relief", "set_epp", "set_inotify", "slow_diag", "fetch_job_log"}, set(scripts))
        self.assertLessEqual({script.file for script in scripts.values()}, set(files))

    def test_tree_refuses_a_script_with_one_changed_byte(self):
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            shutil.copytree(SOURCE, repo / "operator-scripts")
            shutil.copytree(CLIENT, repo / "orchestrator" / "client", ignore=shutil.ignore_patterns("__pycache__"))
            self.assertIn("set_epp.sh", opscripts.tree(repo))
            target = repo / "operator-scripts" / "set_epp.sh"
            target.write_bytes(target.read_bytes() + b"\n")
            with self.assertRaisesRegex(opscripts.Refused, "set_epp"):
                opscripts.tree(repo)

    def test_no_shell_script_calls_sudo_and_the_skill_install_never_copies_the_folder(self):
        for path in SOURCE.glob("*.sh"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\bsudo\b", path.name)
        self.assertNotIn("operator-scripts", (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8"))

    def test_no_root_script_takes_a_free_text_param(self):
        for script in opscripts.read_manifest(SOURCE).values():
            for rule in script.params.values() if script.needs_root else ():
                self.assertTrue(rule["type"] == "integer" or "enum" in rule or "pattern" in rule, script.name)


class TestManifestLoad(unittest.TestCase):
    def manifest(self, **changes: object) -> bytes:
        raw = {**entry("set_epp", "set_epp.sh", b"x", True, EPP), **changes}
        return json.dumps({"scripts": [raw]}).encode()

    def test_a_valid_manifest_loads(self):
        self.assertEqual(list(opscripts.load(self.manifest())), ["set_epp"])

    def test_a_keyword_outside_the_subset_is_refused(self):
        params = {"type": "object", "properties": {"epp": {"type": "string", "enum": ["power"], "format": "uri"}}, "required": ["epp"]}
        with self.assertRaisesRegex(opscripts.Refused, "format"):
            opscripts.load(self.manifest(params=params))

    def test_a_schema_keyword_outside_the_subset_is_refused(self):
        params = {"type": "object", "properties": {}, "required": [], "additionalProperties": True}
        with self.assertRaises(opscripts.Refused):
            opscripts.load(self.manifest(params=params))

    def test_a_missing_field_and_a_bad_sha256_are_refused(self):
        raw = entry("set_epp", "set_epp.sh", b"x", True, EPP)
        del raw["sha256"]
        with self.assertRaisesRegex(opscripts.Refused, "exactly"):
            opscripts.load(json.dumps({"scripts": [raw]}).encode())
        with self.assertRaisesRegex(opscripts.Refused, "sha256"):
            opscripts.load(self.manifest(sha256="ABC"))

    def test_a_root_text_param_without_enum_or_pattern_is_refused(self):
        params = {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]}
        with self.assertRaisesRegex(opscripts.Refused, "enum or a pattern"):
            opscripts.load(self.manifest(params=params))
        self.assertIn("set_epp", opscripts.load(self.manifest(params=params, needs_root=False)))

    def test_a_file_outside_the_folder_or_the_wrapper_name_is_refused(self):
        for file in ("../set_epp.sh", "kvb-opscript", "lib"):
            with self.assertRaises(opscripts.Refused, msg=file):
                opscripts.load(self.manifest(file=file))


class TestParams(unittest.TestCase):
    def setUp(self):
        self.root = opscripts.Script("swap_relief", "d", "swap_relief.sh", {"headroom_mb": {"type": "integer", "minimum": 256, "maximum": 16384}}, True, "a" * 64)
        self.epp = opscripts.Script("set_epp", "d", "set_epp.sh", EPP, True, "b" * 64)
        self.repo = opscripts.Script("fetch_job_log", "d", "f.sh", {"repository": {"type": "string", "pattern": "[a-z]+/[a-z]+"}}, False, "c" * 64)

    def test_integers_inside_the_range_pass_and_others_are_refused(self):
        self.assertEqual(opscripts.checked(self.root, {"headroom_mb": "1024"}), ["1024"])
        for value in ("255", "16385", "1e3", "0x400", "01024", "", "１０２４"):
            with self.assertRaises(opscripts.Refused, msg=value):
                opscripts.checked(self.root, {"headroom_mb": value})

    def test_enum_pattern_unknown_and_missing_keys(self):
        self.assertEqual(opscripts.checked(self.epp, {"epp": "power"}), ["power"])
        self.assertEqual(opscripts.checked(self.repo, {"repository": "a/b"}), ["a/b"])
        for given in ({"epp": "turbo"}, {"epp": "power", "extra": "1"}, {}):
            with self.assertRaises(opscripts.Refused, msg=given):
                opscripts.checked(self.epp, given)
        with self.assertRaises(opscripts.Refused):
            opscripts.checked(self.repo, {"repository": "a/b c"})

    def test_a_root_value_holds_no_path_and_no_leading_dash(self):
        script = self.epp._replace(params={"name": {"type": "string", "pattern": ".+"}})
        self.assertEqual(opscripts.checked(script, {"name": "plain"}), ["plain"])
        for value in ("/etc/shadow", "a/b", "-rf"):
            with self.assertRaises(opscripts.Refused, msg=value):
                opscripts.checked(script, {"name": value})


class TestArgv(unittest.TestCase):
    folder = Path("/usr/local/lib/kvb-operator-scripts")

    def setUp(self):
        self.scripts = opscripts.read_manifest(SOURCE)

    def test_a_root_script_runs_through_sudo_and_the_wrapper_as_a_list(self):
        script = self.scripts["set_epp"]
        argv = opscripts.argv(script, self.folder, ["power"])
        self.assertEqual(argv, ["sudo", "-n", f"{self.folder}/kvb-opscript", "set_epp", script.sha256, "epp=power"])
        self.assertEqual(opscripts.parse(opscripts.shown(script, self.folder, ["power"]), self.folder, self.scripts), (script, ["power"]))

    def test_params_go_in_manifest_order_and_other_spellings_are_refused(self):
        script = self.scripts["fetch_job_log"]
        command = opscripts.shown(script, self.folder, ["owner/repo", "42"])
        self.assertEqual(command, f"{self.folder}/fetch_job_log.sh owner/repo 42")
        self.assertEqual(opscripts.parse(command, self.folder, self.scripts), (script, ["owner/repo", "42"]))
        root = self.scripts["set_epp"]
        for bad in (
            f"{self.folder}/fetch_job_log.sh 42 owner/repo",
            f"{self.folder}/fetch_job_log.sh  owner/repo 42",
            f"{self.folder}/fetch_job_log.sh owner/repo 42; id",
            f"sudo -n {self.folder}/kvb-opscript set_epp {'0' * 64} epp=power",
            f"sudo -n {self.folder}/kvb-opscript set_epp {root.sha256} epp=turbo",
            f"sudo -n {self.folder}/kvb-opscript nothing {root.sha256} epp=power",
            f"sudo -n {self.folder}/kvb-opscript slow_diag {self.scripts['slow_diag'].sha256}",
            f"bash -c 'sudo -n {self.folder}/kvb-opscript set_epp {root.sha256} epp=power'",
        ):
            with self.assertRaises(opscripts.Refused, msg=bad):
                opscripts.parse(bad, self.folder, self.scripts)
        self.assertIsNone(opscripts.parse("git status", self.folder, self.scripts))


class TestSudoers(unittest.TestCase):
    def test_the_entry_names_only_the_wrapper(self):
        text = opscripts.sudoers("kevin", Path("/usr/local/lib/kvb-operator-scripts"))
        self.assertEqual(text, "kevin ALL=(root) NOPASSWD: /usr/local/lib/kvb-operator-scripts/kvb-opscript\n")
        command = text.split("NOPASSWD:", 1)[1]
        for forbidden in ("*", "ALL", "sh", "sudoedit", "SETENV"):
            self.assertNotIn(forbidden, command.replace("kvb-opscript", "").replace("kvb-operator-scripts", ""))
        for user in ("root", "a b", "ALL", "x,y"):
            with self.assertRaises(opscripts.Refused, msg=user):
                opscripts.sudoers(user, opscripts.INSTALLED)

    def test_the_file_moves_into_place_only_once_visudo_passes_it(self):
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "kvb-operator-scripts"
            with self.assertRaises(opscripts.Refused):
                opscripts.write_sudoers("bad", target, os.getuid(), lambda argv: 1)
            self.assertEqual(list(Path(raw).iterdir()), [])
            seen: list[list[str]] = []
            opscripts.write_sudoers("kevin ALL=(root) NOPASSWD: /x\n", target, os.getuid(), lambda argv: seen.append(argv) or 0)
            self.assertEqual((target.stat().st_mode & 0o777, seen[0][:2]), (0o440, [opscripts.VISUDO, "-cf"]))

    @unittest.skipUnless(os.access(opscripts.VISUDO, os.X_OK), "no visudo")
    def test_visudo_accepts_the_rendered_entry(self):
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "entry"
            path.write_text(opscripts.sudoers("kevin", opscripts.INSTALLED), encoding="ascii")
            done = subprocess.run([opscripts.VISUDO, "-cf", str(path)], capture_output=True, text=True, check=False)
            if done.returncode and "syntax error" not in done.stderr:
                self.skipTest(f"visudo cannot check here: {done.stderr.strip()}")
            self.assertEqual(done.returncode, 0, done.stderr)


class TestStage(unittest.TestCase):
    def test_a_failed_stage_leaves_the_old_folder(self):
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw) / "repo"
            shutil.copytree(SOURCE, repo / "operator-scripts")
            shutil.copytree(CLIENT, repo / "orchestrator" / "client", ignore=shutil.ignore_patterns("__pycache__"))
            folder = Path(raw) / "installed"
            files = opscripts.tree(repo)
            opscripts.stage(files, folder, os.getuid())
            self.assertEqual((folder / "set_epp.sh").stat().st_mode & 0o777, 0o755)
            self.assertEqual((folder / "lib" / "verifier.py").stat().st_mode & 0o777, 0o644)
            self.assertEqual([path for path in folder.rglob("*") if path.stat().st_mode & 0o022], [])
            before = sorted(path.name for path in folder.iterdir())
            with self.assertRaises(OSError):
                opscripts.stage({**files, "missing/dir/file": b"x"}, folder, os.getuid())
            self.assertEqual(sorted(path.name for path in folder.iterdir()), before)
            self.assertEqual([path.name for path in Path(raw).iterdir() if path.name.startswith(".")], [])


class TestWrapper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.installed = Installed(Path(self.tmp.name))
        self.sha = opscripts.read_manifest(self.installed.folder)["set_epp"].sha256

    def admit(self, words: list[str], proof: dict, owner: int | None = None) -> list[str]:
        argv, env = opscripts.admitted(words, self.installed.request(proof), self.installed.layout(), os.getuid() if owner is None else owner, time.time())
        self.assertEqual(env, {"PATH": opscripts.ROOT_PATH, "LANG": "C.UTF-8"})
        return argv

    def test_a_valid_proof_admits_the_script_once_and_a_replay_is_refused(self):
        proof = self.installed.proof(self.installed.command("epp=power"))
        self.assertEqual(self.admit(["set_epp", self.sha, "epp=power"], proof), [str(self.installed.folder / "set_epp.sh"), "power"])
        with self.assertRaisesRegex(opscripts.Refused, "already used"):
            self.admit(["set_epp", self.sha, "epp=power"], proof)

    def test_a_proof_for_other_params_or_a_rule_is_refused(self):
        with self.assertRaisesRegex(opscripts.Refused, "does not list this item"):
            self.admit(["set_epp", self.sha, "epp=default"], self.installed.proof(self.installed.command("epp=power")))
        with self.assertRaisesRegex(opscripts.Refused, "never under a rule"):
            self.admit(["set_epp", self.sha, "epp=power"], self.installed.proof(self.installed.command("epp=power"), "rule"))

    def test_a_wrong_or_changed_sha256_is_refused_before_the_proof_is_used(self):
        proof = self.installed.proof(self.installed.command("epp=power"))
        with self.assertRaisesRegex(opscripts.Refused, "signed sha256"):
            self.admit(["set_epp", "0" * 64, "epp=power"], proof)
        script = self.installed.folder / "set_epp.sh"
        original = script.read_bytes()
        script.write_bytes(original + b"id\n")
        with self.assertRaisesRegex(opscripts.Refused, "changed since the install"):
            self.admit(["set_epp", self.sha, "epp=power"], proof)
        script.write_bytes(original)
        self.assertEqual(self.admit(["set_epp", self.sha, "epp=power"], proof)[1:], ["power"])

    def test_params_outside_the_schema_and_unknown_scripts_are_refused(self):
        proof = self.installed.proof(self.installed.command("epp=power"))
        for words in (["set_epp", self.sha, "epp=turbo"], ["set_epp", self.sha], ["set_epp", self.sha, "epp=power", "extra=1"], ["set_epp", self.sha, "epp"], ["nothing", self.sha, "epp=power"], ["slow_diag", self.sha]):
            with self.assertRaises(opscripts.Refused, msg=words):
                self.admit(words, proof)
        self.assertEqual(self.admit(["set_epp", self.sha, "epp=power"], proof)[1:], ["power"])

    def test_a_file_others_may_write_or_another_uid_owns_is_refused(self):
        proof = self.installed.proof(self.installed.command("epp=power"))
        for path in (self.installed.folder / "set_epp.sh", self.installed.folder / opscripts.MANIFEST, self.installed.folder, self.installed.config / opscripts.APPROVERS):
            mode = path.stat().st_mode & 0o777
            os.chmod(path, mode | 0o020)
            with self.assertRaisesRegex(opscripts.Refused, "writable", msg=str(path)):
                self.admit(["set_epp", self.sha, "epp=power"], proof)
            os.chmod(path, mode)
        with self.assertRaisesRegex(opscripts.Refused, "owned by uid"):
            self.admit(["set_epp", self.sha, "epp=power"], proof, owner=os.getuid() + 1)
        self.assertEqual(self.admit(["set_epp", self.sha, "epp=power"], proof)[1:], ["power"])

    def test_the_installed_wrapper_refuses_anyone_but_root(self):
        self.assertNotEqual(os.geteuid(), 0)
        done = subprocess.run([sys.executable, "-I", "-B", str(WRAPPER), "set_epp", self.sha, "epp=power"], input=self.installed.request({}), capture_output=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (2, b""))
        self.assertIn(b"refused", done.stderr)


class TestRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.installed = Installed(base)
        self.bin = base / "bin"
        self.bin.mkdir()
        fake = FAKE_SUDO.replace("@PYTHON@", sys.executable)
        for name, value in (("CLIENT", CLIENT), ("WRAPPER", self.installed.folder / opscripts.WRAPPER), ("FOLDER", self.installed.folder), ("CONFIG", self.installed.config)):
            fake = fake.replace(f"@{name}@", repr(str(value)))
        (self.bin / "sudo").write_text(fake, encoding="utf-8")
        os.chmod(self.bin / "sudo", 0o755)
        self.host = runner.Host("/bin/sh", operator=None, council=None, markers=base / "markers", scripts_dir=self.installed.folder, script_path=f"{self.bin}:/usr/bin:/bin")

    def run_job(self, command: str, proof: dict | None) -> list[dict]:
        reports: list[dict] = []
        job = {"id": "j1", "task": TASK, "command": command, "directory": "/", "proof": proof}
        runner.run(job, runner.Scripts(None, None, None, None, None), self.host, None, reports.append)
        return reports

    def test_a_valid_card_runs_the_root_script_once_through_sudo_and_posts_its_output(self):
        command = self.installed.command("epp=power")
        proof = self.installed.proof(command)
        final = self.run_job(command, proof)[-1]
        self.assertEqual((final["code"], final["refused"]), (0, False), final)
        self.assertIn("ran power", final["output"])
        self.assertEqual(self.installed.runs(), ["ran power"])
        replayed = self.run_job(command, proof)[-1]
        self.assertEqual(replayed["code"], 2)
        self.assertIn("already used", replayed["output"])
        self.assertEqual(self.installed.runs(), ["ran power"])

    def test_a_tampered_file_runs_nothing(self):
        command = self.installed.command("epp=power")
        (self.installed.folder / "set_epp.sh").write_bytes(self.installed.echo + b"echo extra\n")
        final = self.run_job(command, self.installed.proof(command))[-1]
        self.assertTrue(final["refused"])
        self.assertIn("changed since the install", final["output"])
        self.assertEqual(self.installed.runs(), [])

    def test_a_param_outside_the_schema_runs_nothing(self):
        script = opscripts.read_manifest(self.installed.folder)["set_epp"]
        command = f"sudo -n {self.installed.folder}/kvb-opscript set_epp {script.sha256} epp=turbo"
        final = self.run_job(command, self.installed.proof(command))[-1]
        self.assertTrue(final["refused"])
        self.assertEqual(self.installed.runs(), [])

    def test_the_wrapper_refuses_a_proof_the_runner_did_not_check(self):
        command = self.installed.command("epp=power")
        final = self.run_job(command, self.installed.proof(self.installed.command("epp=default")))[-1]
        self.assertEqual(final["code"], 2)
        self.assertIn("does not list this item", final["output"])
        self.assertEqual(self.installed.runs(), [])

    def test_a_non_root_script_runs_without_sudo(self):
        os.chmod(self.bin / "sudo", 0o644)
        script = opscripts.read_manifest(self.installed.folder)["slow_diag"]
        final = self.run_job(opscripts.shown(script, self.installed.folder, []), None)[-1]
        self.assertEqual(final["code"], 0, final)
        self.assertEqual(self.installed.runs(), ["ran "])


class TestHubMounts(unittest.TestCase):
    def test_the_hub_reads_both_folders_through_read_only_mounts_that_exist_before_any_install(self):
        hub = yaml.safe_load((CLIENT.parent / "compose.yml").read_text(encoding="utf-8"))["services"]["hub"]
        mounts = {volume["target"]: volume for volume in hub["volumes"]}
        installed = Path(hub["environment"][opscripts.INSTALLED_ENV])
        parent = mounts[str(installed.parent)]
        self.assertEqual((parent["source"], installed.name), (str(opscripts.INSTALLED.parent), opscripts.INSTALLED.name))
        repo = mounts[hub["environment"][opscripts.REPO_ENV]]
        for mount in (parent, repo):
            self.assertEqual((mount["type"], mount["read_only"], mount["bind"]["create_host_path"]), ("bind", True, False))
        self.assertNotIn(str(opscripts.INSTALLED), mounts)


class TestOperatorAdd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        sessions = base / "home" / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.root = base / "council"
        self.root.mkdir()
        self.installed = base / "installed"
        self.installed.mkdir()
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(base / "home"), "AGENTS_COUNCIL_ROOT": str(self.root), "CLAUDE_CODE_SESSION_ID": "s1", opscripts.INSTALLED_ENV: str(self.installed)}

    def add(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), "add", *args], capture_output=True, text=True, env=self.env, cwd=self.tmp.name, check=False)

    def row(self, task: str) -> dict:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[task]

    def hub_row(self, task: str) -> dict:
        with mock.patch.dict(os.environ, {opscripts.INSTALLED_ENV: str(self.installed)}):
            return next(row for row in register.operator_rows({task: self.row(task)}) if row["task"] == task)

    def install(self, manifest: dict) -> None:
        staged = self.installed / f".{opscripts.MANIFEST}.new"
        staged.write_text(json.dumps(manifest), encoding="utf-8")
        os.replace(staged, self.installed / opscripts.MANIFEST)

    def test_an_installed_script_row_runs_from_the_hub_although_it_calls_sudo(self):
        shutil.copy(SOURCE / opscripts.MANIFEST, self.installed / opscripts.MANIFEST)
        done = self.add("epp", "--script", "set_epp", "--param", "epp=power")
        self.assertEqual(done.returncode, 0, done.stderr)
        row = self.row("operator/epp")
        script = opscripts.read_manifest(SOURCE)["set_epp"]
        self.assertEqual(row["title"], opscripts.shown(script, opscripts.INSTALLED, ["power"]))
        self.assertEqual((row["script"], row["params"], row["workdir"], row["check"]), ("set_epp", {"epp": "power"}, "/", "manual"))
        for absent in ("terminal", "queue_kind", "script_installed"):
            self.assertNotIn(absent, row)
        hub = self.hub_row("operator/epp")
        self.assertIn("sudo", hub["command"])
        self.assertTrue(hub["script_installed"])
        self.assertTrue(register.runnable(hub))
        self.assertEqual((jobs.row_blocked(hub, {}), jobs.row_blocked_kind(hub, {})), ("", ""))

    def test_a_script_only_the_repo_knows_waits_until_the_install_without_adding_it_again(self):
        done = self.add("epp", "--script", "set_epp", "--param", "epp=power")
        self.assertEqual(done.returncode, 0, done.stderr)
        hub = self.hub_row("operator/epp")
        self.assertFalse(hub["script_installed"])
        self.assertFalse(register.runnable(hub))
        self.assertIn("not installed yet", jobs.row_blocked(hub, {}))
        self.assertEqual(jobs.row_blocked_kind(hub, {}), jobs.NOT_INSTALLED)
        manifest = json.loads((SOURCE / opscripts.MANIFEST).read_text(encoding="utf-8"))
        self.install(manifest)
        hub = self.hub_row("operator/epp")
        self.assertTrue(hub["script_installed"])
        self.assertEqual(jobs.row_blocked(hub, {}), "")

    def test_an_install_of_another_sha256_leaves_the_row_not_installed(self):
        manifest = json.loads((SOURCE / opscripts.MANIFEST).read_text(encoding="utf-8"))
        self.install(manifest)
        done = self.add("epp", "--script", "set_epp", "--param", "epp=power")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.hub_row("operator/epp")["script_installed"])
        for entry_ in manifest["scripts"]:
            if entry_["name"] == "set_epp":
                entry_["sha256"] = "f" * 64
        self.install(manifest)
        hub = self.hub_row("operator/epp")
        self.assertFalse(hub["script_installed"])
        self.assertFalse(register.runnable(hub))

    def test_in_the_hub_the_mounted_repo_manifest_and_client_are_used(self):
        mounted = Path(self.tmp.name) / "mounted"
        mounted.mkdir()
        manifest = json.loads((SOURCE / opscripts.MANIFEST).read_text(encoding="utf-8"))
        (mounted / opscripts.MANIFEST).write_text(json.dumps({"scripts": [entry_ for entry_ in manifest["scripts"] if entry_["name"] == "set_epp"]}), encoding="utf-8")
        self.env[opscripts.REPO_ENV] = str(mounted)
        self.env[opscripts.CLIENT_ENV] = str(CLIENT)
        unknown = self.add("x", "--script", "swap_relief", "--param", "headroom_mb=1024")
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("known: set_epp", unknown.stderr)
        self.assertEqual(self.add("epp", "--script", "set_epp", "--param", "epp=power").returncode, 0)
        del self.env[opscripts.CLIENT_ENV]
        self.assertEqual(self.add("x", "--script", "swap_relief", "--param", "headroom_mb=1024").returncode, 0)

    def test_the_hub_passes_its_mounts_to_skill_scripts(self):
        with mock.patch.dict(os.environ, {opscripts.REPO_ENV: "/operator-scripts", opscripts.INSTALLED_ENV: "/host-lib/kvb-operator-scripts"}):
            env = skill_scripts.script_env(Path("/home/op"), Path("/council"))
        self.assertEqual((env[opscripts.REPO_ENV], env[opscripts.INSTALLED_ENV], env[opscripts.CLIENT_ENV]), ("/operator-scripts", "/host-lib/kvb-operator-scripts", str(skill_scripts.CLIENT)))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse({opscripts.REPO_ENV, opscripts.INSTALLED_ENV, opscripts.CLIENT_ENV} & set(skill_scripts.script_env(Path("/home/op"), Path("/council"))))

    def test_unknown_scripts_bad_params_and_covered_free_commands_fail(self):
        unknown = self.add("x", "--script", "nothing")
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("known: fetch_job_log, install, set_epp, set_inotify, slow_diag, swap_relief", unknown.stderr)
        self.assertEqual(self.add("x", "--script", "set_epp", "--param", "epp=turbo").returncode, 2)
        self.assertEqual(self.add("x", "--script", "set_epp", "--param", "epp=power", "--param", "epp=power").returncode, 2)
        covered = self.add("x", "--dir", "/", "--command", "sudo bash /home/op/.local/state/agents-shared/tools/swap_relief.sh 1024", "--reason", "r", "--check", "manual")
        self.assertEqual(covered.returncode, 2)
        self.assertIn("--script swap_relief", covered.stderr)
        hyphen = self.add("x", "--dir", "/", "--command", "bash /tmp/claude-1000/slow-diag.sh /tmp/out", "--reason", "r", "--check", "manual")
        self.assertIn("--script slow_diag", hyphen.stderr)
        self.assertFalse((self.root / "rasci.json").exists())
        plain = self.add("x", "--dir", "/", "--command", "true", "--reason", "r", "--check", "manual", "--kind", "operator")
        self.assertEqual(plain.returncode, 0, plain.stderr)


if __name__ == "__main__":
    unittest.main()
