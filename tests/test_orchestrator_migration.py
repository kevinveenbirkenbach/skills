"""Run orchestrator.sh install twice in a scratch HOME with stub docker, claude and systemctl."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "orchestrator.sh"
HOST_SCRIPTS = (
    "kvb-org-organize/scripts/council.py", "kvb-org-organize/scripts/nofollow.py", "kvb-org-organize/scripts/councilroot.py",
    "kvb-org-rasci/scripts/rasci.py", "kvb-org-rasci/scripts/core/setoptions.py", "kvb-org-operator/scripts/operator.py", "kvb-org-radio/scripts/radio.py",
)
FLOW_SCRIPTS = ("kvb-git-flow/scripts/flow.py", "kvb-git-flow/scripts/merging.py", "kvb-git-flow/scripts/reference-transaction.sh")
OLD = "kvb-hub"
NEW = "kvb-orchestrator"
STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

tool, args = Path(sys.argv[0]).name, sys.argv[1:]
file = Path(os.environ["STUB_STATE"])
state = json.loads(file.read_text())
state["calls"].append([tool, *args])
code = 0
if tool == "docker" and args[:2] == ["image", "inspect"]:
    code = 0 if args[2] in state["images"] else 1
elif tool == "docker" and args[:2] == ["image", "rm"]:
    code = 0 if args[2] in state["images"] else 1
    state["images"] = [image for image in state["images"] if image != args[2]]
elif tool == "docker" and args[0] == "compose" and "build" in args:
    code = 1 if state.get("fail_build") else 0
elif tool == "docker" and args[0] == "compose" and "up" in args:
    state["images"] = sorted({*state["images"], "kvb-orchestrator:local"})
elif tool == "claude" and args[:2] == ["mcp", "get"]:
    code = 0 if args[2] in state["mcp"] else 1
elif tool == "claude" and args[:2] == ["mcp", "remove"]:
    code = 0 if args[-1] in state["mcp"] else 1
    state["mcp"].pop(args[-1], None)
elif tool == "claude" and args[:2] == ["mcp", "add"]:
    split = args.index("--") if "--" in args else len(args) - 1
    state["mcp"][args[split - 1]] = args[split + 1:] if "--" in args else args[-1]
elif tool == "systemctl":
    verb, unit = args[1], args[-1]
    if verb == "is-enabled":
        print("enabled" if unit in state["enabled"] else "disabled")
        code = 0 if unit in state["enabled"] else 1
    elif verb == "disable":
        state["enabled"] = [name for name in state["enabled"] if name != unit]
    elif verb == "enable":
        state["enabled"] = sorted({*state["enabled"], *(name for name in args[2:] if not name.startswith("-"))})
    elif verb == "is-active":
        print("active" if unit in state["enabled"] else "inactive")
        code = 0 if unit in state["enabled"] else 3
file.write_text(json.dumps(state))
sys.exit(code)
'''


def snapshot(root: Path) -> dict:
    found = {}
    for path in sorted(root.rglob("*")):
        key = str(path.relative_to(root))
        if path.is_symlink():
            found[key] = ("link", os.readlink(path))
        elif path.is_dir():
            found[key] = ("dir", path.stat().st_mode & 0o777)
        else:
            found[key] = ("file", path.stat().st_mode & 0o777, hashlib.sha256(path.read_bytes()).hexdigest())
    return found


@unittest.skipUnless(shutil.which("bash") and shutil.which("python3"), "bash or python3 missing")
class TestOrchestratorMigration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        stubs = self.root / "bin"
        stubs.mkdir()
        (stubs / "stub").write_text(STUB, encoding="utf-8")
        (stubs / "stub").chmod(0o755)
        for tool in ("docker", "claude", "systemctl", "systemd-run"):
            (stubs / tool).symlink_to("stub")
        self.state = self.root / "stub.json"
        self.state.write_text(json.dumps({"calls": [], "images": [f"{OLD}:local"], "mcp": {OLD: "http://127.0.0.1:8737/mcp"}, "enabled": [f"{OLD}-runner.service"]}), encoding="utf-8")
        self.env = {**os.environ, "HOME": str(self.home), "PATH": f"{stubs}:{os.environ['PATH']}", "STUB_STATE": str(self.state), "AGENTS_COUNCIL_ROOT": str(self.root / "council"), "PKGMGR_REPO": str(self.root / "no-pkgmgr"), "KVB_MANAGED_SETTINGS": str(self.root / "no-managed-settings.json"), "PIP_NO_CACHE_DIR": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
        self.env.pop("XDG_STATE_HOME", None)
        share, local, config = self.home / ".local" / "share", self.home / ".local" / "state", self.home / ".config"
        self.write(share / OLD / "compose.yml", f"name: {OLD}\n")
        self.write(share / OLD / ".env", "KVB_HUB_PORT=8737\n")
        self.write(local / OLD / "rules.json", '{"rule": 1}\n')
        self.write(local / f"{OLD}-approvals" / "runner.json", '{"used": {}}\n')
        self.write(config / OLD / "approvers.json", '{"credentials": []}\n', 0o600)
        (config / OLD).chmod(0o700)
        units = config / "systemd" / "user"
        self.write(units / f"{OLD}-runner.service", "[Unit]\n")
        (units / "default.target.wants").mkdir()
        (units / "default.target.wants" / f"{OLD}-runner.service").symlink_to(units / f"{OLD}-runner.service")
        self.other = {"matcher": "Bash", "hooks": [{"type": "command", "command": "other-hook"}]}
        legacy = {"matcher": "Bash", "hooks": [{"type": "command", "command": f"python3 {share}/{OLD}/client/permission_hook.py --port 8737"}]}
        self.write(self.home / ".claude" / "settings.json", json.dumps({"model": "x", "hooks": {"PermissionRequest": [self.other, legacy], "Stop": [self.other]}}), 0o640)
        for script in (*HOST_SCRIPTS, *FLOW_SCRIPTS):
            self.write(self.home / ".claude" / "skills" / script, (REPO_ROOT / "skills" / script).read_text(encoding="utf-8"))

    def write(self, path: Path, text: str, mode: int = 0o644) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)

    def private_repo(self) -> Path:
        """Returns:
            A copy of the folders orchestrator.sh reads, so a test may plant
            files there while parallel workers install from the shared tree.
        """
        repo = self.root / "repo"
        for part in ("orchestrator", "scripts", "skills"):
            shutil.copytree(REPO_ROOT / part, repo / part, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        return repo

    def install(self, script: Path = SCRIPT) -> dict:
        done = subprocess.run(["bash", str(script), "install"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(self.state.read_text(encoding="utf-8"))

    def test_install_migrates_every_trace_once(self):
        first = self.install()
        share, local, config = self.home / ".local" / "share", self.home / ".local" / "state", self.home / ".config"
        units = config / "systemd" / "user"
        for gone in (share / OLD, local / OLD, local / f"{OLD}-approvals", config / OLD, units / f"{OLD}-runner.service", units / "default.target.wants" / f"{OLD}-runner.service"):
            with self.subTest(gone=gone):
                self.assertFalse(gone.exists() or gone.is_symlink())
        self.assertEqual((local / NEW / "rules.json").read_text(encoding="utf-8"), '{"rule": 1}\n')
        self.assertEqual((local / f"{NEW}-approvals" / "runner.json").read_text(encoding="utf-8"), '{"used": {}}\n')
        self.assertEqual(((config / NEW).stat().st_mode & 0o777, (config / NEW / "approvers.json").stat().st_mode & 0o777), (0o700, 0o600))
        self.assertTrue((units / f"{NEW}-runner.service").is_file())
        self.assertTrue((units / f"{NEW}-sessions.timer").is_file())
        self.assertTrue((units / f"{NEW}-resources.timer").is_file())
        self.assertIn(f"KVB_ORCHESTRATOR_STATE={local / NEW}", (share / NEW / ".env").read_text(encoding="utf-8"))
        settings = self.home / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        hooks = data["hooks"]["PermissionRequest"]
        stops = data["hooks"]["Stop"]
        self.assertEqual((data["model"], stops[0], len(stops), hooks[0], len(hooks)), ("x", self.other, 2, self.other, 2))
        self.assertIn(f"{share / NEW}/client/permission_hook.py", hooks[1]["hooks"][0]["command"])
        self.assertIn(f"{share / NEW}/client/permission_hook.py", stops[1]["hooks"][0]["command"])
        self.assertEqual(settings.stat().st_mode & 0o777, 0o640)
        self.assertIn(f"{OLD}/client", (self.home / ".claude" / f"settings.json.before-{NEW}-migration").read_text(encoding="utf-8"))
        proxy = [str(share / NEW / "client-venv" / "bin" / "python"), str(share / NEW / "client" / "mcp_proxy.py"), "http://127.0.0.1:8737/mcp"]
        self.assertEqual((first["images"], first["mcp"], first["enabled"]), ([f"{NEW}:local"], {NEW: proxy}, [f"{NEW}-avatars.timer", f"{NEW}-belts.timer", f"{NEW}-channels.timer", f"{NEW}-connections.timer", f"{NEW}-firewall.path", f"{NEW}-firewall.timer", f"{NEW}-flows.path", f"{NEW}-flows.timer", f"{NEW}-github.timer", f"{NEW}-master-apply.path", f"{NEW}-master.path", f"{NEW}-master.timer", f"{NEW}-matrix.timer", f"{NEW}-offices.path", f"{NEW}-openproject.timer", f"{NEW}-resources.timer", f"{NEW}-runner.service", f"{NEW}-sessions.timer", f"{NEW}-tokens.timer"]))
        self.assertIn(["docker", "compose", "--file", str(share / OLD / "compose.yml"), "down", "--remove-orphans"], first["calls"])

        before = snapshot(self.home)
        second = self.install()
        after = snapshot(self.home)
        self.assertEqual({key: (before.get(key), after.get(key)) for key in before.keys() | after.keys() if before.get(key) != after.get(key)}, {})
        self.assertEqual({key: second[key] for key in ("images", "mcp", "enabled")}, {key: first[key] for key in ("images", "mcp", "enabled")})
        legacy_calls = [call for call in second["calls"][len(first["calls"]) :] if any(OLD in arg for arg in call)]
        self.assertEqual(legacy_calls, [["docker", "image", "inspect", f"{OLD}:local"], ["claude", "mcp", "get", OLD]])

    def test_install_registers_the_hub_as_the_stdio_signing_proxy_and_no_http_server(self):
        calls = self.install()["calls"]
        share = self.home / ".local" / "share" / NEW
        registered = [call for call in calls if call[:2] == ["claude", "mcp"] and NEW in call]
        self.assertEqual(registered, [
            ["claude", "mcp", "remove", "--scope", "user", NEW],
            ["claude", "mcp", "add", "--scope", "user", NEW, "--", str(share / "client-venv" / "bin" / "python"), str(share / "client" / "mcp_proxy.py"), "http://127.0.0.1:8737/mcp"],
        ])
        self.assertEqual([call for call in calls if call[0] == "claude" and "--transport" in call], [])
        self.assertTrue((share / "client" / "mcp_proxy.py").is_file())

    def test_install_hands_the_hub_the_agents_root_and_the_host_only_root_apart(self):
        del self.env["AGENTS_COUNCIL_ROOT"]
        self.install()
        state = self.home / ".local" / "state"
        env = (self.home / ".local" / "share" / NEW / ".env").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual({f"KVB_ORCHESTRATOR_COUNCIL={state / 'agents-shared'}", f"KVB_ORCHESTRATOR_KEPT={state / 'agents-council'}"}, set(env))
        self.assertTrue((state / "agents-council" / "resources").is_dir())

    def test_the_hub_is_built_before_it_is_replaced_and_a_failed_build_leaves_it_down_and_fails(self):
        self.install()
        hub = str(self.home / ".local" / "share" / NEW / "compose.yml")
        first = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual([call[4:] for call in first["calls"] if call[:4] == ["docker", "compose", "--file", hub]], [["build"], ["up", "-d"]])
        self.state.write_text(json.dumps({**first, "calls": [], "fail_build": True}), encoding="utf-8")
        done = subprocess.run(["bash", str(SCRIPT), "install"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("building the Orchestrator failed; it stays down until 'bash scripts/orchestrator.sh install' succeeds", done.stderr)
        after = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual([call[4:] for call in after["calls"] if call[:4] == ["docker", "compose", "--file", hub]], [["build"], ["stop"]])
        self.assertIn(f"{NEW}-resources.timer", after["enabled"])
        installer = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.assertIn('if ! bash "${REPO_ROOT}/scripts/orchestrator.sh" install; then', installer)

    def test_check_reports_the_sessions_timer_the_install_enabled_as_active(self):
        for tool in ("curl", "journalctl"):
            (self.root / "bin" / tool).symlink_to("stub")
        timer = f"{NEW}-sessions.timer"
        self.assertIn(timer, self.install()["enabled"])
        checked = subprocess.run(["bash", str(SCRIPT), "check"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertIn(f"ok    {timer} active\n", checked.stdout, checked.stderr)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.state.write_text(json.dumps({**state, "enabled": [unit for unit in state["enabled"] if unit != timer]}), encoding="utf-8")
        stopped = subprocess.run(["bash", str(SCRIPT), "check"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertIn(f"todo  {timer} off: agent states wait for make orchestrator-install\n", stopped.stdout, stopped.stderr)
        self.assertNotIn(f"{timer} active", stopped.stdout)

    def test_the_offices_unit_waits_for_the_installed_skill_scripts_of_this_tree(self):
        self.install()
        stale = self.home / ".claude" / "skills" / HOST_SCRIPTS[2]
        stale.write_text(stale.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        done = subprocess.run(["bash", str(SCRIPT), "install"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("run 'make install' to enable", done.stderr)
        self.assertNotIn(f"{NEW}-offices.path", json.loads(self.state.read_text(encoding="utf-8"))["enabled"])

    def test_the_branch_flows_wait_for_the_installed_skill_scripts_of_this_tree(self):
        flows = {f"{NEW}-flows.timer", f"{NEW}-flows.path"}
        self.assertLessEqual(flows, set(self.install()["enabled"]))
        for script in FLOW_SCRIPTS:
            with self.subTest(script=script):
                installed = self.home / ".claude" / "skills" / script
                kept = installed.read_text(encoding="utf-8")
                installed.write_text(kept + "\n", encoding="utf-8")
                done = subprocess.run(["bash", str(SCRIPT), "install"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(f"run 'make install' to enable {NEW}-flows.timer", done.stderr)
                enabled = set(json.loads(self.state.read_text(encoding="utf-8"))["enabled"])
                self.assertEqual((flows & enabled, f"{NEW}-offices.path" in enabled), (set(), True))
                installed.write_text(kept, encoding="utf-8")
                self.assertLessEqual(flows, set(self.install()["enabled"]))

    def test_the_runner_unit_waits_for_the_installed_skill_scripts_of_this_tree(self):
        self.assertIn(f"{NEW}-runner.service", self.install()["enabled"])
        runner = f"{NEW}-runner.service"
        for script in HOST_SCRIPTS:
            with self.subTest(script=script):
                installed = self.home / ".claude" / "skills" / script
                kept = installed.read_text(encoding="utf-8")
                installed.write_text(kept + "\n", encoding="utf-8")
                state = json.loads(self.state.read_text(encoding="utf-8"))
                self.state.write_text(json.dumps({**state, "calls": [], "enabled": sorted({*state["enabled"], runner})}), encoding="utf-8")
                done = subprocess.run(["bash", str(SCRIPT), "install"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(f"run 'make install' to enable {runner}", done.stderr)
                after = json.loads(self.state.read_text(encoding="utf-8"))
                self.assertNotIn(runner, after["enabled"])
                self.assertNotIn(["systemctl", "--user", "restart", runner], after["calls"])
                refused = subprocess.run(["bash", str(SCRIPT), "runner"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                self.assertNotIn(runner, json.loads(self.state.read_text(encoding="utf-8"))["enabled"])
                installed.write_text(kept, encoding="utf-8")

    def test_install_rewrites_the_runner_unit_always_and_restarts_only_an_enabled_runner(self):
        units = self.home / ".config" / "systemd" / "user"
        (units / "default.target.wants" / f"{OLD}-runner.service").unlink()
        (units / f"{OLD}-runner.service").unlink()
        shipped = (REPO_ROOT / "orchestrator" / "systemd" / f"{NEW}-runner.service").read_text(encoding="utf-8")
        restart = ["systemctl", "--user", "restart", f"{NEW}-runner.service"]
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                self.write(units / f"{NEW}-runner.service", "[Unit]\nstale\n")
                state = json.loads(self.state.read_text(encoding="utf-8"))
                self.state.write_text(json.dumps({**state, "calls": [], "enabled": [f"{NEW}-runner.service"] if enabled else []}), encoding="utf-8")
                calls = self.install()["calls"]
                self.assertEqual((units / f"{NEW}-runner.service").read_text(encoding="utf-8"), shipped)
                self.assertEqual(restart in calls, enabled)

    def test_stop_arms_a_start_of_an_enabled_runner_before_it_stops_the_runner(self):
        runner = f"{NEW}-runner.service"
        armed = ["systemd-run", "--user", "--on-active=10", "--collect", "--quiet", "systemctl", "--user", "start", runner]
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                state = json.loads(self.state.read_text(encoding="utf-8"))
                self.state.write_text(json.dumps({**state, "calls": [], "enabled": [runner] if enabled else []}), encoding="utf-8")
                done = subprocess.run(["bash", str(SCRIPT), "stop"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                calls = json.loads(self.state.read_text(encoding="utf-8"))["calls"]
                stop = next(index for index, call in enumerate(calls) if call[:3] == ["systemctl", "--user", "stop"] and runner in call)
                self.assertEqual(armed in calls, enabled, calls)
                if enabled:
                    self.assertLess(calls.index(armed), stop, calls)

    def test_a_hub_row_the_runner_runs_makes_idle_stop_install_and_runner_refuse_before_any_call(self):
        marker = self.home / ".local" / "state" / NEW / "runner-job.json"
        job = {"job": "0123456789abcdef", "task": "operator/push", "started": 0}
        self.write(marker, json.dumps({**job, "pid": os.getpid()}), 0o600)
        before = snapshot(self.home)
        for command in ("idle", "stop", "install", "runner"):
            with self.subTest(command=command):
                done = subprocess.run(["bash", str(SCRIPT), command], env=self.env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("a hub row runs (operator/push, job 0123456789abcdef): the install would stop the runner and kill it; run the install in a terminal once no row runs", done.stderr)
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["calls"], [])
        self.assertEqual(snapshot(self.home), before)
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.write(marker, json.dumps({**job, "pid": gone.pid}), 0o600)
        passed = subprocess.run(["bash", str(SCRIPT), "idle"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual((passed.returncode, passed.stderr), (0, ""))
        marker.unlink()
        passed = subprocess.run(["bash", str(SCRIPT), "idle"], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual((passed.returncode, passed.stderr), (0, ""))

    def test_every_shipped_service_pins_the_path(self):
        units = sorted((REPO_ROOT / "orchestrator" / "systemd").glob("*.service"))
        self.assertIn(f"{NEW}-runner.service", [unit.name for unit in units])
        for unit in units:
            with self.subTest(unit=unit.name):
                self.assertTrue({"Environment=PATH=/usr/bin:/bin", "Environment=PATH=/usr/local/bin:/usr/bin:/bin"} & set(unit.read_text(encoding="utf-8").splitlines()))

    def test_install_ships_no_bytecode_from_the_tree(self):
        repo = self.private_repo()
        client = repo / "orchestrator" / "client"
        (client / "__pycache__").mkdir()
        for planted in (client / "__pycache__" / "planted.cpython-0.pyc", client / "planted.pyc", client / "planted.pyo"):
            planted.write_bytes(b"planted")
        self.install(repo / "scripts" / "orchestrator.sh")
        hub = self.home / ".local" / "share" / NEW
        self.assertEqual(sorted(path for path in hub.rglob("*") if path.name == "__pycache__" or path.suffix in (".pyc", ".pyo")), [])
        self.assertTrue((hub / "client" / "permission_hook.py").is_file())

    def test_install_carries_legacy_py_as_a_file_and_every_other_link_as_a_link(self):
        secret = self.root / "outside-secret.txt"
        secret.write_text("outside secret\n", encoding="utf-8")
        repo = self.private_repo()
        (repo / "orchestrator" / "client" / "planted_link_probe.py").symlink_to(secret)
        self.install(repo / "scripts" / "orchestrator.sh")
        hub = self.home / ".local" / "share" / NEW / "client"
        self.assertTrue((hub / "planted_link_probe.py").is_symlink())
        self.assertEqual(os.readlink(hub / "planted_link_probe.py"), str(secret))
        self.assertFalse((hub / "legacy.py").is_symlink())
        self.assertEqual((hub / "legacy.py").read_bytes(), (REPO_ROOT / "skills" / "kvb-skill-cleanup" / "scripts" / "legacy.py").read_bytes())
        self.assertTrue((repo / "orchestrator" / "client" / "legacy.py").is_symlink())

    def test_old_names_live_only_in_the_migration(self):
        done = subprocess.run(["git", "grep", "-niE", "kvb[-_]hub", "--", ".", ":!docs/requirements", f":!{Path(__file__).relative_to(REPO_ROOT)}"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        hits = sorted(line.split(":", 2)[0] + ":" + line.split(":", 2)[2].strip() for line in done.stdout.splitlines())
        self.assertEqual(hits, ['orchestrator/templates/page-state.js:let userViews = validViews(stored(STORE.views, stored("kvb-hub.views", [])));', 'scripts/orchestrator.sh:LEGACY="kvb-hub"'])


if __name__ == "__main__":
    unittest.main()
