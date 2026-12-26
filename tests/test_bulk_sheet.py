from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

MODULE = HUB / "templates" / "bulksheet.js"
DIFF_MODES = HUB / "templates" / "diffmodes.js"
PAGE_DIFF = HUB / "templates" / "page-diff.js"
UNSHOWN = HUB / "templates" / "unshown.js"
DIFFS = HUB / "templates" / "diffs.js"
MASKED = r"""
const B = require(process.argv[1]);
const Diffs = require(process.argv[3]);
const source = require("fs").readFileSync(process.argv[2], "utf8");
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub, construct: () => stub});
const scope = new Proxy({Diffs}, {has: (target, key) => typeof key === "string" && !(key in globalThis), get: (target, key) => (key === Symbol.unscopables ? undefined : key in target ? target[key] : stub)});
const {maskedBlocks} = new Function("scope", `with (scope) {\n${source}\nreturn {maskedBlocks};\n}`)(scope);
const file = (path, note, line) => ({path, status: "M", mode: "100644", additions: 1, deletions: 0, note, patch: `@@ -1 +1,2 @@\n x = 1\n+${line}`});
const secret = {id: "secret", kind: "commit", files: [file("src/app.py", "masked", "token = call(\"••••\")"), file("conf/app.yml", "masked", "api_key: ••••"), file("src/b.py", "", "y = 2")]};
const plain = {id: "plain", kind: "commit", files: [file("src/b.py", "", "y = 2"), file("src/c.py", "", "z = 3")]};
console.log(JSON.stringify([secret, plain].map((card) => B.tally(card, () => false, maskedBlocks).masked)));
"""
PROBE = """
const B = require(process.argv[1]);
const D = require(process.argv[2]);
const files = (count, marks) => Array.from({length: count}, (_, at) => ({path: `f${at}.txt`, status: "M", additions: 1, deletions: 0, provenance: marks[at]}));
const commit = (id, count, extra) => ({id, kind: "commit", files: files(count, []), ...extra});
const cards = [commit("big", 1001), commit("edge", 1000), commit("small", 5), commit("stale", 2000, {stale: true}), commit("blocked", 2000, {blocked: "running"}),
  {id: "decision", kind: "decision", files: files(2000, [])}, {id: "rule", kind: "rule"}, commit("pr", 1500, {github: true})];
const mixed = {id: "mixed", kind: "commit", files: [...files(4, ["parent", "parent", "moved"]), {path: ".github/workflows/ci.yml", status: "M", additions: 1, deletions: 0}, {path: "old.py", status: "D", additions: 0, deletions: 1, provenance: "moved"}]};
console.log(JSON.stringify({
  over: B.over(cards, B.threshold(undefined)),
  lower: B.over(cards, B.threshold(4)),
  bad: [B.threshold(0), B.threshold(-3), B.threshold(2.5), B.threshold("7"), B.threshold(null)],
  tally: B.tally(mixed, D.risky, () => 0),
  walked: [...B.walked([mixed], (card) => `review:${card.id}@x`)].slice(0, 2),
}));
"""


def probed(source: str) -> dict:
    module = Path(tempfile.mkdtemp()) / "bulksheet.js"
    module.write_text(source, encoding="utf-8")
    return json.loads(subprocess.run(["node", "-e", PROBE, str(module), str(DIFF_MODES)], capture_output=True, text=True, check=True).stdout)


def masked(source: str) -> list[list[str]]:
    module = Path(tempfile.mkdtemp()) / "bulksheet.js"
    module.write_text(source, encoding="utf-8")
    page = Path(tempfile.mkdtemp()) / "page-diff.js"
    page.write_text(UNSHOWN.read_text(encoding="utf-8") + PAGE_DIFF.read_text(encoding="utf-8"), encoding="utf-8")
    return json.loads(subprocess.run(["node", "-e", MASKED, str(module), str(page), str(DIFFS)], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBulkSheet(unittest.TestCase):
    def setUp(self):
        self.source = MODULE.read_text(encoding="utf-8")
        self.found = probed(self.source)

    def test_select_all_over_n_takes_exactly_the_live_commit_cards_with_more_files_than_the_threshold(self):
        self.assertEqual(self.found["over"], ["big"])
        self.assertEqual(self.found["lower"], ["big", "edge", "small"])

    def test_a_threshold_that_is_no_whole_number_above_zero_falls_back_to_the_default(self):
        self.assertEqual(set(self.found["bad"]), {1000})

    def test_the_sheet_counts_parent_moved_and_the_rest_and_names_every_risky_path(self):
        self.assertEqual(self.found["tally"], {"total": 6, "parent": 2, "moved": 2, "rest": 2, "risky": [".github/workflows/ci.yml", "old.py"], "masked": []})

    def test_skipping_the_walk_counts_every_file_of_a_selected_card_under_its_open_key(self):
        self.assertEqual(self.found["walked"], ["review:mixed@x\nf0.txt", "review:mixed@x\nf1.txt"])

    def test_negative_control_counting_from_the_threshold_on_selects_the_card_of_exactly_n_files(self):
        mutated = self.source.replace(".total > limit", ".total >= limit")
        self.assertNotEqual(mutated, self.source)
        self.assertIn("edge", probed(mutated)["over"])

    def test_negative_control_a_stale_or_blocked_card_would_join_without_the_selectable_guard(self):
        mutated = self.source.replace(" && !card.stale && !card.blocked", "")
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(set(probed(mutated)["over"]) & {"stale", "blocked"}, {"stale", "blocked"})

    def test_a_card_with_a_masked_block_lists_that_file_and_a_plain_data_secret_or_a_card_without_lists_none(self):
        self.assertEqual(masked(self.source), [["src/app.py"], []])

    def test_negative_control_without_the_masked_filter_the_sheet_lists_no_masked_file(self):
        mutated = self.source.replace("files.filter((file) => blocks(file) > 0)", "[]")
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(masked(mutated), [[], []])

    def test_negative_control_without_provenance_every_file_counts_as_rest(self):
        mutated = self.source.replace("file.provenance === PARENT", "false").replace("file.provenance === MOVED", "false")
        self.assertEqual(probed(mutated)["tally"]["rest"], 6)


if __name__ == "__main__":
    unittest.main()
