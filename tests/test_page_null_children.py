from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, template_files
from test_hub_page_signatures import arguments, masked

INSERTS = re.compile(r"\.(?:replaceChildren|append|prepend|before|after|replaceWith)\(")
TAKEN_OR_GROUPED = re.compile(r"(?<=[\w$\])])\([^()]*\)|\(([^()]*)\)")
CONDITION = re.compile(r"[^?:,\[\]]*\?\s")
MISSING = re.compile(r"\b(?:null|undefined)\b|&&|\?\.")
FILTERED = ".filter(Boolean)"
SHOWN = (
    'box.append(tail ? h("p", {}, tail) : null);',
    'box.replaceChildren(head, open && h("p"));',
    'box.prepend(...(open ? [head, tail ? h("p") : undefined] : []));',
    "box.after(view?.node);",
)
KEPT = (
    'box.append(h("p", {}, tail ? "more" : null));',
    'box.replaceChildren(...[head, tail ? h("p") : null].filter(Boolean));',
    'box.append(open && tail !== null ? h("p") : head);',
    "box.replaceChildren(...rows.filter((row) => row !== null && row !== undefined));",
)


def handed_on(value: str) -> str:
    """Args:
        value: one argument of a call, masked().

    Returns:
        The values it stands for: value without its conditions and without what its own calls take, since h() leaves a
        missing child out.
    """
    count = 1
    while count:
        value, count = TAKEN_OR_GROUPED.subn(lambda part: "" if part[1] is None else f"[{part[1]}]", value)
    return CONDITION.sub("", value)


def null_children(folder: Path) -> list[str]:
    """Args:
        folder: a templates directory.

    Returns:
        "file:line" of every call of the DOM's own insertion methods that may get null or undefined: unlike h(), the
        browser then shows that word.
    """
    found = []
    for name, path in template_files(folder, ".js"):
        code = masked(path.read_text(encoding="utf-8"))
        for call in INSERTS.finditer(code):
            values = [value for value in arguments(code, call.end()) if not value.endswith(FILTERED)]
            if any(MISSING.search(handed_on(value)) for value in values):
                found.append(f"{name}:{code.count(chr(10), 0, call.start()) + 1}")
    return found


class TestNullChildren(unittest.TestCase):
    def test_no_page_script_hands_the_dom_a_part_that_may_be_missing(self):
        self.assertEqual(null_children(HUB / "templates"), [])

    def test_each_way_to_hand_over_a_missing_part_is_found_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as scratch:
            (Path(scratch) / "page.js").write_text("\n".join([*SHOWN, *KEPT]), encoding="utf-8")
            self.assertEqual(null_children(Path(scratch)), [f"page.js:{number}" for number in range(1, len(SHOWN) + 1)])


if __name__ == "__main__":
    unittest.main()
