"""Raising the pinned versions takes a new release whole or changes nothing."""

from __future__ import annotations

import importlib
import io
import json
import re
import subprocess
import sys
import unittest
import unittest.mock
from datetime import UTC, datetime, timedelta

import yaml
from _pins_support import LONG_AGO, MOVED, ROOT, RaiseCase, raise_pins
from stubs import stub

SEARCHED = ("cloud", "scripts", "skills", "tools", ".github/scripts", "pyproject.toml", "requirements-ci.txt")
MADE = {"requirements-ci.txt", "tools/package-lock.json"}
FOLLOWS_THE_LAPTOP = {"skills/kvb-release-cut/pin.json"}
SCANNERS = raise_pins.scanners


def naming(pattern: str) -> set[str]:
    """Returns:
        The files of the repository that hold the pattern, without what a
        program installed or compiled there.
    """
    inside = [path for name in SEARCHED for path in (ROOT / name).glob("**/*")]
    files = [path for path in (*inside, *(ROOT / name for name in SEARCHED)) if path.is_file() and not {"node_modules", "__pycache__"} & set(path.parts)]
    return {str(path.relative_to(ROOT)) for path in files if re.search(pattern, path.read_text(encoding="utf-8", errors="replace"))}


def ago(**span: int) -> str:
    return (datetime.now(UTC) - raise_pins.WAIT + timedelta(**span)).isoformat()


class TestRaisePins(RaiseCase):
    def test_a_new_release_of_quality_brings_its_commit_and_its_scanners(self):
        self.tags += ["a" * 40 + "\trefs/tags/v99.2.0", "b" * 40 + "\trefs/tags/v99.2.0^{}", "c" * 40 + "\trefs/tags/v99.10.0", "d" * 40 + "\trefs/tags/v99.11.0-rc1"]
        self.assertEqual(self.raised("quality"), (0, ""))
        known = self.tools()["quality"]
        self.assertEqual((known["newest"], known["releases"]["99.2.0"], known["releases"]["99.10.0"]), ("99.10.0", "b" * 40, "c" * 40))
        self.assertNotIn("99.11.0-rc1", known["releases"])
        self.assertEqual(self.tools()["programs"]["trivy"]["version"], "99.1.0")
        self.assertIn(f"v99.10.0&rev={'c' * 40}", self.read(raise_pins.CLEAN))
        self.assertEqual(self.read(raise_pins.SCAN), f"github:infinito-nexus/quality/{'c' * 40}\n")

    def test_without_a_new_release_every_file_stays_as_it_is(self):
        before = self.files()
        for part in ("quality", "linters", "medusa"):
            with self.subTest(part=part):
                self.assertEqual(self.raised(part), (0, ""))
                self.assertEqual(self.files(), before)

    def test_a_release_that_moved_or_is_gone_and_an_empty_answer_change_nothing(self):
        before = self.files()
        for part in ("quality", "core"):
            known = self.before[part]["releases"]
            newest, tags = list(known)[-1], self.tagged(known)
            for changed, named in (
                ([*tags[:-1], f"{MOVED}\trefs/tags/v{newest}"], newest),
                ([*tags[:-1], f"{MOVED}\trefs/tags/v0.0.1"], newest),
                ([], "names no release"),
            ):
                with self.subTest(part=part, named=named, tags=len(changed)):
                    self.tags = changed
                    code, said = self.raised(part)
                    self.assertEqual((code, self.files()), (1, before))
                    self.assertIn(named, said)

    def test_it_loads_on_a_system_without_fcntl(self):
        kept = {name: module for name, module in sys.modules.items() if name not in {"raise_pins", "marker", "loading"}}
        with unittest.mock.patch.dict(sys.modules, {**kept, "fcntl": None}, clear=True):
            self.assertIsNot(importlib.import_module("raise_pins"), raise_pins)

    def test_core_follows_its_newest_release(self):
        self.tags = [f"{MOVED}\trefs/tags/v100.0.0", "a" * 40 + "\trefs/tags/v99.0.0", *self.tagged(self.before["core"]["releases"])]
        self.assertEqual(self.raised("core"), (0, ""))
        self.assertEqual(self.tools()["core"], {**self.before["core"], "commit": MOVED, "releases": {"100.0.0": MOVED}})

    def test_a_new_linter_reaches_every_place_that_names_it(self):
        self.answers.update({"jscpd": "99.0.0", "ruff": "98.0.0"})
        self.assertEqual(self.raised("linters"), (0, ""))
        lizard = self.before["programs"]["lizard"]["version"]
        self.assertEqual([given for _words, given in self.ran], [f"ruff==98.0.0\nlizard=={lizard}", "", ""])
        self.assertEqual(self.read(raise_pins.LINT), "the new list\n")
        self.assertEqual({self.read(path) for path in MADE}, {"made anew\n"})
        for name, version in (("jscpd", "99.0.0"), ("ruff", "98.0.0")):
            self.assertEqual(self.tools()["programs"][name]["version"], version)
            for path, shape in raise_pins.PLACES[name].items():
                self.assertIn(shape.format(version), self.read(path))
                self.assertNotIn(shape.format(self.before["programs"][name]["version"]), self.read(path))

    def test_a_download_that_fails_leaves_every_file_as_it_was(self):
        self.answers["ruff"] = "98.0.0"
        before = self.files()
        for self.broken in ("uv", "npm"):
            with self.subTest(broken=self.broken), self.assertRaises(subprocess.CalledProcessError):
                self.raised("linters")
            self.assertEqual(self.files(), before)
            self.assertFalse(self.text.exists())

    def test_an_older_newest_release_is_refused_before_any_file_changes(self):
        self.answers.update({"medusa": "1.0.0", "ruff": "98.0.0", "lizard": "1.0.0"})
        self.taken_back = {"medusa", "lizard"}
        before = self.files()
        for part, named in (("medusa", "medusa"), ("linters", "lizard")):
            with self.subTest(part=part):
                code, said = self.raised(part)
                self.assertEqual((code, self.files()), (1, before))
                self.assertIn(named, said)

    def test_every_file_that_names_a_version_is_raised_with_it(self):
        packages = {name: name for name in self.answers} | raise_pins.PYPI
        before, held = self.files(), dict(self.answers)
        for part, name in ((part, name) for part, names in raise_pins.PARTS.items() for name in names):
            with self.subTest(name=name):
                self.answers = {**held, name: "9999.1.0"}
                self.assertEqual(self.raised(part), (0, ""))
                after, made = self.files(), {raise_pins.TOOLS, *raise_pins.MADE[part]}
                named = naming(rf"\b{re.escape(packages[name])}(?:==|@|\": \"){re.escape(held[name])}(?![\d.])")
                self.assertEqual({path for path in after if after[path] != before[path]} - made, named - made)
                for path, text in before.items():
                    (self.root / path).write_bytes(text)

    def test_every_raised_place_names_the_commit_of_the_newest_release_of_quality(self):
        known = self.before["quality"]
        self.assertEqual(naming(known["releases"][known["newest"]]) - FOLLOWS_THE_LAPTOP, set(raise_pins.FILES["quality"]))

    def test_a_scanner_answers_for_itself_or_stops_the_change(self):
        programs = {name: entry for name, entry in self.before["programs"].items() if entry["group"] == "quality" and "version" in entry}
        built = self.root / "built" / "bin"
        for name in programs:
            stub("cloud/other-version.sh", built / name)
        with unittest.mock.patch.object(raise_pins, "printed", lambda *_words: f"{built.parent}\n"):
            self.assertEqual(SCANNERS(self.before), dict.fromkeys(programs, "0.0.1"))
            stub("exit/0.sh", built / "trivy")
            with self.assertRaisesRegex(raise_pins.Refused, "trivy"):
                SCANNERS(self.before)
            (built / "trivy").unlink()
            with self.assertRaisesRegex(raise_pins.Refused, "trivy"):
                SCANNERS(self.before)

    def test_an_unknown_part_is_named_as_such(self):
        self.assertEqual(self.raised("everything")[0], 2)


class TestWaiting(RaiseCase):
    def test_a_release_is_taken_once_it_waited_and_the_newest_old_enough_until_then(self):
        self.answers["medusa"] = "9999.3.0"
        for times, taken in (
            ({"9999.3.0": ago(minutes=5), "9999.2.0": ago(minutes=-5)}, "9999.2.0"),
            ({"9999.3.0": ago(minutes=5)}, self.before["programs"]["medusa"]["version"]),
            ({"9999.3.0": ago(minutes=-5), "9999.4.0": LONG_AGO}, "9999.3.0"),
        ):
            with self.subTest(taken=taken):
                self.times = times
                self.assertEqual(self.raised("medusa"), (0, ""))
                self.assertEqual(self.tools()["programs"]["medusa"]["version"], taken)
                (self.root / raise_pins.TOOLS).write_text(json.dumps(self.before), encoding="utf-8")

    def test_a_version_held_already_needs_no_waiting(self):
        self.times = {self.before["programs"]["medusa"]["version"]: ago(hours=1)}
        before = self.files()
        self.assertEqual((self.raised("medusa"), self.files()), ((0, ""), before))

    def test_the_packages_a_program_needs_wait_as_long(self):
        self.answers["ruff"] = "98.0.0"
        self.assertEqual(self.raised("linters"), (0, ""))
        for (words, _given), option in zip(self.ran, ("--exclude-newer", "--exclude-newer", "--before"), strict=True):
            with self.subTest(words=words[:3]):
                age = datetime.now(UTC) - datetime.fromisoformat(words[words.index(option) + 1])
                self.assertLess(abs(age - raise_pins.WAIT), timedelta(minutes=5))

    def test_the_head_of_a_list_names_no_time_so_a_day_without_a_release_changes_nothing(self):
        self.answers["ruff"] = "98.0.0"
        self.assertEqual(self.raised("linters"), (0, ""))
        compiled = [words for words, _given in self.ran if words[0] == "uv"]
        self.assertEqual(len(compiled), 2)
        for words in compiled:
            with self.subTest(words=words[-3:]):
                head, moment = (words[words.index(option) + 1] for option in ("--custom-compile-command", "--exclude-newer"))
                self.assertIn("uv pip compile", head)
                self.assertNotIn(moment, head)

    def test_the_repositories_of_our_own_need_none(self):
        self.tags.append(f"{MOVED}\trefs/tags/v99.0.0")
        self.assertEqual(self.raised("quality"), (0, ""))
        self.assertEqual(self.tools()["quality"]["newest"], "99.0.0")


class TestDated(unittest.TestCase):
    def asked(self, name: str, answer: dict) -> tuple[str, dict[str, str]]:
        with unittest.mock.patch.object(raise_pins.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(answer).encode())):
            return raise_pins.dated(name)

    def test_each_registry_names_the_releases_nobody_took_back(self):
        def file(day: int, yanked: bool) -> dict:
            return {"upload_time_iso_8601": f"2020-01-0{day}T00:00:00Z", "yanked": yanked}

        pypi = {"info": {"version": "1.2.0"}, "releases": {"1.0.0": [], "1.1.0": [file(1, True)], "1.2.0": [file(3, False), file(2, False)]}}
        npm = {"dist-tags": {"latest": "1.2.0"}, "versions": {"1.1.0": {"deprecated": "x"}, "1.2.0": {}}, "time": {"created": "x", "1.1.0": "x", "1.2.0": "2020-01-02T00:00:00Z"}}
        for name, answer in (("ruff", pypi), ("jscpd", npm)):
            with self.subTest(name=name):
                self.assertEqual(self.asked(name, answer), ("1.2.0", {"1.2.0": "2020-01-02T00:00:00Z"}))

    def test_only_a_plain_version_of_a_registry_is_taken(self):
        for latest, other, taken in (("1.2.3", "1.2.2", "1.2.3"), ("1.2.3", "1.2.3rc1", "1.2.3"), ("1.2.3rc1", "1.2.2", None), ("1.2.3' | sh", "1.2.2", None)):
            with self.subTest(latest=latest, other=other), unittest.mock.patch.object(raise_pins, "dated", return_value=(latest, {latest: LONG_AGO, other: LONG_AGO})):
                if taken:
                    self.assertEqual(raise_pins.published("ruff", "1.0.0", datetime.now(UTC)), taken)
                else:
                    self.assertRaises(raise_pins.Refused, raise_pins.published, "ruff", "1.0.0", datetime.now(UTC))


class TestPullRequest(RaiseCase):
    def setUp(self):
        super().setUp()
        flows = {name: yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")) for name in ("update.yml", "test.yml", "scan.yml")}
        self.flows, self.jobs = flows, flows["update.yml"]["jobs"]

    def test_the_text_names_each_old_and_new_version(self):
        held = self.before["programs"]["ruff"]["version"]
        self.answers["ruff"] = "98.0.0"
        self.raised("linters")
        said = self.text.read_text(encoding="utf-8")
        self.assertEqual([line for line in said.splitlines() if line.startswith("| ")][2:], [f"| ruff | {held} | 98.0.0 |"])
        for rule in ("Nobody has read", "at least 3 days old", "may have moved too", "made here by hand is lost"):
            self.assertIn(rule, said)

    def test_the_text_of_core_names_its_releases(self):
        self.tags = [*self.tagged(self.before["core"]["releases"]), f"{MOVED}\trefs/tags/v100.0.0"]
        self.raised("core")
        self.assertRegex(self.text.read_text(encoding="utf-8"), r"(?m)^\| core \| .+ \| 100\.0\.0 \|$")

    def test_no_answer_of_a_program_reaches_the_text_unless_it_is_a_plain_version(self):
        self.tags.append(f"{MOVED}\trefs/tags/v99.0.0")
        with unittest.mock.patch.object(raise_pins, "scanners", lambda _tools: {"trivy": "99.1.0+own.words"}):
            self.assertEqual(self.raised("quality"), (0, ""))
        said = self.text.read_text(encoding="utf-8")
        self.assertNotIn("own.words", said)
        self.assertRegex(said, r"(?m)^\| trivy \| [\d.]+ \| no plain version \|$")

    def test_each_part_hands_over_only_the_files_it_raises(self):
        given = {entry["part"]: set(entry["paths"].split()) for entry in self.jobs["open-pins"]["strategy"]["matrix"]["include"]}
        self.assertEqual(given, {part: set(paths) for part, paths in raise_pins.FILES.items()})
        self.assertEqual(set(self.jobs["raise-pins"]["strategy"]["matrix"]["part"]), set(given))

    def started(self, job: dict) -> set[str]:
        """Returns:
            The workflows a step of the job starts.
        """
        ran = [step["run"] for step in job["steps"] if "run" in step]
        return set(re.findall(r"gh workflow run (\S+) --ref", "\n".join(ran)))

    def test_only_the_job_that_starts_checks_may_start_them(self):
        may = {name for name, job in self.jobs.items() if "permissions" in job and "actions" in job["permissions"]}
        self.assertTrue(may)
        self.assertEqual({name for name, job in self.jobs.items() if self.started(job)}, may)

    def test_every_check_of_a_branch_is_started_for_a_new_pull_request(self):
        events = {name: flow[True] for name, flow in self.flows.items()}
        checks = {name for name, on in events.items() if "push" in on}
        self.assertEqual(self.started(self.jobs["open-pins"]), checks)
        self.assertEqual({name for name in checks if "workflow_dispatch" not in events[name]}, set())


if __name__ == "__main__":
    unittest.main()
