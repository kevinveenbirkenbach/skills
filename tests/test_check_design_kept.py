"""Requirement 516: how marks and pictures are kept and calibrated."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import threading
import unittest.mock
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from _design_support import PAGE, SKILL, DesignCase, answer, module

council, marks, pictures = module("look.council"), module("look.marks"), module("look.pictures")


class TestSeveralSessions(DesignCase):
    def _at_once(self, *calls: Callable[[], str | None]) -> list[str | None]:
        """Args:
            calls: what the sessions do; each one that read what is kept waits
                for the others, or until it is clear that they wait outside.

        Returns:
            What each call gave back.
        """
        met, known = threading.Barrier(len(calls)), council.kept

        def waiting(name: str) -> list | dict | None:
            found = known(name)
            with contextlib.suppress(threading.BrokenBarrierError):
                met.wait(1)
            return found

        with unittest.mock.patch.object(council, "kept", waiting), ThreadPoolExecutor() as pool:
            return [done.result() for done in [pool.submit(call) for call in calls]]

    def _answered(self, mark: int) -> str:
        try:
            marks.keep("0" * 64, answer(mark))
        except marks.Refused:
            return "refused"
        return "kept"

    def test_no_answer_of_a_reader_takes_the_place_of_another_one(self):
        with unittest.mock.patch.dict(os.environ, self.env):
            self.assertEqual(self._answered(72), "kept")
            self.assertEqual(sorted(self._at_once(partial(self._answered, 40), partial(self._answered, 90))), ["kept", "refused"])
            self.assertEqual(len(marks.readings("0" * 64)), 2)

    def test_what_each_session_took_is_kept(self):
        with unittest.mock.patch.dict(os.environ, self.env):
            self._at_once(*(partial(pictures.take, ["false"], self.repo, self.repo, "before", {page: "state"}) for page in (PAGE, "site/about.html")))
            self.assertEqual(set(pictures.taken(self.repo / pictures.FOLDER / "before")), {PAGE, "site/about.html"})


class TestCalibration(DesignCase):
    def listed(self, *judged: str) -> str:
        """Returns:
            A list with one page per word, each with pictures of its own.
        """
        entries = [{"name": f"page {number}", "folder": f"page-{number}", "judged": word} for number, word in enumerate(judged)]
        for number, entry in enumerate(entries):
            folder = self.root / entry["folder"]
            folder.mkdir(exist_ok=True)
            for view in module("look.pictures").VIEWS:
                (folder / f"{view}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + str(number).encode())
        path = self.root / "judged.json"
        path.write_text(json.dumps(entries), encoding="utf-8")
        return str(path)

    def marked(self, *totals: int) -> None:
        total = module("look.pictures").total
        self.record({total(self.root / f"page-{number}"): answer(mark) for number, mark in enumerate(totals)})

    def test_the_marks_stand_beside_the_judgement_and_a_misfit_ends_with_1(self):
        path = self.listed("praised", "refused", "refused")
        self.assertEqual(self.ok("brief", "--judged", path).count("## Pictures "), 3)
        self.stopped("calibrate", "--judged", path, words=("3 pages need a reader first", "page-0, page-1, page-2"))
        self.marked(85, 40, 88)
        done = self.call("calibrate", "--judged", path)
        self.assertEqual(done.returncode, 1)
        for row in ("| page 0 | praised | 85 | passes | yes |", "| page 1 | refused | 40 | stopped | yes |", "| page 2 | refused | 88 | passes | NO |"):
            self.assertIn(row, done.stdout)

    def test_marks_that_all_fit_end_with_0(self):
        path = self.listed("praised", "refused")
        self.marked(85, 40)
        self.assertNotIn("NO", self.ok("calibrate", "--judged", path))

    def test_other_questions_let_the_same_pages_be_judged_again(self):
        path = self.listed("praised")
        self.marked(40)
        copied = self.root / "skills"
        for name in (SKILL.name, "kvb-code-review", "kvb-org-organize"):
            shutil.copytree(SKILL.with_name(name), copied / name, ignore=shutil.ignore_patterns("__pycache__"))
        with (copied / SKILL.name / "reader.md").open("a", encoding="utf-8") as reader:
            reader.write("Look twice.\n")
        self.program = copied / SKILL.name / "scripts" / "design.py"
        self.assertEqual(self.ok("brief", "--judged", path).count("## Pictures "), 1)
        self.marked(85)
        self.assertIn("| yes |", self.ok("calibrate", "--judged", path))

    def test_a_list_with_another_word_is_refused(self):
        self.stopped("calibrate", "--judged", self.listed("liked"), words=("praised or refused",))

    def test_a_list_may_name_a_folder_an_earlier_brief_printed(self):
        first = self.listed("praised")
        printed = Path(self.ok("brief", "--judged", first).split("## Pictures ")[1].split("\n- ")[1]).parent
        taken = {path.name: path.read_bytes() for path in printed.glob("*.png")}
        again = self.root / "again.json"
        again.write_text(json.dumps([{"name": "page", "folder": str(printed), "judged": "praised"}]), encoding="utf-8")
        self.assertEqual(self.ok("brief", "--judged", str(again)).count(f"- {printed}/"), 4)
        self.assertEqual({path.name: path.read_bytes() for path in printed.glob("*.png")}, taken)


if __name__ == "__main__":
    unittest.main()
