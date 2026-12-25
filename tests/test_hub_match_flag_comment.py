from __future__ import annotations

import json
import subprocess
import unittest

import test_hub_match_focus as focus

CASE = """
mv.front = card;
mv.focus = {key: "review:7@h7", page: 0, steps: [], dom: mv.dom};
run("judgedOf(card).clear()");
mv.marks.set("review:7@h7", [{id: 3, path: "src/f1.py", line: 14, comment: "no inline shell code"}]);
out.flagCommented = {key: press("a"), page: page()};
out.flagBare = {key: press("a"), page: page(), verdicts: verdicts()};
console.log(JSON.stringify(out));
"""
GUARD = " && !marksOf(card).some((mark) => mark.path === file.path)"


def probed(source: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        What the focus probe found after CASE: A on a file with a comment, then on one without.
    """
    probe = focus.PROBE.replace("console.log(JSON.stringify(out));", CASE, 1)
    args = [str(focus.SHORTCUTS), str(focus.HUB / "templates" / "matchseen.js"), str(focus.HUB / "templates" / "matchhold.js")]
    done = subprocess.run(["node", "-e", probe, focus.extracted(source), *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestMatchFlagComment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = focus.MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_a_on_a_file_that_holds_a_comment_flags_it_and_goes_on_to_the_next_file_without_a_comment_field(self):
        self.assertEqual(self.data["flagCommented"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1})
        self.assertEqual(self.data["flagBare"], {"key": {"taken": True, "calls": ["draft src/f2.py:0"]}, "page": 1, "verdicts": {"src/f1.py": "flag", "src/f2.py": "flag"}})

    def test_negative_control_a_flag_blind_to_comments_opens_the_comment_field_again(self):
        mutated = self.source.replace(GUARD, "", 1)
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(probed(mutated)["flagCommented"], {"key": {"taken": True, "calls": ["draft src/f1.py:0"]}, "page": 0})


if __name__ == "__main__":
    unittest.main()
