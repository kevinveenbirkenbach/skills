from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from hub_support import template_files

TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
BASELINE = Path(__file__).resolve().parent / "fixtures" / "tooltips" / "native-titles.json"
SOURCES = (".js", ".j2", ".html")
NATIVE = (
    re.compile(r'\stitle="'),
    re.compile(r"\.title\s*=(?!=)"),
    re.compile(r"""setAttribute\(\s*["']title["']"""),
    re.compile(r'\bh\("[a-z0-9]+", \{[^{}]*\btitle:'),
)


def native_titles(text: str) -> int:
    """Args:
        text: a template's source.

    Returns:
        How many native title tooltips it sets: a title="" attribute, a .title assignment, a setAttribute("title")
        and a title key in the attributes of an h() call.
    """
    return sum(len(pattern.findall(line)) for line in text.splitlines() for pattern in NATIVE)


def counts(folder: Path) -> dict[str, int]:
    """Args:
        folder: a templates directory.

    Returns:
        Path below folder to native_titles() for every template that sets at least one.
    """
    found = {}
    for name, path in template_files(folder, *SOURCES):
        count = native_titles(path.read_text(encoding="utf-8"))
        if count:
            found[name] = count
    return found


def grown(folder: Path, baseline: dict[str, int]) -> list[str]:
    """Args:
        folder: a templates directory.
        baseline: file name to the native titles it held when requirement 264 landed.

    Returns:
        "file: before -> now" for every template that sets more native titles than its baseline, a new file from 0.
    """
    return [f"{name}: {baseline.get(name, 0)} -> {count}" for name, count in counts(folder).items() if count > baseline.get(name, 0)]


class TestNativeTitles(unittest.TestCase):
    def test_no_template_sets_a_new_native_title(self):
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        self.assertEqual(grown(TEMPLATES, baseline), [])

    def test_the_new_hint_helpers_set_no_native_title(self):
        for name in ("keymap.js", "page-keys.js"):
            with self.subTest(name=name):
                self.assertEqual(native_titles((TEMPLATES / name).read_text(encoding="utf-8")), 0)

    def test_the_lint_finds_a_planted_native_title_in_a_template_copy(self):
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            for name in ("keymap.js", "page-keys.js", "index.html.j2"):
                shutil.copy(TEMPLATES / name, copy / name)
            before = counts(copy)
            self.assertNotIn("page-keys.js", before)
            with (copy / "page-keys.js").open("a", encoding="utf-8") as handle:
                handle.write('\n  const planted = h("button", {type: "button", title: "Planted"});\n  planted.setAttribute("title", "again");\n')
            with (copy / "index.html.j2").open("a", encoding="utf-8") as handle:
                handle.write('<button title="Planted">x</button>\n')
            after = counts(copy)
            self.assertEqual({name: count - before.get(name, 0) for name, count in after.items()}, {"index.html.j2": 1, "page-keys.js": 2})
            self.assertIn("page-keys.js: 0 -> 2", grown(copy, baseline))

    def test_each_native_form_counts_and_lookalikes_do_not(self):
        self.assertEqual(native_titles('<a title="x">'), 1)
        self.assertEqual(native_titles("button.title = hint;"), 1)
        self.assertEqual(native_titles('node.setAttribute("title", hint);'), 1)
        self.assertEqual(native_titles('h("span", {class: "x", title: hint}, "y")'), 1)
        self.assertEqual(native_titles('if (a.title === b.title) { h("span", {"data-tip": hint}); }'), 0)
        self.assertEqual(native_titles('FullText.tip(node, hint); h("h2", {}, title);'), 0)


if __name__ == "__main__":
    unittest.main()
