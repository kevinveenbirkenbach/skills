from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

DIFF = "\n".join(str(HUB / "templates" / name) for name in ("unshown.js", "page-diff.js", "page-opened.js"))
PROBE = r"""
const fs = require("fs");
const source = process.argv[1].split("\n").map((path) => fs.readFileSync(path, "utf8")).join("\n");
const held = JSON.parse(process.argv[2]);
const writes = [];
const asked = [];
const window = {localStorage: {getItem: () => null, setItem: (key, value) => writes.push([key, value])}};
const document = {querySelectorAll: () => []};
const sendJson = async (route, body) => {
  asked.push([route, body]);
  return held === null ? {ok: false, data: null} : {ok: true, data: {seen: body.ask.filter((hash) => held.includes(hash)), kept: true}};
};
const load = () => new Function("window", "document", "sendJson", `${source}\nreturn {markOpened, askOpened, diffView};`)(window, document, sendJson);
(async () => {
  const first = load();
  first.markOpened("review:r1@d1", "a.py");
  const reloaded = load();
  await reloaded.askOpened("review:r1@d1", {"a.py": ["h1", "h2"], "b.py": ["h3"]});
  await reloaded.askOpened("review:r1@d2", {"a.py": ["h1", "h4"]});
  console.log(JSON.stringify({opened: [...reloaded.diffView.opened].sort(), writes, asked}));
})();
"""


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
const page = new Function("window", "document", "sendJson", `${source}\nreturn {recordOpened, askOpened, diffView};`)(window, document, sendJson);
(async () => {
  await page.askOpened("review:r1@d1", {"a.py": ["h1", "h2"], "b.py": ["h3"]});
  asked.length = 0;
  page.recordOpened("review:r1@d1", "b.py");
  page.recordOpened("review:r1@d1", "b.py");
  page.recordOpened("review:r9@d9", "c.py");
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
    MatchSeen, OPENED_ROUTE: "/api/match/opened", window: {setTimeout: () => 1}, seenPaint: () => null, openedFrom: () => null, matchOpenKey: (card) => card.id,
    cardKey: (card) => card.id, judgedOf: () => new Map(), focusedOn: () => false, toast: () => null, fail: () => [],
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
  console.log(JSON.stringify({instant, first: blocking(first), sent: first.records, marked: first.marked, reloaded: blocking(reloaded)}));
})();
"""


def signed(sign_on: str, seen_source: str = "", opened_source: str = "") -> dict:
    """Args:
        sign_on: "on" for a hub that keeps marks, "off" for one that refuses every record.
        seen_source: the text of page-seen.js to probe, empty for the file as it is.
        opened_source: the text of page-opened.js to probe, empty for the file as it is.

    Returns:
        The files that hold Accept on a page that opened a.py, then b.py, how many hashes each of its writes sent, and
        the files that hold Accept on that page reloaded.
    """
    seen_text = seen_source or SEEN.read_text(encoding="utf-8")
    opened_text = opened_source or OPENED.read_text(encoding="utf-8")
    parts = [re.search(rf"^  const {name} = .*;$", text, re.MULTILINE).group(0).replace("const ", "var ", 1) for name, text in (("HUB_HASH", seen_text), ("MARKS_ROUTE", seen_text), ("MARKS_ASK", seen_text), ("SEEN_FLUSH_MS", seen_text), ("cardMarks", seen_text), ("seenStore", opened_text))]
    parts += [re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", text, re.MULTILINE | re.DOTALL).group(0) for name, text in (("seenSync", seen_text), ("seenFlush", seen_text), ("marksAsk", seen_text), ("verdictsBack", seen_text), ("seenAsk", opened_text))]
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


def probed(held: list[str] | None) -> dict:
    """Args:
        held: the hunk hashes the hub's seen store holds for the operator, None for a hub that fails.

    Returns:
        The files opened after a reload, every localStorage write and every request to the hub.
    """
    done = subprocess.run(["node", "-e", PROBE, DIFF, json.dumps(held)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestOpenedThroughTheSeenStore(unittest.TestCase):
    def setUp(self):
        self.data = probed(["h1", "h2"])

    def test_a_reload_opens_exactly_the_files_whose_hunks_the_hub_holds(self):
        self.assertEqual(self.data["opened"], ["review:r1@d1\na.py"])

    def test_a_changed_hunk_under_a_new_digest_must_be_opened_again(self):
        self.assertNotIn("review:r1@d2\na.py", self.data["opened"])

    def test_the_page_only_asks_the_hub_and_keeps_nothing_in_local_storage(self):
        self.assertEqual(self.data["writes"], [])
        self.assertEqual(self.data["asked"][0], ["/api/match/opened", {"record": [], "ask": ["h1", "h2", "h3"]}])

    def test_negative_control_a_failing_hub_opens_nothing(self):
        self.assertEqual(probed(None)["opened"], [])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSeenBySignOn(unittest.TestCase):
    def test_without_sign_on_the_page_sends_no_opened_record_yet_the_cards_marks_keep_what_it_opened_across_a_reload(self):
        self.assertEqual(signed("off"), {"instant": ["b.py", "c.py"], "first": ["c.py"], "sent": [0, 0], "marked": [1, 1], "reloaded": ["c.py"]})

    def test_under_sign_on_the_page_records_once_the_hub_keeps_marks_and_a_reload_keeps_them(self):
        self.assertEqual(signed("on"), {"instant": ["b.py", "c.py"], "first": ["c.py"], "sent": [0, 1, 1], "marked": [1, 1], "reloaded": ["c.py"]})

    def test_negative_control_a_page_without_the_cards_marks_starts_unseen_after_a_reload_without_sign_on(self):
        source = SEEN.read_text(encoding="utf-8")
        mutated = source.replace("marksAsk(card, record, MatchSeen.SEEN, ask)", "null", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual(signed("off", seen_source=mutated)["reloaded"], ["a.py", "b.py", "c.py"])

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
        self.assertEqual(found["asked"], [["/api/match/opened", {"record": ["h3"], "ask": []}]])

    def test_the_sheet_records_its_open_file_when_drawn_and_a_file_the_operator_opens(self):
        self.assertEqual(sheet_opened(REVIEW.read_text(encoding="utf-8")), {"drawn": ["review:r1@d1 a.py"], "opened": ["review:r1@d1 a.py", "review:r1@d1 b.py"]})

    def test_negative_control_a_sheet_that_only_marks_the_page_leaves_the_hub_unaware(self):
        source = REVIEW.read_text(encoding="utf-8")
        self.assertIn("recordOpened(file.key, file.path);", source)
        self.assertEqual(sheet_opened(source.replace("recordOpened(file.key, file.path);", "markOpened(file.key, file.path);"))["opened"], [])


if __name__ == "__main__":
    unittest.main()
