"""Exercise requirement 135 in the page: the pull request diffs of a Match card joined into its files, one titled
section per pull request, the moved-head, loading and error lines, and a capped file's GitHub link."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from _page_parts import extracted
from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH_NAMES = ("patched", "matchFileRows", "fileSeen", "hunkVerdicts", "cardFolds", "matchFold", "fileHead", "fileHunks", "fileHashes", "fileDetails", "matchOpenKey")
SEEN_NAMES = ("REVEALED_SEEN", "revealedPatch", "matchSeenView")
MOVED = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
PIN = "abcdef1234567"
PROBE = r"""
const vm = require("vm");
const node = (tag, attrs, ...children) => ({tag, attrs: {...attrs}, dataset: {}, classList: {add: () => null}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false)});
const sandbox = {
  out: {},
  synced: [],
  MatchSeen: require(process.argv[3]),
  diffView: {revealed: new Map()},
  imageBlock: (card, file) => (file.status === "B" ? node("div", {class: "image-diff", "data-path": file.path}) : null),
  seenSync: (card, hashes) => sandbox.synced.push(hashes),
  settings: {},
  h: (tag, attrs, ...children) => Object.assign(node(tag, attrs, ...children), {style: {setProperty: (name, value) => sandbox.styles.push([name, value])}}),
  styles: [],
  now: 1800000030 + 100,
  nowSeconds: () => sandbox.now,
  Dial: require(process.argv[4]),
  glassFace: () => node("svg", {name: "glass"}),
  document: {querySelectorAll: () => sandbox.lines},
  lines: [{textContent: ""}],
  revealed: (text) => text,
  icon: (name) => node("svg", {name}),
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  DIFF_TONES: {A: "ok", M: "info", D: "bad", R: "violet", B: "neutral"},
  fileBlock: (card, file, index) => node("li", {"data-path": file.path, "data-index": index}),
  marksOf: () => [],
  matchView: {drafts: new Map()},
  draftKey: () => "",
  draftSlot: () => "",
  fileNotes: () => null,
  fileModes: (card, file, table) => node("div", {class: "file-mode"}, table),
  pathCode: (root, path, shown) => node("code", {class: "path"}, shown),
  contentRows: () => [],
  foldSeen: (ref, path, rows) => rows,
  foldMark: () => null,
  OPEN_FOLD: {reason: "", digest: ""},
  reasonedFold: (fold) => fold,
  riskMark: () => null,
  seenOf: () => undefined,
  openedMark: () => null,
  patchRow: (row) => {
    const tr = node("tr", {class: row.kind});
    tr.dataset.line = String(row.new || row.old || "");
    tr.dataset.text = row.text;
    return tr;
  },
};
vm.runInNewContext(process.argv[1] + "\n" + process.argv[2], sandbox);
console.log(JSON.stringify(sandbox.out));
"""
CASES = r"""
const flat = (one) => [one, ...(one.children || []).filter((child) => typeof child === "object").flatMap(flat)];
const words = (one) => (one.children || []).map((child) => (typeof child === "object" ? words(child) : String(child))).join("");
const file = (path, lines, capped) => ({path, key: `a/b#44/${path}`, status: "M", additions: lines, deletions: 1, patch: capped ? "" : "@@ -1,1 +1,1 @@\n-a\n+b", capped, url: `https://github.com/a/b/pull/44/files#diff-${path}`});
const card = {id: "operator:x", kind: "command", files: [{path: "Makefile", state: "read", content: "all:", size: 4}], pr_diffs: [
  {slug: "a/b#44", url: "https://github.com/a/b/pull/44", pinned: "@PIN@", base: "main", head: "@MOVED@", moved: true, state: "ready", error: "", files: [file("src/app.py", 1, false), file("big.txt", 900, true)]},
  {slug: "c/d#7", url: "https://github.com/c/d/pull/7", pinned: "", base: "", head: "", moved: false, state: "loading", error: "", files: []},
  {slug: "e/f#9", url: "https://github.com/e/f/pull/9", pinned: "", base: "", head: "", moved: false, state: "error", error: "gh: Not Found (HTTP 404)", files: []},
]};
const joined = prJoined(card);
out.paths = joined.files.map((one) => [one.path, one.name || null, one.pr || null]);
const plain = {id: "operator:y", kind: "command", files: []};
out.same = prJoined(plain) === plain && prJoined({...plain, pr_diffs: [card.pr_diffs[1]]}).files.length === 0;
out.sections = prDiffSections(joined).map((section) => {
  const link = flat(section).find((one) => one.attrs.class === "match-pr-diff-link");
  const range = flat(section).find((one) => one.attrs.class === "match-pr-range");
  const moved = flat(section).find((one) => one.attrs.class === "match-pr-moved");
  const state = flat(section).find((one) => one.attrs.class === "match-pr-state");
  return {
    pr: section.attrs["data-pr"], state: section.attrs["data-state"], moved: moved ? words(moved) : null, line: state ? words(state) : null, range: range ? words(range) : null,
    link: {href: link.attrs.href, target: link.attrs.target, rel: link.attrs.rel, words: words(link)},
    files: flat(section).filter((one) => one.tag === "li").map((one) => [one.attrs["data-path"], one.attrs["data-index"]]),
  };
});
out.styles = [...styles];
const said = (past) => {
  now = 1800000000 + past;
  syncTick();
  return lines[0].textContent;
};
out.countdown = [30, 119, 120, 329, 330].map(said);
out.starts = [...Array(3600).keys()].filter((past) => said(past) === "Diff loads now" && said(past - 1) !== "Diff loads now");
const capped = joined.files.find((one) => one.name === "big.txt");
const head = fileHead(joined, capped);
const headLink = flat(head).find((one) => one.tag === "a");
out.head = {href: headLink.attrs.href, target: headLink.attrs.target, rel: headLink.attrs.rel, path: words(headLink), note: flat(head).filter((one) => one.attrs.class === "note").map(words), stat: words(flat(head).find((one) => one.attrs.class === "stat"))};
const cappedBody = fileDetails(joined, capped, true);
out.capped = {links: flat(cappedBody).filter((one) => one.tag === "a").map((one) => one.attrs.href), table: flat(cappedBody).some((one) => one.tag === "table"), body: words(flat(cappedBody).find((one) => (one.attrs.class || "").includes("match-pr-capped")))};
const shown = fileDetails(joined, joined.files.find((one) => one.name === "src/app.py"), true);
out.shown = {rows: flat(shown).filter((one) => one.tag === "tr").map((one) => one.dataset.text), modes: flat(shown).some((one) => one.attrs.class === "file-mode"), path: shown.attrs["data-path"]};
const own = fileDetails(joined, joined.files[0], true);
out.own = {state: own.attrs["data-state"], words: words(own).includes("Not read.")};
joined.pr_hunks = {"a/b#44/big.txt": ["c1"], "a/b#44/src/app.py": ["s1"]};
const link = (one) => flat(fileHead(joined, one)).find((node) => node.tag === "a").attrs.on;
link(capped).click();
link(joined.files.find((one) => one.name === "src/app.py")).click();
out.synced = [...synced];
synced.length = 0;
link(capped).auxclick({button: 2});
out.right = [...synced];
link(capped).auxclick({button: 1});
out.middle = [...synced];
const commit = {id: "review:3", kind: "commit", diff_sha256: "d3", files: [{path: "s.env", patch: "@@ -1 +1 @@\n-KEY=a\n+KEY=[masked]"}]};
diffView.revealed.set("review:3@d3", new Map([["s.env", "@@ -1 +1 @@\n-KEY=a\n+KEY=clear"]]));
out.clear = matchFileRows(commit, commit.files[0]).map((row) => row.dataset.text);
const drawnImages = (owner, one) => flat(fileDetails(owner, one, true)).filter((node) => node.attrs.class === "image-diff").map((node) => node.attrs["data-path"]);
const opaque = {path: "logo.png", status: "B", additions: 0, deletions: 0, patch: "", note: ""};
out.images = {own: drawnImages({...commit, files: [opaque]}, opaque), text: drawnImages(commit, commit.files[0]), pr: drawnImages(joined, {...joined.files.find((one) => one.name === "src/app.py"), status: "B"}),
  words: words(fileDetails({...commit, files: [opaque]}, opaque)).includes("No patch shipped")};
out.ownModes = flat(fileDetails(commit, commit.files[0], true)).some((one) => one.attrs.class === "file-mode");
""".replace("@PIN@", PIN).replace("@MOVED@", MOVED)


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over diffs.js, page-prdiffs.js and the file blocks of page-match.js.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    script = f"{read('diffs.js')}\n{read('diffmodes.js')}\n{read('scriptpages.js')}\n{read('page-prdiffs.js')}\n{extracted(read('page-match.js'), MATCH_NAMES)}\n{extracted(read('page-seen.js'), SEEN_NAMES)}"
    done = subprocess.run(["node", "-e", PROBE, script, CASES, str(TEMPLATES / "matchseen.js"), str(TEMPLATES / "dial.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchPrDiffsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_pull_request_files_follow_the_cards_own_files_each_under_its_slug(self):
        self.assertEqual(self.data["paths"], [["Makefile", None, None], ["a/b#44/src/app.py", "src/app.py", "a/b#44"], ["a/b#44/big.txt", "big.txt", "a/b#44"]])
        self.assertTrue(self.data["same"])

    def test_each_pull_request_gets_a_titled_section_with_its_range_files_moved_head_loading_or_error_line(self):
        ready, loading, error = self.data["sections"]
        self.assertEqual(ready, {
            "pr": "a/b#44", "state": "ready", "moved": "head moved to 9f8e7d6", "line": None, "range": f"main...{PIN[:7]}",
            "link": {"href": "https://github.com/a/b/pull/44", "target": "_blank", "rel": "noopener noreferrer", "words": "a/b#44"},
            "files": [["a/b#44/src/app.py", 1], ["a/b#44/big.txt", 2]],
        })
        self.assertEqual((loading["pr"], loading["state"], loading["line"], loading["files"], loading["moved"]), ("c/d#7", "loading", "Diff loads in 3:20 min", [], None))
        self.assertEqual(self.data["styles"], [["--match-refresh", "300s"], ["--sync-age", "-100s"]])
        self.assertEqual((error["pr"], error["line"], error["files"]), ("e/f#9", "gh: Not Found (HTTP 404)", []))

    def test_the_waiting_line_counts_down_to_the_next_sync_and_starts_over_after_it(self):
        self.assertEqual(self.data["countdown"], ["Diff loads now", "Diff loads now", "Diff loads in 3:30 min", "Diff loads in 0:01 min", "Diff loads now"])

    def test_the_page_counts_in_the_rhythm_of_the_hosts_timer(self):
        timer = (HUB / "systemd" / "kvb-orchestrator-github.timer").read_text(encoding="utf-8")
        first, step, second = (int(part) for part in re.search(r"^OnCalendar=\*-\*-\* \*:([0-9]+)/([0-9]+):([0-9]+)$", timer, re.MULTILINE).groups())
        self.assertEqual(self.data["starts"], [60 * minute + second for minute in range(first, 60, step)])

    def test_a_capped_file_shows_its_name_counts_and_github_link_instead_of_the_patch(self):
        url = "https://github.com/a/b/pull/44/files#diff-big.txt"
        self.assertEqual(self.data["head"], {"href": url, "target": "_blank", "rel": "noopener noreferrer", "path": "big.txt", "note": ["too large"], "stat": "+900-1"})
        self.assertEqual(self.data["capped"], {"links": [url, url], "table": False, "body": "Too large to show here: open it on GitHub"})

    def test_a_pull_request_file_shows_its_patch_in_the_diff_viewer_and_the_cards_own_file_stays_as_it_was(self):
        self.assertEqual(self.data["shown"], {"rows": ["@@ -1,1 +1,1 @@", "a", "b"], "modes": False, "path": "a/b#44/src/app.py"})
        self.assertEqual(self.data["own"], {"state": "read", "words": True})

    def test_an_own_diffed_file_gets_the_diff_and_file_switch_a_pull_request_file_does_not(self):
        self.assertEqual((self.data["ownModes"], self.data["shown"]["modes"]), (True, False))

    def test_an_opaque_file_of_the_card_gets_its_pictures_and_one_of_a_pull_request_does_not(self):
        self.assertEqual(self.data["images"], {"own": ["logo.png"], "text": [], "pr": [], "words": False})

    def test_negative_control_without_the_switch_an_own_diffed_file_shows_its_patch_alone(self):
        found = probed({"page-match.js": ("diffed && !file.pr ? fileModes(card, file, table, () => viewSeen(card, file)) : table", "table")})
        self.assertEqual(found["ownModes"], False)

    def test_opening_a_capped_file_on_github_counts_it_seen_while_a_shown_file_waits_for_the_card(self):
        self.assertEqual(self.data["synced"], [["c1"]])

    def test_negative_control_a_link_that_counts_every_file_lets_a_shown_one_skip_the_card(self):
        found = probed({"page-prdiffs.js": ("(prUnshown(file) && fileHunks(card, file) ?", "(fileHunks(card, file) ?")})
        self.assertEqual(found["synced"], [["c1"], ["s1"]])

    def test_only_the_middle_button_counts_a_capped_file_seen(self):
        self.assertEqual((self.data["right"], self.data["middle"]), ([], [["c1"]]))

    def test_negative_control_every_auxclick_counts_the_right_button_too(self):
        found = probed({"page-prdiffs.js": ("auxclick: (event) => event.button === 1 && opened()", "auxclick: opened")})
        self.assertEqual(found["right"], [["c1"]])

    def test_a_revealed_own_file_draws_its_clear_patch(self):
        self.assertEqual(self.data["clear"], ["@@ -1 +1 @@", "KEY=a", "KEY=clear"])

    def test_negative_control_rows_of_the_masked_patch_hide_what_the_passkey_revealed(self):
        found = probed({"page-match.js": ("const patch = revealedPatch(card, file) ?? file.patch;", "const patch = file.patch;")})
        self.assertEqual(found["clear"], ["@@ -1 +1 @@", "KEY=a", "KEY=[masked]"])

    def test_negative_control_unprefixed_paths_or_a_dropped_moved_line_are_caught(self):
        flat = probed({"page-prdiffs.js": ("path: file.key", "path: file.path")})
        self.assertNotEqual(flat["paths"], self.data["paths"])
        silent = probed({"page-prdiffs.js": ("const moved = diff.moved ?", "const moved = false ?")})
        self.assertIsNone(silent["sections"][0]["moved"])


if __name__ == "__main__":
    unittest.main()
