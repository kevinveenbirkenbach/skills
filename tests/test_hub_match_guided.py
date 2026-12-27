from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
OPENED = HUB / "templates" / "page-opened.js"
PROBE = r"""
const vm = require("vm");
const h = (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)});
const marks = [];
const sandbox = {
  h, MatchSeen: require(process.argv[2]), matchSeenView: (card) => card, named: (label) => ({title: label}), mustOpen: (file) => Boolean(file.patch), matchOpenKey: (card) => `${card.id}@${card.diff_sha256}`,
  diffView: {opened: new Set(["review:1@d\nb.py"])},
  steps: [], unopened: ["a.py"], masked: [], revealedNow: false,
  unopenedOf: () => sandbox.unopened, unrevealedOf: () => (sandbox.revealedNow ? [] : sandbox.masked.map((path) => ({path, blocks: 1}))), revealedKeys: () => new Set(),
  openFile: (key, path) => { sandbox.steps.push(`open ${path}`); return false; },
  openFocus: (card, page) => sandbox.steps.push(`focus ${page}`), drawMatch: () => sandbox.steps.push("draw"),
  state: {inbox: [{kind: "review", id: "1", diff_sha256: "d"}]}, diffKey: (item) => `${item.kind}:${item.id}@${item.diff_sha256}`,
  revealFiles: async (item, paths) => { sandbox.steps.push(`reveal ${paths.join(",")}`); sandbox.targets.push(item); sandbox.revealedNow = true; }, targets: [],
  toast: (title) => sandbox.steps.push(`toast ${title}`), REVEAL_WORDS: "Reveal masked code before Grant", syncFrontAccept: () => {},
  document: {querySelectorAll: () => marks},
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
(async () => {
  const out = {};
  out.backlog = [
    {kind: "commit", diff_sha256: "", files: null},
    {kind: "commit", diff_sha256: "d", files: []},
    {kind: "command", blocked_kind: "failed", blocked: "Failed: exit 1"},
    {kind: "command", blocked_kind: "running"},
  ].map((card) => run("backlogWhy")(card));
  const card = {id: "review:1", ref: "1", kind: "commit", diff_sha256: "d", files: [{path: "a.py", patch: "x"}, {path: "b.py", patch: "y"}, {path: "c.bin"}]};
  const shown = card.files.map((file) => run("openedMark")(card, file));
  out.marks = shown.map((mark) => (mark ? [mark.kids[0], mark.attrs["data-opened"]] : null));
  const pending = {dataset: {openKey: "review:1@d", openPath: "a.py", opened: "no"}, textContent: "⬜", setAttribute: () => null};
  marks.push(pending);
  sandbox.diffView.opened.add("review:1@d\na.py");
  run("openedMarks")(sandbox.document);
  out.flipped = [pending.dataset.opened, pending.textContent];
  out.closed = [await run("dutiesDone")(card), sandbox.steps.splice(0)];
  sandbox.unopened = [];
  sandbox.masked = ["b.py"];
  out.masked = [await run("dutiesDone")(card), sandbox.steps.splice(0)];
  out.done = [await run("dutiesDone")(card), sandbox.steps.splice(0)];
  sandbox.state.inbox = [];
  sandbox.revealedNow = false;
  sandbox.targets.splice(0);
  out.lagging = [await run("dutiesDone")(card), sandbox.steps.splice(0), sandbox.targets.splice(0)];
  console.log(JSON.stringify(out));
})();
"""


def probed(match: str) -> dict:
    """Args:
        match: the text of page-match.js, real or mutated.

    Returns:
        What PROBE found.
    """
    diff = OPENED.read_text(encoding="utf-8")
    parts = [re.search(rf"^  const {name} = [^\n]*;$", diff, re.MULTILINE).group(0).replace("  const ", "var ", 1) for name in ("OPENED_MARK", "UNOPENED_MARK", "OPENED_WORDS", "UNOPENED_WORDS")]
    parts.append(re.search(r"^  function openedMarks\(.*?^  }$", diff, re.MULTILINE | re.DOTALL).group(0))
    parts.append(re.search(r"^  const backlogWhy = .*?^  };$", match, re.MULTILINE | re.DOTALL).group(0).replace("  const ", "var ", 1))
    parts += [re.search(rf"^  const {name} = [^\n]*;$", match, re.MULTILINE).group(0).replace("  const ", "var ", 1) for name in ("fileHunks", "revealTarget")]
    parts += [re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", match, re.MULTILINE | re.DOTALL).group(0) for name in ("openedMark", "dutiesDone")]
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts), str(HUB / "templates" / "matchseen.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestMatchGuided(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_only_a_commit_without_a_diff_and_a_failed_row_are_agent_only(self):
        self.assertEqual(self.data["backlog"], ["ships no diff to sign; send it again", "", "its row failed: Failed: exit 1", ""])

    def test_each_file_to_open_shows_whether_it_was_opened(self):
        self.assertEqual(self.data["marks"], [["⬜", "no"], ["✅", "yes"], None])

    def test_opening_a_file_turns_its_mark_to_done(self):
        self.assertEqual(self.data["flipped"], ["yes", "✅"])

    def test_accept_opens_the_first_unopened_file_without_a_notice(self):
        self.assertEqual(self.data["closed"], [False, ["open a.py", "focus 0"]])

    def test_accept_reveals_masked_files_redraws_the_view_in_place_and_counts_on_the_next_accept(self):
        self.assertEqual(self.data["masked"], [False, ["reveal b.py", "draw"]])
        self.assertEqual(self.data["done"], [True, []])

    def test_accept_reveals_from_the_card_itself_while_the_inbox_of_the_state_lags_behind_the_deck(self):
        self.assertEqual(self.data["lagging"], [False, ["reveal b.py", "draw"], [{"kind": "review", "id": "1", "diff_sha256": "d"}]])

    def test_negative_control_a_reveal_looked_up_in_the_lagging_inbox_says_its_request_is_gone(self):
        lookup = "    const item = state.inbox.find((entry) => diffKey(entry) === key);\n    if (!item) {\n      toast(`${REVEAL_WORDS}: its request is gone`, masked, false);\n      return false;\n    }\n    await revealFiles(item, masked);\n"
        mutated = self.source.replace("    await revealFiles(revealTarget(card), masked);\n", lookup, 1)
        self.assertEqual(probed(mutated)["lagging"], [False, ["toast Reveal masked code before Grant: its request is gone"], []])

    def test_negative_control_without_the_reveal_step_masked_code_passes_accept(self):
        mutated = self.source.replace("    if (!masked.length) {\n      return true;\n    }", "    return true;", 1)
        self.assertEqual(probed(mutated)["masked"], [True, []])

    def test_negative_control_a_reveal_that_jumps_to_the_file_leaves_the_view(self):
        mutated = self.source.replace("    await revealFiles(revealTarget(card), masked);\n    drawMatch(true);\n", "    await revealFiles(revealTarget(card), masked);\n    openFocus(card, card.files.findIndex((file) => file.path === masked[0]));\n", 1)
        self.assertEqual(probed(mutated)["masked"], [False, ["reveal b.py", "focus 1"]])


if __name__ == "__main__":
    unittest.main()
