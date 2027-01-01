from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import SKILL, git

sys.path.insert(0, str(SKILL / "scripts"))

import review_parts
import review_scope

NAMES = ("first", "second", "third", "last")


def program(**bodies: str) -> str:
    """Args:
        bodies: the value each function of NAMES returns, its name without one.
    """
    returned = {**{name: name for name in NAMES}, **bodies}
    blocks = [f"def {name}(value):\n" + "".join(f"    step_{at} = '{name}'\n" for at in range(6)) + f"    return {returned[name]}\n" for name in NAMES]
    return "\n\n".join(blocks)


class PartCase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        self.commit({"old.py": program(), "keep.txt": "x\n"})
        self.base = git(self.repo, "rev-parse", "HEAD").strip()

    def commit(self, files: dict[str, str | bytes]) -> None:
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "change", "--allow-empty")

    def change(self, path: str) -> review_parts.Change:
        scope = review_scope.Scope(review_scope.RANGE, self.base, git(self.repo, "rev-parse", "HEAD").strip(), "test")
        return review_parts.changes(self.repo, scope, [path])[path]

    def parts(self, path: str, text: str | bytes) -> list[review_parts.Part]:
        self.commit({path: text})
        return review_parts.split(self.change(path))


class WhatAPartIs(PartCase):
    def test_a_change_in_the_last_function_keeps_the_part_of_the_first(self) -> None:
        for path in ("old.py", "new.py"):
            with self.subTest(path=path):
                before = self.parts(path, program(first="1", last="1"))
                after = self.parts(path, program(first="1", last="2"))
                self.assertEqual(before[0], after[0])
                self.assertNotEqual(before[-1].digest, after[-1].digest)
                self.assertEqual(len({part.digest for part in after} - {part.digest for part in before}), 1)

    def test_a_part_that_moved_is_the_same_part_at_another_line(self) -> None:
        text = program(first="1", last="1")
        before, after = self.parts("old.py", text), self.parts("old.py", "import os\nimport re\n" + "\n" * 8 + text)
        moved = {part.digest: part for part in after}
        self.assertEqual([moved[part.digest].wide.start - part.wide.start for part in before[1:]], [10] * len(before[1:]))

    def test_every_changed_line_stands_in_one_part_and_changing_it_makes_that_part_new(self) -> None:
        text = program(first="1", third="3")
        lines = text.splitlines()
        for path in ("old.py", "new.py"):
            before = self.parts(path, text)
            changed = [line.new for hunk in self.change(path).hunks for line in hunk if line.text.startswith(b"+")]
            for number in changed:
                with self.subTest(path=path, number=number):
                    self.assertEqual(sum(number in part.own for part in before), 1)
                    other = [f"{line} # new" if at == number else line for at, line in enumerate(lines, 1)]
                    after = self.parts(path, "\n".join(other) + "\n")
                    self.assertNotIn(review_parts.holding(after, number).digest, {part.digest for part in before})

    def test_a_part_whose_lines_around_change_is_new_as_well(self) -> None:
        text = program(first="1")
        before = self.parts("new.py", text)
        after = self.parts("new.py", text.replace("def second(value):", "def second(other):"))
        self.assertEqual([part.digest in {row.digest for row in before} for part in after], [False, False, True, True])

    def test_a_removed_line_a_line_break_and_the_mode_are_changes_too(self) -> None:
        plain = {part.digest for part in self.parts("old.py", program(first="1"))}
        for name, text in (("removed", program(first="1").replace("    step_3 = 'last'\n", "")), ("line break", program(first="1").replace("return 1\n", "return 1\r\n"))):
            with self.subTest(name):
                self.assertTrue({part.digest for part in self.parts("old.py", text)} - plain)
        (self.repo / "old.py").chmod(0o755)
        self.assertTrue(plain.isdisjoint({part.digest for part in self.parts("old.py", program(first="1"))}))

    def test_equal_parts_of_one_file_are_two(self) -> None:
        block = "def same():\n    return 1\n"
        parts = self.parts("new.py", "\n\n".join([block] * 7))
        self.assertEqual(len({part.digest for part in parts}), len(parts))
        self.assertEqual(len(parts), 7)

    def test_a_file_git_shows_no_line_of_is_one_part_of_its_content(self) -> None:
        [empty] = self.parts("empty", "")
        [binary] = self.parts("model.bin", b"\0one")
        [other] = self.parts("model.bin", b"\0two")
        self.assertEqual(len({empty.digest, binary.digest, other.digest}), 3)

    def test_a_file_of_any_name_is_found(self) -> None:
        for path in ('a "b".py', "[id].py", "é è.py", "a\tb.py"):
            with self.subTest(path=path):
                self.assertEqual([part.path for part in self.parts(path, "x = 1\n")], [path])

    def test_a_link_that_becomes_a_program_shows_both_and_keeps_its_parts(self) -> None:
        (self.repo / "tool.py").symlink_to("old.py")
        self.commit({})
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        (self.repo / "tool.py").unlink()
        before = self.parts("tool.py", program(last="1"))
        shown = review_parts.quoted(self.change("tool.py"), before)
        self.assertEqual([line for line in ("-old.py", "+    return 1") if line in shown.splitlines()], ["-old.py", "+    return 1"])
        after = self.parts("tool.py", program(last="2"))
        self.assertEqual([part.digest for part in after][:-1], [part.digest for part in before][:-1])
        self.assertNotEqual(after[-1].digest, before[-1].digest)

    def test_a_path_the_change_leaves_alone_is_refused(self) -> None:
        with self.assertRaises(review_scope.ScopeError):
            self.change("keep.txt")


class WhatAReaderSees(PartCase):
    def test_all_parts_together_show_every_line_of_the_patch(self) -> None:
        parts = self.parts("old.py", program(first="1", third="3", last="4"))
        shown = review_parts.quoted(self.change("old.py"), parts)
        patch = git(self.repo, "diff", self.base, "HEAD", "--", "old.py")
        marked = [line for line in patch.splitlines() if line[:1] in ("+", "-")]
        self.assertEqual([line for line in shown.splitlines() if line[:1] in ("+", "-")], marked)

    def test_one_part_shows_its_own_lines_at_the_place_they_stand(self) -> None:
        text = program(first="1", last="1")
        parts = self.parts("new.py", text)
        shown = review_parts.quoted(self.change("new.py"), [parts[-1]])
        start, count = map(int, re.search(r"^@@ -0,0 \+(\d+),(\d+) @@$", shown, re.MULTILINE).groups())
        self.assertEqual([line[1:] for line in shown.splitlines()[-count:]], text.splitlines()[start - 1:start - 1 + count])
        self.assertNotIn("def first", shown)


if __name__ == "__main__":
    unittest.main()
