from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import (
    LOGIN_SHELL_STUB,
    OPERATOR,
    REPO_ROOT,
    bare_proof,
    own_scratch,
    runner,
)
from kvb_orchestrator.jobs import blocked_reasons, queue_waits, row_queue, runner_job
from kvb_orchestrator.tasks import queue_row
from stubs import STUBS, cool_sys, free_memory, stub
from test_hub_queue_overlay import NEW_QUEUE, fake_queue
from test_hub_runner_restart import FakeHub

QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
HEAVY = "a" * 16
LIGHT = "b" * 16
BARE = {"command": "true", "directory": "/"}
TOKEN = "ghp_row279secretvalue"
OPEN_MEMORY = {"available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9}


class TestKind(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "council"
        self.root.mkdir()
        sessions = self.base / "home" / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.base / "home"), "AGENTS_COUNCIL_ROOT": str(self.root), "CLAUDE_CODE_SESSION_ID": "s1"}

    def add(self, slug: str, command: str, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), "add", slug, "--dir", str(self.base), "--command", command, "--reason", "r", *flags],
                              capture_output=True, text=True, env=self.env, check=False)

    def kind(self, slug: str) -> str | None:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[f"operator/{slug}"].get("queue_kind")

    def test_a_light_command_is_stored_as_the_light_kind_whatever_kind_names(self):
        for slug, flags in (("lint", ()), ("named", ("--kind", "operator"))):
            with self.subTest(slug=slug):
                done = self.add(slug, "grep -rn TODO .", "--check", "manual", *flags)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.kind(slug), "test-nostack")

    def test_a_heavy_command_without_kind_is_refused_with_the_reason_and_kept_with_one(self):
        refused = self.add("push", "git push", "--check", "manual")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("--kind is required: watch.light() does not accept 'git push' as a light run", refused.stderr)
        self.assertFalse((self.root / "rasci.json").exists())
        added = self.add("push", "git push", "--check", "manual", "--kind", "operator")
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertEqual(self.kind("push"), "operator")

    def test_a_light_kind_for_a_heavy_command_a_kind_outside_the_config_and_no_word_are_refused(self):
        config = self.base / "config.json"
        config.write_text(json.dumps({"slot_need_gb": {"operator": 1, "test-nostack": 0}, "light_kinds": ["test-nostack"]}), encoding="utf-8")
        self.env["AGENTS_COUNCIL_CONFIG"] = str(config)
        for kind, words in (("test-nostack", "is a light kind"), ("deploy", "is no key of slot_need_gb"), ("two words", "is no queue kind")):
            with self.subTest(kind=kind):
                done = self.add("push", "git push", "--check", "manual", "--kind", kind)
                self.assertEqual(done.returncode, 2)
                self.assertIn(words, done.stderr)

    def test_decision_and_terminal_rows_which_the_runner_never_runs_need_no_kind(self):
        decision = self.add("pick", "decide: keep it", "--check", "decision", "--option", "Yes=keep", "--option", "No=drop")
        terminal = self.add("reboot", "sudo reboot", "--check", "manual")
        self.assertEqual((decision.returncode, terminal.returncode), (0, 0), decision.stderr + terminal.stderr)
        self.assertEqual((self.kind("pick"), self.kind("reboot")), (None, None))


class TestHeld(unittest.TestCase):
    def setUp(self):
        self.host = runner.Host("/bin/sh", operator=None, council=Path("/council"), markers=Path("/markers"), queue=Path("/skills/queue.py"))
        self.prepared = runner.desktop.Prepared(f"git push https://x:{TOKEN}@example.org/repo", {"PATH": "/usr/bin", "CLAUDE_CODE_SESSION_ID": "s9"})

    def test_the_hold_argv_names_the_row_slug_only_and_the_command_travels_in_the_environment(self):
        argv, env = runner.held({"id": HEAVY, "task": "operator/push", "queue_kind": "operator", "session": "sid-1", **BARE}, self.host, self.prepared)
        self.assertEqual(argv, [sys.executable, "-I", "-B", "/skills/queue.py", "hold", "--kind=operator", "--task=operator/push", "--session=sid-1", "--", "runner-row", HEAVY])
        self.assertFalse([word for word in argv if TOKEN in word])
        self.assertEqual((env[runner.ROW_COMMAND], env[runner.ROW_SHELL], env[runner.ROW_PATH]), (self.prepared.command, "/bin/sh", "/usr/bin"))
        self.assertEqual((env["PATH"], env["AGENTS_COUNCIL_ROOT"], "CLAUDE_CODE_SESSION_ID" in env), (f"{runner.ROW_DIR}/held:/usr/bin", "/council", False))
        bare, _ = runner.held({"id": HEAVY, "task": "operator/push", "queue_kind": "operator", **BARE}, self.host, self.prepared)
        self.assertIn("--session=Operator", bare)

    def test_the_hold_names_the_stated_disk_need_and_a_job_with_another_kind_of_need_is_refused(self):
        row = {"id": HEAVY, "task": "operator/clean", "queue_kind": "operator", **BARE}
        for need in (0, 5):
            with self.subTest(need=need):
                self.assertEqual(runner.held({**row, "need_gb": need}, self.host, self.prepared)[0][-4:], [f"--need-gb={need}", "--", "runner-row", HEAVY])
        for wrong in (-1, 0.0, "0", True):
            with self.subTest(wrong=wrong):
                self.assertTrue(runner.held({**row, "need_gb": wrong}, self.host, self.prepared).startswith("refused: "))

    def test_a_row_without_a_kind_or_with_a_misread_kind_session_or_id_is_refused_and_no_queue_runs_it_unqueued(self):
        row = {"id": HEAVY, "task": "operator/push", "queue_kind": "operator"}
        self.assertEqual(runner.held({**row, "queue_kind": None}, self.host, self.prepared), runner.UNKINDED)
        for changed in ({"queue_kind": "-x"}, {"session": "a\nb"}, {"id": "../x"}):
            with self.subTest(changed=changed):
                self.assertTrue(runner.held({**row, **changed}, self.host, self.prepared).startswith("refused: "))
        self.assertEqual(runner.held(row, self.host._replace(queue=None), self.prepared), (["/bin/sh", "-ic", self.prepared.command], self.prepared.env))

    def test_a_wrapper_without_the_comparison_put_in_place_while_a_row_waits_never_runs_it(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runner, "ROW_DIR", Path(tmp)):
            stub(LOGIN_SHELL_STUB, Path(tmp) / runner.ROW_WRAPPER)
            argv, env = runner.held({"id": HEAVY, "task": "operator/push", "queue_kind": "operator", **BARE}, self.host, self.prepared)
            with self.assertRaises(FileNotFoundError):
                subprocess.run(argv[argv.index("--") + 1 :], env=env, check=False)

    def test_the_wrapper_runs_the_command_with_the_row_path_and_drops_its_variables(self):
        wrapper = runner.ROW_DIR / "held" / runner.ROW_WRAPPER
        self.assertTrue(os.access(wrapper, os.X_OK))
        with tempfile.TemporaryDirectory() as tmp:
            shell = stub(LOGIN_SHELL_STUB, Path(tmp) / "shell")
            env = {runner.ROW_COMMAND: 'printf "%s|%s" "${KVB_ROW_COMMAND-unset}" "$PATH"', runner.ROW_SHELL: str(shell), runner.ROW_PATH: "/usr/bin:/bin", "PATH": f"{runner.ROW_DIR}/held:/usr/bin:/bin"}
            done = subprocess.run([runner.ROW_WRAPPER, HEAVY], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (0, "unset|/usr/bin:/bin"), done.stderr)


class TestRowsSideBySide(unittest.TestCase):
    def setUp(self):
        own_scratch(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.log = self.base / "queue.log"
        self.done = self.base / "light.done"
        self.host = runner.Host(shell=str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=self.base, markers=self.base / runner.MARKERS,
                                session=dict, queue=stub("hub/runner/queue.py", self.base / "queue.py"))
        self.trust = runner.verifier.Trust(approvers=self.base / "approvers.json", replay=self.base / "replay.json", origin="http://localhost:1")
        self.enterContext(mock.patch.dict(os.environ, {"STUB_QUEUE_LOG": str(self.log)}))
        self.enterContext(mock.patch.object(runner.shown_files, "settled", side_effect=lambda path, _: runner.filemarks.mark_of(path, False)))

    def hub(self, jobs: list[dict]) -> FakeHub:
        hub = FakeHub(jobs, 200)
        threading.Thread(target=hub.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(hub.server_close)
        self.addCleanup(hub.shutdown)
        return hub

    def job(self, job_id: str, task: str, command: str, kind: str) -> dict:
        return {"id": job_id, "task": task, "command": command, "directory": str(self.base), "sha256": "", "shown": None, "proof": bare_proof(task), "queue_kind": kind, "session": "sid-1"}

    def cycle(self, hub: FakeHub, rows: runner.Rows | None = None) -> None:
        forged = runner.Forge(sample=None, gh=None, audit=self.base / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        with mock.patch.object(runner, "refusal", return_value=None), mock.patch.object(runner.shown_files, "marks_of", return_value=[]):
            runner.cycle(runner.hub_api.base_url(hub.server_address[1]), self.trust, scripts, self.host, forged, rows)

    def test_a_light_row_runs_beside_a_running_heavy_row_each_held_by_its_slug(self):
        heavy = self.job(HEAVY, "operator/gate", f"{sys.executable} {STUBS / 'hub' / 'runner' / 'row-await.py'} {self.done} 15", "test")
        light = self.job(LIGHT, "operator/lint", f"touch {self.done} # {TOKEN}", "test-nostack")
        hub = self.hub([heavy, light])
        self.cycle(hub)
        finals = {job_id: body for job_id, body in hub.reports if body["code"] is not None or body["refused"]}
        self.assertEqual((finals[HEAVY]["code"], finals[LIGHT]["code"]), (0, 0), finals)
        held = sorted((json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()), key=lambda call: call["argv"][-1])
        self.assertEqual([call["argv"] for call in held], [
            ["hold", "--kind=test", "--task=operator/gate", "--session=sid-1", "--", "runner-row", HEAVY],
            ["hold", "--kind=test-nostack", "--task=operator/lint", "--session=sid-1", "--", "runner-row", LIGHT],
        ])
        self.assertEqual([call["row"] for call in held], [True, True])
        self.assertNotIn(TOKEN, self.log.read_text(encoding="utf-8"))
        self.assertEqual(list(self.host.markers.iterdir()), [])

    def test_a_row_past_the_thread_cap_stays_queued_at_the_hub(self):
        rows, release = runner.Rows(1), threading.Event()
        rows.start(release.wait)
        hub = self.hub([self.job(LIGHT, "operator/lint", "true", "test-nostack")])
        self.cycle(hub, rows)
        self.assertNotIn(("POST", f"/api/runner/{LIGHT}/claim"), hub.seen)
        release.set()
        rows.join()
        self.cycle(hub, rows)
        rows.join()
        self.assertIn(("POST", f"/api/runner/{LIGHT}/claim"), hub.seen)

    def asleep(self, rows: runner.Rows, told: threading.Event, release: threading.Event) -> None:
        rows.park(True)
        told.set()
        release.wait()

    def test_rows_that_wait_free_their_places_but_not_without_an_end(self):
        rows, release = runner.Rows(1), threading.Event()
        self.addCleanup(rows.join)
        self.addCleanup(release.set)
        for number in range(1 + runner.ASLEEP):
            self.assertTrue(rows.free(), number)
            told = threading.Event()
            rows.start(functools.partial(self.asleep, rows, told, release))
            told.wait()
        self.assertFalse(rows.free())


class TestQueueStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "council"
        self.root.mkdir()
        home = self.base / "home"
        home.mkdir()
        config = self.base / "config.json"
        config.write_text(json.dumps({
            "disk": str(self.base), "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0}, "projection_minutes": 30,
            "slot_need_gb": {"test": 0.001, "test-nostack": 0},
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1, "band_low": 99, "band_high": 100, "swap_used_percent": 101, "swap_out_mb_min": 1e9, "editor_gb": 1e6},
            "budget_percent": {"ram": 75, "cpu": 100}, "memory_limits": {stage: OPEN_MEMORY for stage in ("warn", "stop")},
            "heavy_commands": ["^make compose-deploy"], "never_block": ["^make compose-down"], "light_kinds": ["test-nostack"], "exclusive_kinds": ["test"],
        }), encoding="utf-8")
        (self.root / "rasci.json").write_text(json.dumps({task: {"roles": {}, "status": "queued"} for task in ("operator/push", "operator/lint")}), encoding="utf-8")
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "AGENTS_COUNCIL_ROOT": str(self.root), "AGENTS_COUNCIL_CONFIG": str(config), "GIT_CEILING_DIRECTORIES": str(self.base.parent),
               "KVB_QUEUE_SYS": str(cool_sys(self.base)), **free_memory(self.base)}
        self.enterContext(mock.patch.dict(os.environ, env, clear=True))
        own_scratch(self)
        self.enterContext(mock.patch.object(runner.shown_files, "settled", side_effect=lambda path, _: runner.filemarks.mark_of(path, False)))
        self.host = runner.Host(shell=str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=self.root, markers=self.base / runner.MARKERS, session=dict, queue=QUEUE)

    def run_row(self, job_id: str, task: str, command: str, kind: str, directory: Path | None = None) -> tuple[int | None, str]:
        reports: list[dict] = []
        row = {"id": job_id, "task": task, "command": command, "directory": str(directory or self.base), "queue_kind": kind, "session": "sid-1"}
        code = runner.execute(row, self.host, reports.append)
        return code, reports[-1]["output"]

    def test_a_row_with_a_token_in_its_argv_leaves_neither_queue_json_nor_the_list_holding_it(self):
        seen, listed = self.base / "seen.json", self.base / "listed.json"
        command = f'cp "$AGENTS_COUNCIL_ROOT"/queue.jso[n] {seen} && {sys.executable} {QUEUE} list --json > {listed} && echo {TOKEN}'
        code, output = self.run_row(HEAVY, "operator/push", command, "test")
        self.assertEqual(code, 0, output)
        self.assertIn(TOKEN, output)
        kept = self.base / "home" / ".local" / "state" / "agents-council" / "queue-history.jsonl"
        for path in (seen, listed, self.root / "queue.json", self.root / "queue-history.jsonl", kept):
            with self.subTest(path=path.name):
                self.assertNotIn(TOKEN, path.read_text(encoding="utf-8") if path.exists() else "")
        self.assertEqual([entry["cmd"] for entry in json.loads(seen.read_text(encoding="utf-8"))["entries"]], [f"runner-row {HEAVY}"])
        self.assertEqual([(row["cmd"], row["task"]) for row in json.loads(listed.read_text(encoding="utf-8"))], [(f"runner-row {HEAVY}", "operator/push")])

    def test_the_queue_checks_a_light_row_by_its_real_command(self):
        cgroups = {
            "inside": "0::/user.slice/user-1000.slice/user@1000.service/app.slice/kvb-orchestrator-runner.service\n",
            "outside": "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-agent.scope\n",
        }
        held = {name: self.base / f"queue-{name}.py" for name in cgroups}
        for name, text in cgroups.items():
            held[name].write_text(
                "import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('queue_row', {str(QUEUE)!r})\n"
                "queue = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(queue)\n"
                f"queue.hubrows.cgroup = lambda: {text!r}\n"
                "sys.exit(queue.main())\n",
                encoding="utf-8",
            )
        self.host = self.host._replace(queue=held["inside"])
        self.assertEqual(self.run_row(LIGHT, "operator/lint", "true", "test-nostack")[0], 0)
        code, output = self.run_row(LIGHT, "operator/lint", f"git push origin {TOKEN}", "test-nostack")
        self.assertEqual(code, 2, output)
        self.assertNotIn("git push", output)
        self.assertNotIn(TOKEN, output)
        self.host = self.host._replace(queue=held["outside"])
        code, output = self.run_row(LIGHT, "operator/lint", "true", "test-nostack")
        self.assertEqual(code, 2, output)


class TestRowView(unittest.TestCase):
    def test_queue_waits_keeps_the_first_waiting_job_per_task(self):
        listed = [
            {"id": "q-1", "status": "active", "task": "operator/push", "position": "run", "waited_s": 1, "reason": ""},
            {"id": "q-2", "status": "waiting", "task": "operator/push", "position": 2, "waited_s": 60, "reason": "waits in line behind q-1"},
            {"id": "q-3", "status": "waiting", "task": "operator/push", "position": 3, "waited_s": 5, "reason": ""},
            {"id": "q-4", "status": "waiting", "task": None, "position": 4, "waited_s": 5, "reason": ""},
        ]
        self.assertEqual(queue_waits(listed), {"operator/push": {"position": 2, "waited_s": 60, "reason": "waits in line behind q-1"}})
        self.assertEqual(queue_waits(None), {})

    def test_a_running_row_the_queue_holds_back_names_its_position_and_one_it_granted_runs(self):
        now = 10_000.0
        jobs = [{"task": "operator/push", "status": "running", "created_ts": 9_000.0, "started": 9_700.0}, {"task": "operator/lint", "status": "running", "created_ts": 9_000.0, "started": 9_400.0}]
        waits = {"operator/push": {"position": 2, "waited_s": 300, "reason": "waits in line behind q-1"}}
        reasons = blocked_reasons(jobs, now, waits)
        self.assertEqual(reasons["operator/push"], "Waits in the queue at position 2 for 5 min (waits in line behind q-1); it starts when the queue grants it, and its result comes in Waits on Operator.")
        self.assertEqual(reasons["operator/lint"], "The hub runner runs it for 10 min; its result comes in Waits on Operator.")

    def test_the_job_carries_the_rows_queue_kind_and_session_to_the_runner(self):
        self.assertEqual(row_queue({"queue_kind": "operator", "sessions": {"Skills": "sid-1"}}), {"queue_kind": "operator", "session": "sid-1"})
        self.assertEqual(row_queue({"sessions": ["x"], "queue_kind": 5}), {})
        record = {"id": HEAVY, "task": "operator/push", "command": "git push", "directory": "/r", "sha256": "", "proof": None}
        self.assertEqual({key: runner_job({**record, "queue_kind": "operator", "session": "sid-1"}).get(key) for key in ("queue_kind", "session")}, {"queue_kind": "operator", "session": "sid-1"})
        self.assertNotIn("queue_kind", runner_job(record))
        self.assertEqual([row_queue({"need_gb": need}) for need in (0, 5, None, -1, 0.0, True)], [{"need_gb": 0}, {"need_gb": 5}, {}, {}, {}, {}])
        self.assertEqual([runner_job({**record, "need_gb": need}).get("need_gb") for need in (0, 5)], [0, 5])

    def test_a_hub_row_queue_card_is_titled_by_its_row_never_by_a_command(self):
        entry = {"id": "test-7", "kind": "test", "task": "operator/push", "workdir": "/r", "status": "waiting", "cmd": f"runner-row {HEAVY}"}
        self.assertEqual(queue_row(entry, 0.0, [])["title"], "Hub row operator/push")
        self.assertEqual(queue_row({**entry, "cmd": "make test"}, 0.0, [])["title"], "make test")


class TestRowViewOnTheHub(HubCase):
    def test_the_inbox_row_shows_its_queue_position_and_the_board_its_queue_entry(self):
        now = time.time()
        row = {"title": "git push", "workdir": "/r", "description": "push", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "operator", "sessions": {"Skills": "sid-1"}}
        entry = {"id": "operator-7", "kind": "operator", "task": "operator/push", "workdir": "/r", "session": "sid-1", "name": "Skills", "status": "waiting", "enqueued": now - 60, "cmd": f"runner-row {HEAVY}"}
        self.write_council({"rasci.json": {"operator/push": row}, "queue.json": {"seq": 7, "entries": [entry]}})
        listed = [{"id": "operator-7", "position": 2, "status": "waiting", "task": "operator/push", "kind": "operator", "reason": "waits in line behind test-3", "waited_s": 60}]
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-queue", NEW_QUEUE, listed)
        fields = {"task": "operator/push", "command": "git push", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": ""}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": now - 120, "started": now - 120, "finished": None, "dismissed": False})
        state = self.snapshot()
        inbox = {item["id"]: item for item in state["inbox"] if item["kind"] == "operator"}
        self.assertTrue(inbox["operator/push"]["blocked"].startswith("Waits in the queue at position 2 for 2 min (waits in line behind test-3)"), inbox["operator/push"])
        cards = {task["task"]: task for task in state["tasks"]}
        self.assertEqual((cards["queue/operator-7"]["title"], cards["queue/operator-7"]["queue"]["parent"]), ("Hub row operator/push", "operator/push"))
        self.assertEqual([(job["id"], job["position"], job["task"]) for job in state["queue_jobs"]], [("operator-7", 2, "operator/push")])


if __name__ == "__main__":
    unittest.main()
