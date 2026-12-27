from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from hub_support import FakeScripts, runner
from kvb_orchestrator import skill_scripts
from kvb_orchestrator.errors import Conflict
from radio_parts_support import reassembled
from radio_support import UNTRUSTED, load
from test_hub_prune import PruneCase

pruning = runner.pruning
TASKS = [f"work/t{number:03d}" for number in range(load(UNTRUSTED).LIMIT // 5)]


class TestApplyNeedsItsAnnouncement(PruneCase):
    def apply_after(self, announced: str) -> str:
        now = int(time.time())
        announce, apply = self.queue_prune(["work/a"], now - 100, now + 600)["jobs"]
        self.httpd.hub.jobs.change(announce, {"status": announced})
        return apply

    def test_an_apply_job_whose_announce_job_failed_is_refused_at_its_claim(self):
        apply = self.apply_after("failed")
        with self.assertRaises(Conflict):
            self.httpd.hub.claim(apply, b'{"shown": true}')
        self.assertEqual(self.httpd.hub.jobs.get(apply)["status"], "refused")

    def test_an_apply_job_whose_announce_job_never_ran_is_refused_at_its_claim(self):
        apply = self.apply_after("queued")
        with self.assertRaises(Conflict):
            self.httpd.hub.claim(apply, b'{"shown": true}')
        self.assertEqual(self.httpd.hub.jobs.get(apply)["status"], "refused")

    def test_negative_control_an_apply_job_whose_announce_job_is_done_is_claimed(self):
        apply = self.apply_after("done")
        self.httpd.hub.claim(apply, b'{"shown": true}')
        self.assertEqual(self.httpd.hub.jobs.get(apply)["status"], "running")


class TestAnnounceInParts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.radio = Path(tmp.name) / "radio.py"

    def install(self) -> None:
        self.radio.with_name("untrusted.py").write_bytes((FakeScripts.skills / skill_scripts.RADIO_UNTRUSTED).read_bytes())

    def announced(self, tasks: list[str], failing: int | None) -> tuple[int, list[list[str]], list[dict]]:
        runs, reports = [], []

        def run(argv: list[str], told) -> int:
            runs.append(argv)
            told({"output": "sending", "code": None, "refused": False})
            code = 1 if len(runs) == failing else 0
            told({"output": f"part {len(runs)}", "code": code, "refused": False})
            return code

        argv = ["announce", "--days", "3", "--deadline", "2000000000", *tasks]
        return pruning.announce(argv, self.radio, run, reports.append), runs, reports

    def test_a_long_announcement_goes_out_in_parts_and_ends_the_job_once(self):
        self.install()
        code, runs, reports = self.announced(TASKS, None)
        self.assertEqual(code, 0)
        self.assertEqual({(tuple(argv[:2]), tuple(argv[3:])) for argv in runs}, {(("send", "security"), ("--session", "Operator"))})
        self.assertIn(f": {', '.join(TASKS)}. Each had", " ".join(reassembled([argv[2] for argv in runs])))
        self.assertEqual([report["code"] for report in reports], [None] * len(runs) + [0])
        self.assertEqual(reports[-1]["output"], f"part {len(runs)}")

    def test_a_failed_part_stops_the_rest_and_its_final_ends_the_job(self):
        self.install()
        code, runs, reports = self.announced(TASKS, 2)
        self.assertEqual((code, len(runs), [report["code"] for report in reports]), (1, 2, [None, None, 1]))
        self.assertEqual(reports[-1]["output"], "part 2")

    def test_without_the_radios_untrusted_module_nothing_is_sent_and_the_job_is_refused(self):
        code, runs, reports = self.announced(["work/a"], None)
        self.assertEqual((code, runs, [(report["code"], report["refused"]) for report in reports]), (2, [], [(None, True)]))

    def test_negative_control_a_short_announcement_goes_out_as_one_row(self):
        self.install()
        code, runs, reports = self.announced(["work/a"], None)
        self.assertEqual((code, len(runs), [report["code"] for report in reports]), (0, 1, [None, 0]))
        self.assertFalse(runs[0][2].startswith("(1/"))


if __name__ == "__main__":
    unittest.main()
