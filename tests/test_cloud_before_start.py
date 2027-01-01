"""What a new cloud agent could reuse, and what the set-ups cost (requirement 532)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import tracemalloc
import unittest.mock
import zipfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills" / "kvb-org-parallel" / "scripts"), str(ROOT / "cloud" / "agent")]

import door
import package_norm
import parcel
from reuse import before_start, handedin, reuseblock, setup_minutes

RULES = ROOT / "cloud" / "CLAUDE.md"
SAID = "Set-up minutes: {}\nInstalled by hand: {}\n"
WEEK = "2026-53"
SESSION = "https://claude.ai/code/session_0123456789"
BOTH = ("reuse agent walle-tv: ", "reuse package walle-tv-20261230-2014.zip: ")


def ran(main: Callable[[list[str]], int], *words: object) -> tuple[int, str, str]:
    """Returns:
        (exit code, stdout, stderr) of a program.
    """
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main([str(word) for word in words])
        except SystemExit as error:
            code = error.code
    return code, out.getvalue(), err.getvalue()


def patch(*files: str) -> str:
    return "".join(f"diff --git a/{file} b/{file}\n" for file in files)


class ReuseCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.packages = self.base / "packages"
        self.packages.mkdir()
        self.lanes: list[dict] = []
        self.gap = ""
        self.task = self.base / "walle-radio.txt"
        self.text("cloud/machine/marker.py", "Requirement: docs/requirements/532-a-cloud-agent-reuses-what-is-there.md")

    def text(self, touches: str, requirement: str) -> None:
        task = f"repository: o/r\nBranch: feature/radio\nChange {touches}.\n{requirement}\n"
        self.task.write_text(reuseblock.with_block(task, reuseblock.points_of(RULES)), encoding="utf-8")

    def works(self, topic: str, **other: object) -> None:
        """Puts an agent on the list that works on the account and in the folder of the new task."""
        self.lanes.append({"topic": topic, "repository": "o/r", "account": "account-1", "state": "working", "url": SESSION, "files": ["cloud/machine/loading.py"], **other})

    def hands_in(self, name: str, files: dict[str, str], week: str) -> None:
        """Args:
            name: of the zip or of the folder.
            files: per file of the package its text.
        """
        (self.packages / week).mkdir(exist_ok=True)
        place = self.packages / week / name
        if place.suffix == ".zip":
            with zipfile.ZipFile(place, "w") as archive:
                for file, text in files.items():
                    archive.writestr(file, text)
            return
        place.mkdir()
        for file, text in files.items():
            (place / file).write_text(text, encoding="utf-8")

    def profile(self, topic: str, **other: object) -> str:
        return json.dumps({"topic": topic, "repository": "o/r", "version": 1, "state": "ready", **other})

    def asks(self, *more: str) -> tuple[int, str, str]:
        agents = self.base / "agents.json"
        agents.write_text(json.dumps({"lanes": self.lanes, "error": self.gap}), encoding="utf-8")
        return ran(before_start.main, self.task, "--account", "account-1", "--agents", agents, "--packages", self.packages, "--rules", RULES, *more)


class TestBeforeAStart(ReuseCase):
    def test_nothing_fits(self) -> None:
        self.works("other-account", account="account-2")
        self.works("other-repository", repository="o/x")
        self.works("other-folder", files=["docs/page.md", "cloud/README.md"])
        self.hands_in("other-20261230-2014.zip", {"package.json": self.profile("other"), "HANDOVER.md": SAID.format(1, "nothing"), "commits.patch": patch("docs/requirements/471-x.md")}, WEEK)
        self.assertEqual(self.asks(), (0, "go\n", ""))

    def test_a_living_agent_that_knows_the_folder(self) -> None:
        for state in ("working", "needs you", "done", "handed over"):
            with self.subTest(state=state):
                self.lanes.clear()
                self.works("less", files=["cloud/machine/", "docs/a.md"])
                self.text("cloud/machine/marker.py and cloud/agent/", "Requirement: none, a trial")
                self.works("walle-tv", state=state, repository="O/R", files=["cloud/machine/loading.py", "cloud/agent/parcel.py"])
                code, told, _ = self.asks()
                self.assertEqual((code, told), (1, f"reuse agent walle-tv: it works on account-1 and knows O/R, cloud/agent, cloud/machine; {SESSION}\n"))

    def test_a_dead_agent_is_none(self) -> None:
        for state in ("silent", "stopped", "failed", "start failed", "not started", "at the limit"):
            with self.subTest(state=state):
                self.lanes.clear()
                self.works("walle-tv", state=state)
                self.assertEqual(self.asks(), (0, "go\n", ""))

    def test_the_package_of_an_agent_names_its_files(self) -> None:
        self.works("walle-tv")
        del self.lanes[0]["files"]
        self.assertEqual(self.asks(), (0, "unknown: nobody names the files of walle-tv, a living agent of this account in o/r\ngo\n", ""))
        self.hands_in("walle-tv-20261230-2014.zip", {"package.json": self.profile("walle-tv"), "HANDOVER.md": SAID.format(1, "nothing"), "commits.patch": patch("cloud/machine/core.py")}, WEEK)
        code, told, _ = self.asks()
        self.assertEqual(code, 1)
        self.assertTrue(told.startswith(BOTH[0]), told)

    def test_a_file_without_an_ending_names_its_folder(self) -> None:
        for touches, folder in (("cloud/machine/cloud-ready", "cloud/machine"), ("roles/x/files/Dockerfile", "roles/x/files")):
            with self.subTest(touches=touches):
                self.lanes.clear()
                self.text(touches, "Requirement: none")
                self.works("walle-tv", files=[f"{folder}/other.py"])
                self.assertIn(f"knows o/r, {folder}; ", self.asks()[1])

    def test_what_cannot_be_compared_is_said(self) -> None:
        self.works("walle-tv")
        for nothing in ("what you find", "it by 30/12/2026.\nBranch: feature/cloud/ready-machine\nYour branch is feature/cloud/ready-machine, no other"):
            with self.subTest(nothing=nothing):
                self.text(nothing, "Requirement: none")
                self.assertEqual(self.asks(), (0, "unknown: the text names no file or folder, so no agent was compared\ngo\n", ""))
        self.text("cloud/machine/marker.py", "Requirement: none")
        self.lanes.clear()
        self.works("by-hand", account="")
        self.assertEqual(self.asks(), (0, "unknown: the list names no account for by-hand, a living agent in o/r\ngo\n", ""))

    def test_a_day_and_none_are_no_requirement(self) -> None:
        self.text("cloud/machine/marker.py", "Requirement: none, order of 2026-12-30, see 12")
        for topic, line in (("one", "none, order 12 of 2026-12-30"), ("two", "471 and 12, order of 30 December 2026"), ("three", "471, see 2026-12-30T10:00, 30 and 12")):
            self.hands_in(f"{topic}-1.zip", {"package.json": self.profile(topic), "HANDOVER.md": f"Requirement: {line}\n"}, WEEK)
        self.assertEqual(self.asks(), (0, "go\n", ""))
        self.text("cloud/machine/marker.py", "Requirement: docs/requirements/012-x.md, order of 30 December 2026")
        self.assertEqual(self.asks()[1], "reuse package two-1.zip: it is work on the same requirement, 12; its state is ready\n")

    def test_a_package_on_the_same_topic_or_requirement(self) -> None:
        self.hands_in("walle-radio-20261229T101112Z", {"HANDOVER.md": SAID.format(1, "nothing"), "PRIVATE.md": "x", "changes.patch": patch("a.txt")}, "2026-52")
        self.hands_in("by-file-7.zip", {"package.json": self.profile("by-file", state="proposal"), "HANDOVER.md": "", "commits.patch": ""}, WEEK)
        self.hands_in("by-patch-8.zip", {"package.json": self.profile("by-patch"), "HANDOVER.md": "x", "commits.patch": patch("docs/requirements/532-a.md")}, WEEK)
        self.hands_in("by-line-9.zip", {"package.json": self.profile("by-line", state="proposal"), "HANDOVER.md": "**Requirement:** 471 and 532\n"}, WEEK)
        self.hands_in("elsewhere-9.zip", {"package.json": self.profile("elsewhere", repository="o/x"), "HANDOVER.md": "Requirement: 532\n"}, WEEK)
        code, told, _ = self.asks()
        self.assertEqual(code, 1)
        self.assertEqual(told.splitlines(), [
            "reuse package by-line-9.zip: it is work on the same requirement, 532; its state is proposal",
            "reuse package by-patch-8.zip: it is work on the same requirement, 532; its state is ready",
            "reuse package walle-radio-20261229T101112Z: it is work on the same topic; its state is handed over",
            "unknown: the package by-file-7.zip: it holds no HANDOVER.md",
        ])

    def test_the_newest_package_of_a_topic_counts(self) -> None:
        for name, version in (("walle-radio-20261230-0900.zip", 3), ("walle-radio-20261230-2014.zip", 1)):
            self.hands_in(name, {"package.json": self.profile("walle-radio", version=version), "HANDOVER.md": "x"}, WEEK)
        self.assertTrue(self.asks()[1].startswith("reuse package walle-radio-20261230-2014.zip: "))

    def test_a_text_without_a_line_of_the_block_is_refused_and_the_line_named(self) -> None:
        points = reuseblock.points_of(RULES)
        whole = self.task.read_text(encoding="utf-8")
        for point in points:
            with self.subTest(point=point):
                self.task.write_text(whole.replace(f"- {point}", ""), encoding="utf-8")
                code, told, reason = self.asks("--because", "it is another part")
                self.assertEqual((code, told), (2, ""))
                self.assertTrue(reason.partition("Missing: ")[2].startswith(f"{point}; give "), reason)

    def test_a_start_in_spite_of_a_hint_keeps_its_reason(self) -> None:
        self.works("walle-tv")
        kept = self.task.with_suffix(".reuse.json")
        self.assertEqual((self.asks()[0], kept.exists()), (1, False))
        for reason in ("", "  "):
            with self.subTest(reason=reason):
                self.assertEqual((self.asks("--because", reason)[0], kept.exists()), (2, False))
        code, told, _ = self.asks("--because", "it waits for the owner")
        self.assertEqual((code, told.splitlines()[-1]), (0, f"go: the reason is kept in {kept}"))
        held = json.loads(kept.read_text(encoding="utf-8"))
        self.assertEqual((held["because"], len(held["hints"])), ("it waits for the owner", 1))

    def test_what_it_cannot_judge_is_said_or_refused(self) -> None:
        self.gap = "GitHub did not answer"
        self.hands_in("broken-1.zip", {"package.json": "{}", "HANDOVER.md": "x"}, WEEK)
        (self.packages / WEEK / "torn-2.zip").write_bytes(b"no zip")
        self.hands_in("empty-3.zip", {"package.json": self.profile("empty", repository=None), "HANDOVER.md": "x"}, WEEK)
        damaged = self.packages / WEEK / "damaged-4.zip"
        with zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("HANDOVER.md", "x" * 999)
        content = damaged.read_bytes()
        damaged.write_bytes(content[:41] + b"\xff" * 4 + content[45:])
        self.hands_in("deep-5.zip", {"package.json": "[" * 200_000, "HANDOVER.md": "x"}, WEEK)
        packed = self.packages / WEEK / "packed-6.zip"
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_LZMA) as archive:
            archive.writestr("HANDOVER.md", "x" * 999)
        (self.packages / WEEK / "torn-2.questions.md").write_text("beside a package", encoding="utf-8")
        code, told, _ = self.asks()
        self.assertEqual((code, len(told.splitlines())), (0, 8), told)
        for part in ("broken-1.zip: its package.json cannot be read", "torn-2.zip: it cannot be opened", "damaged-4.zip: it cannot be opened", "deep-5.zip: its package.json cannot be read", "packed-6.zip: it is packed in another way", "empty-3.zip: its package.json cannot be read: no valid repository", "not whole: GitHub did not answer"):
            self.assertIn(part, told)
        for wrong, named in ({"account": None}, "None"), ({"files": [7]}, "7"), ({"files": "cloud/machine/core.py"}, "files is no list"), ({}, "'account'"):
            with self.subTest(wrong=wrong):
                self.lanes.clear()
                self.works("walle-tv", **wrong)
                if not wrong:
                    del self.lanes[0]["account"]
                code, _, reason = self.asks()
                self.assertEqual(code, 2)
                self.assertIn(named, reason)

    def test_a_package_that_grows_or_names_a_file_twice_is_not_read(self) -> None:
        (self.packages / WEEK).mkdir()
        place, size = self.packages / WEEK / "grows-1.zip", 8_000_000
        with zipfile.ZipFile(place, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("HANDOVER.md", "x" * size)
            archive.writestr("commits.patch", "x")
        with unittest.mock.patch.object(handedin, "MOST_BYTES", size + 1):
            self.assertEqual(len(handedin.texts_in(place)), 2)
        with unittest.mock.patch.object(handedin, "MOST_BYTES", size), self.assertRaisesRegex(handedin.Unread, "grows over"):
            handedin.texts_in(place)
        place.write_bytes(place.read_bytes().replace(size.to_bytes(4, "little"), (1).to_bytes(4, "little")))
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        with unittest.mock.patch.object(handedin, "MOST_BYTES", 1000), self.assertRaises(handedin.Unread):
            handedin.texts_in(place)
        self.assertLess(tracemalloc.get_traced_memory()[1], size // 4)
        with self.assertWarns(UserWarning), zipfile.ZipFile(place, "w") as archive:
            archive.writestr("HANDOVER.md", "x")
            archive.writestr("HANDOVER.md", "y")
        with self.assertRaisesRegex(handedin.Unread, "two files of one name"):
            handedin.texts_in(place)

    def test_the_text_of_an_order_passes(self) -> None:
        task, orders = self.base / "task.txt", self.base / "orders"
        orders.mkdir()
        task.write_text("repository: o/r\nChange docs/a.md.\nRequirement: none, a trial\nStatic: make test\nE2E: make e2e\nMinutes: 20\n", encoding="utf-8")
        words = ("order", task, "--topic", "radio", "--owner", "Skills", "--repository", "o/r", "--branch", "feature/radio", "--base", "b" * 40, "--skills", "c" * 40, "--orders", orders)
        self.assertEqual(ran(package_norm.main, *words)[0], 2)
        self.assertEqual(ran(package_norm.main, *words, "--rules", self.packages / "none.md")[0], 2)
        self.assertEqual(ran(package_norm.main, *words, "--rules", RULES)[0], 0)
        self.task = orders / "radio.txt"
        self.works("walle-tv", files=["skills/kvb-org-parallel/package.md", "scripts/a.py"])
        self.assertEqual(self.asks(), (0, "go\n", ""))


class TestSetupMinutes(ReuseCase):
    def test_each_week_is_summed_up_and_nobody_counts_twice(self) -> None:
        for name, week, minutes, by_hand in (("one-1.zip", "2026-52", 4, "Nothing."), ("one-2.zip", "2026-52", 5, "nothing"), ("two-20261230T101112Z", "2026-52", 2.5, "jq, rsync"), ("three-1.zip", "2026-53", 1, "none")):
            topic = name.partition("-")[0]
            files = {"HANDOVER.md": f"# Hand-over\n\n- {SAID.format(f'**{minutes}**', by_hand)}"}
            self.hands_in(name, files if topic == "two" else {**files, "package.json": self.profile(topic, version=int(name[-5]))}, week)
        self.hands_in("four-1.zip", {"package.json": self.profile("four"), "HANDOVER.md": "Set-up minutes: 3\n"}, WEEK)
        self.hands_in("five-1.zip", {"package.json": "x", "HANDOVER.md": "x"}, WEEK)
        code, told, _ = ran(setup_minutes.main, self.packages)
        self.assertEqual(code, 0)
        lines = told.splitlines()
        self.assertEqual(lines[:3], [
            "2026-52: 2 agents, 7.5 minutes of set-up; by hand: two: jq, rsync",
            "2026-53: 1 agents, 1 minutes of set-up; by hand: nothing",
            "unsaid: four-1.zip names no set-up minutes or not what was installed by hand",
        ])
        self.assertTrue(lines[3].startswith("unread: five-1.zip: "))

    def test_the_handover_and_the_sum_agree_on_each_line(self) -> None:
        lines = {"3": "jq", "**2.5** minutes": "_nothing_", "3.": "**none.**", "4 (measured)": "a, b"}
        refused = {"3min": "**", "3,5": "", "about 3": " ", "12345": "_", "1:30": "."}
        for said, taken in ((lines, True), (refused, False)):
            for minutes, by_hand in said.items():
                with self.subTest(minutes=minutes, by_hand=by_hand):
                    text = SAID.format(minutes, by_hand)
                    (self.base / "HANDOVER.md").write_text(text, encoding="utf-8")
                    self.assertEqual(len(parcel.unsaid(self.base / "HANDOVER.md")), 0 if taken else 2)
                    read = [pattern.search(text) is not None for pattern in (handedin.MINUTES, handedin.BY_HAND)]
                    self.assertEqual(read, [taken, taken])

    def test_a_handover_that_is_no_text_is_refused(self) -> None:
        handover = self.base / "HANDOVER.md"
        handover.write_bytes(SAID.format(1, "nothing").encode() + b"gr\xfcn")
        with self.assertRaisesRegex(door.Refused, "write it anew"):
            parcel.unsaid(handover)

    def test_no_folder_of_packages(self) -> None:
        self.assertEqual(ran(setup_minutes.main, self.base / "none")[0], 2)

    def test_a_folder_without_a_package_is_said(self) -> None:
        self.assertEqual(ran(setup_minutes.main, self.packages)[:2], (0, "no package lies there\n"))


class TestBlock(unittest.TestCase):
    def test_a_page_without_the_block_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "CLAUDE.md"
            page.write_text(f"## {reuseblock.HEADING}\n\n## Git\n\n- Push only\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "take cloud/CLAUDE.md of a checkout"):
                reuseblock.points_of(page)

    def test_the_block_comes_once(self) -> None:
        points = reuseblock.points_of(RULES)
        once = reuseblock.with_block("the task", points)
        self.assertEqual(reuseblock.with_block(once, points), once)
        self.assertEqual(once.count(points[0]), 1)


if __name__ == "__main__":
    unittest.main()
