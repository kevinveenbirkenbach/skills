from __future__ import annotations

import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path
from urllib.parse import urlsplit

from _cloud_setup import REAL, REPO_ROOT, HomeCase, ServedCase

sys.path.append(str(REPO_ROOT / "cloud" / "machine"))

import core
import loading

PARTS = {"core-python", "core-collections", "core-images"}
ELSEWHERE = "https://collections.example.org/"


class CoreCase(ServedCase):
    def parts(self, state: str) -> set[str]:
        """Returns:
            The parts of core that stand in this list of the marker.
        """
        return PARTS & self.marker()[state].keys()

    def set_up_whole(self, **extra: str) -> None:
        done = self.set_up(**extra)
        self.assertEqual((done.returncode, self.parts("left_out")), (0, set()), done.stderr)


class TestShare(CoreCase):
    def test_what_core_names_comes_and_nothing_else_from_core(self):
        (self.home / ".ansible.cfg").write_text(f"[galaxy]\nserver = {ELSEWHERE}\n", encoding="utf-8")
        self.set_up_whole(ANSIBLE_GALAXY_SERVER=ELSEWHERE, ANSIBLE_CONFIG=str(self.home / ".ansible.cfg"))
        self.assertEqual({self.marker()["installed"][part] for part in PARTS}, {self.core["commit"][:12]})
        packages = self.machine([str(self.kept / "venv" / "bin" / "python"), "-m", "pip", "freeze"]).stdout
        for name in ("needed-by-core==", "needed-to-test==", "ansible==", "by-address @ "):
            self.assertIn(name, packages)
        self.assertNotIn("never-asked", packages)
        self.assertEqual({path.name for path in (self.home / "docker" / "images").iterdir()}, {"ghcr.io_somebody_base-plain:latest", "coredns_coredns:9.9.9"})
        files = self.home / ".local" / "share" / "cloud-agent" / "core"
        self.assertEqual(((files / "pyproject.toml").is_file(), (files / "README.md").exists()), (True, False))
        self.assertEqual(self.hosts.refused, [])
        with self.subTest("a Galaxy the machine names is not even the one that would be asked"):
            self.assertEqual(urlsplit((self.home / "galaxy-server").read_text(encoding="utf-8")).hostname, "127.0.0.1")
        with self.subTest("the Docker service of the setup is over, and the marker says that none runs"):
            self.assertFalse((self.home / "docker" / "service").exists())
            self.assertIn("start dockerd", self.marker()["limits"]["core-images"])

    def test_a_part_that_is_no_longer_whole_does_not_count_and_is_loaded_again(self):
        self.set_up_whole()
        shutil.rmtree(self.home / ".ansible" / "collections" / "ansible_collections" / "two")
        (self.home / "docker" / "images" / "coredns_coredns:9.9.9").unlink()
        python = str(self.kept / "venv" / "bin" / "python")
        self.assertEqual(self.machine([python, "-m", "pip", "uninstall", "--yes", "by-address"]).returncode, 0)
        self.assertEqual(self.machine(["cloud-ready", "load", "node"]).returncode, 0)
        self.assertEqual((self.marker()["state"], self.parts("left_out")), ("partial", PARTS))
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        self.assertEqual((self.marker()["state"], self.parts("installed")), ("ready", PARTS))

    def test_a_part_that_was_cut_off_halfway_does_not_count_and_comes_anew(self):
        (self.home / "cut").touch()
        self.assertEqual(self.set_up().returncode, 0)
        self.assertEqual((self.marker()["state"], self.parts("left_out")), ("partial", {"core-collections"}))
        (self.home / "cut").unlink()
        self.assertEqual(self.machine(["cloud-ready", "load", "node"]).returncode, 0)
        self.assertIn("did not come to its end", self.marker()["left_out"]["core-collections"])
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        self.assertEqual((self.marker()["state"], self.parts("installed")), ("ready", PARTS))
        self.assertTrue((self.home / ".ansible" / "collections" / "ansible_collections" / "two" / "second" / "plugins").is_dir())

    def test_packages_of_a_load_that_was_cut_off_are_not_believed(self):
        self.set_up_whole()
        half = self.kept / "venv" / "half"
        half.touch()
        (self.home / ".local" / "bin" / "medusa").resolve().unlink()
        for group in ("core-python", "medusa"):
            loading.begun(group).touch()
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        self.assertEqual((self.marker()["state"], half.exists()), ("ready", False))

    def test_what_make_install_of_a_checkout_put_there_stays_as_it_is(self):
        self.set_up_whole()
        python = str(self.kept / "venv" / "bin" / "python")
        site = Path(self.machine([python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"]).stdout.strip())
        info = site / "small_core-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: small-core\nVersion: 1.0\n", encoding="utf-8")
        self.assertEqual(self.machine([python, "-m", "pip", "uninstall", "--yes", "by-address"]).returncode, 0)
        manifest = self.home / ".ansible" / "collections" / "ansible_collections" / "two" / "second" / "MANIFEST.json"
        manifest.write_text('{"collection_info": {"version": "7"}}', encoding="utf-8")
        loading.begun("core-python").touch()
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        self.assertEqual((self.marker()["state"], self.parts("installed")), ("ready", PARTS))
        self.assertTrue(info.is_dir())
        self.assertIn('"7"', manifest.read_text(encoding="utf-8"))
        self.assertNotIn("by-address", self.machine([python, "-m", "pip", "freeze"]).stdout)
        with self.subTest("a folder with a collection missing is not whole"):
            shutil.rmtree(manifest.parent)
            self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
            self.assertTrue((manifest.parent / "plugins").is_dir())
        with self.subTest("collections of a load that was cut off come anew"):
            shutil.rmtree(manifest.parent / "plugins")
            loading.begun("core-collections").touch()
            self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
            self.assertTrue((manifest.parent / "plugins").is_dir())
        self.assertEqual((self.marker()["state"], info.is_dir()), ("ready", True))

    def test_the_service_that_runs_already_is_asked_and_goes_on(self):
        state = self.home / "docker"
        state.mkdir()
        (state / "service").touch()
        self.set_up_whole()
        self.assertTrue((state / "service").exists())
        self.assertNotIn("core-images", self.marker()["limits"])


class TestClosed(CoreCase):
    def missing(self, host: str, wanted: set[str]) -> None:
        """Checks that a setup with this host closed ends with 0 and names what did not come."""
        with self.subTest(host=host):
            shutil.rmtree(self.home)
            self.home.mkdir()
            shutil.rmtree(self.kept / "venv", ignore_errors=True)
            self.hosts.closed = {host}
            done = self.set_up()
            marker = self.marker()
            self.assertEqual((done.returncode, marker["state"]), (0, "partial"))
            self.assertLessEqual(wanted, marker["left_out"].keys())
            self.assertFalse(wanted & marker["installed"].keys())
            for name in wanted:
                self.assertIn("cloud-ready load", marker["left_out"][name])

    def test_the_hosts_of_the_programs(self):
        self.missing("registry.npmjs.org", {"jscpd", "markdownlint-cli2"})
        self.missing("cache.nixos.org", {"quality", "shellcheck"})

    def test_the_hosts_of_the_packages(self):
        self.missing("pypi.org", {"medusa", "ruff", "core-python", "core-collections"})
        self.missing("files.pythonhosted.org", {"medusa", "ruff", "core-python", "core-collections"})

    def test_the_host_of_the_files_of_core(self):
        self.missing("github.com", {"quality", *PARTS})

    def test_the_hosts_of_the_first_image(self):
        self.missing("ghcr.io", {"core-images"})
        self.missing("pkg-containers.githubusercontent.com", {"core-images"})

    def test_the_hosts_of_the_second_image(self):
        for host in ("registry-1.docker.io", "auth.docker.io", "production.cloudfront.docker.com"):
            self.missing(host, {"core-images"})

    def test_a_package_that_is_not_the_one_its_page_names(self):
        for name in ("medusa-99.0.2", "needed_by_core-99.0.2"):
            place = f"files.pythonhosted.org/packages/{name}-py3-none-any.whl"
            self.hosts.files[place] = self.hosts.files[place] + b"more"
        self.assertEqual(self.set_up().returncode, 0)
        self.assertLessEqual({"medusa", "core-python"}, self.marker()["left_out"].keys())
        self.assertLessEqual({"quality", "core-images"}, self.marker()["installed"].keys())


class TestFullDisk(CoreCase):
    stay_free = 10**6

    def test_what_would_fill_the_disk_is_left_out_and_said(self):
        self.assertEqual(self.set_up().returncode, 0)
        marker = self.marker()
        self.assertEqual((marker["state"], self.parts("left_out")), ("partial", PARTS))
        for part in PARTS:
            self.assertIn("too little of the disk would stay free", marker["left_out"][part])
        self.assertIn("medusa", marker["installed"])
        self.assertFalse((self.kept / "venv").exists())


class TestTime(HomeCase):
    def test_the_parts_of_core_wait_and_get_what_the_others_leave(self):
        lines = {"medusa": "sleep 0.7", "quality": "sleep 0.7", "core-python": "sleep 60", "core-images": "sleep 60"}
        with unittest.mock.patch.object(loading, "LIMIT", 2), unittest.mock.patch.object(loading, "command", lambda group, _version: lines[group]):
            started = time.monotonic()
            failed, steps = loading.load(["medusa", "quality", "core-python", "core-images"], "1")
        self.assertEqual(set(failed), {"core-python", "core-images"})
        self.assertLess(time.monotonic() - started, 3)
        self.assertGreater(steps["core-python"], steps["core-images"])
        self.assertIn("was ended after", failed["core-images"])


class TestCore(HomeCase):
    def test_a_line_core_does_not_hold_any_more_is_told_and_nothing_is_guessed(self):
        place = self.home / "files"
        place.mkdir()
        (place / "default.env").write_text("INFINITO_VENV=/opt/x\n", encoding="utf-8")
        with unittest.mock.patch.object(core, "files", return_value=place), self.assertRaisesRegex(core.Missing, "default.env of core"):
            core.venv()

    def test_without_the_files_of_core_no_part_counts(self):
        for part in core.PARTS:
            with self.subTest(part=part):
                done = subprocess.run([sys.executable, "-I", str(REPO_ROOT / "cloud" / "machine" / "core.py"), "ask", part], capture_output=True, text=True, check=False, timeout=60)
                self.assertEqual(done.returncode, 1)
                self.assertIn("core: the files of core are not there", done.stderr)
                self.assertIn(f"cloud-ready load core-{part}", done.stderr)

    def test_the_size_of_a_part_counts_before_it_comes(self):
        known, load = REAL["core"], unittest.mock.Mock()
        edge = (known["stay_free"] + known["gigabytes"]["python"]) * core.GIGABYTE
        for free, code, calls in ((edge - 10**6, core.FULL, 0), (edge + 10**6, 1, 1)):
            with (
                self.subTest(free=free),
                unittest.mock.patch.object(core, "fetched"),
                unittest.mock.patch.dict(core.PARTS, {"python": (lambda: False, load)}),
                unittest.mock.patch.object(core.shutil, "disk_usage", return_value=unittest.mock.Mock(free=free)),
            ):
                self.assertEqual((core.loaded("python", False), load.call_count), (code, calls))

    def test_each_part_has_its_group_its_size_and_its_time(self):
        for facts in ("gigabytes", "seconds"):
            self.assertEqual(REAL["core"][facts].keys(), core.PARTS.keys())
        self.assertEqual({group["core"] for group in REAL["groups"].values() if "core" in group}, core.PARTS.keys())


if __name__ == "__main__":
    unittest.main()
