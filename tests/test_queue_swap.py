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

SWAPGATE = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "swapgate.py"
EDITOR = "app-code-oss-4242.scope"
GB = 1e9


def meminfo(used_percent: float) -> str:
    total = 1_000_000
    return f"MemTotal: 16000000 kB\nMemAvailable: 12000000 kB\nSwapTotal: {total} kB\nSwapFree: {int(total * (100 - used_percent) / 100)} kB\n"


class ProcCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.proc, self.root = self.base / "proc", self.base / "council"
        self.proc.mkdir()
        self.root.mkdir()
        self.enterContext(mock.patch.dict(os.environ, {"KVB_PROC_ROOT": str(self.proc), "KVB_CGROUP_ROOT": str(self.base / "cgroup")}))
        self.gate = fixtures._load(SWAPGATE)
        self.swap(0)

    def swap(self, used_percent: float) -> None:
        (self.proc / "meminfo").write_text(meminfo(used_percent), encoding="utf-8")

    def pages(self, count: int) -> None:
        (self.proc / "vmstat").write_text(f"nr_free_pages 1\npswpin 0\npswpout {count}\n", encoding="utf-8")

    def reading(self, now: float = fixtures.NOW, cfg: dict | None = None):
        return self.gate.read(self.root, cfg or {"load_limits": {}}, now)


class TestSwapLines(ProcCase):
    def test_at_75_percent_swap_used_every_waiting_job_holds_naming_swap_and_at_60_none_does(self):
        self.swap(75)
        jobs = [fixtures.job(1), fixtures.job(2, status="active")]
        held = self.gate.held(jobs, self.reading(), lambda e: 0.1, lambda e: 0)
        self.assertEqual(list(held), ["j1"])
        text, alone = held["j1"]
        self.assertTrue(text.startswith("swap hold: swap used 75 %, above 70 %"), text)
        self.assertTrue(alone)
        self.swap(60)
        self.assertEqual(self.gate.held(jobs, self.reading(), lambda e: 0.1, lambda e: 0), {})

    def test_the_swap_line_comes_from_load_limits(self):
        self.swap(75)
        self.assertEqual(self.reading(cfg={"load_limits": {"swap_used_percent": 80}}).swap, [])
        self.assertNotEqual(self.reading(cfg={"load_limits": {"swap_used_percent": 50}}).swap, [])

    def test_two_swap_out_samples_a_minute_apart_with_1_5_gb_hold_the_next_grant_one_alone_does_not(self):
        step = int(1.5 * GB / os.sysconf("SC_PAGE_SIZE"))
        self.pages(1000)
        self.assertEqual(self.reading(fixtures.NOW).swap, [])
        self.pages(1000 + step)
        one = self.reading(fixtures.NOW + 60)
        self.assertEqual(one.swap, [])
        self.assertGreaterEqual(one.rate, 1000)
        self.pages(1000 + 2 * step)
        two = self.reading(fixtures.NOW + 120)
        self.assertEqual(len(two.swap), 1)
        self.assertIn("swap-out", two.swap[0])
        self.assertEqual(list(self.gate.held([fixtures.job(1)], two, lambda e: 0.1, lambda e: 0)), ["j1"])

    def test_negative_control_a_calm_swap_out_never_holds(self):
        for at, count in ((0, 1000), (60, 1010), (120, 1020)):
            self.pages(count)
            calm = self.reading(fixtures.NOW + at)
        self.assertEqual(calm.swap, [])

    def test_list_and_controls_name_the_line_while_it_holds(self):
        self.swap(75)
        found = self.gate.summary(self.reading())
        self.assertEqual((found["used"], found["lines"]["swap_used_percent"], len(found["holding"])), (75.0, 70.0, 1))
        self.assertTrue(self.gate.headline(self.reading()).endswith("no new grant, running jobs go on"))
        self.swap(10)
        self.assertIsNone(self.gate.headline(self.reading()))


class TestEditorLine(ProcCase):
    def setUp(self):
        super().setUp()
        scope = self.base / "cgroup" / "user.slice" / f"user-{os.getuid()}.slice" / f"user@{os.getuid()}.service" / "app.slice" / EDITOR
        scope.mkdir(parents=True)
        self.scope = scope

    def editor(self, gb: float) -> None:
        (self.scope / "memory.stat").write_text(f"anon {int(gb * GB)}\nfile 1\n", encoding="utf-8")

    def decide(self, jobs: list[dict], costs: dict[str, float], resident: dict[str, float], places: dict[int, str]) -> dict:
        return self.gate.held(jobs, self.reading(), lambda e: costs[e["id"]], lambda e: int(resident.get(e["id"], 0) * GB), lambda pid: places.get(pid))

    def test_a_grant_that_would_cross_the_editor_line_waits_independent_of_mem_available(self):
        self.editor(29)
        jobs = [fixtures.job(1, status="active", pid=11), fixtures.job(2, pid=12), fixtures.job(3, pid=13)]
        held = self.decide(jobs, {"j1": 15, "j2": 9, "j3": 5}, {"j1": 15}, {11: EDITOR, 12: EDITOR, 13: EDITOR})
        self.assertEqual(list(held), ["j2"])
        self.assertIn("above 35 GB", held["j2"][0])
        self.assertFalse(held["j2"][1])

    def test_negative_control_a_job_alone_in_the_editor_or_outside_it_is_never_held_by_the_editor_line(self):
        self.editor(34)
        alone = [fixtures.job(2, pid=12)]
        self.assertEqual(self.decide(alone, {"j2": 9}, {}, {12: EDITOR}), {})
        outside = [fixtures.job(1, status="active", pid=11), fixtures.job(2, pid=12)]
        self.assertEqual(self.decide(outside, {"j1": 15, "j2": 9}, {"j1": 15}, {11: EDITOR}), {})

    def test_a_granted_jobs_resident_size_counts_when_it_exceeds_its_learned_cost(self):
        self.editor(20)
        jobs = [fixtures.job(1, status="active", pid=11), fixtures.job(2, pid=12)]
        self.assertEqual(self.decide(jobs, {"j1": 1, "j2": 4}, {"j1": 8}, {11: EDITOR, 12: EDITOR}), {})
        self.editor(32)
        self.assertEqual(list(self.decide(jobs, {"j1": 1, "j2": 4}, {"j1": 8}, {11: EDITOR, 12: EDITOR})), ["j2"])

    def test_the_editor_scope_of_a_pid_comes_from_its_cgroup(self):
        own = self.proc / "77"
        own.mkdir()
        (own / "cgroup").write_text(f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/{EDITOR}\n", encoding="utf-8")
        other = self.proc / "78"
        other.mkdir()
        (other / "cgroup").write_text("0::/user.slice/user-1000.slice/session-2.scope\n", encoding="utf-8")
        self.assertEqual([self.gate.editor_scope(pid) for pid in (77, 78, 79, None, True)], [EDITOR, None, None, None, None])


class TestSwapInThePass(fixtures.Passes, unittest.TestCase):
    def test_a_swap_hold_keeps_every_waiting_job_out_an_override_too_and_leaves_the_running_one(self):
        reason = "swap hold: swap used 75 %, above 70 %"
        running = fixtures.job(9, status="active", workdir="/run")
        waiting = [fixtures.job(1, override={"ts": fixtures.NOW, "at": 0, "mode": "absolute"}), fixtures.job(2, task="work/b")]
        loaded = {e["id"]: self.queue.Outside(reason) for e in waiting}
        verdicts = self.decide([running, *waiting], loaded=loaded)
        self.assertNotIn("j9", verdicts)
        self.assertTrue(all(reason in str(value) for value in verdicts.values()), verdicts)

    def test_negative_control_without_the_hold_both_start(self):
        verdicts = self.decide([fixtures.job(9, status="active", workdir="/run"), fixtures.job(2, task="work/b")])
        self.assertEqual(verdicts, {"j2": None})


class TestSwapHolds(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue
    wait_for = fixtures.Commands.wait_for

    def swap(self, used_percent: float) -> None:
        (self.proc / "meminfo").write_text(meminfo(used_percent), encoding="utf-8")

    def hold(self, name: str, *command: str) -> tuple[subprocess.Popen, Path]:
        err = self.base / f"{name}.err"
        with open(err, "w", encoding="utf-8") as handle:
            started = subprocess.Popen([sys.executable, str(fixtures.QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", *command],
                                       cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle, start_new_session=True)
        self.addCleanup(started.wait)
        self.addCleanup(started.kill)
        return started, err

    def test_hold_waits_at_75_percent_swap_naming_it_list_and_learned_show_it_and_at_60_it_is_granted(self):
        self.write_store([])
        self.swap(75)
        stamp = self.base / "ran"
        held, err = self.hold("held", sys.executable, "-c", f"open({str(stamp)!r}, 'w').write('ran')")
        self.wait_for(lambda: "swap hold: swap used 75 %" in err.read_text(encoding="utf-8"))
        self.assertFalse(stamp.exists())
        self.assertTrue(self.run_queue("list").stdout.startswith("swap hold: swap used 75 %"))
        self.assertEqual(len(json.loads(self.run_queue("learned", "--json").stdout)["swap"]["holding"]), 1)
        self.swap(60)
        self.assertEqual(held.wait(timeout=90), 0)
        self.assertTrue(stamp.exists())

    def test_a_running_job_is_never_stopped_or_signalled_because_of_swap(self):
        self.write_store([])
        gate = self.base / "go"
        first, _ = self.hold("first", sys.executable, "-c", f"import os, time\nwhile not os.path.exists({str(gate)!r}):\n    time.sleep(0.05)\n")
        self.wait_for(lambda: any(e["status"] == "active" for e in self.entries()))
        self.swap(90)
        self.assertTrue(self.run_queue("list").stdout.startswith("swap hold: swap used 90 %"))
        self.assertIsNone(first.poll())
        self.assertEqual([e["status"] for e in self.entries()], ["active"])
        gate.write_text("go", encoding="utf-8")
        self.assertEqual(first.wait(timeout=90), 0)


if __name__ == "__main__":
    unittest.main()
