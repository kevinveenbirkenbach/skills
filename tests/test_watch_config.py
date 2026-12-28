from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import unittest.mock
from collections.abc import Callable

from _watch_support import (
    CALM,
    DEFAULT,
    LIVE_MEMORY,
    OLD_MEMORY,
    PAGE,
    SHIPPED,
    WATCH,
    WatchCase,
    _load,
)

mock = unittest.mock
HEAVY_LIVE = ("make compose-deploy ROLE=x", "docker build .", "docker pull nginx", "make swarm-deploy", "make roundtrip", "make worktree-up")


class TestWatchCommands(WatchCase):
    def _broken_configs(self) -> list[tuple[str, Callable[[], None]]]:
        good = json.dumps(self.cfg)

        def text(content: str) -> Callable[[], None]:
            return lambda: self.config.write_text(content, encoding="utf-8")

        return [
            ("comma", text(good[:-1] + ",}")), ("empty", text("")), ("list", text("[]")),
            ("string never_block", text(json.dumps({**self.cfg, "never_block": "."}))),
            ("broken regex", text(json.dumps({**self.cfg, "heavy_commands": ["("]}))),
            ("empty-matching heavy", text(json.dumps({**self.cfg, "heavy_commands": [""]}))),
            ("empty-matching never_block", text(json.dumps({**self.cfg, "never_block": ["x*"]}))),
            ("dot heavy", text(json.dumps({**self.cfg, "heavy_commands": ["."]}))),
            ("word-boundary heavy", text(json.dumps({**self.cfg, "heavy_commands": [r"\b"]}))),
            ("dot never_block", text(json.dumps({**self.cfg, "never_block": ["."]}))),
            ("dangling link", lambda: self.config.symlink_to(self.base / "absent.json")),
            ("link loop", lambda: self.config.symlink_to(self.config)),
            ("directory", lambda: self.config.mkdir()),
        ]

    def _reset_config(self) -> None:
        if self.config.is_dir() and not self.config.is_symlink():
            self.config.rmdir()
        else:
            self.config.unlink(missing_ok=True)

    def test_a_broken_config_falls_back_to_defaults_so_light_commands_pass_and_heavy_ones_stay_refused(self):
        self._stage("ok")
        for name, make in self._broken_configs():
            with self.subTest(config=name):
                self._reset_config()
                make()
                passed = self._run("block", stdin=self._bash("ls -la"))
                self.assertEqual(passed.returncode, 0, passed.stderr)
                self.assertIn(str(self.config), passed.stderr)
                self.assertIn("built-in defaults", passed.stderr)
                self.assertEqual(self._run("block", stdin=self._bash("make test")).returncode, 2)
                self.assertEqual(self._run("block", stdin=self._bash(HEAVY_LIVE[0])).returncode, 2)
                watched = self._run("watch", stdin=json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit"}))
                self.assertEqual(watched.returncode, 0, watched.stderr)
                self.assertIn(str(self.config), watched.stdout)
        self._reset_config()
        self.assertEqual(self._run("block", stdin=self._bash("make test")).returncode, 0)

    def test_a_broken_config_keeps_the_shipped_patterns_so_every_live_heavy_command_stays_refused(self):
        self._stage("ok")
        self._broken_configs()[0][1]()
        for command in HEAVY_LIVE:
            with self.subTest(command=command):
                refused = self._run("block", stdin=self._bash(command))
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn(str(self.config), refused.stderr)

    def test_a_pattern_matching_a_probe_command_is_refused(self):
        watch = _load()
        reproducers = {
            "heavy_commands": (r"\.", "/", ".{11}", ".{34}", r"\bgrep\b", r"\becho\b", r"\bhead\b"),
            "never_block": (r"\.", "compose", "quality", ".{20}", "swarm", "pull", "roundtrip", "act-"),
        }
        derived = {
            "heavy_commands": [rf"\b{re.escape(tool)}\b" for tool in sorted(watch.LIGHT_TOOLS)],
            "never_block": [rf"^{re.escape(tool)}\b" for tool in sorted(watch.HEAVY_TOOLS)],
        }
        for key, probes in watch.PATTERN_PROBES.items():
            for pattern in (*map(re.escape, probes), *reproducers[key], *derived[key]):
                with self.subTest(key=key, pattern=pattern), self.assertRaises(ValueError):
                    watch.checked_config({"heavy_commands": [], "never_block": [], key: [pattern]})
        self.assertEqual(watch.checked_config(self.cfg), self.cfg)
        self.assertEqual(watch.checked_config(DEFAULT), DEFAULT)
        for key, pattern in (("heavy_commands", r"\bhead\b"), ("never_block", "swarm")):
            with self.subTest(preflight=pattern):
                self.cfg[key] = [*self.cfg[key], pattern]
                self._write_config()
                refused = self._run("preflight")
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn(repr(pattern), refused.stderr)
                self.cfg[key] = self.cfg[key][:-1]
        self._write_config()
        self.assertEqual(self._run("preflight").returncode, 0)

    def test_the_refuse_everything_mode_never_promises_that_teardown_still_runs(self):
        scripts = self.base / "skills" / "kvb-org-organize" / "scripts"
        shutil.copytree(WATCH.parent, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        self._stage("ok")
        self._broken_configs()[0][1]()
        for command in ("make compose-down", "ls -la"):
            with self.subTest(command=command):
                refused = subprocess.run(
                    [sys.executable, str(scripts / "watch.py"), "block"], capture_output=True, text=True, env=self._env(),
                    input=self._bash(command), check=False,
                )
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("every command is refused", refused.stderr)
                self.assertNotIn("Teardown commands still run", refused.stderr)

    def test_the_shipped_default_is_complete_and_samples_long_enough_for_a_swap_out_rate(self):
        watch = _load()
        self.assertIsNone(watch.missing(DEFAULT, watch.MEMORY_KEYS))
        self.assertGreaterEqual(DEFAULT["load_limits"]["sample_seconds"], watch.SWAP_SPAN[0])
        self.assertLessEqual(set(self.cfg), set(DEFAULT))
        for command in HEAVY_LIVE:
            with self.subTest(command=command):
                self.assertTrue(watch.heavy(command, DEFAULT, tuple(DEFAULT["never_block"]), None))

    def test_a_broken_config_uses_the_shipped_file_and_an_unreadable_one_refuses_every_command(self):
        watch = _load()
        watch.CONFIG = self.config
        self.config.write_text("{", encoding="utf-8")
        cfg, warning = watch.settled_config()
        self.assertEqual(cfg, DEFAULT)
        self.assertIn(str(SHIPPED), warning)
        watch.SHIPPED = self.base / "absent.json"
        cfg, warning = watch.settled_config()
        self.assertIn(str(watch.SHIPPED), warning)
        for command in ("ls -la", *HEAVY_LIVE):
            with self.subTest(command=command):
                self.assertTrue(watch.heavy(command, cfg, tuple(cfg["never_block"]), None))

    def test_admit_under_the_shipped_default_denies_at_psi_full_5_and_rates_swap_out_after_idle(self):
        watch = _load()
        watch.ROOT, watch.SWAP_OUT, watch.VMSTAT, watch.PAGE_BYTES = self.base, self.base / "swap-out.json", self.base / "vmstat", PAGE
        watch.CONFIG = self.config
        self.config.write_text("{", encoding="utf-8")
        cfg, _ = watch.settled_config()
        args = mock.Mock(kind="test-nostack", need_gb=None, command=["true"])
        out = io.StringIO()
        with mock.patch.object(watch, "admit_sample", return_value=(1.0, 1.0, CALM | {"psi_full": 5.0}, {})), \
                mock.patch.object(watch, "disk", return_value=(1e6, 2e6)), mock.patch.object(watch, "loaded", return_value=mock.Mock(admit=mock.Mock(return_value=None))), \
                contextlib.redirect_stdout(out):
            self.assertEqual(watch.cmd_admit(cfg, args), 3)
        self.assertIn("memory stage stop", out.getvalue())
        now = 1_800_000_000.0
        clock = [now]
        watch.SWAP_OUT.write_text(json.dumps({"readings": [[now - 1000, 1000]]}), encoding="utf-8")
        watch.VMSTAT.write_text("pswpout 1000\n", encoding="utf-8")

        def window(limits: dict) -> tuple[float, float]:
            clock[0] += limits["load_limits"]["sample_seconds"]
            return 10.0, 50.0

        with mock.patch.object(watch.time, "time", side_effect=lambda: clock[0]), \
                mock.patch.object(watch, "load", side_effect=window):
            _, _, sample, _ = watch.admit_sample(cfg)
        self.assertEqual(sample["swap_out_mb_min"], 0.0)

    def test_admit_and_status_on_a_broken_config_warn_and_use_the_built_in_limits(self):
        for name, make in self._broken_configs()[:1] + self._broken_configs()[-1:]:
            with self.subTest(config=name):
                self._reset_config()
                make()
                runs = [self._run("status"), self._run("admit", "--kind", "nosuch", "--", "true")]
                self.assertEqual(runs[0].returncode, 0, runs[0].stderr)
                self.assertTrue(runs[0].stdout.startswith("stage="), runs[0].stdout)
                self.assertEqual(runs[1].returncode, 3, runs[1].stderr)
                if name == "comma":
                    runs.append(self._run("admit", "--kind", "test-nostack", "--", "true"))
                    self.assertIn(runs[-1].returncode, (0, 3), runs[-1].stderr)
                    self.assertRegex(runs[-1].stdout, r"^(grant|deny): free .* memory stage ")
                for done in runs:
                    self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)
                    self.assertIn(str(self.config), done.stderr)
                    self.assertIn("built-in defaults", done.stderr)
        self._reset_config()

    def test_preflight_names_every_missing_memory_bound_and_passes_a_complete_or_absent_config(self):
        self.cfg["memory_limits"] = OLD_MEMORY
        self._write_config()
        refused = self._run("preflight")
        self.assertEqual(refused.returncode, 2)
        self.assertIn(
            "lacks memory_limits.warn.psi_some, memory_limits.warn.swap_out_mb_min, memory_limits.stop.swap_out_mb_min;",
            refused.stderr,
        )
        self.assertFalse(self.root.exists())
        self.cfg["memory_limits"] = LIVE_MEMORY
        self._write_config()
        self.assertEqual(self._run("preflight").returncode, 0)
        self.config.unlink()
        self.assertEqual(self._run("preflight").returncode, 0)

    def test_a_config_without_memory_limits_blocks_heavy_jobs_keeps_the_disk_watch_and_stops_commands(self):
        del self.cfg["memory_limits"]
        self.cfg["thresholds_gb"] = {"warn": 1e9, "stop": -1, "critical": -2}
        self._write_config()
        blocked = self._run("block", stdin=self._bash("make compose-deploy"))
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("lacks memory_limits", blocked.stderr)
        self.assertEqual(self._run("block", stdin=self._bash("ls")).returncode, 0)
        payload = json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit"})
        watched = self._run("watch", stdin=payload)
        self.assertEqual(watched.returncode, 0)
        self.assertIn("RESOURCE WARN", watched.stdout)
        self.assertIn("lacks memory_limits", watched.stdout)
        command = self._run("admit", "--need-gb", "0", "--", "true")
        self.assertEqual(command.returncode, 2)
        self.assertIn("lacks memory_limits", command.stderr)

    def test_a_memory_limit_missing_one_bound_names_it_and_blocks_heavy_jobs(self):
        del self.cfg["memory_limits"]["stop"]["psi_full"]
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self._write_config()
        blocked = self._run("block", stdin=self._bash("make compose-deploy"))
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("lacks memory_limits.stop.psi_full;", blocked.stderr)
        self.assertEqual(self._run("block", stdin=self._bash("ls")).returncode, 0)
        payload = json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit"})
        watched = self._run("watch", stdin=payload)
        self.assertEqual(watched.returncode, 0, watched.stderr)
        self.assertIn("lacks memory_limits.stop.psi_full", watched.stdout)

    def test_without_config_every_command_is_a_no_op(self):
        self.config.unlink()
        result = self._run("status")
        self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
