from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import unittest

from hub_support import HUB

SIGN_ITEMS = HUB / "templates" / "signitems.js"
COMMAND = "/usr/bin/python3 -I /x/pins.py run --pin /x/rows/push.sh 0123 -- bash /x/rows/push.sh"
DIRECTORY = "/repo/.worktrees/clone/side"
SHA = hashlib.sha256(COMMAND.encode()).hexdigest()
ROW = {"kind": "operator", "id": "operator/push", "title": COMMAND, "command": COMMAND, "directory": DIRECTORY, "agent": "LIM", "check": "manual"}
FACE = {"kind": "commit", "title": "Merge side into main", "agent": "Store", "command": COMMAND, "directory": DIRECTORY, "sha256": SHA, "hash": "t", "repo": "/repo", "worktree": "/repo", "branch": "main"}
PROBE = r"""
const SignItems = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map(([card, shown, sha]) => SignItems.judged(card, shown, sha, ""))));
"""


def judged(*cases: tuple[dict, dict, str]) -> list[bool]:
    """Args:
        cases: (card, shown, commandSha256) triples for SignItems.judged().

    Returns:
        judged() of each case, in order.
    """
    done = subprocess.run(["node", "-e", PROBE, str(SIGN_ITEMS), json.dumps(cases)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestJudgedRows(unittest.TestCase):
    def test_a_row_card_wearing_the_face_of_its_approved_review_is_judged_by_what_its_signature_binds(self):
        self.assertEqual(judged((FACE, ROW, SHA), ({**FACE, "title": COMMAND[:40] + "…", "kind": "command"}, ROW, SHA)), [True, True])

    def test_a_row_card_with_another_command_directory_or_digest_is_refused(self):
        found = judged(({**FACE, "command": COMMAND + " x"}, ROW, SHA), ({**FACE, "directory": "/elsewhere"}, ROW, SHA), ({**FACE, "sha256": "0" * 64}, ROW, SHA), (FACE, ROW, "1" * 64))
        self.assertEqual(found, [False, False, False, False])

    def test_a_decision_row_still_binds_the_agent_its_answer_names(self):
        decision = {**ROW, "check": "decision"}
        self.assertEqual(judged(({**FACE, "agent": "LIM"}, decision, SHA), (FACE, decision, SHA)), [True, False])

    def test_an_ask_still_compares_its_title(self):
        ask = {"kind": "ask", "id": "a1", "title": "Bash: ls", "command": "ls", "directory": "/repo", "agent": "LIM", "tool": "Bash"}
        self.assertEqual(judged(({**ask}, ask, ""), ({**ask, "title": "Bash: rm"}, ask, "")), [True, False])


if __name__ == "__main__":
    unittest.main()
