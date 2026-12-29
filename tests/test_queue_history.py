from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures
from stubs import free_memory

FIRST_ID, SECOND_ID, THIRD_ID, FOURTH_ID, FIFTH_ID, SIXTH_ID = (letter * 16 for letter in "abcdef")
REPO = "repo"
COMMAND = "echo one"
STEPS = "git pull && make orchestrator-install"
TOKEN = "tok-3f9a1c"
LIGHT_USE = 2.0
HEAVY_USE = 35.0
LAYERED = 6.0
BUDGET = {"ram": 75, "cpu": 100}
CFG = {"load_limits": {"mem_percent": 101, "cpu_percent": 101}, "light_kinds": ["test-nostack"], "budget_percent": BUDGET}
CLIENT_DIR = fixtures.REPO_ROOT / "orchestrator" / "client"
QUIET = "#!/bin/sh\nexit 0\n"
INSIDE = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/kvb-orchestrator-runner.service\n"
OUTSIDE = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-agent.scope\n"
NESTED = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/kvb-orchestrator-runner.service/agent\n"
LEGACY = "1:name=systemd:/user.slice/user-1000.slice/user@1000.service/app.slice/kvb-orchestrator-runner.service\n"
SUFFIXED = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/x-kvb-orchestrator-runner.service\n"
HARNESS = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('queue_rows', sys.argv[1])\n"
    "queue = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(queue)\n"
    "text = sys.argv[2]\n"
    "queue.hubrows.cgroup = lambda: text\n"
    "sys.argv = [sys.argv[1], *sys.argv[3:]]\n"
    "sys.exit(queue.main())\n"
)


def runs(signature: str, count: int, used: float, kind: str = "operator", start: int = 0) -> list[dict]:
    return [
        fixtures.history_row(start + n, kind=kind, signature=signature, mem_max=20.0 + used, cpu_max=10.0 + used, end=fixtures.NOW - 1000 + start + n)
        for n in range(count)
    ]


def program(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def client(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *argv], env={**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (CLIENT_DIR, CLIENT_DIR.parent)))},
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.enterContext(mock.patch.dict(os.environ, {
            "HOME": str(base / "home"), "AGENTS_COUNCIL_ROOT": str(base / "council"), "AGENTS_COUNCIL_CONFIG": str(base / "config.json"),
            "KVB_QUEUE_SYS": str(base / "no-sys"), **free_memory(base),
        }))
        self.queue = fixtures._load(fixtures.QUEUE)
        self.rows = self.queue.hubrows


class TestRowContract(Isolated):
    def test_the_queue_and_the_orchestrator_client_name_one_wrapper_command_and_approval_steps(self):
        named = client("-c", "import json, runner\nprint(json.dumps([runner.ROW_WRAPPER, runner.ROW_COMMAND]))")
        self.assertEqual(named.returncode, 0, named.stderr)
        self.assertEqual(json.loads(named.stdout), [self.rows.WRAPPER, self.rows.COMMAND])
        parsed = {step: client(str(CLIENT_DIR / self.rows.APPROVAL), step, "--help").returncode for step in (*self.rows.STEPS, "unknown-step")}
        self.assertEqual(parsed, {**dict.fromkeys(self.rows.STEPS, 0), "unknown-step": 2})


class TestRowLearning(Isolated):
    def setUp(self):
        super().setUp()
        self.script = str(self.rows.CLIENT / self.rows.APPROVAL)

    def row(self, argv: list[str], cgroup: str) -> str | None:
        with mock.patch.dict(os.environ, {self.rows.COMMAND: COMMAND}), mock.patch.object(self.rows, "cgroup", return_value=cgroup):
            return self.rows.command(argv)

    def names(self, command: str) -> tuple[str, ...]:
        return self.queue.signing.row_aliases(REPO, command, self.queue.watch, self.queue.history)

    def entry(self, command: str, kind: str = "operator", row: bool = True) -> dict:
        return {"id": f"{kind}-9", "kind": kind, "status": "waiting", "workdir": f"/nowhere/{REPO}", "cmd": f"{self.rows.WRAPPER} {THIRD_ID}",
                self.queue.ALIASES: list(self.names(command)), **({self.rows.ROW: True} if row else {})}

    def learned(self, rows: list[dict]) -> tuple[dict, dict]:
        return self.queue.history.learn(rows, fixtures.NOW, CFG)

    def test_a_hold_is_a_row_only_inside_the_runner_unit_whatever_its_environment_says(self):
        wrapper = [self.rows.WRAPPER, FIRST_ID]
        self.assertEqual([self.row(wrapper, text) for text in (INSIDE, OUTSIDE, NESTED, LEGACY, SUFFIXED, "")], [COMMAND, None, None, None, None, None])
        self.assertEqual([self.row(argv, INSIDE) for argv in ([*wrapper, "extra"], ["sh", "-c", COMMAND])], [None, None])

    def test_two_rows_of_one_command_share_one_signature_whatever_their_job_ids_and_every_step_signs_it(self):
        inside = [self.row([self.rows.WRAPPER, job_id], INSIDE) for job_id in (FIRST_ID, SECOND_ID)]
        self.assertEqual(self.names(inside[0]), self.names(inside[1]))
        self.assertNotEqual(self.names(STEPS), self.names("git pull"))
        self.assertEqual(self.names(STEPS), self.names("cd /x && git pull; make orchestrator-install"))
        wrapped = [self.queue.aliases(f"/nowhere/{REPO}", [self.rows.WRAPPER, job_id], None) for job_id in (FIRST_ID, SECOND_ID)]
        self.assertNotEqual(wrapped[0], wrapped[1])

    def test_code_a_row_runs_signs_by_its_steps_and_code_the_row_cannot_read_leaves_it_unsigned(self):
        same = {
            "bash -c 'git pull; make orchestrator-install'": "git pull; make orchestrator-install",
            "sh -c 'make deploy' _ test": "make deploy",
            "trap 'make test' EXIT; true": "make test; true",
            "source ./heavy.sh deploy": "bash ./heavy.sh deploy",
            ". ./heavy.sh": "bash ./heavy.sh",
            "eval make deploy": "make deploy",
            "bash <<< 'make deploy'": "make deploy",
            "bash <<'EOF'\nmake deploy\nEOF": "make deploy",
            "builtin source ./heavy.sh": "bash ./heavy.sh",
            "command . ./heavy.sh": "bash ./heavy.sh",
            "builtin eval make deploy": "make deploy",
            "coproc make deploy": "make deploy",
            "make 'a$b'": "make a\\$b",
        }
        for command, steps in same.items():
            with self.subTest(command=command):
                self.assertEqual(self.names(command), self.names(steps))
        for first, second in (
            ("source ./heavy.sh", "source ./light.sh"), ("source ./heavy.sh", "source ./heavy.sh deploy"), ("eval make deploy", "eval make test"),
            ("bash <<< 'make deploy'", "bash <<< 'make test'"), ("true", "bash ./true"), ("true", "./true"), ("true", "source ./true"),
            ("make --file Makefile.x deploy", "make --file Makefile.x test"), ("echo caf\udce9", "echo caf\xe9"),
            ("coproc make deploy", "coproc make test"), ("builtin source ./heavy.sh", "builtin source ./light.sh"),
            ("builtin eval make deploy", "builtin eval make test"), ("bash -c 'source ./heavy.sh'", "bash -c 'source ./light.sh'"),
        ):
            with self.subTest(first=first, second=second):
                one, other = self.names(first), self.names(second)
                self.assertEqual((len(one), len(other)), (1, 1))
                self.assertNotEqual(one, other)
        for command in (
            "sh -c 'make \"$1\"' _ deploy", "bash -c 'shift; make $@' _ x deploy", "python3 -c 'print(1)'", "perl -e 'print 1'", "node -e 1",
            "ruby -e 1", "python3 - <<'EOF'\nprint(1)\nEOF", "echo 'make deploy' | bash", "set -- deploy; make \"$1\"",
            "f() { make \"$2\"; }; f x deploy", "T=deploy; make \"$T\"", "read t <<< deploy; make $t", "X='make deploy'; eval \"$X\"",
            "make \"$(printf %s deploy)\"", "make `printf deploy`", "bash -c 'make ${!a}' _ deploy", "bash -c 'make ${BASH_ARGV[0]}' _ deploy",
            "make \\' $T \\'", "source <(echo make deploy)", ". <(curl x)", "source -- ./heavy.sh", "source", "BASH_ENV=./heavy.sh bash -c true",
            "env BASH_ENV=./heavy.sh bash light.sh", "export ENV=./heavy.sh; sh -c true", "bash kvbherestring true", "bash kvbheredoc74727565",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.names(command), ())

    def test_a_row_without_a_step_or_that_cannot_be_split_gets_no_alias_and_books_like_a_row_never_run(self):
        for command in ("", "cd /x", "make deploy; echo $'don\\'t'", "bash -c 'make deploy \"'"):
            with self.subTest(command=command):
                self.assertEqual(self.names(command), ())
        signatures, kinds = self.learned(runs(f"{REPO}: make deploy", 5, HEAVY_USE))
        unsigned = {**self.entry(COMMAND), self.queue.ALIASES: []}
        self.assertEqual(self.queue.need_of(CFG, unsigned, signatures, kinds), self.queue.need_of(CFG, self.entry("never ran"), signatures, kinds))

    def test_a_row_whose_command_ran_five_times_books_that_command_s_share_and_not_its_kind_s(self):
        [alias] = self.names(COMMAND)
        signatures, kinds = self.learned([*runs(f"{REPO}: make deploy", 5, HEAVY_USE), *runs(alias, 5, LIGHT_USE, start=10)])
        self.assertEqual(self.queue.footprint(self.entry(COMMAND), signatures, kinds), {"ram": LIGHT_USE, "cpu": LIGHT_USE})

    def test_a_row_whose_command_ran_fewer_than_five_times_books_the_layered_kind_share(self):
        [alias] = self.names(COMMAND)
        signatures, kinds = self.learned([*runs(f"{REPO}: make deploy", 3, HEAVY_USE), *runs(alias, 4, LIGHT_USE, start=10)])
        self.assertEqual(self.queue.footprint(self.entry(COMMAND), signatures, kinds), {"ram": LAYERED, "cpu": LAYERED})

    def test_an_unlearned_operator_kind_books_a_row_on_the_learned_light_kind_and_else_on_the_budget(self):
        signatures, kinds = self.learned(runs(f"{REPO}: true", 5, LIGHT_USE, kind="test-nostack"))
        self.assertEqual(self.queue.need_of(CFG, self.entry(COMMAND), signatures, kinds), {"ram": LIGHT_USE, "cpu": LIGHT_USE})
        self.assertEqual(self.queue.need_of(CFG, self.entry(COMMAND), {}, {}), {"ram": 75, "cpu": 100})
        for entry in (self.entry(COMMAND, row=False), self.entry(COMMAND, kind="deploy")):
            with self.subTest(kind=entry["kind"], row=self.rows.ROW in entry):
                self.assertEqual(self.queue.need_of(CFG, entry, signatures, kinds), {"ram": 75, "cpu": 100})

    def test_only_request_commit_and_verify_of_the_installed_client_s_approval_py_count_as_card_steps(self):
        steps, script = self.rows.approval_steps, self.script
        shipped = CLIENT_DIR / self.rows.APPROVAL
        for command in (f"python3 {script} request --port 8737 --title 'feat: x; a > b'", f"cd /r && python3 {script} commit --port 8737",
                        "python3 ~/.local/share/kvb-orchestrator/client/approval.py verify 3", f"  python3 {script} request  "):
            with self.subTest(command=command):
                self.assertTrue(steps(command, self.queue.watch))
        for command in (f"python3 {script} status", f"python3 {script}", f"python3 {shipped} request", f"{script} verify 3",
                        f"/usr/bin/python3 {script} request", f"python {script} request", "python3 approval.py request",
                        f"python3 {script}/../approval.py request", f"python3 {script} request && make compose-deploy",
                        f"python3 {script} request $(make deploy)", f"PYTHONPATH=/x python3 {script} request", f"sudo python3 {script} request",
                        f"python3 {script} request &", f"python3 {script} request <<EOF\nx\nEOF", "cd /r", f"LANG=C python3 {script} request",
                        "python3 '~/.local/share/kvb-orchestrator/client/approval.py' verify 3", "python3 \\~/.local/share/kvb-orchestrator/client/approval.py verify 3",
                        f"python3 -IX {script} request", f"python3 -I {script} request", f"time python3 {script} request",
                        f"python3 {script} request > ~/.bashrc", f"python3 {script} request --title $'x\\' ;touch y'",
                        f"\x1cpython3 {script} request", f"python3 {script} request\x0b;touch y", f"python3 {script} request\x85",
                        f"python3\t{script}\trequest", f"python3 {script} request\n", f"python3 {script} request --title a\x1fb"):
            with self.subTest(command=command):
                self.assertFalse(steps(command, self.queue.watch))


class TestSeedRam(Isolated):
    SEEDED = 40.0
    HELD = f"{REPO}: review.py held-base"

    def entry(self, seeded: bool) -> dict:
        return {"id": "test-9", "kind": "test", "status": "waiting", "workdir": f"/nowhere/{REPO}", "cmd": "python3 review.py held-base",
                self.queue.ALIASES: [self.HELD], **({self.queue.parts["common"].SEED: self.SEEDED} if seeded else {})}

    def footprint(self, seeded: bool, rows: list[dict]) -> dict:
        signatures, kinds = self.queue.history.learn(rows, fixtures.NOW, CFG)
        return self.queue.parts["load"].footprint(self.entry(seeded), signatures, kinds)

    def test_a_seeded_hold_books_its_seed_ram_until_its_signature_is_learned(self):
        kind_only = runs(f"{REPO}: make test", 5, LIGHT_USE, kind="test")
        self.assertEqual(self.footprint(True, kind_only)["ram"], self.SEEDED)
        learned = [*kind_only, *runs(self.HELD, 5, HEAVY_USE, kind="test", start=10)]
        self.assertEqual(self.footprint(True, learned), self.footprint(False, learned))
        self.assertNotEqual(self.footprint(True, learned)["ram"], self.SEEDED)

    def test_seed_gb_and_max_gb_are_stored_as_their_share_of_memtotal(self):
        meminfo = Path(os.environ["HOME"]) / "meminfo"
        meminfo.parent.mkdir(parents=True, exist_ok=True)
        meminfo.write_text(f"MemTotal: {100 * 1024 * 1024} kB\nMemAvailable: 1 kB\n", encoding="utf-8")
        bounds, common = self.queue.parts["holder"].ram_bounds, self.queue.parts["common"]
        with mock.patch.object(self.queue.watch, "MEMINFO", meminfo):
            self.assertEqual(bounds(20.0, None), {common.SEED: 20.0})
            self.assertEqual(bounds(20.0, 30.0), {common.SEED: 20.0, common.CAP_RAM: 30.0})
        self.assertEqual(bounds(None, None), {})

    def test_a_seeded_hold_books_its_learned_subkind_layer_instead_of_the_seed(self):
        reviews = [{**row, self.queue.history.SUBKIND: "test/review"} for row in runs("other: review.py held-base", 5, LIGHT_USE, kind="test")]
        entry = {**self.entry(True), self.queue.history.SUBKIND: "test/review"}
        signatures, kinds = self.queue.history.learn(reviews, fixtures.NOW, CFG)
        self.assertEqual(self.queue.parts["load"].footprint(entry, signatures, kinds)["ram"], LIGHT_USE)
        self.assertEqual(self.queue.parts["load"].footprint({**entry, self.queue.history.SUBKIND: "test/e2e"}, signatures, kinds)["ram"], self.SEEDED)

    def test_negative_control_without_a_seed_the_unlearned_signature_books_its_kind_share(self):
        kind_only = runs(f"{REPO}: make test", 5, LIGHT_USE, kind="test")
        self.assertNotEqual(self.footprint(False, kind_only)["ram"], self.SEEDED)


class TestRowHolds(unittest.TestCase):
    write_config = fixtures.Commands.write_config
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.cfg["slot_need_gb"] = {**self.cfg["slot_need_gb"], "test-nostack": 0}
        self.cfg["light_kinds"] = ["test-nostack"]
        self.write_config()
        shell = program(self.base / "shell", QUIET)
        self.approval = fixtures._load(fixtures.QUEUE).hubrows.CLIENT / "approval.py"
        self.env.update({"KVB_ROW_SHELL": str(shell), "KVB_ROW_PATH": "/usr/bin:/bin", "PATH": f"{CLIENT_DIR}:{self.env['PATH']}"})

    def row(self, kind: str, job_id: str, command: str, cgroup: str = INSIDE) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", HARNESS, str(fixtures.QUEUE), cgroup, "hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--", "runner-row", job_id],
            cwd=self.base, env={**self.env, "KVB_ROW_COMMAND": command}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False,
        )

    def signatures(self) -> list[str]:
        text = self.history_file.read_text(encoding="utf-8") if self.history_file.exists() else ""
        return [json.loads(line)["signature"] for line in text.splitlines()]

    def test_rows_inside_the_runner_unit_learn_by_their_command_and_the_same_environment_outside_by_its_own_argv(self):
        for job_id, command, cgroup in ((FIRST_ID, COMMAND, INSIDE), (SECOND_ID, COMMAND, INSIDE), (THIRD_ID, STEPS, INSIDE),
                                        (FOURTH_ID, "git pull", INSIDE), (FIFTH_ID, COMMAND, OUTSIDE), (SIXTH_ID, "cd /x", INSIDE)):
            with self.subTest(job_id=job_id, cgroup=cgroup):
                done = self.row("deploy", job_id, command, cgroup)
                self.assertEqual(done.returncode, 0, done.stderr)
        first, second, steps, pull, outside = self.signatures()
        self.assertEqual(first, second)
        self.assertNotIn(steps, (first, pull))
        self.assertNotIn(outside, (first, second))

    def test_an_approval_step_holds_as_a_light_run_only_inside_the_unit_and_a_refusal_never_shows_the_row(self):
        request, status = (f"python3 {self.approval} {step} --port 1 --title {TOKEN}" for step in ("request", "status"))
        self.assertEqual(self.row("test-nostack", FIRST_ID, request).returncode, 0)
        refused = self.row("test-nostack", SECOND_ID, status)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertNotIn(TOKEN, refused.stderr)
        self.assertEqual(self.row("test-nostack", THIRD_ID, request, OUTSIDE).returncode, 2)
        self.assertEqual((len(self.signatures()), self.entries()), (1, []))


if __name__ == "__main__":
    unittest.main()
