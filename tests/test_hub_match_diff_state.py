"""A Match card without files shows the Match hourglass while its diff loads and the no-diff icon once none exists."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_hub_match_pr_diffs_page import TEMPLATES, extracted

PROBE = r"""
const vm = require("vm");
const node = (tag, attrs, ...children) => ({tag, attrs: {...attrs}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined)});
const sandbox = {out: {}, h: node, icon: (name) => node("svg", {name}), glassFace: () => node("svg", {class: "match-glass-face"})};
vm.runInNewContext(process.argv[1] + "\n" + process.argv[2], sandbox);
console.log(JSON.stringify(sandbox.out));
"""
CASES = r"""
const look = (card) => {
  const found = matchDiffState(card, "No diff shipped with this stage.");
  return [found.attrs["data-state"], found.children[0].attrs.class || found.children[0].attrs.name];
};
out.loading = look({kind: "commit", files: null, diff_error: null});
out.empty = look({kind: "commit", files: [], diff_error: null});
out.failed = look({kind: "commit", files: null, diff_error: "git: bad object"});
out.command = look({kind: "command", files: []});
"""


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js to replace for a negative control.
        new: its replacement.

    Returns:
        The diff state of each case in CASES.
    """
    source = (TEMPLATES / "page-match.js").read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"page-match.js lost {old!r}")
        source = source.replace(old, new, 1)
    done = subprocess.run(["node", "-e", PROBE, extracted(source, ("matchDiffState",)), CASES], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchDiffState(unittest.TestCase):
    def test_a_commit_card_waiting_for_its_diff_shows_the_hourglass_and_an_empty_one_the_no_diff_icon(self):
        found = probed()
        self.assertEqual(found["loading"], ["loading", "match-glass-face"])
        self.assertEqual(found["empty"], ["empty", "bi-file-earmark-minus"])
        self.assertEqual(found["failed"], ["empty", "bi-file-earmark-minus"])
        self.assertEqual(found["command"], ["empty", "bi-file-earmark-minus"])

    def test_without_the_null_check_a_loading_diff_reads_as_no_diff(self):
        found = probed('card.kind === "commit" && card.files == null && !card.diff_error', "false")
        self.assertEqual(found["loading"], ["empty", "bi-file-earmark-minus"])


if __name__ == "__main__":
    unittest.main()
