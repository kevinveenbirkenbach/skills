from __future__ import annotations

import json
import subprocess
import sys
import unittest

from test_route_cloud import MATRIX, ROUTE_PY, CloudCase

DOCKER = "privileged-docker"


class TestJobPlace(CloudCase):
    def matrix(self, smoke: str | None = None, needs: tuple[str, ...] = ()) -> str:
        data = json.loads(MATRIX.read_text(encoding="utf-8"))
        data["classes"]["verify"]["needs"] = list(needs)
        if smoke is not None:
            data["jobs"]["vm"]["smoke"][DOCKER] = smoke
        path = self.base / "matrix.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def job(self, *extra: str) -> tuple[str, str]:
        lines = self.resolve("verify", "claude-code", extra=extra)
        return next(line.removeprefix("job: ") for line in lines if line.startswith("job: ")), lines[-1]

    def test_a_class_that_needs_privileged_docker_runs_on_the_vm_only_while_its_smoke_test_passed_and_in_ci_otherwise(self):
        for smoke, place in (("passed", "vm"), ("unproven", "ci"), ("failed", "ci")):
            with self.subTest(smoke=smoke):
                found, why = self.job("--matrix", self.matrix(smoke, (DOCKER,)))
                self.assertEqual(found, place)
                self.assertEqual("vm has no passed smoke test for privileged-docker" in why, place == "ci")

    def test_the_vm_set_for_a_class_yields_to_ci_while_nobody_proved_the_docker_it_needs(self):
        self.routing("operator-row", [], {"verify": {"job": "vm"}})
        self.assertEqual(self.job("--matrix", self.matrix("unproven", (DOCKER,)))[0], "ci")
        self.assertEqual(self.job("--matrix", self.matrix("passed", (DOCKER,)))[0], "vm")
        self.assertEqual(self.job("--matrix", self.matrix("unproven"))[0], "vm")

    def test_auto_takes_the_first_place_that_offers_all_and_says_so_when_none_does(self):
        self.assertEqual(self.job()[0], "queue")
        self.assertEqual(self.job("--needs", "secrets", "host-state")[0], "queue")
        found, why = self.job("--needs", "secrets", DOCKER)
        self.assertEqual(found, "none")
        self.assertIn("queue offers no privileged-docker", why)
        self.assertIn("ci offers no secrets", why)

    def test_an_unknown_need_is_refused_with_the_known_ones(self):
        done = subprocess.run([sys.executable, "-I", str(ROUTE_PY), "resolve", "verify", "--harness", "claude-code", "--needs", "a-moon"], capture_output=True, text=True, env=self.env(), cwd=self.work, check=False)
        self.assertEqual(done.returncode, 2)
        self.assertIn("unknown need 'a-moon'; known: host-state, privileged-docker, secrets", done.stderr)


if __name__ == "__main__":
    unittest.main()
