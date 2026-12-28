from __future__ import annotations

import itertools
import os
import time
import unittest.mock
from collections.abc import Callable
from pathlib import Path

from _watch_support import HeavyCase

mock = unittest.mock


class TestHeavy(HeavyCase):
    def _closure(self, modules: int) -> Path:
        repo = self.base / f"closure{modules}"
        (repo / ".git").mkdir(parents=True)
        (repo / "pkg").mkdir()
        (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        for n in range(modules):
            (repo / "pkg" / f"m{n}.py").write_text(f"from pkg import m{n + 1}\n" if n + 1 < modules else "", encoding="utf-8")
        (repo / "test_wide.py").write_text("import pkg.m0\n", encoding="utf-8")
        return repo

    def test_a_large_import_closure_is_walked_and_one_past_the_bound_is_heavy_in_admit_and_hook(self):
        command = "python3 -m pytest test_wide.py"
        small = self._closure(1500)
        large = self._closure(2500)
        jumps = itertools.count(0, 3600)
        with mock.patch.object(time, "monotonic", side_effect=lambda: next(jumps)):
            self.assertTrue(self.light(command, small))
            self.assertFalse(self.heavy(command, small))
            self.assertFalse(self.light(command, large))
            self.assertTrue(self.heavy(command, large))

    def test_a_walk_past_the_byte_budget_is_heavy_in_admit_and_hook(self):
        command = "python3 -m pytest test_wide.py"
        self.assertEqual(self.watch.REACH_BYTES, 4 * 2**20)
        within, past = self._closure(4), self._closure(5)
        for repo, modules in ((within, 4), (past, 5)):
            for n in range(modules):
                with (repo / "pkg" / f"m{n}.py").open("a", encoding="utf-8") as module:
                    module.write("# " + "x" * 900_000 + "\n")
        self.assertTrue(self.light(command, within))
        self.assertFalse(self.heavy(command, within))
        self.assertFalse(self.light(command, past))
        self.assertTrue(self.heavy(command, past))

    def test_a_deep_dotted_import_stops_looking_at_the_first_missing_folder(self):
        (self.base / "ns" / "deep").mkdir(parents=True)
        (self.base / "ns" / "deep" / "mod.py").write_text("", encoding="utf-8")
        looked: list[str] = []
        isfile, isdir = os.path.isfile, os.path.isdir

        def counted(check: Callable[[str], bool]) -> Callable[[str], bool]:
            return lambda path: looked.append(path) or check(path)

        with mock.patch.object(self.watch.os.path, "isfile", counted(isfile)), mock.patch.object(self.watch.os.path, "isdir", counted(isdir)):
            self.assertEqual(self.watch.rooted_files(".".join(["absent"] + ["b"] * 97), (str(self.base),)), frozenset())
        self.assertLessEqual(len(looked), 3)
        self.assertEqual(self.watch.rooted_files("ns.deep.mod", (str(self.base),)), frozenset({str(self.base / "ns" / "deep" / "mod.py")}))

    def test_deep_imports_through_existing_folders_look_at_each_folder_once(self):
        repo = self.base / "tower"
        chain = ["b"] * 98
        os.makedirs(repo.joinpath(*chain))
        (repo / ".git").mkdir()
        imports = "".join(f"import {'.'.join(chain)}.x{k}\n" for k in range(2000))
        (repo / "test_tower.py").write_text(imports + "def test_x():\n    assert True\n", encoding="utf-8")
        looked: list[str] = []
        isfile, isdir = os.path.isfile, os.path.isdir

        def counted(check: Callable[[str], bool]) -> Callable[[str], bool]:
            return lambda path: looked.append(path) or check(path)

        start = time.perf_counter()
        with mock.patch.object(self.watch.os.path, "isfile", counted(isfile)), mock.patch.object(self.watch.os.path, "isdir", counted(isdir)):
            self.assertFalse(self.heavy("python3 -m pytest test_tower.py", repo))
        self.assertLess(time.perf_counter() - start, 10)
        self.assertLessEqual(len([path for path in looked if path.startswith(str(repo / "b"))]), 3 * (98 + 2000))


if __name__ == "__main__":
    unittest.main()
