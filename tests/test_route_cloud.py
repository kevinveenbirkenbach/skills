from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"
LEAKS_PY = REPO_ROOT / "skills" / "kvb-check-leaks" / "scripts" / "leaks.py"
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
FAKE_OPERATOR = "import json, sys\nsys.path.pop(0)\nopen(sys.argv[0] + '.calls', 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
READS_ENV = 'import os\n\n\ndef token() -> str:\n    return os.environ["TOKEN"]\n'
LOG_KEYS = {"kind", "time", "task", "harness", "class", "where", "session"}


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def real_token() -> str:
    return "ghp_" + "".join("aB3dE5gH7jK9mN1pQ2rS4tU6"[index % 24] for index in range(36))


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.council = self.base / "council"
        self.council.mkdir()
        self.work = self.base / "work"
        self.work.mkdir()
        self.log = self.base / "state" / "subagent-model.jsonl"

    def env(self) -> dict:
        return {"AGENTS_COUNCIL_ROOT": str(self.council), "SUBAGENT_MODEL_LOG": str(self.log), "HOME": str(self.base)}

    def file(self, name: str, text: str) -> str:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(ROUTE_PY), *args], capture_output=True, text=True, env=self.env(), cwd=self.work, check=False)

    def resolve(self, task_class: str, harness: str, *files: str, extra: tuple[str, ...] = ()) -> list[str]:
        done = self.run_cli("resolve", task_class, "--harness", harness, "--files", *files, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def decisions(self) -> list[dict]:
        path = self.council / "routing.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def routing(self, start: str, secrets: list[str], classes: dict | None = None) -> None:
        general = {"general": {"classes": classes}} if classes else {}
        (self.council / "routing.json").write_text(json.dumps({"cloud": {"start": start, "secrets": secrets}, **general}), encoding="utf-8")


class TestAgentPlace(CloudCase):
    def test_lookup_and_mechanical_edit_stay_local_by_their_agent_place_and_the_longer_classes_go_to_the_cloud(self):
        clean = self.file("a.py", READS_ENV)
        for name in json.loads(MATRIX.read_text(encoding="utf-8"))["classes"]:
            with self.subTest(name=name):
                found = self.resolve(name, "claude-code", clean)
                self.assertIn("where: local" if name in ("lookup", "mechanical-edit") else "where: cloud", found)
                self.assertEqual(self.decisions()[-1]["rule"], f"class:{name}" if name in ("lookup", "mechanical-edit") else "default")

    def test_an_agent_place_set_in_the_hub_moves_its_class_at_the_next_resolve_and_auto_checks_as_cloud_does(self):
        clean = self.file("a.py", READS_ENV)
        self.routing("agent", ["inventories/**"], {"judgement": {"agent": "local"}, "lookup": {"agent": "auto"}, "mechanical-edit": {"agent": "cloud"}})
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean))
        self.assertEqual(self.decisions()[-1]["rule"], "class:judgement")
        for name in ("lookup", "mechanical-edit"):
            with self.subTest(name=name):
                self.assertIn("where: cloud", self.resolve(name, "claude-code", clean))
                self.assertIn("where: local", self.resolve(name, "claude-code", "inventories/x.yml"))
                self.assertEqual(self.decisions()[-1]["rule"], "inventories/**")

    def test_an_agent_place_outside_cloud_and_auto_keeps_its_class_local(self):
        clean = self.file("a.py", READS_ENV)
        for place in ("remote", "", None, "Cloud"):
            with self.subTest(place=place):
                self.routing("agent", [], {"judgement": {"agent": place}})
                self.assertIn("where: local", self.resolve("judgement", "claude-code", clean))
                self.assertEqual(self.decisions()[-1]["rule"], "class:judgement")


class TestSecretLine(CloudCase):
    def test_an_inventory_file_keeps_the_task_local_and_names_the_rule(self):
        found = self.resolve("judgement", "claude-code", "inventories/x.yml", extra=("--package", "t1"))
        self.assertIn("where: local", found)
        [line] = self.decisions()
        self.assertEqual((line["task"], line["where"], line["rule"], line["file"]), ("t1", "local", "inventories/**", "inventories/x.yml"))
        self.assertIn("where local: rule inventories/**", found[-1])

    def test_code_that_only_reads_a_secret_from_the_environment_goes_to_the_cloud(self):
        found = self.resolve("judgement", "claude-code", self.file("app/settings.py", READS_ENV))
        self.assertIn("where: cloud", found)
        [line] = self.decisions()
        self.assertEqual((line["where"], line["rule"]), ("cloud", "default"))

    def test_a_real_token_keeps_the_task_local_by_the_findings_name_and_never_its_value(self):
        token = real_token()
        found = self.resolve("judgement", "claude-code", self.file("app/config.py", f'HEADERS = {{"Authorization": "{token}"}}\n'))
        self.assertIn("where: local", found)
        [line] = self.decisions()
        self.assertEqual((line["where"], line["scan"]), ("local", "token-prefix"))
        self.assertNotIn("rule", line)
        self.assertNotIn(token, (self.council / "routing.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn(token, "\n".join(found))

    def test_each_default_rule_kind_matches_its_file_and_a_plain_file_matches_none(self):
        route = load(ROUTE_PY, "kvb_test_route_cloud")
        rules = json.loads(MATRIX.read_text(encoding="utf-8"))["cloud"]["secrets"]
        cases = {"core/inventories/prod/hosts.yml": "inventories/**", "group_vars/vault.yml": "**/vault*.yml", "app/.env.local": "**/.env*", "tls/site.pem": "**/*.pem",
                 "tls/site.key": "**/*.key", "home/.netrc": "**/.netrc", "db/passwords.kdbx": "**/*.kdbx", "~/.ssh/config": "~/.ssh/**"}
        for path, rule in cases.items():
            with self.subTest(path=path):
                self.assertEqual(route.secret_rule(path, rules), rule)
        for path in ("app/secrets_handler.py", "docs/inventory.md", "src/keys.py", "environment.yml"):
            with self.subTest(path=path):
                self.assertIsNone(route.secret_rule(path, rules))

    def test_a_task_without_files_stays_local_since_its_secret_line_cannot_be_checked(self):
        done = self.run_cli("resolve", "judgement", "--harness", "claude-code")
        self.assertIn("where: local", done.stdout.splitlines())
        self.assertEqual(self.decisions()[0]["rule"], "no-files")


class TestRoutingLog(CloudCase):
    def test_every_decision_writes_exactly_one_line_with_time_task_harness_class_where_rule_or_scan_and_session(self):
        clean = self.file("a.py", READS_ENV)
        secret = self.file("b.py", f'TOKEN = "{real_token()}"\n')
        self.resolve("judgement", "claude-code", clean, extra=("--log", "find callers"))
        self.resolve("lookup", "codex", clean)
        self.resolve("verify", "claude-code", secret)
        self.resolve("lookup", "claude-code", "inventories/a.yml")
        lines = self.decisions()
        self.assertEqual(len(lines), 4)
        for line in lines:
            with self.subTest(line=line):
                self.assertLessEqual(LOG_KEYS, set(line))
                self.assertEqual(("rule" in line) + ("scan" in line), 1)
        self.assertEqual([line["task"] for line in lines], ["find callers", "lookup", "verify", "lookup"])
        self.assertEqual([line["where"] for line in lines], ["cloud", "local", "local", "local"])

    def test_a_session_line_records_a_claude_session_and_refuses_another_url(self):
        done = self.run_cli("session", "t1", "--agent", "Scout", "--url", "https://claude.ai/code/session_01abc")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.run_cli("session", "t1", "--agent", "Scout", "--url", "https://evil.example/x").returncode, 2)
        [line] = self.decisions()
        self.assertEqual((line["kind"], line["agent"], line["url"], line["open"]), ("session", "Scout", "https://claude.ai/code/session_01abc", True))


class TestStartModes(CloudCase):
    def test_the_default_mode_has_the_agent_start_its_own_cloud_session(self):
        found = self.resolve("judgement", "claude-code", self.file("a.py", READS_ENV), extra=("--package", "t1"))
        self.assertIn("start: agent", found)
        command = next(line for line in found if line.startswith("cloud: "))
        self.assertIn("script -q -e -c 'claude --cloud' ", command)
        self.assertIn(str(self.council / "cloud-t1.log"), command)
        self.assertTrue(found[-1].startswith("reason: "))
        self.assertEqual(self.decisions()[0]["start"], "agent")

    def test_operator_row_mode_raises_one_row_per_swarm_round(self):
        self.routing("operator-row", ["inventories/**"])
        fake = self.base / "operator.py"
        fake.write_text(FAKE_OPERATOR, encoding="utf-8")
        route = load(ROUTE_PY, "kvb_test_route_rows")
        route.OPERATOR = fake
        clean = self.file("a.py", READS_ENV)
        outputs = []
        with mock.patch.dict(os.environ, self.env()):
            for package, round_id in (("t1", "r1"), ("t2", "r1"), ("t3", "r2")):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(route.main(["resolve", "judgement", "--harness", "claude-code", "--files", clean, "--package", package, "--round", round_id]), 0)
                outputs.append(out.getvalue().splitlines())
        rows = [json.loads(line) for line in Path(f"{fake}.calls").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row[1] for row in rows], ["cloud-round-r1", "cloud-round-r2"])
        self.assertIn("claude --cloud", rows[0][rows[0].index("--command") + 1])
        self.assertEqual(rows[0][rows[0].index("--check") + 1], "manual")
        self.assertEqual([next(line for line in found if line.startswith("start: ")) for found in outputs],
                         ["start: operator-row cloud-round-r1", "start: operator-row cloud-round-r1", "start: operator-row cloud-round-r2"])
        self.assertFalse(any(line.startswith("cloud: ") for found in outputs for line in found))
        self.assertEqual([line.get("row") for line in self.decisions()], ["cloud-round-r1", "cloud-round-r1", "cloud-round-r2"])

    def test_a_hub_rule_reaches_the_next_decision_without_a_restart(self):
        clean = self.file("app/main.py", READS_ENV)
        self.assertIn("where: cloud", self.resolve("judgement", "claude-code", clean))
        self.routing("agent", ["**/main.py"])
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean))
        self.assertEqual(self.decisions()[-1]["rule"], "**/main.py")


class TestHarnessAdapters(CloudCase):
    def matrix(self, smoke: str) -> str:
        data = json.loads(MATRIX.read_text(encoding="utf-8"))
        data["adapters"]["claude-code"]["cloud"]["smoke"] = smoke
        path = self.base / "matrix.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_a_harness_without_a_passing_smoke_test_resolves_local(self):
        clean = self.file("a.py", READS_ENV)
        for harness in ("codex", "hermes", "openclaw"):
            with self.subTest(harness=harness):
                self.assertIn("where: local", self.resolve("lookup", harness, clean))
                self.assertEqual(self.decisions()[-1]["rule"], f"smoke:{harness}")
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean, extra=("--matrix", self.matrix("failed"))))
        self.assertIn("where: cloud", self.resolve("judgement", "claude-code", clean, extra=("--matrix", self.matrix("passed"))))

    def test_every_adapter_declares_its_cloud_start_and_smoke_result(self):
        adapters = json.loads(MATRIX.read_text(encoding="utf-8"))["adapters"]
        for name, adapter in adapters.items():
            with self.subTest(harness=name):
                self.assertEqual(set(adapter["cloud"]), {"start", "smoke"})
                self.assertTrue(adapter["cloud"]["smoke"] != "passed" or "{log}" in adapter["cloud"]["start"])


class TestLeaksScan(CloudCase):
    def scan(self, *paths: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(LEAKS_PY), "scan", *paths], capture_output=True, text=True, check=False)

    def test_each_secret_kind_is_named_and_no_value_is_printed(self):
        token = real_token()
        assigned = "Zq8" + "".join("xY4wV7uT2sR9pO" for _ in range(2))
        texts = {"t.py": f'x = "{token}"\n', "k.txt": "-----BEGIN OPENSSH " + "PRIVATE KEY-----\n", "a.yml": f'api_key: "{assigned}"\n', "u.cfg": "url = https://bob:" + "hunter2x@db.example/x\n"}
        found = {Path(path).name: path for path in (self.file(name, text) for name, text in texts.items())}
        done = self.scan(*found.values())
        self.assertEqual(done.returncode, 1, done.stderr)
        names = {Path(item["file"]).name: item["name"] for item in map(json.loads, done.stdout.splitlines())}
        self.assertEqual(names, {"t.py": "token-prefix", "k.txt": "private-key", "a.yml": "assigned-secret", "u.cfg": "url-login"})
        self.assertNotIn(token, done.stdout)
        self.assertNotIn(assigned, done.stdout)

    def test_reading_a_secret_a_digest_or_a_missing_file_finds_nothing(self):
        clean = self.file("r.py", READS_ENV + 'DIGEST = "' + "ab12" * 16 + '"\nTOKEN_NAME = "github-token-for-the-release-job"\n')
        done = self.scan(clean, str(self.work / "missing.py"))
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_a_folder_is_scanned_file_by_file(self):
        self.file("deep/er/x.env.py", f'SECRET = "{real_token()}"\n')
        done = self.scan(str(self.work / "deep"))
        self.assertEqual(done.returncode, 1)
        self.assertEqual([json.loads(line)["line"] for line in done.stdout.splitlines()], [1, 1])


if __name__ == "__main__":
    unittest.main()
