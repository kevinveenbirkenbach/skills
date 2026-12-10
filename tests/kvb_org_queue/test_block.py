from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from collections.abc import Callable
from pathlib import Path

from kvb_org_queue.support import OPEN_MEMORY, QUEUE, Commands, _load, stored


class TestBlockHook(Commands, unittest.TestCase):
    def test_cancel_removes_only_the_callers_waiting_entry(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([stored(1, "waiting", me, mine, None, None), stored(2, "active", me, mine, me, mine)])
        self.assertEqual(self.run_queue("cancel", "test-1", "--session", "s2").returncode, 2)
        self.assertEqual(self.run_queue("cancel", "test-2", "--session", "s1").returncode, 2)
        result = self.run_queue("cancel", "test-1", "--session", "s1")
        self.assertEqual((result.returncode, result.stdout), (0, "cancelled test-1\n"))
        self.assertEqual([e["id"] for e in self.entries()], ["test-2"])

    def test_block_allows_everything_without_queue_enforce(self):
        self.assertEqual(self.bash("make compose-deploy"), 0)
        self.cfg["queue_enforce"] = False
        self.write_config()
        self.assertEqual(self.bash("make compose-deploy"), 0)

    def test_list_and_hold_on_a_broken_config_warn_and_use_the_shipped_default(self):
        self.config.write_text(json.dumps(self.cfg)[:-1] + ",}", encoding="utf-8")
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("built-in defaults", listing.stderr)
        held = self.run_queue("hold", "--kind", "nosuch", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(held.returncode, 2, held.stderr)
        self.assertIn("built-in defaults", held.stderr)
        self.assertIn("'nosuch' is not in slot_need_gb", held.stderr)
        for done in (listing, held):
            self.assertNotIn("Traceback", done.stderr)

    def test_a_broken_config_falls_back_to_defaults_so_light_commands_pass_and_heavy_ones_stay_refused(self):
        self.cfg["queue_enforce"] = True
        good = json.dumps(self.cfg)

        def text(content: str) -> Callable[[], None]:
            return lambda: self.config.write_text(content, encoding="utf-8")

        shapes = {
            "comma": text(good[:-1] + ",}"), "empty": text(""), "list": text("[]"),
            "string enforce": text(json.dumps({**self.cfg, "queue_enforce": "yes"})),
            "empty-matching heavy": text(json.dumps({**self.cfg, "heavy_commands": [""]})),
            "dot heavy": text(json.dumps({**self.cfg, "heavy_commands": ["."]})),
            "word-boundary heavy": text(json.dumps({**self.cfg, "heavy_commands": [r"\b"]})),
            "dot never_block": text(json.dumps({**self.cfg, "never_block": ["."]})),
            "dangling link": lambda: self.config.symlink_to(self.base / "absent.json"),
            "link loop": lambda: self.config.symlink_to(self.config),
            "directory": lambda: self.config.mkdir(),
        }
        for name, make in shapes.items():
            with self.subTest(config=name):
                if self.config.is_dir() and not self.config.is_symlink():
                    self.config.rmdir()
                self.config.unlink(missing_ok=True)
                make()
                passed = self.hook(json.dumps({"tool_input": {"command": "ls -la"}}))
                self.assertEqual(passed.returncode, 0, passed.stderr)
                self.assertIn(str(self.config), passed.stderr)
                self.assertIn("built-in defaults", passed.stderr)
                self.assertEqual(self.bash("make test"), 2)
                live = ("make compose-deploy ROLE=x", "docker build .", "docker pull nginx", "make swarm-deploy", "make roundtrip",
                        "make worktree-up")
                for command in live if name in ("comma", "directory") else live[:1]:
                    self.assertEqual(self.bash(command), 2, command)

    def test_block_with_queue_enforce_refuses_heavy_commands_outside_the_queue(self):
        self.cfg["queue_enforce"] = True
        self.write_config()
        refused = self.hook(json.dumps({"tool_input": {"command": "make compose-deploy apps=x"}}))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("queue.py hold --kind <kind> --task <register task> -- <command>", refused.stderr)
        self.assertEqual(self.bash("python3 skills/kvb-check-gate/scripts/gate.py run --repo . --target test"), 2)
        for command in ("make -j4 compose-deploy apps=x", "make 'compose-deploy'", "cd x && make compose-deploy"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), 2)
        for command in (
            "python3 /x/queue.py hold --kind deploy --task work/a -- make compose-deploy",
            "make compose-down",
            "ls",
            'git commit -m "make compose-deploy"',
        ):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), 0)
        for payload in ("not json", json.dumps({"tool_input": ["make test"]})):
            with self.subTest(payload=payload):
                crashed = self.hook(payload)
                self.assertEqual(crashed.returncode, 2, crashed.stderr)
                self.assertIn("counts as heavy", crashed.stderr)
        self.assertEqual(self.bash("CARGO_BUILD_JOBS=² cargo build ; make test"), 2)
        self.config.unlink()
        self.assertEqual(self.bash("make compose-deploy"), 0)

    def test_block_with_queue_enforce_refuses_builds_installs_and_full_suites_by_itself(self):
        self.cfg["queue_enforce"] = True
        self.cfg["heavy_commands"] = []
        self.write_config()
        for name in ("tests/test_queue.py", "tests/test_watch.py", "sub/tests/test_queue.py", "tree/a/test_main.py",
                     "tree/b/test_main.py"):
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_text("", encoding="utf-8")
        for command in (
            "python3 -m unittest discover -s tree -p test_main.py",
            "python3 -m unittest discover -s tests -p test_gone.py",
            "python3 -m unittest discover -s . -p test_queue.py",
            "python3 -m unittest discover tree test_main.py",
            "docker compose up -d --build",
            "docker compose -f x.yml build web",
            "docker-compose up --build",
            "make install",
            "make -C core verify-test",
            "pytest tests/",
            "python3 -m pytest -q",
            ".venv/bin/pytest tests/lint tests/unit",
            "pytest tests/a.py tests/b.py",
            "python3 -m unittest discover -s tests",
            "python3 -m unittest discover -s tests -p 'test_*.py'",
            "pytest tests/x.py tests/lint",
            "pytest tests/lint --ignore=tests/lint/y.py",
            "python3 -m unittest",
            "make -j4 install",
            "make VAR=x install",
            "cd core && env A=1 timeout 600 python3 -m pytest -q 2>&1 | tee /tmp/log",
            "bash -c 'pytest tests/'",
            "pytest tests/  # queue.py hold",
            "python3 /x/queue.py hold --kind test --task work/a -- true & pytest tests/",
            "make compose-down; make install",
            "uv run pytest tests/",
            "coverage run -m pytest",
            "python3 -mpytest tests/",
            "python3 -X dev -m pytest",
            "timeout -s KILL 900 pytest tests/",
            "sudo -u nobody pytest tests/",
            "env -u FOO pytest",
            "{ pytest tests/; }",
            "! pytest tests/",
            "if pytest tests/; then echo ok; fi",
            "echo `pytest tests/`",
            "bash -c -- 'pytest tests/'",
            "bash <<'EOF'\npytest tests/\nEOF",
            'OUT="$(pytest tests/ 2>&1)"',
            'echo "r: $(make install)"',
            "cat <<EOF\n`make install`\nEOF",
            "uv run --extra dev pytest tests/",
            "uv run --with pytest-xdist pytest -n 8 tests/",
            "coverage run --source pkg -m pytest tests/",
            "poetry -C core run pytest tests/",
            "python3 -m coverage run -m pytest tests/",
            "uvx pytest tests/",
            "uv tool run pytest tests/",
            "time -p pytest tests/",
            "/usr/bin/time -v pytest tests/",
            "/usr/bin/time -f %M make install",
            "make 2>&1 install",
            ">/tmp/log pytest tests/",
            "2>/dev/null make install",
            "pytest tests/test_watch.py 2>/dev/null tests/",
            "make compose-down install",
            "make -C core compose-down verify-test",
            "make --directory core install",
            "command pytest tests/",
            "command -p pytest tests/",
            "command make install",
            "env -S 'pytest tests/'",
            "bash -Ec 'pytest tests/'",
            "exec -a x pytest tests/",
            "sudo --user root pytest tests/",
            "env $(printenv | grep -o -E '^INFINITO_[A-Z0-9_]+' | sed 's/^/-u /') -C /x python3 -m pytest tests/",
            "env $(cat .env) -u X make install",
            "sudo -u $(id -un) -- pytest tests/",
            "timeout --signal=$(echo KILL) 900 pytest tests/",
            "sudo --chdir /x pytest tests/",
            "sudo bash <<'EOF'\npytest tests/\nEOF",
            "bash -s <<'END-MSG'\nmake install\nEND-MSG",
            "out=$(bash <<'EOF'\nmake install\nEOF\n)",
            "bash -c 'bash <<EOF\nmake install\nEOF\n'",
            "bash <<'A'\nbash <<'B'\nmake install\nB\nA",
            "bash -euo pipefail <<'EOF'\nmake test\nmake install\nEOF",
            "bash -o pipefail <<'EOF'\npytest tests/\nEOF",
            "bash -s -- one <<'EOF'\nmake install\nEOF",
            "bash --rcfile x <<'EOF'\nmake install\nEOF",
            "make -Cinfinito install",
            "make -Oline install",
            "bash <<'EOF'\nmake install \ud800\nEOF",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), 2)
        for command in (
            "docker compose up -d",
            "docker compose ps",
            "make install-skills",
            "pytest tests/unit/test_x.py",
            "python3 -m pytest tests/unit/test_x.py::TestA -q",
            "pip install pytest",
            "python3 -m unittest discover -s tests -p test_queue.py",
            "python3 -m unittest tests.test_queue",
            "python3 /x/queue.py hold --kind test --task work/a -- pytest tests/",
            'pytest "tests/unit/test_x.py"',
            "python3 -m unittest discover -s tests -p 'test_queue.py'",
            "env -C sub python3 -m unittest discover -s tests -p test_queue.py",
            f"env --chdir={self.base / 'sub'} python3 -m unittest discover -s tests -p 'test_q*.py'",
            "grep -rn pytest tests/",
            "which pytest",
            "pytest --version",
            "pytest tests/unit/test_x.py -p no:cacheprovider 2>&1 | tee /tmp/log",
            "command -v pytest",
            "make -n install",
            "cat <<'EOF'\npytest tests/\nEOF",
            "pytest >/tmp/out.log tests/test_watch.py",
            "git commit -m \"$(cat <<'EOF'\nfix: run `make install` once\nEOF\n)\"",
            "gh pr create --body-file - <<'EOF'\nruns `make verify-test`\nEOF",
            "echo '$(make install)'",
            "uv pip install pytest",
            "command -V pytest",
            "time pytest tests/unit/test_x.py",
            "docker compose -f compose.yml -f build/compose/runner-mirror.override.yml config --services",
            "docker compose --project-directory build up -d",
            'echo "see \\`make install\\` and \\$(make install) docs"',
            "pytest -n auto --dist loadscope tests/x.py",
            "pytest --cov src --timeout 30 tests/x.py",
            "cat > /tmp/run.sh <<'EOF'\npytest tests/\nEOF",
            "gh pr create --title \"fix(bash): quoting\" --body \"$(cat <<'EOF'\nruns `make install`\nEOF\n)\"",
            "ls # it's $(make install)",
            "make -nC core install",
            "make -kn install",
            "python3 /x/queue.py hold --kind test --task work/a -- bash <<'EOF'\nmake install\nEOF",
            "python3 /x/queue.py hold --kind test --task work/a -- bash -c \"$(cat <<'EOF'\nmake install\nEOF\n)\"",
            "cat <<'END-MSG'\nmake install\nEND-MSG",
            "cat <<\\EOF\n$(make install)\nEOF",
            "pytest --numprocesses 4 tests/x.py",
            "pytest tests/lint --collect-only",
            "bash script.sh <<'EOF'\nmake install\nEOF",
            "out=$(cat <<'EOF'\nmake install\nEOF\n)",
            "echo kvbheredoc1 kvbheredoczz",
            "cd sub && python3 -m unittest discover -s . -p test_queue.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), 0)
        self.assertEqual(self.bash_in("python3 -m unittest discover -s tests -p 'test_*.py'", self.base / "sub"), 0)
        self.assertEqual(self.bash_in("python3 -m unittest discover -s tree -p test_main.py", None), 0)

    def test_block_matches_a_config_regex_on_the_wrapped_program_too(self):
        self.cfg["queue_enforce"] = True
        self.cfg["heavy_commands"] = [r"^docker compose up"]
        self.write_config()
        for command in ("timeout 900 docker compose up -d", "sudo docker compose up -d", "docker compose up -d"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), 2)
        self.assertEqual(self.bash("docker compose ps"), 0)

    def test_a_queue_grant_counts_a_live_admit_record_and_ignores_an_expired_one(self):
        def admitted(expires: float) -> None:
            (self.root / "queue.json").write_text(
                json.dumps({"seq": 0, "entries": [], "admits": [{"ram": 300, "expires": expires}]}), encoding="utf-8"
            )

        admitted(time.time() + 300)
        _, err = self.blocked_hold("true")
        self.assertRegex(err.read_text(encoding="utf-8"), r"RAM \d+ % used \+ 300 % still to come reach the limit 101 %")
        admitted(time.time() - 1)
        result = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s2", "--", "true")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_light_kind_refuses_a_heavy_command_names_the_test_kind_and_enqueues_nothing(self):
        self.cfg["slot_need_gb"] |= {"test-nostack": 0, "quick": 0}
        self.cfg["light_kinds"] = ["quick"]
        self.write_config()
        (self.base / "tests" / "e2e").mkdir(parents=True)
        (self.base / "tests" / "e2e" / "test_orchestrator_e2e.py").write_text("", encoding="utf-8")
        for kind, command, shown in (
            ("test-nostack", ("python", "-m", "unittest"), "python -m unittest"),
            ("test-nostack", ("pytest", "tests/e2e/test_orchestrator_e2e.py"), "pytest tests/e2e/test_orchestrator_e2e.py"),
            ("quick", ("bash", "-c", "make test"), "bash -c 'make test'"),
            ("quick", ("python3", "gate.py", "run", "--target", "test-unit"), "python3 gate.py run --target test-unit"),
        ):
            with self.subTest(kind=kind, command=command):
                result = self.run_queue("hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--", *command)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"the light kind {kind} skips every reservation", result.stderr)
                self.assertIn(f"run `queue.py hold --kind test --task <register task> -- {shown}`", result.stderr)
                self.assertFalse((self.root / "queue.json").exists())
        light = self.run_queue("hold", "--kind", "test-nostack", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual((light.returncode, light.stderr), (0, ""))

    def test_hold_refuses_a_config_without_the_budget_or_the_memory_limits(self):
        for key, cfg in (
            ("budget_percent", {k: v for k, v in self.cfg.items() if k != "budget_percent"}),
            ("memory_limits", {k: v for k, v in self.cfg.items() if k != "memory_limits"}),
            ("budget_percent.cpu", {**self.cfg, "budget_percent": {"ram": 75}}),
            ("budget_percent.ram", {**self.cfg, "budget_percent": {"ram": "75", "cpu": 100}}),
            ("budget_percent.cpu", {**self.cfg, "budget_percent": {"ram": 75, "cpu": float("nan")}}),
            ("memory_limits.warn.container_swap_gb", {**self.cfg, "memory_limits": {
                "warn": {k: v for k, v in OPEN_MEMORY.items() if k != "container_swap_gb"}, "stop": OPEN_MEMORY,
            }}),
        ):
            with self.subTest(key=key):
                self.config.write_text(json.dumps(cfg), encoding="utf-8")
                result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"lacks {key};", result.stderr)
                self.assertFalse((self.root / "queue.json").exists())

    def test_block_holds_a_held_command_to_the_bash_rules_of_the_settings(self):
        project = self.base / "project"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude" / "settings.json").write_text(
            json.dumps({"permissions": {"ask": ["Bash(docker build:*)"]}}), encoding="utf-8"
        )
        user = Path(self.env["HOME"]) / ".claude"
        user.mkdir()
        (user / "settings.json").write_text(
            json.dumps({"permissions": {"allow": ["Bash"], "deny": ["Bash(git push *)"]}}), encoding="utf-8"
        )
        self.env["CLAUDE_PROJECT_DIR"] = str(project)
        hold = "python3 /x/queue.py hold --kind deploy --task work/a "
        for command in (hold + "-- docker build -t 'a b' .", hold + "-- nice -n 5 docker build ."):
            with self.subTest(command=command):
                asked = self.hook(json.dumps({"tool_input": {"command": command}}))
                self.assertEqual(asked.returncode, 0)
                self.assertEqual(json.loads(asked.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")
        for command in (
            hold + "-- git push origin main",
            hold + "git push",
            hold + "-- git push origin main # don't",
            hold + "-- timeout 60 git push",
            hold + "-- true; " + hold + "-- git push origin main",
            'python3 "/x/queue.py" hold --kind deploy --task work/a -- git push origin main',
            'python3 /x/queue.py "hold" --kind deploy --task work/a -- git push origin main',
            "python3 /x/queue.p''y ho''ld --kind deploy --task work/a -- git push origin main",
            "python3 /x/queue.py \\\nhold --kind deploy --task work/a -- git push origin main",
            "curl -s http://x/#top && " + hold + "-- git push origin main",
            "true a#b && " + hold + "-- git push origin main # it's",
            "echo '#' && " + hold + "-- git push origin main",
            "echo \\# x && " + hold + "-- git push origin main",
        ):
            with self.subTest(command=command):
                denied = self.hook(json.dumps({"tool_input": {"command": command}}))
                self.assertEqual(denied.returncode, 2)
                self.assertIn("deny rule", denied.stderr)
        for command in (
            hold + "-- make test",
            hold + "-- docker buildx ls",
            "docker build .",
            "git push",
            "# " + hold + "-- git push origin main",
        ):
            with self.subTest(command=command):
                allowed = self.hook(json.dumps({"tool_input": {"command": command}}))
                self.assertEqual((allowed.returncode, allowed.stdout), (0, ""))

    def test_block_reads_an_empty_read_only_settings_file_as_no_rules(self):
        project = self.base / "project"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude" / "settings.json").write_text(
            json.dumps({"permissions": {"deny": ["Bash(git push *)"]}}), encoding="utf-8"
        )
        local = project / ".claude" / "settings.local.json"
        local.write_text("", encoding="utf-8")
        local.chmod(0o444)
        self.env["CLAUDE_PROJECT_DIR"] = str(project)
        hold = "python3 /x/queue.py hold --kind deploy --task work/a -- "
        allowed = self.hook(json.dumps({"tool_input": {"command": hold + "make test"}}))
        self.assertEqual((allowed.returncode, allowed.stdout), (0, ""), allowed.stderr)
        denied = self.hook(json.dumps({"tool_input": {"command": hold + "git push origin main"}}))
        self.assertEqual(denied.returncode, 2)
        self.assertIn("deny rule", denied.stderr)

    def test_block_refuses_a_hold_it_cannot_check(self):
        hold = "python3 /x/queue.py hold --kind deploy --task work/a -- "
        unchecked = {"unbalanced quote": (hold + "echo 'x", self.env)}
        broken = self.base / "project" / ".claude"
        broken.mkdir(parents=True)
        (broken / "settings.json").write_text("{", encoding="utf-8")
        unchecked["broken settings"] = (hold + "make test", self.env)
        unchecked["no project dir"] = (
            hold + "make test", {k: v for k, v in self.env.items() if k != "CLAUDE_PROJECT_DIR"}
        )
        for name, (command, env) in unchecked.items():
            with self.subTest(name=name):
                result = subprocess.run(
                    [sys.executable, str(QUEUE), "block"], cwd=self.base, env=env, check=False,
                    input=json.dumps({"tool_input": {"command": command}}), capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("cannot check the held command", result.stderr)
        self.assertEqual(self.bash("ls"), 0)
        self.assertEqual(self.bash("echo it's"), 0)

    def test_hold_creates_no_lock_in_a_planted_holds_directory(self):
        victims = self.base / "victims"
        victims.mkdir()
        (self.root / "holds").symlink_to(victims)
        seen = self.base / "seen.txt"
        listing = "import os, sys; open(sys.argv[2], 'w').write(repr(os.listdir(sys.argv[1])))"
        result = self.run_queue(
            "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--",
            sys.executable, "-c", listing, str(victims), str(seen),
        )
        self.assertEqual(seen.read_text(encoding="utf-8") if seen.exists() else "[]", "[]")
        self.assertEqual(os.listdir(victims), [])
        self.assertNotEqual(result.returncode, 0)

    def test_list_unlinks_no_lock_in_a_planted_holds_directory(self):
        victims = self.base / "victims"
        victims.mkdir()
        (victims / "1-2.lock").write_text("", encoding="utf-8")
        (self.root / "holds").symlink_to(victims)
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.write_store([{**stored(1, "waiting", gone.pid, "1", None, None), "lock": "1-2"}])
        self.run_queue("list")
        self.assertEqual(os.listdir(victims), ["1-2.lock"])

    def test_the_store_lock_creates_no_file_through_a_planted_name(self):
        created = self.base / "created"
        (self.root / "queue.lock").symlink_to(created)
        result = self.run_queue("list")
        self.assertFalse(created.exists())
        self.assertNotEqual(result.returncode, 0)

    def test_hold_appends_no_history_row_through_a_planted_name(self):
        victim = self.base / "victim"
        victim.write_text("keep\n", encoding="utf-8")
        self.history_file.symlink_to(victim)
        result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no history row", result.stderr)
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep\n")

    def test_a_council_root_others_can_write_stops_commands_but_not_the_hook(self):
        self.root.chmod(0o777)
        refused = self.run_queue("list")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("cannot write", refused.stderr)
        hook = self.hook(json.dumps({"tool_input": {"command": "make compose-deploy"}}))
        self.assertEqual(hook.returncode, 0)
        self.assertIn("council hooks stay off", hook.stdout)


if __name__ == "__main__":
    unittest.main()
