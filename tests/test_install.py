"""Pin scripts/install.sh: the installed skill directories keep their inode, so a bind mount of them stays current."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from _install_support import code_graph, living_rows
from hub_support import runner
from stubs import stub

drain = runner.drain
REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL = REPO_ROOT / "scripts" / "install.sh"
ORGANIZE = REPO_ROOT / "skills" / "kvb-org-organize"
UNIT = REPO_ROOT / "skills" / "kvb-agent-optimize" / "systemd" / "kvb-code-graph.service"
NPX = "install/npx.sh"
BYTECODE = ("__pycache__/radio.cpython-312.pyc", "json.pyc", "legacy.pyo")
LIVE_MEMORY = {
    "warn": {"available": 15, "swap_free": 40, "psi_full": 5, "container_swap_gb": 4},
    "stop": {"available": 8, "swap_free": 10, "psi_full": 10, "container_swap_gb": 16},
}
SHIPPED = ORGANIZE / "config.default.json"
DEFAULT = json.loads(SHIPPED.read_text(encoding="utf-8"))
ROW_MEMORY = DEFAULT["memory_limits"]
HOME_TOOLS = ("bash", "cp", "dirname", "find", "install", "ln", "mkdir", "mktemp", "python3", "rm")
COUNCIL_PARTS = (
    "scripts/orchestrator.sh", "scripts/tokeneconomizer.sh", "plugins-lock.json",
    "skills/kvb-org-organize/scripts/councilroot.py", "skills/kvb-org-organize/scripts/nofollow.py",
    "skills/kvb-org-organize/scripts/parts/councilmove.py", "skills/kvb-org-organize/scripts/parts/councilcheck.py",
    "skills/kvb-org-organize/scripts/schedules.py", "skills/kvb-org-organize/scripts/parts/unitfiles.py",
    "skills/kvb-org-organize/scripts/parts/taskfiles.py", "skills/kvb-code-review/scripts/review_store.py",
    "skills/kvb-code-review/scripts/review_table.py", "skills/kvb-code-review/scripts/review_tiers.py",
    *(str(path.relative_to(REPO_ROOT)) for folder in ("kvb-org-route", "kvb-org-perform") for path in sorted((REPO_ROOT / "skills" / folder).rglob("*")) if path.suffix in (".py", ".json")),
)
LEGACY_CACHE = "Repositories/github.com/o/r/.git/kvb-review-cache.json"
RUNNING_JOB = "0123456789abcdef"
WAITING_JOBS = ("b" * 16, "c" * 16)
HUB = "kvb-orchestrator"
RUNNER = f"{HUB}-runner.service"
AGENT_ROOTS = {"sandbox": {"filesystem": {"allowWrite": ["~/.local/state/agents-shared", "~/.local/state/agents-release/**"]}}}
HOME_STUBS = (
    ("medusa", "exit/0.sh"), ("systemctl", "install/systemctl.sh"), ("curl", "install/curl.sh"),
    ("codebase-memory-mcp", "install/codebase-memory-mcp.sh"),
)
HOME_UNITS = (
    "kvb-dream/systemd/kvb-dream-notify.service",
    "kvb-dream/systemd/kvb-dream-notify.timer",
    "kvb-dream/systemd/kvb-memory-history.service",
    "kvb-dream/systemd/kvb-memory-history.timer",
    "kvb-dream/systemd/kvb-memory-copy.service",
    "kvb-dream/systemd/kvb-memory-copy.timer",
    "kvb-org-queue-cleanup/systemd/kvb-org-queue-cleanup.service",
    "kvb-org-queue-cleanup/systemd/kvb-org-queue-cleanup.timer",
    "kvb-org-queue-cleanup/systemd/kvb-org-queue-cleanup.path",
    "kvb-org-organize/systemd/kvb-schedules.service",
    "kvb-org-organize/systemd/kvb-schedules.timer",
    "kvb-org-organize/systemd/kvb-schedules.path",
    "kvb-ci-tend/systemd/kvb-orchestrator-tend.service",
    "kvb-ci-tend/systemd/kvb-orchestrator-tend.timer",
    "kvb-ci-tend/systemd/kvb-orchestrator-merge.service",
    "kvb-ci-tend/systemd/kvb-orchestrator-merge.timer",
    "kvb-check-security/systemd/kvb-trivy-database.service",
    "kvb-check-security/systemd/kvb-trivy-database.timer",
)


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def home_tree(root: Path, binary: bool, config: bool = True, fail_now: bool = False, schedules: dict | None = None, runner_job: dict | None = None,
              planted: dict[str, str] | None = None, drained: bool = False, rows: dict[str, dict | None] | None = None) -> tuple[list[str], dict[str, str]]:
    """Args:
        drained: the installed runner knows the drain of requirement 304 (its client/drain.py exists) and the repo carries orchestrator/.
        rows: job id -> stamp of a hub row whose runner lives; None leaves it without a stamp, a running row.

    Returns:
        The command running the copied scripts/install.sh for the home target, and its environment.
    """
    repo, stubs, home = root / "repo", root / "bin", root / "home"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(INSTALL, repo / "scripts" / "install.sh")
    for part in COUNCIL_PARTS:
        (repo / part).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / part, repo / part)
    for unit in HOME_UNITS:
        (repo / "skills" / unit).parent.mkdir(parents=True, exist_ok=True)
        (repo / "skills" / unit).write_text("[Unit]\n", encoding="utf-8")
    (repo / "skills" / UNIT.relative_to(REPO_ROOT / "skills")).parent.mkdir(parents=True)
    shutil.copy(UNIT, repo / "skills" / UNIT.relative_to(REPO_ROOT / "skills"))
    (repo / "skills-lock.json").write_text('{"skills": {"locked": {}}}', encoding="utf-8")
    stub(NPX, repo / "tools" / "skills-cli.sh")
    stubs.mkdir()
    for tool in HOME_TOOLS:
        (stubs / tool).symlink_to(shutil.which(tool))
    if fail_now:
        (root / "systemctl.fail-now").touch()
    for name, fixture in HOME_STUBS:
        stub(fixture, stubs / name)
    home.mkdir()
    (home / ".claude").mkdir()
    (home / ".claude" / "settings.json").write_text(json.dumps(AGENT_ROOTS), encoding="utf-8")
    for name, text in (planted or {}).items():
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text, encoding="utf-8")
    code_graph(home, stubs, binary, config)
    if schedules is not None:
        council = home / ".local" / "state" / "agents-shared"
        council.mkdir(parents=True, mode=0o700)
        (council / "schedules.json").write_text(json.dumps(schedules), encoding="utf-8")
    hub_state, approvals = home / ".local" / "state" / HUB, home / ".local" / "state" / f"{HUB}-approvals"
    if runner_job is not None:
        hub_state.mkdir(parents=True)
        (hub_state / "runner-job.json").write_text(json.dumps(runner_job), encoding="utf-8")
    if drained:
        (repo / "orchestrator").symlink_to(REPO_ROOT / "orchestrator")
        (home / ".local" / "share" / HUB / "client").mkdir(parents=True)
        (home / ".local" / "share" / HUB / "client" / "drain.py").write_text("", encoding="utf-8")
        approvals.mkdir(parents=True, mode=0o700)
    living_rows(hub_state, approvals, rows or {})
    env = {"PATH": str(stubs), "TARGET": str(home), "HOME": str(home), "AGENTS_COUNCIL_LEGACY": str(root / "legacy")}
    return ["/bin/bash", str(repo / "scripts" / "install.sh")], env


class TestInstall(unittest.TestCase):
    def install(self, root: Path, target: Path, npx: str = NPX, planted: tuple[str, ...] = (), config: Path | None = None,
                code: int = 0, stubs_extra: tuple[tuple[str, str], ...] = ()) -> subprocess.CompletedProcess:
        """Args:
            npx: fixture stub installed as tools/skills-cli.sh.
            stubs_extra: (command name, fixture stub) pairs on PATH.
        """
        repo, stubs = root / "repo", root / "bin"
        (repo / "scripts").mkdir(parents=True)
        shutil.copy(INSTALL, repo / "scripts" / "install.sh")
        if config is not None:
            shutil.copytree(ORGANIZE, repo / "skills" / ORGANIZE.name, ignore=shutil.ignore_patterns("__pycache__"))
        (repo / "scripts" / "enable-plugins.js").write_text("", encoding="utf-8")
        (repo / "skills-lock.json").write_text('{"skills": {"locked": {}}}', encoding="utf-8")
        (repo / "skills" / "own").mkdir(parents=True)
        (repo / "skills" / "own" / "SKILL.md").write_text("own", encoding="utf-8")
        for name in planted:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_bytes(b"planted")
        stubs.mkdir()
        stub(npx, repo / "tools" / "skills-cli.sh")
        for name, fixture in stubs_extra:
            stub(fixture, stubs / name)
        env ={**os.environ, "PATH": f"{stubs}:/usr/bin:/bin", "TARGET": str(target), "HOME": str(root / "home")}
        if config is not None:
            env |= {"AGENTS_COUNCIL_CONFIG": str(config), "AGENTS_COUNCIL_ROOT": str(root / "council")}
        done = subprocess.run(["bash", str(repo / "scripts" / "install.sh")], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, code, done.stderr)
        return done

    def test_the_install_stops_before_any_copy_while_the_live_config_lacks_a_memory_bound_the_new_code_needs(self):
        for limits, code in ((LIVE_MEMORY, 2), (ROW_MEMORY, 0)):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                target = root / "target"
                target.mkdir()
                config = root / "config.json"
                config.write_text(json.dumps({**DEFAULT, "memory_limits": limits}), encoding="utf-8")
                before = config.stat()
                done = self.install(root, target, config=config, code=code)
                after = config.stat()
                self.assertEqual((after.st_ino, after.st_mtime_ns, after.st_mode), (before.st_ino, before.st_mtime_ns, before.st_mode))
                installed = sorted(path.name for path in target.iterdir())
                if code:
                    self.assertIn(
                        "lacks memory_limits.warn.psi_some, memory_limits.warn.swap_out_mb_min, memory_limits.stop.swap_out_mb_min;",
                        done.stderr,
                    )
                    self.assertEqual(installed, [])
                    self.assertFalse((root / "repo" / ".agents").exists())
                else:
                    self.assertEqual(installed, [".agents", ".claude"])
                self.assertEqual(json.loads(config.read_text(encoding="utf-8")), {**DEFAULT, "memory_limits": limits})

    def test_an_install_without_a_config_writes_the_shipped_default_as_the_initial_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir()
            config = root / "council-config" / "config.json"
            self.install(root, target, config=config)
            self.assertEqual(config.read_bytes(), SHIPPED.read_bytes())
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            self.assertEqual(config.parent.stat().st_mode & 0o777, 0o700)

    def test_a_config_written_while_the_install_creates_its_folder_survives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir()
            config = root / "council-config" / "config.json"
            done = self.install(root, target, config=config, stubs_extra=(("install", "install/racer.sh"),))
            self.assertEqual(json.loads(config.read_text(encoding="utf-8")), {"mine": True})
            self.assertIn(str(config), done.stderr)

    def home_install(self, root: Path, binary: bool, **tree) -> tuple[subprocess.CompletedProcess, list[str], list[str]]:
        """Args:
            tree: home_tree() arguments.
        """
        command, env = home_tree(root, binary, **tree)
        done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        return done, read_lines(root / "systemctl.log"), read_lines(root / "cbm.log")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_home_install_refreshes_the_hooks_of_each_project_that_runs_ours(self):
        ours = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": 'python3 "/s/kvb-org-radio/scripts/radio.py" mailbox'}]}]}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home, scripts = root / "home", root / "repo" / "scripts"
            projects = {"projects": {str(home / "ours"): {}, str(home / "other"): {}}}
            command, env = home_tree(root, True, planted={".claude.json": json.dumps(projects), "ours/.claude/settings.local.json": json.dumps(ours), "other/.claude/settings.local.json": "{}"})
            shutil.copy(REPO_ROOT / "scripts" / "hook-set.js", scripts / "hook-set.js")
            (scripts / "enable-plugins.js").write_text('require("fs").appendFileSync(`${process.env.HOME}/patched.log`, `${process.argv[2]}\\n`);', encoding="utf-8")
            (scripts / "council-deny.js").write_text("", encoding="utf-8")
            (root / "bin" / "node").symlink_to(shutil.which("node"))
            done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(read_lines(home / "patched.log"), [str(home / folder / "settings.local.json") for folder in (".claude", "ours/.claude")])

    def test_the_home_install_moves_an_old_review_store_into_the_shared_one_before_copying(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, _, _ = self.home_install(root, binary=True, planted={LEGACY_CACHE: json.dumps({"files": {"k1": []}, "diffs": {"k2": {"findings": []}}})})
            self.assertEqual(done.returncode, 0, done.stderr)
            home = root / "home"
            with contextlib.closing(sqlite3.connect(home / ".local" / "state" / "agents-shared" / "review.sqlite3")) as connection:
                rows = sorted(connection.execute("SELECT section, key, level FROM records").fetchall())
            self.assertEqual(rows, [("diffs", "k2", None), ("files", "k1", None)])
            self.assertEqual(((home / LEGACY_CACHE).exists(), (home / f"{LEGACY_CACHE}.migrated").is_file()), (False, True))

    def test_an_unreadable_old_review_store_stops_the_home_install_before_any_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, _, _ = self.home_install(root, binary=True, planted={LEGACY_CACHE: "[]"})
            self.assertEqual(done.returncode, 1)
            self.assertIn("the review store migration failed", done.stderr)
            self.assertFalse((root / "home" / ".agents").exists())

    def test_the_home_install_enables_the_code_graph_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, calls, _ = self.home_install(root, binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("--user enable --now kvb-code-graph.service", calls)
            installed = root / "home" / ".config" / "systemd" / "user" / "kvb-code-graph.service"
            self.assertEqual(installed.read_text(encoding="utf-8"), UNIT.read_text(encoding="utf-8"))
            self.assertNotIn("kvb-code-graph: no config", done.stderr)

    def test_the_home_install_starts_the_schedules_reconciler_and_leaves_the_dream_timer_to_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, calls, _ = self.home_install(root, binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("--user enable --now kvb-org-queue-cleanup.timer kvb-org-queue-cleanup.path kvb-schedules.path kvb-schedules.timer kvb-orchestrator-tend.timer kvb-orchestrator-merge.timer kvb-memory-history.timer kvb-memory-copy.timer kvb-trivy-database.timer", calls)
            self.assertIn("--user start kvb-schedules.service", calls)
            self.assertFalse([call for call in calls if "enable" in call and "kvb-dream-notify" in call])
            units = root / "home" / ".config" / "systemd" / "user"
            for name in ("kvb-schedules.service", "kvb-schedules.timer", "kvb-schedules.path", "kvb-dream-notify.timer"):
                self.assertTrue((units / name).is_file(), name)

    def test_a_code_graph_row_switched_off_keeps_the_service_off_on_a_reinstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, calls, _ = self.home_install(Path(tmp), binary=True, schedules={"code-graph": {"on": False}})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertFalse([call for call in calls if "kvb-code-graph" in call])
            self.assertIn("kvb-code-graph.service stays off", done.stdout + done.stderr)

    def test_the_home_install_turns_the_daemon_auto_index_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _, cbm = self.home_install(Path(tmp), binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("config set auto_index false", cbm)
            self.assertNotIn("config set auto_index true", cbm)

    def test_the_home_install_without_config_says_so_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _, _ = self.home_install(Path(tmp), binary=True, config=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            notes = [line for line in done.stderr.splitlines() if line.startswith("skills: kvb-code-graph: no config")]
            self.assertEqual(len(notes), 1, done.stderr)
            self.assertIn("queue_file_threshold", notes[0])
            self.assertIn("queue_task", notes[0])

    def test_a_reinstall_restarts_a_running_supervisor_on_the_new_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, calls, _ = self.home_install(Path(tmp), binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            reload = max(number for number, call in enumerate(calls) if call == "--user daemon-reload")
            self.assertIn("--user try-restart kvb-code-graph.service", calls[reload:])

    def test_a_restart_of_the_supervisor_leaves_its_daemon_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _, _ = self.home_install(Path(tmp), binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(read_lines(Path(tmp) / "daemon.log"), [])

    def test_a_unit_that_cannot_start_now_takes_effect_at_next_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, calls, _ = self.home_install(Path(tmp), binary=True, fail_now=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("--user enable kvb-code-graph.service", calls)
            self.assertIn("takes effect at next login", done.stdout + done.stderr)

    def test_the_home_install_skips_the_service_without_the_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, calls, _ = self.home_install(Path(tmp), binary=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertFalse([call for call in calls if "kvb-code-graph" in call])
            self.assertIn("graphs keep their watch only while a session runs", done.stderr)

    def test_the_home_install_runs_the_tokeneconomizer_step_and_a_host_without_git_skips_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _, _ = self.home_install(Path(tmp), binary=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("skills: git or python3 not found; skipped TokenEconomizer.", done.stderr)
            self.assertFalse((Path(tmp) / "home" / "Repositories").exists())

    def test_a_hub_row_the_runner_runs_stops_the_home_install_before_it_changes_anything(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, calls, _ = self.home_install(root, binary=True, runner_job={"pid": os.getpid(), "job": RUNNING_JOB, "task": "operator/push", "started": 0})
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertIn(f"a hub row runs (operator/push, job {RUNNING_JOB}): the install would stop the runner and kill it; run the install in a terminal once no row runs", done.stderr)
            self.assertEqual(calls, [])
            self.assertFalse((root / "repo" / ".agents").exists() or (root / "home" / ".agents").exists() or (root / "home" / ".claude" / "skills").exists())

    def test_a_marker_whose_runner_is_gone_lets_the_home_install_pass(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done, _, _ = self.home_install(root, binary=True, runner_job={"pid": gone.pid, "job": RUNNING_JOB, "task": "operator/push", "started": 0})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("a hub row runs", done.stderr)
            self.assertTrue((root / "home" / ".claude" / "skills" / "locked" / "SKILL.md").is_file())

    def test_reinstall_replaces_its_own_skills_in_place_and_keeps_another_installers_skills(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            installed = [target / ".agents" / "skills", target / ".claude" / "skills"]
            for folder in installed:
                (folder / "kvb-quality-score").mkdir(parents=True)
                (folder / "own").mkdir()
                (folder / "own" / "removed.md").write_text("gone upstream\n", encoding="utf-8")
            before = [folder.stat().st_ino for folder in installed]
            self.install(root, target)
            self.assertEqual([folder.stat().st_ino for folder in installed], before)
            for folder in installed:
                self.assertEqual(sorted(path.name for path in folder.iterdir()), ["kvb-quality-score", "locked", "own"])
                self.assertFalse((folder / "own" / "removed.md").exists())

    def test_a_reinstall_keeps_each_locked_skill_for_the_hash_check_and_drops_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "target").mkdir()
            self.install(root, root / "target", planted=(".agents/skills/locked/kept.md", ".agents/skills/renamed/SKILL.md"))
            self.assertTrue((root / "repo" / ".agents" / "skills" / "locked" / "kept.md").is_file())
            self.assertFalse((root / "repo" / ".agents" / "skills" / "renamed").exists())

    def test_a_project_install_links_every_skill_the_global_install_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir()
            linked = (".agents/skills/locked", ".claude/skills/own")
            for folder in linked:
                (root / "home" / folder).mkdir(parents=True)
            self.install(root, target)
            for folder in (".agents/skills", ".claude/skills"):
                installed = {path.name: path.readlink() if path.is_symlink() else None for path in (target / folder).iterdir()}
                expected = {name: root / "home" / folder / name if f"{folder}/{name}" in linked else None for name in ("locked", "own")}
                self.assertEqual(installed, expected)

    def test_no_python_bytecode_reaches_the_installed_skills(self):
        npx = "install/npx-bytecode.sh"
        for linked in (False, True):
            with self.subTest(linked=linked), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                target = root / "target"
                (target / ".agents" / "skills").mkdir(parents=True)
                if linked:
                    (target / ".claude").mkdir()
                    (target / ".claude" / "skills").symlink_to(Path("..") / ".agents" / "skills")
                self.install(root, target, npx, (*(f"skills/own/scripts/{name}" for name in BYTECODE), "skills/own/scripts/radio.py"))
                for folder in (".agents/skills", ".claude/skills"):
                    installed = target / folder
                    with self.subTest(folder=folder):
                        bytecode = [str(path.relative_to(installed)) for path in sorted(installed.rglob("*")) if path.name == "__pycache__" or path.suffix in (".pyc", ".pyo")]
                        self.assertEqual(bytecode, [])
                        self.assertTrue((installed / "own" / "scripts" / "radio.py").is_file())
                        self.assertTrue((installed / "locked" / "SKILL.md").is_file())


class TestHomeInstallDrain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def state(self, root: Path) -> Path:
        return root / "home" / ".local" / "state"

    def flag(self, root: Path) -> dict | None:
        path = self.state(root) / f"{HUB}-approvals" / drain.FLAG
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def untouched(self, root: Path) -> tuple[list[str], bool]:
        return read_lines(root / "systemctl.log"), (root / "home" / ".claude" / "skills").exists()

    def markers(self, root: Path) -> list[str]:
        return sorted(path.stem for path in (self.state(root) / HUB / drain.MARKERS).iterdir())

    def run_install(self, root: Path, **tree) -> subprocess.CompletedProcess:
        command, env = home_tree(root, True, **tree)
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=120, check=False)

    def draining(self, rows: dict[str, dict | None]) -> tuple[subprocess.Popen, Path]:
        command, env = home_tree(self.root, True, drained=True, rows=rows)
        log = self.root / "install.log"
        with log.open("w", encoding="utf-8") as out:
            install = subprocess.Popen(command, env=env, stdout=out, stderr=subprocess.STDOUT)
        self.addCleanup(install.wait)
        self.addCleanup(lambda: install.poll() is None and install.kill())
        deadline = time.monotonic() + 60
        while f"skills: draining the runner: waits for 1 running hub rows (operator/push, job {RUNNING_JOB})" not in log.read_text(encoding="utf-8"):
            self.assertTrue(install.poll() is None and time.monotonic() < deadline, log.read_text(encoding="utf-8"))
            time.sleep(0.1)
        self.assertEqual((self.flag(self.root)["pid"], self.untouched(self.root)), (install.pid, ([], False)))
        return install, log

    def test_the_home_install_waits_for_the_running_row_only_keeps_the_waiting_rows_and_never_stops_the_runner(self):
        install, log = self.draining({RUNNING_JOB: None, **{job_id: {"pid": None} for job_id in WAITING_JOBS}})
        self.assertIn(f"job {RUNNING_JOB}); 2 waiting in the queue stay queued", log.read_text(encoding="utf-8"))
        (self.state(self.root) / HUB / drain.MARKERS / f"{RUNNING_JOB}.json").unlink()
        self.assertEqual(install.wait(120), 0, log.read_text(encoding="utf-8"))
        calls, installed = self.untouched(self.root)
        self.assertEqual((installed, self.flag(self.root), self.markers(self.root)), (True, None, sorted(WAITING_JOBS)))
        self.assertEqual([call for call in calls if RUNNER in call], [])
        self.assertTrue([call for call in calls if call.startswith(f"--user stop {HUB}-offices.path ")], calls)

    def test_a_signal_while_the_home_install_drains_ends_the_drain_before_anything_changed(self):
        install, _ = self.draining({RUNNING_JOB: None})
        install.send_signal(signal.SIGTERM)
        self.assertEqual(install.wait(30), 1)
        self.assertEqual((self.flag(self.root), self.untouched(self.root), self.markers(self.root)), (None, ([], False), [RUNNING_JOB]))

    def test_a_second_home_install_is_refused_while_another_install_drains_the_runner(self):
        command, env = home_tree(self.root, True, drained=True)
        first = subprocess.Popen(["sleep", "120"])
        self.addCleanup(first.wait)
        self.addCleanup(first.kill)
        self.assertIsNone(drain.take(self.state(self.root) / f"{HUB}-approvals", first.pid, time.time()))
        done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"skills: another install drains the runner (pid {first.pid}, since ", done.stderr)
        self.assertEqual((self.flag(self.root)["pid"], self.untouched(self.root)), (first.pid, ([], False)))

    def test_a_failed_home_install_ends_the_drain_and_says_so(self):
        done = self.run_install(self.root, drained=True, planted={LEGACY_CACHE: "[]"})
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("the review store migration failed", done.stderr)
        self.assertIn("skills: the install failed (exit 1); the drain ended, the runner claims rows again", done.stderr)
        self.assertIsNone(self.flag(self.root))

    def test_bootstrap_a_waiting_row_refuses_the_home_install_like_idle_until_the_installed_runner_knows_the_drain(self):
        for drained in (False, True):
            with self.subTest(drained=drained):
                root = self.root / str(drained)
                root.mkdir()
                done = self.run_install(root, drained=drained, rows={WAITING_JOBS[0]: {"pid": None}})
                self.assertEqual(done.returncode, 0 if drained else 1, done.stderr)
                refused = f"a hub row runs (operator/push, job {WAITING_JOBS[0]}): the install would stop the runner and kill it; run the install in a terminal once no row runs"
                self.assertEqual((refused in done.stderr, self.untouched(root)[1], self.flag(root), self.markers(root)), (not drained, drained, None, [WAITING_JOBS[0]]))


if __name__ == "__main__":
    unittest.main()
