from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

DIFF = "\n".join(str(HUB / "templates" / name) for name in ("unshown.js", "page-diff.js", "page-opened.js"))
RECORD_PROBE = r"""
const fs = require("fs");
const source = process.argv[1].split("\n").map((path) => fs.readFileSync(path, "utf8")).join("\n");
const asked = [];
const window = {localStorage: {getItem: () => null, setItem: () => null}};
const document = {querySelectorAll: () => []};
const sendJson = async (route, body) => {
  asked.push([route, body]);
  return {ok: true, data: {seen: [], kept: true}};
};
const page = new Function("window", "document", "sendJson", `${source}\nreturn {recordOpened, diffView};`)(window, document, sendJson);
(async () => {
  page.diffView.hunks.set("review:r1@d1", {"a.py": ["h1", "h2"], "b.py": ["h3"]});
  page.recordOpened("review:r1@d1", "b.py");
  page.recordOpened("review:r1@d1", "b.py");
  page.recordOpened("review:r9@d9", "c.py");
  await new Promise((resolve) => setImmediate(resolve));
  console.log(JSON.stringify({opened: [...page.diffView.opened].sort(), asked}));
})();
"""
REVIEW = HUB / "templates" / "page-review.js"
SHEET_PROBE = r"""
const vm = require("vm");
const opened = [];
const sandbox = {
  FILE_STATUS: {M: ["M", "info"]}, ui: {file: 0},
  h: (tag, attrs) => ({tag, attrs, open: Boolean(attrs && attrs.open), listeners: {}, addEventListener(name, run) { this.listeners[name] = run; }}),
  pathCode: () => null, pill: () => null, stat: () => null, diffRow: () => null, foldSeen: () => [], withLineMarks: () => [],
  recordOpened: (key, path) => opened.push(`${key} ${path}`),
  markOpened: () => null,
};
vm.runInNewContext(process.argv[1], sandbox);
const file = (path) => ({path, key: "review:r1@d1", status: "M", tags: [], lines: [], detail: ""});
sandbox.first = vm.runInNewContext("reviewFile", sandbox)(file("a.py"), 0, null, "/repo");
const drawn = [...opened];
const second = vm.runInNewContext("reviewFile", sandbox)(file("b.py"), 1, null, "/repo");
second.open = true;
second.listeners.toggle();
console.log(JSON.stringify({drawn, opened}));
"""


SEEN = HUB / "templates" / "page-seen.js"
OPENED = HUB / "templates" / "page-opened.js"
SIGN_ON_PROBE = r"""
const vm = require("vm");
const MatchSeen = require(process.argv[2]);
const on = process.argv[3] === "on";
const stored = new Set();
const marks = new Map();
const page = () => {
  const sandbox = {
    MatchSeen, OPENED_ROUTE: "/api/match/opened", window: {setTimeout: () => 1}, seenPaint: () => null, judged: new Map(),
    cardKey: (card) => card.id, judgedOf: () => sandbox.judged, focusedOn: () => false, toast: () => null, fail: () => [],
    matchView: {seenHunks: new Set(), seenPending: new Set(), seenCard: null, seenTimer: 0}, records: [], marked: [],
    sendJson: async (route, body) => {
      if (route === sandbox.MARKS_ROUTE) {
        sandbox.marked.push(body.record.length);
        const own = marks.get(body.card) || new Set();
        body.record.forEach((hash) => own.add(hash));
        marks.set(body.card, own);
        return {ok: true, status: 200, data: {seen: body.ask.filter((hash) => own.has(hash)), verdicts: {}}};
      }
      sandbox.records.push(body.record.length);
      if (!on && body.record.length) {
        return {ok: false, status: 403, data: null};
      }
      body.record.forEach((hash) => stored.add(hash));
      return {ok: true, status: 200, data: {seen: body.ask.filter((hash) => stored.has(hash)), kept: on}};
    },
  };
  vm.runInNewContext(process.argv[1], sandbox);
  return sandbox;
};
const card = {id: "review:1", files: [{path: "a.py"}, {path: "b.py"}, {path: "c.py"}], hunks: {"a.py": ["a".repeat(64)], "b.py": ["b".repeat(64)], "c.py": ["c".repeat(64)]}};
const shown = (sandbox) => card.files.map((file) => MatchSeen.shownOf(card.hunks[file.path], sandbox.matchView.seenHunks, sandbox.cardMarks.before));
const blocking = (sandbox) => MatchSeen.blocking(card, sandbox.matchView.seenHunks).map((file) => file.path);
(async () => {
  const first = page();
  first.seenSync(card, card.hunks["a.py"]);
  const instant = blocking(first);
  await first.seenFlush();
  first.seenSync(card, card.hunks["b.py"]);
  await first.seenFlush();
  const reloaded = page();
  reloaded.matchView.seenCard = card;
  await reloaded.seenFlush();
  const kept = {["a".repeat(64)]: "fine", ["b".repeat(64)]: "flag", ["c".repeat(64)]: "fine"};
  first.markVerdicts(card, ["c.py"], "fine");
  first.cardMarks.restored.clear();
  first.verdictsBack(card, kept);
  reloaded.cardMarks.restored.clear();
  reloaded.verdictsBack(card, kept);
  console.log(JSON.stringify({instant, first: blocking(first), sent: first.records, marked: first.marked.slice(0, 2), reloaded: blocking(reloaded), shown: [shown(first), shown(reloaded)], judged: [[...first.judged], [...reloaded.judged]]}));
})();
"""


def signed(sign_on: str, seen_source: str = "", opened_source: str = "") -> dict:
    """Args:
        sign_on: "on" for a hub that keeps marks, "off" for one that refuses every record.
        seen_source: the text of page-seen.js to probe, empty for the file as it is.
        opened_source: the text of page-opened.js to probe, empty for the file as it is.

    Returns:
        The files that hold Accept on a page that opened a.py, then b.py, how many hashes each of its writes sent, and
        the files that hold Accept on that page reloaded, the state each file shows on both pages, and the verdicts each
        takes back from a hub that keeps a.py and c.py fine and b.py flagged, c.py judged fine on the first page only.
    """
    seen_text = seen_source or SEEN.read_text(encoding="utf-8")
    opened_text = opened_source or OPENED.read_text(encoding="utf-8")
    parts = [re.search(rf"^  const {name} = .*;$", text, re.MULTILINE).group(0).replace("const ", "var ", 1) for name, text in (("HUB_HASH", seen_text), ("MARKS_ROUTE", seen_text), ("MARKS_ASK", seen_text), ("SEEN_FLUSH_MS", seen_text), ("cardMarks", seen_text), ("seenStore", opened_text))]
    parts += [re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", text, re.MULTILINE | re.DOTALL).group(0) for name, text in (("seenSync", seen_text), ("seenFlush", seen_text), ("marksAsk", seen_text), ("markVerdicts", seen_text), ("verdictsBack", seen_text), ("seenAsk", opened_text))]
    done = subprocess.run(["node", "-e", SIGN_ON_PROBE, "\n".join(parts), str(HUB / "templates" / "matchseen.js"), sign_on], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


def recorded() -> dict:
    """Returns:
        The files the review sheet's recordOpened() counted opened and every request it sent to the hub.
    """
    done = subprocess.run(["node", "-e", RECORD_PROBE, DIFF], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


def sheet_opened(source: str) -> dict:
    """Args:
        source: the text of page-review.js, real or mutated.

    Returns:
        The files recordOpened() took while the review sheet drew its open file, then while a closed one was opened.
    """
    found = re.search(r"^  function reviewFile\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
    done = subprocess.run(["node", "-e", SHEET_PROBE, found], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSeenBySignOn(unittest.TestCase):
    def mutated(self, old: str, new: str) -> str:
        source = SEEN.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1)
        return source.replace(old, new)

    def test_a_reload_starts_with_every_file_to_open_and_shows_the_marks_of_the_hub_as_a_hint(self):
        for sign_on, sent in (("off", [0, 0]), ("on", [0, 1, 1])):
            with self.subTest(sign_on=sign_on):
                found = signed(sign_on)
                self.assertEqual((found["instant"], found["first"], found["sent"], found["marked"]), (["b.py", "c.py"], ["c.py"], sent, [1, 1]))
                self.assertEqual(found["reloaded"], ["a.py", "b.py", "c.py"])
                self.assertEqual(found["shown"], [["seen", "seen", "unseen"], ["before", "before", "unseen"]])

    def test_negative_control_a_page_that_counts_the_marks_of_the_hub_opens_accept_on_files_never_opened_here(self):
        found = signed("off", seen_source=self.mutated("cardMarks.before.add(hash)", "matchView.seenHunks.add(hash)"))
        self.assertEqual(found["reloaded"], ["c.py"])

    def test_a_flag_comes_back_from_the_hub_and_fine_only_where_this_window_gave_it(self):
        self.assertEqual(signed("off")["judged"], [[["b.py", "flag"], ["c.py", "fine"]], [["b.py", "flag"]]])

    def test_negative_control_a_page_that_takes_every_fine_judges_files_nobody_opened(self):
        found = signed("off", seen_source=self.mutated("MatchSeen.fileVerdicts(card, own)", "MatchSeen.fileVerdicts(card, verdicts)"))
        self.assertEqual(found["judged"][1], [["a.py", "fine"], ["b.py", "flag"], ["c.py", "fine"]])

    def test_negative_control_a_page_that_counts_only_what_the_hub_stored_keeps_the_opened_files_unseen(self):
        source = SEEN.read_text(encoding="utf-8")
        mutated = source.replace("    record.forEach((hash) => matchView.seenHunks.add(hash));\n", "", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual(signed("off", seen_source=mutated)["instant"], ["a.py", "b.py", "c.py"])

    def test_negative_control_a_page_that_writes_whatever_the_hub_keeps_sends_refused_records(self):
        source = OPENED.read_text(encoding="utf-8")
        mutated = source.replace("{record: seenStore.kept ? record : [], ask}", "{record, ask}", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual(signed("off", opened_source=mutated)["sent"], [1, 1])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestReviewSheetRecordsOpened(unittest.TestCase):
    def test_a_file_opened_in_the_review_sheet_records_its_hunks_in_the_hub_once(self):
        found = recorded()
        self.assertEqual(found["opened"], ["review:r1@d1\nb.py", "review:r9@d9\nc.py"])
        self.assertEqual([body["record"] for _, body in found["asked"]], [[], ["h3"]])

    def test_the_sheet_records_its_open_file_when_drawn_and_a_file_the_operator_opens(self):
        self.assertEqual(sheet_opened(REVIEW.read_text(encoding="utf-8")), {"drawn": ["review:r1@d1 a.py"], "opened": ["review:r1@d1 a.py", "review:r1@d1 b.py"]})

    def test_negative_control_a_sheet_that_only_marks_the_page_leaves_the_hub_unaware(self):
        source = REVIEW.read_text(encoding="utf-8")
        self.assertIn("recordOpened(file.key, file.path);", source)
        self.assertEqual(sheet_opened(source.replace("recordOpened(file.key, file.path);", "markOpened(file.key, file.path);"))["opened"], [])


if __name__ == "__main__":
    unittest.main()
