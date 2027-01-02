from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from _cloud_setup import LISTS, REAL, REPO_ROOT, HomeCase
from stubs import stub

sys.path.append(str(REPO_ROOT / "cloud" / "machine"))

import loading
import marker
import repository
from makefile import Makefile

OLD, NEW = REAL["quality"]["releases"]["1.7.0"], REAL["quality"]["releases"]["1.8.1"]
USES = "uses: infinito-nexus/quality/.github/workflows/quality.yml@{}\n"
LATER = 60.0


class TestLoading(HomeCase):
    def test_a_step_that_hangs_is_ended_with_all_it_started(self):
        late, started = self.base / "late", time.monotonic()
        self.assertIsNone(loading.ran(f"(sleep 2; touch {late}) & sleep 60", 0.5))
        self.assertLess(time.monotonic() - started, 2)
        time.sleep(2)
        self.assertFalse(late.exists())

    def test_git_reads_no_file_that_could_name_another_host(self):
        for name in ("GIT_CONFIG_SYSTEM", "GIT_CONFIG_GLOBAL"):
            with self.subTest(name=name):
                asked = subprocess.run(["git", "var", name], env=loading.surroundings(), capture_output=True, text=True, check=True)
                self.assertEqual(asked.stdout.strip(), os.devnull)

    def test_what_a_load_starts_is_handed_no_key_of_the_session(self):
        seen = self.base / "seen"
        way_out = {"https_proxy", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "GIT_SSL_CAPATH", "GIT_PROXY_SSL_CAINFO"}
        with unittest.mock.patch.dict(os.environ, dict.fromkeys((*way_out, "A_TOKEN", "DOCKER_AUTH_CONFIG", "GIT_ASKPASS"), "x")):
            self.assertEqual(loading.ran(f"env >{seen}", LATER), 0)
            names = {line.partition("=")[0] for line in seen.read_text(encoding="utf-8").splitlines()}
            self.assertEqual({name for name in os.environ if os.environ[name] == "x"} & names, way_out)

    def test_a_name_of_the_list_is_one_word_of_the_command(self):
        with unittest.mock.patch.dict(loading.listed()["programs"], {"x; touch y": {"group": "quality"}}):
            words = shlex.split(loading.quality(REAL["quality"]["newest"]))
        self.assertIn(f"{loading.share()}/nix/*/bin/x; touch y", words)

    def test_a_group_whose_load_was_cut_off_counts_once_it_came_anew(self):
        killed = "true && sh -c 'kill -9 $$' && true"
        steps = {
            "ruff": (("sleep 60", False), ("exit 1", False), ("exit 0", True), (killed, False), ("exit 0", True), ("kill -9 $$", False), ("exit 0", True), ("exit 1", False)),
            "actionlint": (("exit 0", True), ("exit 1", True), (killed, False), ("exit 1", False), ("exit 0", True)),
        }
        for name, lines in steps.items():
            known = REAL["programs"][name]
            for place, (line, counts) in enumerate(lines):
                with (
                    self.subTest(name=name, place=place, line=line),
                    unittest.mock.patch.object(loading, "LIMIT", 0.5),
                    unittest.mock.patch.object(loading, "command", return_value=line),
                    unittest.mock.patch.object(marker, "said", return_value=f"{name} {known['version']}"),
                ):
                    loading.load([known["group"]], "1")
                    self.assertEqual(marker.version(name, LATER), known["version"] if counts else None)

    def test_a_second_load_is_refused_while_anything_of_the_first_runs(self):
        with unittest.mock.patch.object(loading, "command", return_value="sleep 1 & exit 0"):
            self.assertEqual(loading.load(["node"], "1")[0], {})
            with self.assertRaisesRegex(loading.Refused, "another load runs"):
                loading.load(["lint"], "1")
            self.assertFalse(loading.begun("lint").exists())
            time.sleep(1.2)
            self.assertEqual(loading.load(["lint"], "1")[0], {})

    def test_a_step_that_hangs_leaves_the_others_their_time(self):
        with unittest.mock.patch.object(loading, "LIMIT", 2), unittest.mock.patch.object(loading, "command", lambda group, _version: "sleep 60" if group == "first" else "sleep 0.2"):
            failed, steps = loading.load(["first", "second", "third"], "1")
        self.assertEqual((list(failed), list(steps)), (["first"], ["first", "second", "third"]))
        self.assertIn("was ended after", failed["first"])

    def test_the_list_of_tools_and_the_packages_with_their_hashes_name_the_same_versions(self):
        node = json.loads((REPO_ROOT / "tools" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
        for name, entry in REAL["programs"].items():
            with self.subTest(program=name):
                if entry["group"] in LISTS:
                    text = (REPO_ROOT / LISTS[entry["group"]]).read_text(encoding="utf-8")
                    self.assertRegex(text, rf"(?m)^[a-z-]+=={re.escape(entry['version'])}(\.\d+)? \\$")
                elif entry["group"] == "node":
                    self.assertEqual(node[f"node_modules/{name}"]["version"], entry["version"])
        self.assertIn(REAL["quality"]["newest"], REAL["quality"]["releases"])


class TestMarker(HomeCase):
    def test_a_program_is_asked_outside_of_the_folder_of_the_agent(self):
        self.assertEqual(Path(marker.said("pwd", [], time.monotonic() + LATER).strip()).resolve(), loading.share().resolve())

    def test_a_late_answer_does_not_count(self):
        self.assertIsNone(marker.said("sleep", ["5"], time.monotonic() + 0.2))
        self.assertIsNone(marker.said("pwd", [], time.monotonic()))

    def test_what_a_late_program_started_is_ended_too(self):
        late = self.base / "late"
        self.assertIsNone(marker.said("bash", ["-c", f"(sleep 1; touch {late}) & wait"], time.monotonic() + 0.3))
        time.sleep(1.2)
        self.assertFalse(late.exists())

    def test_a_program_that_names_its_pin_beside_another_version_does_not_count(self):
        pin = REAL["programs"]["bandit"]["version"]
        for text, counts in ((f"bandit {pin}\n  python 3.13.1", pin), (f"bandit 2.0.0 (config of {pin} found)", None), (f"bandit {pin}-rc1", None), (f"bandit {pin}.1", None)):
            with self.subTest(text=text), unittest.mock.patch.object(marker, "said", return_value=text):
                self.assertEqual(marker.version("bandit", LATER), counts)

    def test_a_limit_stands_as_long_as_it_holds(self):
        found = marker.limits({}, time.monotonic() + LATER)
        self.assertIn("trivy has no database", found["trivy"])
        self.assertIn("a whole check ends with 2", found["quality"])
        self.assertRegex(found["medusa"], "gitleaks.*trivy")
        for name in ("trivy", "quality"):
            database = self.home / REAL["programs"][name]["holds"]
            database.parent.mkdir(parents=True)
            database.touch()
        self.assertFalse({"trivy", "quality", "medusa"} & marker.limits(dict.fromkeys(REAL["programs"], "1"), time.monotonic() + LATER).keys())
        for script, told in (("exit/1.sh", True), ("cloud/other-version.sh", False)):
            system = stub(script, self.base / script)
            with self.subTest(script=script), unittest.mock.patch.dict(marker.listed()["programs"]["git"], {"fine": [str(system), "--no-lazy-fetch"]}):
                self.assertEqual("git" in marker.limits({}, time.monotonic() + LATER), told)

    def test_a_bare_name_that_leads_to_another_program_is_told(self):
        ours, other = self.home / ".local" / "bin", self.base / "other"
        for folder in (ours, other):
            stub("cloud/other-version.sh", folder / "shellcheck")
        for path, told in ((f"{other}:{ours}", True), (f"{ours}:{other}", False), (os.defpath, True)):
            with self.subTest(path=path), unittest.mock.patch.dict(os.environ, {"PATH": path}):
                self.assertEqual("shellcheck" in marker.elsewhere(["shellcheck"]), told)

    def test_a_load_that_is_killed_leaves_no_promise_and_a_refused_one_keeps_it(self):
        ready = {"state": "ready", "reason": "", "installed": {"ruff": "1"}}
        for error, state in ((KeyboardInterrupt, "partial"), (loading.Refused, "ready")):
            marker.write(ready)
            with self.subTest(state=state), self.assertRaises(error), marker.doubted(marker.earlier()):
                self.assertEqual(marker.read()["state"], "partial")
                raise error
            self.assertEqual((marker.read()["state"], marker.read()["installed"]), (state, {"ruff": "1"}))

    def test_without_a_marker_nothing_counts(self):
        done = subprocess.run([sys.executable, str(REPO_ROOT / "cloud" / "machine" / "cloud-ready"), "show"], capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("count no program as there", done.stderr)


class TestPin(HomeCase):
    def test_a_pin_is_found_where_it_stands(self):
        cases = (
            ("1.7.0", {".github/workflows/a.yml": USES.format(f"{OLD} # v9.9.9"), ".github/scripts/b.sh": f'quality="github:infinito-nexus/quality/{OLD}"\n'}),
            ("1.7.0", {".github/workflows/a.yml": USES.format("v1.7.0")}),
            ("1.7.0", {".github/workflows/a.yml": USES.format("refs/tags/v1.7.0").replace("infinito-nexus", "Infinito-Nexus")}),
            ("1.7.0", {".github/a.sh": "pip install kvb-quality==1.7.0\n"}),
            ("0.3.0", {"compose.yml": "image: ghcr.io/infinito-nexus/quality:v0.3.0@sha256:1bd5\n"}),
            ("0.3.0", {"docker-compose.yaml": "image: ghcr.io/infinito-nexus/quality:0.3.0\n"}),
            ("1.8.1", {".github/a.sh": f"nix build 'git+https://github.com/infinito-nexus/quality?ref=refs/tags/v1.8.1&rev={NEW}'\n"}),
            (None, {"README.md": f"infinito-nexus/quality/{OLD}\n", ".github/workflows/a.yml": "uses: actions/checkout@v4\n"}),
        )
        for wanted, files in cases:
            with self.subTest(files=files):
                self.assertEqual(repository.pinned(self.held(files)), wanted)

    def test_this_repository_gets_the_release_its_own_workflow_installs(self):
        commit = REAL["quality"]["releases"][repository.pinned(REPO_ROOT)]
        workflow = (REPO_ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        self.assertIn(f"quality.yml@{commit}", workflow)

    def test_a_pin_nobody_can_read_is_refused_and_never_the_newest(self):
        lines = (
            *(USES.format(reference).strip() for reference in ("main", OLD[:12], "a" * 40, "release/v2", "v1.7.0-rc1")),
            "repository: infinito-nexus/quality", "pip install kvb-quality", "kvb-quality == 1.7.0", "kvb-quality~=1.7.0", "kvb_quality<=1.7.0",
            "https://github.com/infinito-nexus/quality/archive/refs/tags/v1.7.0.tar.gz", "git clone --branch v1.7.0 https://github.com/infinito-nexus/quality",
            "image: ghcr.io/infinito-nexus/quality:1.7.0-alpine", f"infinito-nexus/quality@main infinito-nexus/quality@{NEW}",
        )
        for line in lines:
            with self.subTest(line=line), self.assertRaisesRegex(loading.Refused, re.escape(line)):
                repository.pinned(self.held({".github/a.yml": f"{line}\n", ".github/b.yml": USES.format(NEW)}))
        with self.assertRaisesRegex(loading.Refused, rf"(?s){OLD}.*:v0\.3\.0"):
            repository.pinned(self.held({".github/a.yml": USES.format(OLD), "compose.dev.yaml": "infinito-nexus/quality:v0.3.0\n"}))


class TestMakefile(HomeCase):
    def shown(self, text: str, **more: str) -> list[str]:
        """Args:
            more: further files of the checkout, a dot written as _.

        Returns:
            What is printed for the target install.
        """
        makefile = Makefile(self.held({"Makefile": text, **{name.replace("_", "."): content for name, content in more.items()}}))
        lines = makefile.recipe("install", set())
        return makefile.values(lines) + lines

    def test_what_the_target_needs_stands_first(self):
        text = "STEP = one $(TWO)\nTWO := two\nOTHER := no\nall: other\nvenv:\n\t@make-a-venv\ninstall: venv | dirs # words\n\t@step $(STEP)\n\nother:\n\t@never\ndirs: ; @A=1 mkdir -p x\n"
        self.assertEqual(self.shown(text), ["STEP = one $(TWO)", "TWO := two", "venv:", "\t@make-a-venv", "dirs: ; @A=1 mkdir -p x", "install: venv | dirs # words", "\t@step $(STEP)"])

    def test_every_branch_the_included_files_and_the_calls_of_make_are_shown(self):
        text = "include more.mk\ninstall:\n\t@one\nifdef CI\n\t@two\nelse\n\t@three\nendif\n\t@$(MAKE) later\n"
        lines = self.shown(text, more_mk="later: %.done\n\t@four\n%.done:\n\t@five\n")
        self.assertEqual([line.strip("\t@") for line in lines if line.startswith("\t@")], ["one", "two", "three", "$(MAKE) later", "five", "four"])


if __name__ == "__main__":
    unittest.main()
