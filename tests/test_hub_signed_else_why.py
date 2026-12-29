from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
COMMAND = "/usr/bin/python3 -I /x/pins.py run -- bash /x/rows/push.sh"
DIRECTORY = "/repo/side"
SHA = hashlib.sha256(COMMAND.encode()).hexdigest()
ROW = {"kind": "operator", "id": "operator/push", "command": COMMAND, "directory": DIRECTORY, "sha256": SHA, "agent": "LIM", "check": "manual"}
COMMIT_CARD = {"kind": "commit", "title": "Merge", "agent": "Store", "command": COMMAND, "directory": DIRECTORY, "hash": "t", "repo": "/repo", "worktree": "/repo", "branch": "main", "diff_sha256": "d"}
COMMIT_SHOWN = {"kind": "review", "title": "Merge", "agent": "Store", "command": COMMAND, "directory": DIRECTORY, "tree": "t", "repo": "/repo/.git", "worktree": "/repo", "branch": "main", "diff_sha256": "d"}
DIFFERS = r"""
const SignItems = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map(([card, shown, sha, files]) => SignItems.differs(card, shown, sha, files))));
"""
ASKED = r"""
const source = require("fs").readFileSync(process.argv[1], "utf8");
const cases = JSON.parse(process.argv[2]);
const window = {location: {hostname: "localhost", port: "8737", pathname: "/", hash: ""}};
const P = new Function("window", "navigator", "sendJson", "toast", "fail", "h", "promptText", "document", "notice", "closeNotice", `${source}\nreturn {askedWhy, itemHash};`)(window, {}, async () => ({}), () => {}, () => [], () => ({}), (label) => label, {body: {}}, () => ({}), () => {});
(async () => {
  const out = [];
  for (const [payloadItems, items, kind] of cases) {
    const resolved = await Promise.all(payloadItems.map(async (entry) => (typeof entry === "string" ? entry : P.itemHash(entry))));
    out.push(await P.askedWhy({kind, items: resolved.sort()}, items));
  }
  console.log(JSON.stringify(out));
})();
"""
FIRST, SECOND = {"kind": "match", "id": "a"}, {"kind": "board", "action": "x"}


def probe(code: str, script: Path, cases: list) -> list:
    """Args:
        code: the node probe source.
        script: the template file the probe loads.
        cases: the JSON-encoded probe cases.

    Returns:
        the probe's JSON answer.
    """
    done = subprocess.run(["node", "-e", code, str(script), json.dumps(cases)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSignedElseNamesTheCheck(unittest.TestCase):
    def test_differs_names_the_first_differing_field_of_an_operator_row_and_nothing_when_equal(self):
        found = probe(DIFFERS, TEMPLATES / "signitems.js", [
            [ROW, ROW, SHA], [{**ROW, "command": "x"}, ROW, SHA], [{**ROW, "directory": "/e"}, ROW, SHA], [ROW, ROW, "0" * 64],
            [{**ROW, "agent": "Z"}, {**ROW, "check": "decision"}, SHA],
        ])
        self.assertEqual(found, ["", "command", "directory", "sha256", "agent"])

    def test_differs_names_the_first_differing_field_of_a_commit_card_and_nothing_when_equal(self):
        found = probe(DIFFERS, TEMPLATES / "signitems.js", [
            [COMMIT_CARD, COMMIT_SHOWN, "", "d"], [{**COMMIT_CARD, "hash": "u"}, COMMIT_SHOWN, "", "d"], [{**COMMIT_CARD, "repo": "/o"}, COMMIT_SHOWN, "", "d"],
            [{**COMMIT_CARD, "branch": "b"}, COMMIT_SHOWN, "", "d"], [{**COMMIT_CARD, "diff_sha256": "e"}, COMMIT_SHOWN, "", "d"], [COMMIT_CARD, COMMIT_SHOWN, "", "other"],
            [{**COMMIT_CARD, "title": "T"}, COMMIT_SHOWN, "", "d"],
        ])
        self.assertEqual(found, ["", "hash/tree", "repo", "branch", "diff_sha256", "files", "title"])

    def test_a_card_that_showed_another_handed_over_command_is_never_signed(self):
        handed = {"handover": {"task": "operator/a", "command": "make a", "directory": "/r"}}
        other = {"handover": {**handed["handover"], "command": "make b"}}
        ask = {"kind": "decision", "title": "Go?", "command": "", "directory": "", "agent": "LIM"}
        found = probe(DIFFERS, TEMPLATES / "signitems.js", [
            [{**COMMIT_CARD, **handed}, {**COMMIT_SHOWN, **handed}, "", "d"], [COMMIT_CARD, {**COMMIT_SHOWN, **handed}, "", "d"],
            [{**ask, "options": [handed]}, {**ask, "options": [handed]}, "", ""], [{**ask, "options": [other]}, {**ask, "options": [handed]}, "", ""],
        ])
        self.assertEqual(found, ["", "handover", "", "handover"])

    def test_askedwhy_names_the_page_kinds_the_payload_lacks_and_counts_the_hub_extras(self):
        found = probe(ASKED, TEMPLATES / "page-passkey.js", [
            [[FIRST, SECOND], [FIRST, SECOND], "approve"],
            [[FIRST], [FIRST, SECOND], "approve"],
            [[FIRST, SECOND], [FIRST], "approve"],
            [["f" * 64], [FIRST], "approve"],
            [[FIRST], [FIRST], "other"],
            [[FIRST], [], "approve"],
        ])
        self.assertEqual(found, ["", "page adds [board]; hub adds 0 hash(es)", "page adds []; hub adds 1 hash(es)", "page adds [match]; hub adds 1 hash(es)", "payload is not an approval", "the page computed no items"])


if __name__ == "__main__":
    unittest.main()
