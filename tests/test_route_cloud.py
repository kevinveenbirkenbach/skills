from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"
ROUND_PY = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "cloud_round.py"
LEAKS_PY = REPO_ROOT / "skills" / "kvb-check-leaks" / "scripts" / "leaks.py"
LOG_PY = REPO_ROOT / "skills" / "kvb-org-perform" / "scripts" / "log.py"
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
FAKE_OPERATOR = "import sys\nsys.path.pop(0)\nimport json\nopen(sys.argv[0] + '.calls', 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
READS_ENV = 'import os\n\n\ndef token() -> str:\n    return os.environ["TOKEN"]\n'
LOG_KEYS = {"kind", "time", "task", "harness", "class", "where", "session"}
FORK, REPO = "https://github.com/me/demo.git", "me/demo"
BRANCH = ("--branch", "feature/t1", "--ci-jobs", "2")
ROW = "operator-row"
CONFIRMED = {"ruleset": True, "app": True, "card146": True}
SECRETS = json.loads(MATRIX.read_text(encoding="utf-8"))["cloud"]["secrets"]
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull}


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
        self.operator = self.base / "operator.py"
        self.operator.write_text(FAKE_OPERATOR, encoding="utf-8")
        self.route = load(ROUTE_PY, "kvb_test_route_cloud")
        self.route.OPERATOR = self.operator
        self.route.CLOUD_ROUND.changeable = lambda script: False
        asking = mock.patch.object(self.route.PLACE.VISIBILITY, "asked", return_value=None)
        self.asked = asking.start()
        self.addCleanup(asking.stop)
        self.limits(five=10, week=10, running=0)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", FORK)
        self.routing(ROW, SECRETS)

    def limits(self, five: float, week: float, running: int) -> None:
        now = time.time()
        rates = {"five_hour": {"used_percentage": five, "resets_at": now + 3600}, "seven_day": {"used_percentage": week, "resets_at": now + 3 * 86400}}
        (self.council / "rate-limits.json").write_text(json.dumps(rates), encoding="utf-8")
        (self.council / "ci-runners.json").write_text(json.dumps({"running": running}), encoding="utf-8")

    def env(self) -> dict:
        return {"AGENTS_COUNCIL_ROOT": str(self.council), "SUBAGENT_MODEL_LOG": str(self.log), "HOME": str(self.base), "CLAUDE_CODE_SESSION_ID": "s1"}

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.work, env={**os.environ, **GIT_ENV, "HOME": str(self.base)}, capture_output=True, text=True, check=True).stdout

    def file(self, name: str, text: str) -> str:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def ready(self, name: str, text: str) -> str:
        path = self.file(name, text)
        self.git("add", "--", path)
        self.git("commit", "-q", "-m", name)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        return path

    def main(self, *args: str) -> tuple[int, list[str]]:
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.env()), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = self.route.main(list(args))
        return code, out.getvalue().splitlines()

    def resolve(self, task_class: str, harness: str, *files: str, extra: tuple[str, ...] = ()) -> list[str]:
        code, lines = self.main("resolve", task_class, "--harness", harness, "--files", *files, *extra)
        self.assertEqual(code, 0)
        return lines

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(ROUTE_PY), *args], capture_output=True, text=True, env=self.env(), cwd=self.work, check=False)

    def decisions(self) -> list[dict]:
        path = self.council / "routing.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def routing(self, start: str, secrets: list[str], classes: dict | None = None) -> None:
        general = {"general": {"classes": classes}} if classes else {}
        (self.council / "routing.json").write_text(json.dumps({"cloud": {"start": start, "repos": [REPO], "confirmed": {REPO: CONFIRMED}, "secrets": secrets}, **general}), encoding="utf-8")

    def rows(self) -> list[list[str]]:
        calls = Path(f"{self.operator}.calls")
        return [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()] if calls.exists() else []


class TestCaller(unittest.TestCase):
    def test_a_tier_set_to_a_whole_model_name_is_compared_by_its_family_and_an_unknown_one_is_said(self):
        cloud = load(ROUTE_PY.with_name("cloud.py"), "kvb_test_cloud")
        adapter = {"strength": ["haiku", "sonnet", "opus", "fable"], "tiers": {"balanced": "claude-opus-5-6", "deep": "vim"}}
        self.assertEqual(cloud.model_of(adapter, "balanced", "fable", "inherit")[0], "claude-opus-5-6")
        self.assertEqual(cloud.model_of(adapter, "balanced", "sonnet", "inherit")[0], "inherit")
        with self.assertRaisesRegex(LookupError, "'vim' is no Claude model"):
            cloud.model_of(adapter, "deep", "fable", "inherit")

    def test_the_cheapest_family_is_taken_without_a_caller_also_by_its_whole_name(self):
        cloud = load(ROUTE_PY.with_name("cloud.py"), "kvb_test_cloud")
        adapter = {"strength": ["haiku", "sonnet", "opus", "fable"], "tiers": {"fast": "claude-haiku-4-5", "balanced": "claude-opus-5-6"}}
        self.assertEqual([cloud.model_of(adapter, tier, None, "inherit")[0] for tier in adapter["tiers"]], ["claude-haiku-4-5", "inherit"])


class TestAgentPlace(CloudCase):
    def test_small_work_and_the_parts_of_a_review_stay_local_by_their_agent_place_and_the_longer_classes_go_to_the_cloud(self):
        clean = self.ready("a.py", READS_ENV)
        for name, cell in json.loads(MATRIX.read_text(encoding="utf-8"))["classes"].items():
            with self.subTest(name=name):
                found = self.resolve(name, "claude-code", clean, extra=BRANCH)
                local = name in ("lookup", "mechanical-edit") or "part" in cell
                self.assertIn("where: local" if local else "where: cloud", found)
                self.assertEqual(self.decisions()[-1]["rule"], f"class:{name}" if local else "default")

    def test_an_agent_place_set_in_the_hub_moves_its_class_at_the_next_resolve_and_auto_checks_as_cloud_does(self):
        clean = self.ready("a.py", READS_ENV)
        self.routing(ROW, ["inventories/**"], {"judgement": {"agent": "local"}, "lookup": {"agent": "auto"}, "mechanical-edit": {"agent": "cloud"}})
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean, extra=BRANCH))
        self.assertEqual(self.decisions()[-1]["rule"], "class:judgement")
        for name in ("lookup", "mechanical-edit"):
            with self.subTest(name=name):
                self.assertIn("where: cloud", self.resolve(name, "claude-code", clean, extra=BRANCH))
                self.assertIn("where: local", self.resolve(name, "claude-code", "inventories/x.yml", extra=BRANCH))
                self.assertEqual(self.decisions()[-1]["rule"], "inventories/**")

    def test_an_agent_place_outside_cloud_and_auto_keeps_its_class_local(self):
        clean = self.ready("a.py", READS_ENV)
        for place in ("remote", "", None, "Cloud"):
            with self.subTest(place=place):
                self.routing(ROW, [], {"judgement": {"agent": place}})
                self.assertIn("where: local", self.resolve("judgement", "claude-code", clean, extra=BRANCH))
                self.assertEqual(self.decisions()[-1]["rule"], "class:judgement")


class TestSecretLine(CloudCase):
    def test_an_inventory_file_keeps_the_task_local_and_names_the_rule(self):
        found = self.resolve("judgement", "claude-code", "inventories/x.yml", extra=("--package", "t1", *BRANCH))
        self.assertIn("where: local", found)
        [line] = self.decisions()
        self.assertEqual((line["task"], line["where"], line["rule"], line["file"]), ("t1", "local", "inventories/**", "inventories/x.yml"))
        self.assertIn("where local: rule inventories/**", found[-1])

    def test_code_that_only_reads_a_secret_from_the_environment_goes_to_the_cloud(self):
        found = self.resolve("judgement", "claude-code", self.ready("app/settings.py", READS_ENV), extra=BRANCH)
        self.assertIn("where: cloud", found)
        [line] = self.decisions()
        self.assertEqual((line["where"], line["rule"]), ("cloud", "default"))

    def test_a_real_token_keeps_the_task_local_by_the_findings_name_and_never_its_value(self):
        token = real_token()
        found = self.resolve("judgement", "claude-code", self.file("app/config.py", f'HEADERS = {{"Authorization": "{token}"}}\n'), extra=BRANCH)
        self.assertIn("where: local", found)
        [line] = self.decisions()
        self.assertEqual((line["where"], line["scan"]), ("local", "token-prefix"))
        self.assertNotIn("rule", line)
        self.assertNotIn(token, (self.council / "routing.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn(token, "\n".join(found))

    def test_each_default_rule_kind_matches_its_file_and_a_plain_file_matches_none(self):
        cases = {"core/inventories/prod/hosts.yml": "inventories/**", "group_vars/vault.yml": "**/vault*.yml", "app/.env.local": "**/.env*", "tls/site.pem": "**/*.pem",
                 "tls/site.key": "**/*.key", "home/.netrc": "**/.netrc", "db/passwords.kdbx": "**/*.kdbx", "~/.ssh/config": "~/.ssh/**"}
        for path, rule in cases.items():
            with self.subTest(path=path):
                self.assertEqual(self.route.secret_rule(path, SECRETS), rule)
        for path in ("app/secrets_handler.py", "docs/inventory.md", "src/keys.py", "environment.yml"):
            with self.subTest(path=path):
                self.assertIsNone(self.route.secret_rule(path, SECRETS))

    def test_a_task_without_files_stays_local_since_its_secret_line_cannot_be_checked(self):
        code, found = self.main("resolve", "judgement", "--harness", "claude-code", *BRANCH)
        self.assertEqual((code, "where: local" in found), (0, True))
        self.assertEqual(self.decisions()[0]["rule"], "no-files")


class TestPlace(CloudCase):
    def place(self, harness: str, files: list[str], branch: str | None, *setting: str | list[str]) -> dict:
        start, repos = setting
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        cloud = {"start": start, "repos": repos, "confirmed": {REPO: CONFIRMED}, "secrets": SECRETS, "hub": self.council}
        return self.route.place(matrix, ("judgement", "cloud"), harness, self.route.Ask(files=files, branch=branch, jobs=2), cloud)

    def test_a_clean_pushed_file_of_an_opted_in_repository_with_a_cloud_branch_on_a_smoked_harness_goes_to_the_cloud(self):
        clean = self.ready("a.py", READS_ENV)
        self.assertEqual(self.place("claude-code", [clean], "feature/t1", ROW, [REPO]), {"where": "cloud", "rule": "default"})

    def test_each_missing_condition_keeps_the_task_local_and_names_the_check_that_failed(self):
        clean = self.ready("a.py", READS_ENV)
        loose = self.file("b.py", READS_ENV)
        outside = self.base / "outside.py"
        outside.write_text(READS_ENV, encoding="utf-8")
        cases = {
            "untracked file": (("claude-code", [clean, loose], "feature/t1", ROW, [REPO]), {"rule": "untracked", "file": loose}),
            "file outside the repository": (("claude-code", [clean, str(outside)], "feature/t1", ROW, [REPO]), {"rule": "untracked", "file": str(outside)}),
            "repository not opted in": (("claude-code", [clean], "feature/t1", ROW, ["me/other"]), {"rule": "opt-in:me/demo"}),
            "no result branch": (("claude-code", [clean], None, ROW, [REPO]), {"rule": "branch"}),
            "branch of the old way": (("claude-code", [clean], "cloud/t1", ROW, [REPO]), {"rule": "branch"}),
            "harness without cloud entry": (("codex", [clean], "feature/t1", ROW, [REPO]), {"rule": "smoke:codex"}),
            "hub start without routine": (("claude-code", [clean], "feature/t1", "hub", [REPO]), {"rule": "start:hub"}),
        }
        for label, (args, expected) in cases.items():
            with self.subTest(label):
                self.assertEqual(self.place(*args), {"where": "local", **expected})
        Path(clean).write_text(READS_ENV + "X = 1\n", encoding="utf-8")
        self.assertEqual(self.place("claude-code", [clean], "feature/t1", ROW, [REPO]), {"where": "local", "rule": "dirty", "file": clean})

    def test_a_head_that_no_github_remote_tracking_ref_holds_stays_local_as_unpushed(self):
        clean = self.ready("a.py", READS_ENV)
        self.git("commit", "-q", "--allow-empty", "-m", "local only")
        self.assertEqual(self.place("claude-code", [clean], "feature/t1", ROW, [REPO]), {"where": "local", "rule": "unpushed"})
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("remote", "set-url", "origin", str(self.base / "clone"))
        self.assertEqual(self.place("claude-code", [clean], "feature/t1", ROW, [REPO]), {"where": "local", "rule": "unpushed"})


class TestStartModes(CloudCase):
    def round_file(self, name: str, text: str) -> tuple[Path, str]:
        file = self.council / "rows" / f"cloud-{name}" / "round.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file, hashlib.sha256(text.encode()).hexdigest()

    def test_the_default_start_raises_one_operator_row_per_swarm_round_running_the_round_script_on_its_pinned_file(self):
        (self.council / "routing.json").write_text(json.dumps({"cloud": {"repos": [REPO], "confirmed": {REPO: CONFIRMED}}}), encoding="utf-8")
        file, digest = self.round_file("r1", "{}")
        self.round_file("r2", "[]")
        clean = self.ready("a.py", READS_ENV)
        outputs = [self.resolve("judgement", "claude-code", clean, extra=("--package", package, "--round", round_id, *BRANCH)) for package, round_id in (("t1", "r1"), ("t2", "r1"), ("t3", "r2"))]
        rows = self.rows()
        self.assertEqual([row[1] for row in rows], ["cloud-round-r1", "cloud-round-r2"])
        self.assertEqual(rows[0][rows[0].index("--command") + 1], shlex.join(["python3", str(ROUND_PY), str(file), "--claude", "claude"]))
        self.assertEqual((rows[0][rows[0].index("--pin") + 1], rows[0][rows[0].index("--check") + 1]), (f"{file}={digest}", "manual"))
        self.assertEqual([next(line for line in found if line.startswith("start: ")) for found in outputs],
                         ["start: operator-row cloud-round-r1", "start: operator-row cloud-round-r1", "start: operator-row cloud-round-r2"])
        self.assertFalse(any(line.startswith("cloud: ") for found in outputs for line in found))
        self.assertEqual([line.get("row") for line in self.decisions()], ["cloud-round-r1", "cloud-round-r1", "cloud-round-r2"])

    def test_a_round_whose_file_is_missing_raises_no_row_and_names_the_file_and_one_that_changed_is_pinned_anew(self):
        clean = self.ready("a.py", READS_ENV)
        extra = ("--package", "t1", "--round", "r1", *BRANCH)
        missing = self.council / "rows" / "cloud-r1" / "round.json"
        self.assertIn(f"start: operator-row once {missing} holds the round", self.resolve("judgement", "claude-code", clean, extra=extra))
        self.assertEqual((self.rows(), self.decisions()[-1]["start"], "row" in self.decisions()[-1]), ([], ROW, False))
        pins = []
        for text in ("{}", '{"lanes": []}'):
            file, digest = self.round_file("r1", text)
            self.assertIn("start: operator-row cloud-round-r1", self.resolve("judgement", "claude-code", clean, extra=extra))
            pins.append(f"{file}={digest}")
        self.assertEqual([row[row.index("--pin") + 1] for row in self.rows()], pins)

    def test_a_round_script_the_agent_can_change_raises_no_row_and_the_lane_keeps_its_model_and_place(self):
        clean = self.ready("a.py", READS_ENV)
        self.round_file("r1", "{}")
        rounds = load(ROUTE_PY.with_name("rounds.py"), "kvb_test_rounds")
        self.route.CLOUD_ROUND = rounds
        rounds.STARTER = Path(self.file("cloud_round.py", "print()\n"))
        found = self.resolve("judgement", "claude-code", clean, extra=("--package", "t1", "--round", "r1", *BRANCH))
        self.assertIn(f"start: operator-row once the operator installed {self.base.name} where this agent cannot write", found)
        self.assertEqual((found[0], "where: cloud" in found, self.rows()), ("model: opus", True, []))
        with mock.patch.object(os, "access", side_effect=lambda path, mode: not mode & os.W_OK):
            self.assertIn("start: operator-row cloud-round-r1", self.resolve("judgement", "claude-code", clean, extra=("--package", "t1", "--round", "r1", *BRANCH)))
        with mock.patch.object(rounds, "changeable", side_effect=lambda script: script == rounds.LEAKS):
            self.assertIn("start: operator-row once the operator installed kvb-check-leaks where this agent cannot write",
                          self.resolve("judgement", "claude-code", clean, extra=("--package", "t1", "--round", "r1", *BRANCH)))
        for name in ("STARTER", "LEAKS", "PINS"):
            with self.subTest(missing=name), mock.patch.object(rounds, name, self.base / "kvb-gone" / "scripts" / "gone.py"):
                self.assertIn("start: operator-row once kvb-gone is installed", self.resolve("judgement", "claude-code", clean, extra=("--package", "t1", "--round", "r1", *BRANCH)))

    def test_no_start_names_the_agent_and_a_start_saved_as_agent_reads_as_operator_row(self):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        self.assertEqual(matrix["cloud"]["start"], ROW)
        self.assertNotIn('"agent"', json.dumps({key: value for key, value in matrix.items() if key != "classes"}))
        self.assertEqual(self.route.cloud_setting(matrix, {"cloud": {"start": "agent"}})["start"], ROW)
        self.routing("agent", SECRETS)
        self.round_file("t1", "{}")
        found = self.resolve("judgement", "claude-code", self.ready("a.py", READS_ENV), extra=("--package", "t1", *BRANCH))
        self.assertIn("start: operator-row cloud-round-t1", found)
        self.assertNotIn("start: agent", found)
        self.assertEqual(self.decisions()[-1]["start"], ROW)

    def test_a_hub_rule_reaches_the_next_decision_without_a_restart(self):
        clean = self.ready("app/main.py", READS_ENV)
        self.assertIn("where: cloud", self.resolve("judgement", "claude-code", clean, extra=BRANCH))
        self.routing(ROW, ["**/main.py"])
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean, extra=BRANCH))
        self.assertEqual(self.decisions()[-1]["rule"], "**/main.py")


class TestHarnessAdapters(CloudCase):
    def matrix(self, smoke: str) -> str:
        data = json.loads(MATRIX.read_text(encoding="utf-8"))
        data["adapters"]["claude-code"]["cloud"]["smoke"] = smoke
        path = self.base / "matrix.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_a_harness_without_a_passing_smoke_test_resolves_local(self):
        clean = self.ready("a.py", READS_ENV)
        for harness in ("codex", "hermes", "openclaw"):
            with self.subTest(harness=harness):
                self.assertIn("where: local", self.resolve("judgement", harness, clean, extra=BRANCH))
                self.assertEqual(self.decisions()[-1]["rule"], f"smoke:{harness}")
        self.assertIn("where: local", self.resolve("judgement", "claude-code", clean, extra=("--matrix", self.matrix("failed"), *BRANCH)))
        self.assertIn("where: cloud", self.resolve("judgement", "claude-code", clean, extra=("--matrix", self.matrix("passed"), *BRANCH)))

    def test_only_claude_code_has_a_cloud_entry_with_smoke_starts_session_and_a_branch_result(self):
        adapters = json.loads(MATRIX.read_text(encoding="utf-8"))["adapters"]
        self.assertEqual([name for name, adapter in adapters.items() if adapter["cloud"] is not None], ["claude-code"])
        cloud = adapters["claude-code"]["cloud"]
        self.assertEqual((set(cloud), set(cloud["starts"]), cloud["smoke"], cloud["result"]), ({"smoke", "starts", "session", "result"}, {"operator-cli", "hub"}, "passed", "branch"))
        self.assertLessEqual({"{starter}", "{round}"}, set(cloud["starts"]["operator-cli"]))
        self.assertIsNone(cloud["starts"]["hub"])


class TestRoutingLog(CloudCase):
    def test_every_decision_writes_exactly_one_line_with_time_task_harness_class_where_rule_or_scan_and_session(self):
        clean = self.ready("a.py", READS_ENV)
        secret = self.file("b.py", f'TOKEN = "{real_token()}"\n')
        self.resolve("judgement", "claude-code", clean, extra=("--log", "find callers", *BRANCH))
        self.resolve("lookup", "codex", clean)
        self.resolve("verify", "claude-code", secret, extra=BRANCH)
        self.resolve("lookup", "claude-code", "inventories/a.yml")
        lines = self.decisions()
        self.assertEqual(len(lines), 4)
        for line in lines:
            with self.subTest(line=line):
                self.assertLessEqual(LOG_KEYS, set(line))
                self.assertEqual(("rule" in line) + ("scan" in line), 1)
        self.assertEqual([line["task"] for line in lines], ["find callers", "lookup", "verify", "lookup"])
        self.assertEqual([line["where"] for line in lines], ["cloud", "local", "local", "local"])

    def test_a_session_line_needs_a_url_the_harness_adapters_session_pattern_matches(self):
        url = "https://claude.ai/code/session_01abc"
        done = self.run_cli("session", "t1", "--harness", "claude-code", "--agent", "Scout", "--url", url)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.run_cli("session", "t1", "--harness", "claude-code", "--agent", "Scout", "--url", "https://evil.example/x").returncode, 2)
        self.assertEqual(self.run_cli("session", "t1", "--harness", "codex", "--agent", "Scout", "--url", url).returncode, 2)
        [line] = self.decisions()
        self.assertEqual((line["kind"], line["agent"], line["url"], line["open"]), ("session", "Scout", url, True))


class TestSpawnLog(CloudCase):
    def test_a_read_only_spawn_log_prints_the_pending_line_the_persist_hook_appends(self):
        blocker = self.base / "blocker"
        blocker.write_text("", encoding="utf-8")
        self.log = blocker / "subagent-model.jsonl"
        command = [str(ROUTE_PY), "resolve", "lookup", "--harness", "codex", "--log", "find callers"]
        done = self.run_cli(*command[1:])
        self.assertEqual(done.returncode, 0, done.stderr)
        pending = [line for line in done.stdout.splitlines() if line.startswith("pending: ")]
        self.assertEqual((len(pending), "not logged" in done.stderr), (1, False))
        kept = self.base / "kept.jsonl"
        for shown, stored in ((f"{ROUTE_PY} classes", False), (shlex.join(command), True)):
            payload = {"session_id": "s1", "tool_input": {"command": shown}, "tool_response": {"stdout": done.stdout}}
            subprocess.run([sys.executable, str(LOG_PY), "persist"], input=json.dumps(payload), env={**self.env(), "SUBAGENT_MODEL_LOG": str(kept)}, capture_output=True, text=True, check=True)
            self.assertEqual(kept.exists(), stored)
        self.assertEqual(json.loads(kept.read_text(encoding="utf-8")), json.loads(pending[0][len("pending: "):]))

    def test_a_local_claude_code_spawn_is_left_to_the_agent_hook_and_a_cloud_one_is_logged(self):
        clean = self.ready("a.py", READS_ENV)
        local = self.resolve("lookup", "claude-code", clean, extra=("--log", "find callers"))
        self.assertEqual((self.log.exists(), [line for line in local if line.startswith("pending: ")]), (False, []))
        self.resolve("judgement", "claude-code", clean, extra=("--log", "fix it", *BRANCH))
        [line] = [json.loads(text) for text in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual((line["description"], line["harness"], line["where"]), ("fix it", "claude-code", "cloud"))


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

    def test_reading_a_secret_or_a_digest_finds_nothing_and_a_missing_path_never_reads_like_a_clean_one(self):
        clean = self.file("r.py", READS_ENV + 'DIGEST = "' + "ab12" * 16 + '"\nTOKEN_NAME = "github-token-for-the-release-job"\n')
        missing = str(self.work / "missing.py")
        for paths, code, said in (((clean,), 0, ""), ((missing,), 2, missing), ((clean, missing), 2, missing)):
            with self.subTest(paths=paths):
                done = self.scan(*paths)
                self.assertEqual((done.returncode, done.stdout), (code, ""))
                self.assertIn(said, done.stderr)

    def test_a_folder_is_scanned_file_by_file(self):
        self.file("deep/er/x.env.py", f'SECRET = "{real_token()}"\n')
        done = self.scan(str(self.work / "deep"))
        self.assertEqual(done.returncode, 1)
        self.assertEqual([json.loads(line)["line"] for line in done.stdout.splitlines()], [1, 1])


if __name__ == "__main__":
    unittest.main()
