from __future__ import annotations

import importlib
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, PAGE
from kvb_orchestrator import diffs, seen
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.handler import OPENED_ROUTE as OPENED
from kvb_orchestrator.seen import OPERATOR, OpenedHunks, hunk_hashes, hunks_of
from test_hub_sso import SUBJECT, SsoCase

staged_diff = importlib.import_module("staged_diff")
hub_limits = importlib.import_module("hub_limits")
SECRET_LINE = "+token = load_value()"


def patch(*bodies: str) -> str:
    return "\n".join(f"@@ -{index} +{index} @@\n{body}" for index, body in enumerate(bodies, 1))


def diff(*files: tuple[str, str]) -> list[dict]:
    return [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": text, "note": ""} for path, text in files]


def logo(digest: str, status: str = "M") -> list[dict]:
    return [{"path": "logo.png", "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": staged_diff.binary_note(10, digest, status)}]


def binary_changes() -> dict[str, bool]:
    """Returns:
        Per pair of changes whether hunks_of() gives logo.png with one size
        and sha256 the same hash added, deleted and changed.
    """
    found = {status: hunks_of(logo("a" * 64, status))["logo.png"] for status in ("A", "D", "M")}
    return {"added changed": found["A"] == found["M"], "deleted changed": found["D"] == found["M"], "added deleted": found["A"] == found["D"]}


def bare_twins() -> tuple[bool, bool, bool]:
    """Returns:
        Whether hunks_of() gives the same hash to a binary file before and
        after its content changed, to a payload file before and after its
        sha256 changed, and to the same binary file twice.
    """
    def payload(digest: str) -> list[dict]:
        return [{"path": "run.sh", "sha256": digest, "content": "echo"}]

    return hunks_of(logo("a" * 64)) == hunks_of(logo("a" * 63 + "b")), hunks_of(payload("ab" * 32)) == hunks_of(payload("cd" * 32)), hunks_of(logo("a" * 64)) == hunks_of(logo("a" * 64))


def head_twins() -> dict[str, bool]:
    """Returns:
        Per change whether hunks_of() gives run.sh with the same hunk the same
        hashes before and after it: its mode turning executable, its status
        turning added, deleted or renamed, and nothing.
    """
    text = patch("-old\n+new")

    def run(status: str = "M", mode: str = "100644") -> list[str]:
        return hunks_of([{"path": "run.sh", "status": status, "mode": mode, "additions": 1, "deletions": 1, "patch": text, "note": ""}])["run.sh"]

    return {"mode": run() == run(mode="100644 => 100755"), "added": run() == run("A"), "deleted": run() == run("D"), "renamed": run() == run("R"), "same": run() == run()}


class TestHunksOf(unittest.TestCase):
    def test_a_file_carries_the_same_hashes_as_the_decided_hunks_and_a_file_without_hunks_one_of_its_own(self):
        text = patch("-old\n+new", SECRET_LINE)
        found = hunks_of([*diff(("app.py", text), ("logo.png", "")), {"path": "run.sh", "sha256": "ab" * 32, "content": "echo"}])
        self.assertEqual(found["app.py"], hunk_hashes("app.py", text))
        self.assertEqual([len(found["logo.png"]), len(found["run.sh"])], [1, 1])
        self.assertNotEqual(found["logo.png"], found["run.sh"])

    def test_a_binary_file_with_new_content_and_a_payload_file_with_a_new_sha256_are_unseen_again(self):
        self.assertEqual(bare_twins(), (False, False, True))

    def test_negative_control_a_hash_over_the_path_and_sha256_alone_keeps_a_changed_binary_seen(self):
        with mock.patch.object(seen, "BARE_KEYS", ("sha256",)):
            self.assertEqual(bare_twins()[0], True)

    def test_a_binary_file_added_deleted_or_changed_with_the_same_content_is_a_new_version_each_time(self):
        self.assertEqual(binary_changes(), {"added changed": False, "deleted changed": False, "added deleted": False})

    def test_negative_control_a_note_without_its_change_gives_an_added_deleted_and_changed_binary_one_hash(self):
        with mock.patch.dict(hub_limits.BINARY_CHANGES, dict.fromkeys(hub_limits.BINARY_CHANGES, "changed")):
            self.assertEqual(binary_changes(), {"added changed": True, "deleted changed": True, "added deleted": True})

    def test_a_diff_listing_one_path_twice_is_refused_by_valid_diff_and_hunks_of(self):
        twice = diff(("app.py", patch("-old\n+new")), ("app.py", patch(SECRET_LINE)))
        with self.assertRaises(ToolError):
            diffs.valid_diff(twice, diffs.limits.NEVER_DIFF)
        with self.assertRaises(ToolError):
            hunks_of(twice)

    def test_negative_control_the_same_patches_under_two_paths_pass_both(self):
        apart = diff(("app.py", patch("-old\n+new")), ("lib.py", patch(SECRET_LINE)))
        self.assertEqual(diffs.valid_diff(apart, diffs.limits.NEVER_DIFF), apart)
        self.assertEqual(hunks_of(apart), {"app.py": hunk_hashes("app.py", patch("-old\n+new")), "lib.py": hunk_hashes("lib.py", patch(SECRET_LINE))})

    def test_negative_control_one_changed_line_changes_only_its_hunk(self):
        before, after = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE))))["app.py"], hunks_of(diff(("app.py", patch("-old\n+new", "+other"))))["app.py"]
        self.assertEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])

    def test_a_new_mode_or_an_added_deleted_or_renamed_status_is_a_new_version_of_the_same_hunks(self):
        self.assertEqual(head_twins(), {"mode": False, "added": False, "deleted": False, "renamed": False, "same": True})

    def test_negative_control_a_fingerprint_of_the_hunks_alone_keeps_a_new_mode_and_status_seen(self):
        with mock.patch.object(seen, "headed", lambda entry: False):
            self.assertEqual(head_twins(), {"mode": True, "added": True, "deleted": True, "renamed": True, "same": True})


class TestOpenedHunks(unittest.TestCase):
    def test_the_store_holds_hashes_only_per_operator_and_answers_what_each_has_opened(self):
        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE))))["app.py"]
        with tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "opened-hunks.json"
            self.assertEqual(OpenedHunks(file).opened(OPERATOR, hashes[:1], hashes), hashes[:1])
            reloaded = OpenedHunks(file)
            self.assertEqual(reloaded.opened(OPERATOR, [], hashes), hashes[:1])
            self.assertEqual(reloaded.opened("person:alma", [], hashes), [])
            stored = file.read_text(encoding="utf-8")
            self.assertNotIn("app.py", stored)
            self.assertNotIn("load_value", stored)
            self.assertEqual(list(json.loads(stored)), [OPERATOR])

    def appends(self, store: type[OpenedHunks]) -> tuple[bool, bool, list[str]]:
        """Args:
            store: the store class that takes three records, the second one already held.

        Returns:
            Whether the held record left the file as it was, whether the store was ever written whole, and what a
            store loaded from the file afterwards answers for all three hashes.
        """
        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE, "+third"))))["app.py"]
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(seen, "write_atomic", wraps=seen.write_atomic) as writes:
            file = Path(scratch) / "opened-hunks.json"
            opened = store(file)
            opened.opened(OPERATOR, hashes[:1], [])
            before = file.read_bytes()
            opened.opened(OPERATOR, hashes[:1], [])
            held = file.read_bytes() == before
            opened.opened(OPERATOR, hashes[1:], [])
            return held, writes.called, OpenedHunks(file).opened(OPERATOR, [], hashes)

    def test_a_held_hash_writes_nothing_and_a_new_one_is_kept_without_rewriting_the_store(self):
        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE, "+third"))))["app.py"]
        self.assertEqual(self.appends(OpenedHunks), (True, False, hashes))

    def test_negative_control_a_store_written_whole_on_every_record_is_seen(self):
        class Whole(OpenedHunks):
            def store(self, line: dict, count: int) -> None:
                seen.write_atomic(self.file, json.dumps(self.items, sort_keys=True).encode("utf-8"))

        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE, "+third"))))["app.py"]
        self.assertEqual(self.appends(Whole), (True, True, hashes))

    def test_negative_control_a_store_that_writes_a_held_record_is_seen(self):
        class Always(OpenedHunks):
            def opened(self, operator: str, record: list[str], ask: list[str]) -> list[str]:
                self.store({operator: dict.fromkeys(record, 0.0)}, len(record))
                return super().opened(operator, record, ask)

        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE, "+third"))))["app.py"]
        self.assertEqual(self.appends(Always), (False, False, hashes))

    def test_past_the_bound_the_store_is_written_whole_and_keeps_the_newest_hash(self):
        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE, "+third"))))["app.py"]
        with mock.patch.object(seen, "OPENED_KEPT", 1):
            self.assertEqual(self.appends(OpenedHunks), (True, True, hashes[-1:]))

    def legacy(self, store: type[OpenedHunks]) -> list[str]:
        """Args:
            store: the store class that appends to a store written whole before, without a final line break.

        Returns:
            What a store loaded afterwards answers for both hashes.
        """
        hashes = hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE))))["app.py"]
        with tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "opened-hunks.json"
            file.write_text(json.dumps({OPERATOR: {hashes[0]: 1.0}}, sort_keys=True), encoding="utf-8")
            store(file).opened(OPERATOR, hashes[1:], [])
            return OpenedHunks(file).opened(OPERATOR, [], hashes)

    def test_a_store_written_whole_before_loads_and_takes_appended_lines(self):
        self.assertEqual(self.legacy(OpenedHunks), hunks_of(diff(("app.py", patch("-old\n+new", SECRET_LINE))))["app.py"])

    def test_negative_control_an_append_without_its_line_break_spoils_the_store(self):
        class Glued(OpenedHunks):
            def store(self, line: dict, count: int) -> None:
                with self.file.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(line, sort_keys=True))

        self.assertEqual(self.legacy(Glued), [])

    def test_a_malformed_hash_is_refused(self):
        with tempfile.TemporaryDirectory() as scratch:
            store = OpenedHunks(Path(scratch) / "opened-hunks.json")
            for record, ask in ((["app.py"], []), ([], ["ABC"]), ("x", []), ([], None)):
                with self.subTest(record=record, ask=ask), self.assertRaises(ToolError):
                    store.opened(OPERATOR, record, ask)


MARKS_PROBE = """
const S = require("vm").runInNewContext(`${process.argv[1]}\nMatchSeen`, {});
const paths = (files) => files.map((file) => (file.pr ? `pr ${file.path}` : file.path));
const seen = new Set(["a", "b"]);
const card = {files: [{path: "one.py"}, {path: "two.py"}, {path: "three.py"}], hunks: {"one.py": ["a"], "two.py": ["b", "c"], "three.py": ["d"]}};
const joined = {...card, files: [...card.files, {path: "pr.md", pr: "a/b#1"}]};
const twin = {files: [{path: "a/b#1/x.sh"}, {path: "a/b#1/x.sh", name: "x.sh", pr: "a/b#1"}], hunks: {"a/b#1/x.sh": ["own"]}, pr_hunks: {"a/b#1/x.sh": ["pr"]}};
console.log(JSON.stringify({
  states: card.files.map((file) => S.stateOf(card.hunks[file.path], seen)), blocking: paths(S.blocking(card, seen)), fresh: S.fresh(card.hunks["two.py"], seen),
  shown: ["one.py", "two.py", "three.py"].map((path) => [new Set(), new Set(["c"]), new Set(["a", "b", "c", "d"])].map((before) => S.shownOf(card.hunks[path], seen, before))),
  all: S.allOf(card), open: paths(S.blocking(card, new Set(["a", "b", "c", "d"]))),
  joined: {blocking: paths(S.blocking(joined, seen)), all: S.allOf(joined), open: paths(S.blocking(joined, new Set(["a", "b", "c", "d"])))},
  twin: {prSeen: paths(S.blocking(twin, new Set(["pr"]))), ownSeen: paths(S.blocking(twin, new Set(["own"]))), all: S.allOf(twin)},
}));
"""
MATCHSEEN = HUB / "templates" / "matchseen.js"


def marks(source: str) -> dict:
    """Args:
        source: the text of matchseen.js, real or mutated.

    Returns:
        What MARKS_PROBE found.
    """
    done = subprocess.run(["node", "-e", MARKS_PROBE, source], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestSeenMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCHSEEN.read_text(encoding="utf-8")
        cls.data = marks(cls.source)

    def test_a_file_is_seen_unseen_or_partly_new_and_only_seen_files_free_accept(self):
        self.assertEqual(self.data["states"], ["seen", "partial", "unseen"])
        self.assertEqual(self.data["blocking"], ["two.py", "three.py"])
        self.assertEqual(self.data["fresh"], [1])
        self.assertEqual(self.data["all"], ["a", "b", "c", "d"])
        self.assertEqual(self.data["open"], [])

    def test_what_the_hub_kept_shows_as_opened_before_and_never_as_seen(self):
        self.assertEqual(self.data["shown"], [["seen", "seen", "seen"], ["partial", "before", "before"], ["unseen", "unseen", "before"]])

    def test_a_joined_pull_request_file_without_hunk_hashes_neither_blocks_nor_asks(self):
        self.assertEqual(self.data["joined"], {"blocking": ["two.py", "three.py"], "all": ["a", "b", "c", "d"], "open": []})

    def test_a_pull_request_file_keyed_like_an_own_file_neither_marks_it_seen_nor_is_marked_by_it(self):
        self.assertEqual(self.data["twin"], {"prSeen": ["a/b#1/x.sh"], "ownSeen": ["pr a/b#1/x.sh"], "all": ["own", "pr"]})

    def test_negative_control_one_map_for_both_kinds_lets_the_pull_request_file_mark_the_own_file_seen(self):
        found = marks(self.source.replace("(file.pr ? card.pr_hunks : card.hunks) || {}", "{...card.hunks, ...card.pr_hunks}", 1))
        self.assertEqual(found["twin"]["prSeen"], [])


GATE_PROBE = r"""
const vm = require("vm");
const sandbox = {
  MatchSeen: require(process.argv[2]), matchView: {seenHunks: new Set(["a"])}, PICK_AT_LEAST_ONE: "pick", Shortcuts: {hint: (id, words) => words}, revealed: (words) => words, prUnshown: (file) => Boolean(file.pr) && !file.patch,
  acceptHint: () => "Accept", filesSeen: () => null, needsPick: () => false, acceptsRunning: () => false, onSummary: () => false, matchSeenView: (card) => card, prWaiting: (card) => card.waiting || [], prMute: () => false, countAccept: () => null,
  acceptGate: (card) => ({disabled: card.comments > 0, label: card.comments ? `Accept (${card.comments} blockers)` : "Accept"}),
};
vm.runInNewContext(process.argv[1], sandbox);
const button = () => ({dataset: {}, attrs: {}, setAttribute(name, value) { this.attrs[name] = value; }, toggleAttribute(name, force) { if (force) { this.attrs[name] = ""; } else { delete this.attrs[name]; } return Boolean(force); }});
const card = (hunks, comments) => ({id: "review:1", files: [{path: "a.py"}, {path: "b.py"}], hunks, comments, blocked: "", stale: false});
const gate = (one) => {
  const found = button();
  sandbox.syncAccept(found, one);
  return {disabled: found.disabled, seen: found.dataset.seen || ""};
};
const waiting = [{path: "a/b#1", waiting: "its diff is not here yet"}];
const advised = (one) => {
  const found = button();
  sandbox.syncAccept(found, one);
  return [found.disabled, found.dataset.tip.includes(waiting[0].waiting), found.dataset.tip.includes("(E)")];
};
console.log(JSON.stringify({
  advised: [{"a.py": ["a"], "b.py": ["a"]}, {"a.py": ["b"], "b.py": ["a"]}].map((hunks) => advised({...card(hunks, 0), waiting})),
  unseen: gate(card({"a.py": ["a"], "b.py": ["b"]}, 0)), partial: gate(card({"a.py": ["a"], "b.py": ["a", "b"]}, 0)),
  seen: gate(card({"a.py": ["a"], "b.py": ["a"]}, 0)), comment: gate(card({"a.py": ["a"], "b.py": ["a"]}, 1)), plain: gate({...card(undefined, 0), hunks: undefined}),
}));
"""


def gated(source: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        Accept's disabled state and seen mark for unseen, partly new, seen and commented cards; under advised, for a card
        that waits for a pull request diff, its own files first all seen, then not, whether Accept is disabled, says why
        and advises to open a file.
    """
    parts = [re.search(r"^  function syncAccept\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0), *(re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1) for name in ("unseenOf", "unseenWords"))]
    done = subprocess.run(["node", "-e", GATE_PROBE, "\n".join(parts), str(MATCHSEEN)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestAcceptGate(unittest.TestCase):
    def test_accept_stays_closed_while_a_file_is_unseen_or_partly_new_or_a_line_comment_blocks(self):
        out = gated((HUB / "templates" / "page-match.js").read_text(encoding="utf-8"))
        self.assertEqual(out["unseen"], {"disabled": True, "seen": "partial"})
        self.assertEqual(out["partial"], {"disabled": True, "seen": "partial"})
        self.assertEqual(out["seen"], {"disabled": False, "seen": ""})
        self.assertEqual(out["comment"], {"disabled": True, "seen": ""})
        self.assertEqual(out["plain"], {"disabled": False, "seen": ""})

    def test_a_card_that_only_waits_for_a_diff_says_so_and_sends_nobody_to_a_file_that_is_not_there(self):
        out = gated((HUB / "templates" / "page-match.js").read_text(encoding="utf-8"))
        self.assertEqual(out["advised"], [[True, True, False], [True, True, True]])

    def test_negative_control_a_gate_blind_to_unseen_files_opens_accept(self):
        source = (HUB / "templates" / "page-match.js").read_text(encoding="utf-8").replace("button.disabled = held || unseen.length > 0;", "button.disabled = held;", 1)
        self.assertFalse(gated(source)["unseen"]["disabled"])


class TestOpenedThroughTheHub(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        self.tab = self.login()

    def card(self, text: str, branch: str = "feature/seen") -> dict:
        result = self.tool("review_request", {**self.arguments("feat: seen", "", self.page("seen.html", PAGE)), **self.branched(branch), "agent": "Skills", "diff": diff(("app.py", text))})
        self.assertFalse(result["isError"], result)
        status, _, body = self.browse("GET", "/api/match", self.tab, {})
        self.assertEqual(status, 200, body)
        return next(card for card in json.loads(body)["cards"] if card["id"] == f"review:{result['structuredContent']['id']}")

    def opened(self, record: list[str], ask: list[str]) -> tuple[int, dict]:
        status, _, body = self.browse("POST", OPENED, self.tab, self.guarded(), json.dumps({"record": record, "ask": ask}).encode())
        return status, json.loads(body) if status == 200 else {}

    def test_an_opened_file_marks_its_hunks_for_a_card_with_the_same_diff(self):
        text = patch("-old\n+new", SECRET_LINE)
        hashes = self.card(text)["hunks"]["app.py"]
        self.assertEqual(hashes, hunk_hashes("app.py", text))
        self.assertEqual(self.opened([], hashes), (200, {"seen": [], "kept": True}))
        self.assertEqual(self.opened(hashes, []), (200, {"seen": [], "kept": True}))
        self.assertEqual(self.opened([], hashes), (200, {"seen": hashes, "kept": True}))

    def test_a_second_card_with_the_same_file_diff_comes_up_seen_and_its_diff_carries_the_hashes(self):
        text = patch("-old\n+new", SECRET_LINE)
        first = self.card(text)
        hashes = first["hunks"]["app.py"]
        self.assertEqual(self.opened(hashes, []), (200, {"seen": [], "kept": True}))
        again = self.card(text, "feature/again")
        self.assertNotEqual(again["id"], first["id"])
        self.assertEqual(self.opened([], again["hunks"]["app.py"]), (200, {"seen": hashes, "kept": True}))
        status, _, body = self.browse("GET", f"/api/diffs/review/{again['id'].removeprefix('review:')}", self.tab, {})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["hunks"], {"app.py": hashes})

    def test_negative_control_a_post_without_the_page_guard_is_refused(self):
        status, _, _ = self.browse("POST", OPENED, self.tab, {"Content-Type": "application/json"}, json.dumps({"record": [], "ask": []}).encode())
        self.assertNotEqual(status, 200)


class TestOpenedWithoutSignOn(HubCase):
    def opened(self, record: list[str], ask: list[str]) -> tuple[int, dict]:
        status, _, body = self.call("POST", OPENED, json.dumps({"record": record, "ask": ask}).encode(), {**self.guard(self.host), "Content-Type": "application/json"})
        return status, json.loads(body) if status == 200 else {}

    def test_a_record_is_refused_and_nothing_lands_on_disk(self):
        hashes = hunk_hashes("app.py", patch("-old\n+new", SECRET_LINE))
        self.assertEqual(self.opened(hashes, hashes), (403, {}))
        self.assertFalse(self.httpd.hub.opened_hunks.file.exists())

    def test_a_read_answers_empty_even_over_marks_stored_before(self):
        hashes = hunk_hashes("app.py", patch("-old\n+new", SECRET_LINE))
        self.httpd.hub.opened_hunks.opened(OPERATOR, hashes, [])
        self.assertEqual(self.opened([], hashes), (200, {"seen": [], "kept": False}))

    def test_negative_control_a_hub_taken_for_signed_on_stores_a_local_record(self):
        hashes = hunk_hashes("app.py", patch("-old\n+new", SECRET_LINE))
        hub = self.httpd.hub
        with mock.patch.object(type(hub), "sso_enforced", lambda own: True):
            self.assertEqual(hub.match_opened(json.dumps({"record": hashes, "ask": hashes}).encode(), OPERATOR), {"seen": hashes, "kept": True})
        self.assertTrue(hub.opened_hunks.file.exists())


if __name__ == "__main__":
    unittest.main()
