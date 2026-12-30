from __future__ import annotations

import itertools
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from stubs import stub

ROOT = Path(__file__).resolve().parents[1]
GITHUB = ROOT / ".github"
APT = GITHUB / "scripts" / "apt.sh"
TRIES = 3
HOW = ("waits", "trickles", "gives-up")
PACKAGES = ("--no-install-recommends", "xvfb")


class TestApt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.bin = self.base / "bin"
        for name, source in (("apt-get", "ci/apt-get.sh"), ("sudo", "ci/sudo.sh"), ("timeout", "ci/timeout.sh"), ("sleep", "exit/0.sh"), ("xvfb-run", "ci/xvfb-run.sh"), *((name, "exit/0.sh") for name in ("pip", "npm", "pulseaudio"))):
            stub(source, self.bin / name)
        self.keep_silent("waits", update=0, install=0)
        self.come_from("http://update.example:3128/ubuntu/pool")
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.base),
                    "GITHUB_WORKSPACE": str(self.base), "GITHUB_PATH": str(self.base / "path")}

    def keep_silent(self, how: str, update: int, install: int) -> None:
        """Args:
            how: what a call does whose mirror does not answer in full:
                waits, trickles or gives-up.
            update: how many calls of it meet such a mirror.
            install: the same for the download of an install.
        """
        (self.bin / "silent").write_text(f"update {update} {how}\ninstall {install} {how}\n", encoding="utf-8")

    def come_from(self, origin: str) -> None:
        (self.bin / "origin").write_text(f"{origin}\n", encoding="utf-8")

    def installed(self) -> list[str]:
        """Returns:
            The packages on this computer since the last call, [] for none.
        """
        found = self.bin / "installed"
        packages = found.read_text(encoding="utf-8").splitlines() if found.exists() else []
        found.unlink(missing_ok=True)
        return packages

    def ran(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", *argv], cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)

    def calls(self) -> list[str]:
        return (self.bin / "calls").read_text(encoding="utf-8").splitlines()

    def assert_named(self, done: subprocess.CompletedProcess, verb: str) -> None:
        self.assertEqual(done.returncode, 1, done.stderr)
        [error] = [line for line in done.stderr.splitlines() if line.startswith("::error::")]
        self.assertIn(f"apt-get {verb} failed {TRIES} times", error)
        self.assertRegex(error, rf": {verb}\.example:3128$")

    def test_mirrors_that_answer_are_asked_once_and_the_packages_are_installed(self):
        done = self.ran(str(APT), *PACKAGES)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.installed(), ["xvfb"])
        self.assertEqual([call.split()[0] for call in self.calls()], ["update", "install", "install"])

    def test_a_mirror_that_stays_silent_is_asked_three_times_and_then_named(self):
        for how, (verb, update, install) in itertools.product(HOW, (("update", 600, 0), ("install", 0, 600))):
            with self.subTest(how=how, verb=verb):
                (self.bin / "calls").unlink(missing_ok=True)
                self.keep_silent(how, update, install)
                self.assert_named(self.ran(str(APT), *PACKAGES), verb)
                self.assertEqual([call.split()[0] for call in self.calls()].count(verb), TRIES)
                self.assertEqual(self.installed(), [])

    def test_a_mirror_that_answers_the_next_try_is_enough(self):
        for how in HOW:
            with self.subTest(how=how):
                (self.bin / "calls").unlink(missing_ok=True)
                self.keep_silent(how, update=TRIES - 1, install=1)
                done = self.ran(str(APT), *PACKAGES)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual([call.split()[0] for call in self.calls()], ["update"] * TRIES + ["install"] * 3)
                self.assertEqual(self.installed(), ["xvfb"])

    def test_a_mirror_that_answered_the_next_try_is_not_named_for_a_later_failure(self):
        self.keep_silent("waits", update=1, install=600)
        self.assert_named(self.ran(str(APT), *PACKAGES), "install")

    def test_a_source_no_package_comes_from_fails_no_job_and_is_named(self):
        mirrors = self.base / "apt-mirrors.txt"
        mirrors.write_text("http://azure.example/ubuntu/\tpriority:1\nhttps://archive.example/ubuntu/\tpriority:2\n", encoding="utf-8")
        for how, origin in itertools.product(HOW, ("http://answers.example/ubuntu/pool", f"mirror+file:{mirrors}/pool")):
            with self.subTest(how=how, origin=origin):
                self.keep_silent(how, update=600, install=0)
                self.come_from(origin)
                done = self.ran(str(APT), *PACKAGES)
                self.assertEqual((done.returncode, self.installed()), (0, ["xvfb"]), done.stderr)
                self.assertRegex(done.stderr, rf"(?m)^::warning::apt-get update failed {TRIES} times.* update\.example:3128; no package comes from them$")

    def test_a_failed_source_ends_the_job_when_a_package_comes_from_it_or_nobody_can_tell(self):
        mirrors = self.base / "apt-mirrors.txt"
        mirrors.write_text("https://archive.example/ubuntu/\nhttp://update.example:3128/ubuntu/\n", encoding="utf-8")
        self.keep_silent("gives-up", update=600, install=0)
        for origin in (f"mirror+file:{mirrors}/pool", f"mirror+file:{self.base}/gone/pool", "cdrom:[Ubuntu]/pool", None):
            with self.subTest(origin=origin):
                if origin is None:
                    (self.bin / "origin").unlink()
                else:
                    self.come_from(origin)
                self.assert_named(self.ran(str(APT), *PACKAGES), "update")
                self.assertEqual(self.installed(), [])

    def test_every_job_that_installs_packages_ends_at_a_silent_mirror_and_names_it(self):
        self.keep_silent("waits", update=600, install=0)
        steps = {name: yaml.safe_load((GITHUB / "workflows" / name).read_text(encoding="utf-8")) for name in ("test.yml", "update.yml")}
        texts = [step["run"] for flow in steps.values() for job in flow["jobs"].values() for step in job.get("steps", ()) if "shellcheck" in step.get("run", "")]
        self.assertEqual(len(texts), len(steps))
        for argv in (["-e", "-c", texts[0]], ["-e", "-c", texts[1]], [str(GITHUB / "scripts" / "e2e.sh")]):
            with self.subTest(argv=argv[-1]):
                self.assert_named(self.ran(*argv), "update")
        self.assertFalse((self.bin / "display").exists())


if __name__ == "__main__":
    unittest.main()
