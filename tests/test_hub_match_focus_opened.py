from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
SEEN = HUB / "templates" / "page-seen.js"
PRDIFFS = HUB / "templates" / "page-prdiffs.js"
FILEMODE = HUB / "templates" / "page-filemode.js"
MATCHSEEN = HUB / "templates" / "matchseen.js"
PROBE = r"""
const vm = require("vm");
const marked = [];
const synced = [];
const painted = [];
const summary = {addEventListener: () => {}};
const sandbox = {
  MatchSeen: require(process.argv[2]), FileMode: require(process.argv[3]), diffView: {revealed: new Map()}, document: {visibilityState: "visible"},
  h: (tag, attrs, ...children) => ({tag, attrs, children}),
  fileDetails: () => ({dataset: {}, querySelector: () => summary}),
  markOpened: (key, path) => marked.push(`${key} ${path}`),
  seenSync: (card, record) => synced.push(record), seenPaint: () => painted.push(sandbox.matchView.focus.page),
  matchFold: () => ({mode: sandbox.filesOnly ? "files" : "open"}), filesOnly: false,
  openedMarks: () => null,
  drawMatch: () => null,
  matchView: {focus: {key: "review:7@d7", page: 0, steps: []}},
};
vm.runInNewContext(process.argv[1], sandbox);
const card = {id: "review:7", ref: "0123456789abcdef", hash: "d7", kind: "commit", diff_sha256: "d7", files: [{path: "src/f1.py"}, {path: "src/f2.py"}], hunks: {"src/f1.py": ["a"], "src/f2.py": ["b", "c"]}};
sandbox.card = card;
vm.runInNewContext("card.files.forEach((file, index) => focusPage(card, file, index))", sandbox);
const drawn = [...marked];
vm.runInNewContext("focusGo(card, 1)", sandbox);
const went = [...marked];
vm.runInNewContext("focusSeen(card)", sandbox);
const out = {drawn, went, marked: marked.splice(0), synced: synced.splice(0), page: sandbox.matchView.focus.page};
const counted = (source) => {
  vm.runInNewContext(source, sandbox);
  return [marked.splice(0).length, synced.splice(0).length];
};
const view = (mode) => `FileMode.changed(fileModeView.views, fileModeKey(filesSource(card), "src/f2.py"), card.files[1], {mode: "${mode}"})`;
sandbox.filesOnly = true;
out.filesOnly = counted("focusSeen(card)");
sandbox.filesOnly = false;
out.fileView = counted(`${view("file")}; focusSeen(card)`);
out.oldSide = counted(`${view("file")}; FileMode.changed(fileModeView.views, fileModeKey(filesSource(card), "src/f2.py"), card.files[1], {side: "old"}); focusSeen(card)`);
out.switched = {otherPage: counted(`${view("diff")}; viewSeen(card, card.files[0])`), thisPage: counted("viewSeen(card, card.files[1])")};
sandbox.matchView.focus.page = card.files.length;
painted.splice(0);
out.summary = {counted: counted("focusSeen(card)"), painted: painted.splice(0)};
sandbox.twin = {id: "review:8", kind: "commit", diff_sha256: "d8", files: [{path: "a/b#1/x.sh"}, {path: "a/b#1/x.sh", name: "x.sh", pr: "a/b#1", patch: "@@"}], hunks: {"a/b#1/x.sh": ["own"]}, pr_hunks: {"a/b#1/x.sh": ["pr"]}};
sandbox.matchView.focus = {key: "review:8@d8", page: 1, steps: []};
vm.runInNewContext("focusSeen(twin)", sandbox);
out.twin = {marked, synced};
console.log(JSON.stringify(out));
"""
ACCEPT_PROBE = r"""
const vm = require("vm");
const log = {toasts: [], decided: [], synced: [], marked: [], draws: 0};
const sandbox = {
  SignItems: require(require("path").join(process.argv[2], "..", "signitems.js")), MatchSeen: require(process.argv[2]), FileMode: require(process.argv[3]), MatchRisk: {riskOf: () => ""}, log,
  h: (tag, attrs, ...children) => ({tag, attrs, children}), icon: () => null, revealed: (text) => text,
  refusedHere: () => false, acceptGate: () => ({disabled: false, hint: ""}), lapsedCard: () => false, expiredWords: () => "", needsPick: () => false, pickOnly: () => false, acceptLabel: () => "", matchSeenView: (card) => card,
  toast: (title) => log.toasts.push(title), decide: (card, verdict) => log.decided.push(verdict),
  seenSync: (card, record) => log.synced.push(record), markOpened: (key, path) => log.marked.push(path), drawMatch: () => { log.draws += 1; },
  AbortController, focusSpy: () => null, handScrolled: () => null,
  matchView: {front: null, focus: null, seenHunks: new Set(["x"]), dom: {stack: {addEventListener: () => null}}},
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = {id: "review:7", hash: "h7", kind: "commit", files: [{path: "a.py"}, {path: "b.py"}, {path: "c.py"}], hunks: {"a.py": ["x"], "b.py": ["y"], "c.py": ["z"]}};
  const entry = menuEntry("Accept", "bi-check-lg", acceptBlock(card), () => acceptCard(card));
  [1, 2, 3].forEach(() => (entry.attrs.disabled ? null : entry.attrs.on.click({currentTarget: {closest: () => ({open: true})}})));
  log.menu = [entry.attrs.disabled, unseenOf(card).map((file) => file.path)];
  log.direct = Promise.all([1, 2, 3].map(() => acceptCard(card)));
`, sandbox);
sandbox.log.direct.then(async () => {
  delete sandbox.log.direct;
  const out = {...sandbox.log, focus: sandbox.matchView.focus};
  sandbox.waiting = {id: "review:9", hash: "h9", kind: "commit", files: [{path: "a.py"}], hunks: {"a.py": ["x"]}, pr_diffs: [{slug: "a/b#1", state: "loading", files: []}]};
  Object.assign(sandbox.matchView, {front: sandbox.waiting, focus: null});
  sandbox.log.toasts = [];
  out.waiting = {blocked: Boolean(vm.runInNewContext("acceptBlock(waiting)", sandbox)), unseen: vm.runInNewContext("unseenOf(waiting).map((file) => file.path)", sandbox)};
  await vm.runInNewContext("acceptCard(waiting)", sandbox).catch(() => null);
  Object.assign(out.waiting, {toasts: sandbox.log.toasts.length, focus: sandbox.matchView.focus && sandbox.matchView.focus.key});
  sandbox.failed = {...sandbox.waiting, pr_diffs: [{slug: "a/b#1", state: "error", error: "gh: Not Found (HTTP 404)", files: []}]};
  out.why = ["waiting", "failed"].map((name) => vm.runInNewContext(`acceptBlock(${name})`, sandbox));
  sandbox.reading = {...sandbox.waiting, id: "ask:9", kind: "ask", wants_diff: false};
  sandbox.log.decided = [];
  await vm.runInNewContext("acceptCard(reading)", sandbox);
  await vm.runInNewContext("acceptCard({...reading, wants_diff: true})", sandbox).catch(() => null);
  out.reading = {blocked: Boolean(vm.runInNewContext("acceptBlock(reading)", sandbox)), decided: sandbox.log.decided};
  Object.assign(sandbox, {state: {inbox: [{kind: "rule", id: "9"}]}, keyOf: (item) => `${item.kind}:${item.id}`, acceptRule: async (item) => log.signed.push(item.id), fetchMatch: async () => log.signed.push("read again")});
  sandbox.log.signed = [];
  await vm.runInNewContext('acceptCard({id: "rule:9", hash: "h", kind: "rule", files: []})', sandbox);
  out.rule = sandbox.log.signed;
  const joined = (file) => ({id: "ask:0123456789abcdef", ref: "0123456789abcdef", hash: "h1", kind: "ask", wants_diff: true, files: [{path: "a/b#1/x", name: "x", pr: "a/b#1", status: "M", patch: "", additions: 0, deletions: 0, ...file}], pr_hunks: {"a/b#1/x": ["new"]}});
  const tried = async (card, before) => {
    Object.assign(sandbox, {tried: card});
    Object.assign(sandbox.matchView, {front: card, focus: null});
    Object.assign(sandbox.log, {toasts: [], decided: []});
    vm.runInNewContext(before, sandbox);
    await vm.runInNewContext("acceptCard(tried)", sandbox);
    return {decided: sandbox.log.decided, toasts: sandbox.log.toasts, opened: Boolean(sandbox.matchView.focus), diff: vm.runInNewContext("diffShown(tried, tried.files[0])", sandbox)};
  };
  out.picture = await tried(joined({capped: false}), "");
  out.large = await tried(joined({capped: true}), "");
  out.leftOut = await tried(joined({capped: false, additions: 5000}), "");
  out.fileView = await tried(joined({pr: undefined, patch: "@@"}).pr_hunks && {...joined({pr: undefined, patch: "@@"}), wants_diff: false, pr_hunks: {}, hunks: {"a/b#1/x": ["new"]}}, 'FileMode.changed(fileModeView.views, fileModeKey(filesSource(tried), "a/b#1/x"), tried.files[0], {mode: "file"})');
  console.log(JSON.stringify(out));
});
"""


def picked(source: str, names: tuple[str, ...]) -> list[str]:
    """Args:
        source: the text of a page file, real or mutated.
        names: the functions and one-line consts to take from it, each const turned into a var.

    Returns:
        Their sources.
    """
    found = []
    for name in names:
        function = re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        found.append(function.group(0) if function else re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1))
    return found


def node(probe: str, *args: str) -> dict:
    """Args:
        probe: the node script.
        args: its arguments.

    Returns:
        What the probe printed.
    """
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def probed(match: str, seen: str) -> dict:
    """Args:
        match: the text of page-match.js, real or mutated.
        seen: the text of page-seen.js, real or mutated.

    Returns:
        What drawing the stream, going to the second file's page and that page's draw recorded, then as [opened, seen]
        counts what that page recorded under files only, in the File view, on its old side and after a switch back to
        Diff on another page and on its own.
    """
    parts = picked(match, ("focusPage", "focusGo", "matchOpenKey", "fileHunks", "cardKey", "focusedOn"))
    parts += picked(seen, ("focusSeen", "matchSeenView", "revealedPatch", "REVEALED_SEEN", "patchShown", "viewSeen"))
    parts += picked(FILEMODE.read_text(encoding="utf-8"), ("fileModeView", "fileModeKey", "filesSource", "diffShown")) + picked(PRDIFFS.read_text(encoding="utf-8"), ("prUnshown",))
    return node(PROBE, "\n".join(parts), str(MATCHSEEN), str(HUB / "templates" / "filemode.js"))


def accepted(match: str, prdiffs: str = "") -> dict:
    """Args:
        match: the text of page-match.js, real or mutated.
        prdiffs: a mutated text of page-prdiffs.js, "" for the real one.

    Returns:
        What three clicks on the release card's Accept entry and three Accepts of the card itself did while the release
        card holds the front and two of the card's three files are unseen; under waiting, what Accept showed and did for
        a front card whose own file is seen and whose pull request diff is loading; under why, the reasons for that card
        and for one whose diff failed; under reading, what Accept did for the same ask once it only reads and once not;
        under picture, large and fileView, what Accept did for an ask whose only unseen file GitHub sent no patch for,
        is too large for the card, or was left in the File view, and under leftOut for a text whose patch GitHub left out.
    """
    names = ("acceptCard", "acceptBlock", "focusStart", "focusEnd", "openFocus", "focusGo", "menuEntry", "unseenOf", "unseenWords", "unseenWhy", "cardKey", "UNOPENED_WHY")
    parts = picked(match, names) + picked(prdiffs or PRDIFFS.read_text(encoding="utf-8"), ("prWaiting", "prUnshown", "prMute", "leadToUnseen"))
    parts += picked(FILEMODE.read_text(encoding="utf-8"), ("fileModeView", "fileModeKey", "filesSource", "diffShown"))
    return node(ACCEPT_PROBE, "\n".join(parts), str(MATCHSEEN), str(HUB / "templates" / "filemode.js"))


class TestFocusPageOpened(unittest.TestCase):
    def test_going_to_a_page_opens_nothing_until_its_draw_then_its_file_under_the_review_key_with_its_hunks(self):
        found = probed(MATCH.read_text(encoding="utf-8"), SEEN.read_text(encoding="utf-8"))
        self.assertEqual({key: found[key] for key in ("drawn", "went", "marked", "synced", "page")}, {"drawn": [], "went": [], "marked": ["review:7@d7 src/f2.py"], "synced": [["b", "c"]], "page": 1})

    def test_the_page_of_a_pull_request_file_named_like_an_own_file_records_its_hashes_and_opens_no_own_file(self):
        found = probed(MATCH.read_text(encoding="utf-8"), SEEN.read_text(encoding="utf-8"))
        self.assertEqual(found["twin"], {"marked": [], "synced": [["pr"]]})

    def test_negative_control_an_opened_mark_for_every_page_signs_the_own_file_never_drawn(self):
        seen = SEEN.read_text(encoding="utf-8").replace("    if (!file.pr) {\n      markOpened(", "    if (true) {\n      markOpened(", 1)
        self.assertEqual(probed(MATCH.read_text(encoding="utf-8"), seen)["twin"], {"marked": ["review:8@d8 a/b#1/x.sh"], "synced": [["pr"]]})

    def test_a_page_in_the_file_view_counts_nothing_until_the_operator_switches_it_to_diff(self):
        found = probed(MATCH.read_text(encoding="utf-8"), SEEN.read_text(encoding="utf-8"))
        self.assertEqual((found["fileView"], found["oldSide"]), ([0, 0], [0, 0]))
        self.assertEqual(found["switched"], {"otherPage": [0, 0], "thisPage": [1, 1]})

    def test_the_summary_page_counts_no_file_and_its_dots_take_their_marks(self):
        found = probed(MATCH.read_text(encoding="utf-8"), SEEN.read_text(encoding="utf-8"))
        self.assertEqual(found["summary"], {"counted": [0, 0], "painted": [2]})

    def test_a_files_only_kind_still_counts_the_page_its_detail_view_draws_open(self):
        found = probed(MATCH.read_text(encoding="utf-8"), SEEN.read_text(encoding="utf-8"))
        self.assertEqual(found["filesOnly"], [1, 1])

    def test_negative_control_a_record_that_skips_files_only_never_counts_it_and_blocks_accept(self):
        seen = SEEN.read_text(encoding="utf-8").replace("const patchShown = (card, file) => diffShown(card, file);", 'const patchShown = (card, file) => (Boolean(file.pr) || matchFold(card, file).mode !== "files") && diffShown(card, file);', 1)
        self.assertEqual(probed(MATCH.read_text(encoding="utf-8"), seen)["filesOnly"], [0, 0])

    def test_negative_control_a_record_blind_to_the_view_counts_files_only_and_the_file_view(self):
        seen = SEEN.read_text(encoding="utf-8").replace("    if (!file || !patchShown(card, file)) {", "    if (!file) {", 1)
        found = probed(MATCH.read_text(encoding="utf-8"), seen)
        self.assertEqual((found["filesOnly"], found["fileView"], found["oldSide"]), ([1, 1], [1, 1], [1, 1]))

    def test_negative_control_a_switch_on_another_page_counts_the_focused_file(self):
        seen = SEEN.read_text(encoding="utf-8").replace("page.path === file.path && ", "", 1)
        self.assertEqual(probed(MATCH.read_text(encoding="utf-8"), seen)["switched"]["otherPage"], [1, 1])

    def test_negative_control_a_page_counted_before_its_draw_is_opened_unseen(self):
        match = MATCH.read_text(encoding="utf-8").replace("    matchView.focus.page = page;\n", "    matchView.focus.page = page;\n    focusSeen(card);\n", 1)
        self.assertEqual(probed(match, SEEN.read_text(encoding="utf-8"))["went"], ["review:7@d7 src/f2.py"])

    def test_negative_control_a_page_without_the_record_leaves_the_hub_unaware(self):
        seen = SEEN.read_text(encoding="utf-8").replace("      seenSync(card, fileHunks(card, file));\n", "", 1)
        self.assertEqual(probed(MATCH.read_text(encoding="utf-8"), seen)["synced"], [])


class TestAcceptOffTheFront(unittest.TestCase):
    def setUp(self):
        self.found = accepted(MATCH.read_text(encoding="utf-8"))

    def test_the_release_card_greys_accept_with_the_unseen_files(self):
        self.assertEqual(self.found["menu"], [True, ["b.py", "c.py"]])

    def test_repeated_accepts_record_nothing_sign_nothing_and_open_no_focus_mode(self):
        self.assertEqual({key: self.found[key] for key in ("decided", "synced", "marked", "draws", "focus")}, {"decided": [], "synced": [], "marked": [], "draws": 0, "focus": None})
        self.assertEqual(len(self.found["toasts"]), 3)

    def test_negative_control_a_release_entry_without_the_unseen_block_takes_the_clicks(self):
        match = MATCH.read_text(encoding="utf-8").replace("return unseenWhy(card) || (", "return (", 1)
        found = accepted(match)
        self.assertEqual((found["menu"][0], len(found["toasts"])), (False, 6))

    def test_negative_control_focus_mode_opened_off_the_front_card(self):
        match = MATCH.read_text(encoding="utf-8").replace("if (!files.length || !matchView.front || cardKey(matchView.front) !== cardKey(card)) {", "if (!files.length) {", 1)
        found = accepted(match)
        self.assertEqual((found["focus"]["page"], found["draws"], found["toasts"]), (1, 3, []))

    def test_a_pull_request_whose_diff_is_loading_keeps_accept_closed_with_its_reason_and_opens_nothing(self):
        self.assertEqual(self.found["waiting"], {"blocked": True, "unseen": ["a/b#1"], "toasts": 1, "focus": None})

    def test_the_reason_names_the_pull_request_and_what_github_answered(self):
        loading, failed = self.found["why"]
        self.assertIn("a/b#1", loading)
        self.assertIn("a/b#1", failed)
        self.assertIn("gh: Not Found (HTTP 404)", failed)

    def test_accept_on_a_rule_card_signs_the_rule_without_opening_its_row_first(self):
        self.assertEqual(self.found["rule"], ["9", "read again"])

    def test_an_ask_that_only_reads_is_accepted_while_the_diff_of_its_pull_request_is_missing_and_any_other_is_not(self):
        self.assertEqual(self.found["reading"], {"blocked": False, "decided": ["accept"]})

    def test_negative_control_a_gate_blind_to_reading_asks_keeps_them_closed(self):
        found = accepted(MATCH.read_text(encoding="utf-8").replace('|| card.wants_diff ||', "||", 1).replace('card.kind !== "ask" ||', "true ||", 1))
        self.assertEqual(found["reading"], {"blocked": True, "decided": []})

    def test_negative_control_without_the_waiting_pull_requests_accept_opens_on_seen_own_files(self):
        found = accepted(MATCH.read_text(encoding="utf-8").replace("[...prWaiting(card), ...MatchSeen.blocking(", "[...MatchSeen.blocking(", 1))
        self.assertEqual((found["waiting"]["blocked"], found["waiting"]["unseen"]), (False, []))

    def test_negative_control_accept_on_a_waiting_pull_request_jumps_into_file_mode(self):
        found = accepted(MATCH.read_text(encoding="utf-8"), PRDIFFS.read_text(encoding="utf-8").replace("if (next.waiting || !openFocus(", "if (!openFocus(", 1))
        self.assertEqual((found["waiting"]["toasts"], found["waiting"]["focus"]), (0, "review:9@h9"))

    def test_a_picture_of_a_pull_request_keeps_no_accept_back(self):
        self.assertEqual((self.found["picture"]["decided"], self.found["picture"]["opened"]), (["accept"], False))

    def test_a_file_too_large_for_the_card_opens_its_page_and_says_where_to_read_it(self):
        for name in ("large", "leftOut"):
            with self.subTest(name):
                self.assertEqual((self.found[name]["decided"], self.found[name]["opened"], self.found[name]["toasts"]), ([], True, ["Accept: open this file on GitHub first"]))

    def test_negative_control_a_gate_blind_to_the_line_counts_lets_a_large_text_through_unread(self):
        found = accepted(MATCH.read_text(encoding="utf-8"), PRDIFFS.read_text(encoding="utf-8").replace(" && !(file.additions + file.deletions)", "", 1))
        self.assertEqual(found["leftOut"]["decided"], ["accept"])

    def test_accept_leads_to_a_file_left_in_the_file_view_in_the_view_that_counts_it(self):
        self.assertEqual((self.found["fileView"]["opened"], self.found["fileView"]["diff"]), (True, True))


if __name__ == "__main__":
    unittest.main()
