from __future__ import annotations

import json
import shlex
import unittest

from kvb_org_queue import support as fixtures


class TestDeployTarget(fixtures.Passes, unittest.TestCase):
    def test_the_target_is_the_one_host_of_the_limit_also_inside_an_inline_shell_script(self):
        cases = {
            "infinito deploy x.yml --limit alpha": "alpha",
            "infinito deploy x.yml -l alpha.example.org": "alpha.example.org",
            "infinito deploy x.yml --limit=beta": "beta",
            "infinito deploy x.yml -lgamma": "gamma",
            "bash -lc 'infinito deploy x.yml --limit alpha'": "alpha",
            "/bin/sh -e -c \"cd /srv && infinito deploy x.yml -l beta\"": "beta",
            "bash -lc \"bash -c 'infinito deploy x.yml --limit=gamma'\"": "gamma",
            "ansible-playbook -c local site.yml --limit alpha": "alpha",
            "infinito deploy x.yml --limit 'web:&prod'": None,
            "infinito deploy x.yml --limit alpha,beta": None,
            "infinito deploy x.yml --limit": None,
            "infinito deploy x.yml": None,
            "bash -lc 'infinito deploy x.yml'": None,
            "bash -lc \"infinito deploy 'unclosed\"": None,
            "bash -lc": None,
        }
        self.assertEqual({cmd: self.queue.deploy_target(shlex.split(cmd)) for cmd in cases}, cases)

    def test_the_history_row_of_a_job_keeps_its_deploy_target_and_one_without_has_none(self):
        entry = {**fixtures.job(1, kind="deploy"), self.queue.DEPLOY_TARGET: "alpha"}
        self.assertEqual(self.queue.finished(entry, "infinito deploy", None, False, None)[self.queue.DEPLOY_TARGET], "alpha")
        self.assertNotIn(self.queue.DEPLOY_TARGET, self.queue.finished(fixtures.job(2, kind="deploy"), "infinito deploy", None, False, None))


class TestDeployTargetHold(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    run_queue = fixtures.Commands.run_queue

    def test_a_held_deploy_leaves_its_target_in_its_history_row(self):
        for command in (["true", "--limit", "alpha"], ["true"]):
            done = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--need-gb", "0", "--", *command)
            self.assertEqual(done.returncode, 0, done.stderr)
        rows = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row.get("deploy_target") for row in rows], ["alpha", None])


if __name__ == "__main__":
    unittest.main()
