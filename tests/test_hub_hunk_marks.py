from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, PAGE, iso
from kvb_orchestrator import handler, ledger, records, seen
from kvb_orchestrator.clientload import limits
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.handler import MARKS_ROUTE as ROUTE
from kvb_orchestrator.seen import OPERATOR, SEEN, HunkMarks, SeenHunks, hunk_hashes
from test_hub_sso import SUBJECT, SsoCase


def patch(*bodies: str) -> str:
    return "\n".join(f"@@ -{index} +{index} @@\n{body}" for index, body in enumerate(bodies, 1))


OLD = hunk_hashes("app.py", patch("-a\n+b", "-c\n+d"))
NEW = hunk_hashes("app.py", patch("-a\n+b", "-c\n+e"))
OTHER = hunk_hashes("lib.py", patch("-x\n+y"))


def digests(start: int, count: int) -> list[str]:
    return [hashlib.sha256(str(number).encode()).hexdigest() for number in range(start, start + count)]


class StoreCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "seen-hunks.json"
        self.store = SeenHunks(self.file).marks

    def kept(self) -> dict:
        return json.loads(self.file.with_name(seen.MARKS_FILE).read_text(encoding="utf-8"))


class TestHunkMarks(StoreCase):
    def test_went_over_marks_and_verdicts_come_back_per_card_and_hunk_hash(self):
        self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
        self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
        self.store.mark(OPERATOR, "review:1", OTHER, "flag", [])
        self.assertEqual(self.store.mark(OPERATOR, "review:1", [], SEEN, [*OLD, *OTHER]), {"seen": OLD, "verdicts": {**dict.fromkeys(OLD, "fine"), **dict.fromkeys(OTHER, "flag")}})
        self.assertEqual(self.store.mark(OPERATOR, "review:2", [], SEEN, [*OLD, *OTHER]), {"seen": [], "verdicts": {}})

    def test_another_operator_holds_none_of_the_marks(self):
        self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
        self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
        self.assertEqual(self.store.mark("someone-else", "review:1", [], SEEN, OLD), {"seen": [], "verdicts": {}})

    def test_a_changed_hunk_gets_no_mark_while_the_unchanged_one_keeps_its_own(self):
        self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
        self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
        self.assertEqual((OLD[0] == NEW[0], OLD[1] == NEW[1]), (True, False))
        self.assertEqual(self.store.mark(OPERATOR, "review:1", [], SEEN, NEW), {"seen": NEW[:1], "verdicts": {NEW[0]: "fine"}})

    def test_a_verdict_marks_nothing_went_over_and_taking_it_back_keeps_the_went_over_mark(self):
        self.store.mark(OPERATOR, "review:1", OTHER, "fine", [])
        self.assertEqual(self.store.mark(OPERATOR, "review:1", [], SEEN, OTHER), {"seen": [], "verdicts": dict.fromkeys(OTHER, "fine")})
        self.store.mark(OPERATOR, "review:1", OTHER, SEEN, [])
        self.assertEqual(self.store.mark(OPERATOR, "review:1", OTHER, "", OTHER), {"seen": OTHER, "verdicts": {}})

    def test_a_new_store_on_the_same_file_brings_every_mark_back(self):
        self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
        self.store.mark(OPERATOR, "review:1", OLD[:1], "flag", [])
        self.assertEqual(SeenHunks(self.file).marks.mark(OPERATOR, "review:1", [], SEEN, OLD), {"seen": OLD, "verdicts": {OLD[0]: "flag"}})

    def test_only_a_change_writes(self):
        with mock.patch.object(seen, "write_atomic", wraps=seen.write_atomic) as written:
            self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
            self.store.mark(OPERATOR, "review:1", OLD, SEEN, OLD)
            self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
            self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
            self.store.mark(OPERATOR, "review:1", OTHER, "", [])
        self.assertEqual(written.call_count, 2)

    def test_the_store_keeps_the_cards_marked_last(self):
        with mock.patch.object(seen, "MARKS_CARDS", 2):
            for card in ("review:1", "review:2", "review:3"):
                self.store.mark(OPERATOR, card, OTHER, SEEN, [])
        self.assertEqual(sorted(self.kept()), [seen.marks_key(OPERATOR, "review:2"), seen.marks_key(OPERATOR, "review:3")])

    def test_the_store_drops_the_oldest_cards_past_marks_kept_hashes(self):
        with mock.patch.object(seen, "MARKS_KEPT", 3):
            self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
            self.store.mark(OPERATOR, "review:2", OTHER, "fine", [])
            self.assertEqual(sorted(self.kept()), [seen.marks_key(OPERATOR, "review:1"), seen.marks_key(OPERATOR, "review:2")])
            self.store.mark(OPERATOR, "review:3", OLD, "flag", [])
        self.assertEqual(sorted(self.kept()), [seen.marks_key(OPERATOR, "review:2"), seen.marks_key(OPERATOR, "review:3")])

    def test_a_card_past_marks_hashes_is_refused_and_writes_nothing(self):
        with mock.patch.object(seen, "MARKS_HASHES", 2):
            self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
            with self.assertRaises(ToolError):
                self.store.mark(OPERATOR, "review:1", OTHER, SEEN, [])
        self.assertEqual(self.kept()[seen.marks_key(OPERATOR, "review:1")]["seen"], sorted(OLD))

    def test_a_full_store_stays_far_under_the_json_limit_and_loads_back(self):
        for card in range(seen.MARKS_KEPT // seen.MARKS_HASHES + 1):
            for start in range(0, seen.MARKS_HASHES, seen.OPENED_ASK):
                self.store.mark(OPERATOR, f"review:{card}", digests(card * seen.MARKS_HASHES + start, seen.OPENED_ASK), "flag", [])
        self.assertLessEqual(sum(len(entry["seen"]) + len(entry["verdicts"]) for entry in self.kept().values()), seen.MARKS_KEPT)
        self.assertLess(self.file.with_name(seen.MARKS_FILE).stat().st_size, records.JSON_LIMIT // 4)
        last = seen.MARKS_KEPT // seen.MARKS_HASHES
        self.assertEqual(len(SeenHunks(self.file).marks.mark(OPERATOR, f"review:{last}", [], SEEN, digests(last * seen.MARKS_HASHES, seen.OPENED_ASK))["verdicts"]), seen.OPENED_ASK)

    def test_negative_control_without_marks_kept_every_card_stays_and_the_store_outgrows_the_cap(self):
        cards = seen.MARKS_KEPT // seen.MARKS_HASHES + 1
        with mock.patch.object(seen, "MARKS_KEPT", 10**9):
            for card in range(cards):
                self.store.mark(OPERATOR, f"review:{card}", digests(card * seen.OPENED_ASK, seen.OPENED_ASK), "flag", [])
                self.store.mark(OPERATOR, f"review:{card}", digests(10**7 + card * seen.OPENED_ASK, seen.OPENED_ASK), "flag", [])
        self.assertGreater(sum(len(entry["verdicts"]) for entry in self.kept().values()), seen.MARKS_KEPT)

    def test_a_card_without_marks_takes_those_of_its_newest_marked_version_once(self):
        self.store.mark(OPERATOR, "review:1", OLD, "flag", [])
        self.store.mark(OPERATOR, "review:2", OLD, "fine", [])
        self.store.mark(OPERATOR, "review:2", OLD, SEEN, [])
        self.store.inherit(OPERATOR, "review:4", lambda: {card: set(OLD) for card in ("review:3", "review:2", "review:1")})
        self.assertEqual(self.store.mark(OPERATOR, "review:4", [], SEEN, NEW), {"seen": NEW[:1], "verdicts": {NEW[0]: "fine"}})
        self.store.mark(OPERATOR, "review:4", OLD, "", [])
        self.store.inherit(OPERATOR, "review:4", lambda: self.fail("a card with marks asks for no earlier version"))
        self.assertEqual(SeenHunks(self.file).marks.mark(OPERATOR, "review:4", [], SEEN, OLD), {"seen": OLD, "verdicts": {}})
        self.assertEqual(self.store.mark(OPERATOR, "review:2", [], SEEN, OLD)["verdicts"], dict.fromkeys(OLD, "fine"))

    def test_another_operator_inherits_nothing_and_a_card_without_a_marked_version_writes_nothing(self):
        self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
        with mock.patch.object(seen, "write_atomic", wraps=seen.write_atomic) as written:
            self.store.inherit("someone-else", "review:2", lambda: {"review:1": set(OLD)})
            self.store.inherit(OPERATOR, "review:2", dict)
            self.store.inherit(OPERATOR, "review:2", lambda: {"review:1": set(OTHER)})
        self.assertEqual((written.call_count, sorted(self.kept())), (0, [seen.marks_key(OPERATOR, "review:1")]))

    def test_a_card_inherits_only_the_hashes_of_its_own_hunks(self):
        self.store.mark(OPERATOR, "review:1", OLD, SEEN, [])
        self.store.mark(OPERATOR, "review:1", OLD, "fine", [])
        self.store.inherit(OPERATOR, "review:2", lambda: {"review:1": set(NEW)})
        self.assertEqual({name: value for name, value in self.kept()[seen.marks_key(OPERATOR, "review:2")].items() if name != "at"}, {"seen": NEW[:1], "verdicts": {NEW[0]: "fine"}})

    def test_a_file_that_can_change_under_the_same_hash_is_not_whole(self):
        binary = f"binary changed, 12 bytes, sha256 {'a' * 64}"
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": text, "note": note} for path, text, note in (
            ("a.py", patch("-a\n+b"), ""), ("b.png", "", binary), ("c.py", patch("-a\n+b"), limits.MASKED), ("d.bin", "", limits.EXTERNAL), ("e.txt", "", limits.WITHHELD), ("f.txt", "", limits.OVER_DIFF), ("g.py", "", ""))]
        diff.append({"path": "h.py", "from": "old.py", "status": "R", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": ""})
        hunks = seen.hunks_of(diff)
        self.assertEqual(seen.whole_hunks(diff), {*hunks["a.py"], *hunks["b.png"]})

    def test_a_malformed_card_verdict_or_hash_is_refused(self):
        for card, record, verdict in (("", OTHER, SEEN), ("review 1", OTHER, SEEN), ("review:1", OTHER, "approved"), ("review:1", ["abc"], SEEN), ("review:1", "x" * 64, SEEN)):
            with self.subTest(card=card, verdict=verdict), self.assertRaises(ToolError):
                self.store.mark(OPERATOR, card, record, verdict, [])

    def test_a_malformed_store_file_loads_empty(self):
        keys = [seen.marks_key(OPERATOR, card) for card in ("review:1", "review:2", "review:3")]
        self.file.with_name(seen.MARKS_FILE).write_text(json.dumps({keys[0]: {"at": "x", "seen": OLD}, keys[1]: [1], keys[2]: {"at": 1, "seen": "no", "verdicts": {OLD[0]: "maybe"}}}), encoding="utf-8")
        loaded = HunkMarks(self.file.with_name(seen.MARKS_FILE))
        self.assertEqual([loaded.mark(OPERATOR, card, [], SEEN, OLD) for card in ("review:1", "review:2", "review:3")], [{"seen": [], "verdicts": {}}] * 3)


VERDICTS_PROBE = r"""
const MatchSeen = require(process.argv[1]);
const card = {files: [{path: "a.py"}, {path: "b.py"}, {path: "c.py"}, {path: "d.py"}, {path: "e.py", pr: "o/r#1"}], hunks: {"a.py": ["a1", "a2"], "b.py": ["b1", "b2"], "c.py": ["c1", "c3"], "d.py": ["d1"]}, pr_hunks: {"e.py": ["e1"]}};
console.log(JSON.stringify(MatchSeen.fileVerdicts(card, {a1: "fine", a2: "fine", b1: "fine", b2: "flag", c1: "flag", c2: "flag", e1: "flag"})));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestVerdictsBack(unittest.TestCase):
    def test_a_file_takes_the_hubs_verdict_only_while_every_hunk_holds_the_same_one(self):
        done = subprocess.run(["node", "-e", VERDICTS_PROBE, str(HUB / "templates" / "matchseen.js")], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), [["a.py", "fine"], ["e.py", "flag"]])


def review(case: HubCase, browse) -> dict:
    return sent(case, browse, "feature/marks", 0)


def sent(case: HubCase, browse, branch: str, age: float) -> dict:
    return listed(case, browse, requested(case, branch, "", ""), age)


def listed(case: HubCase, browse, arguments: dict, age: float) -> dict:
    """Args:
        case: the hub test that sends the card.
        browse: its GET for a method and a path.
        arguments: the requested() of the card.
        age: how many seconds ago it was sent.

    Returns:
        The commit card as /api/match lists it.
    """
    with mock.patch.object(ledger, "stamp", return_value=iso(time.time() - age)):
        result = case.tool("review_request", arguments)
    case.assertFalse(result["isError"], result)
    status, _, body = browse("GET", "/api/match")
    case.assertEqual(status, 200, body)
    return next(card for card in json.loads(body)["cards"] if card["id"] == f"review:{result['structuredContent']['id']}")


def requested(case: HubCase, branch: str, tree: str, note: str) -> dict:
    """Args:
        case: the hub test that sends the card.
        branch: the branch the card commits on.
        tree: its staged tree, "" for the one every card of the case has.
        note: the note of its second file, "" for a card of one file.

    Returns:
        The review_request arguments of the card.
    """
    files = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 2, "deletions": 2, "patch": patch("-a\n+b", "-c\n+d"), "note": ""}]
    files += [{"path": "big.bin", "status": "M", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": note}] if note else []
    return {**case.arguments("feat: marks", "", case.page("marks.html", PAGE)), **case.branched(branch), "agent": "Skills", "diff": files, **({"tree": tree} if tree else {})}


class TestMarksThroughTheHub(HubCase):
    def marks(self, payload: dict, headers: dict[str, str]) -> tuple[int, object]:
        status, _, body = self.call("POST", ROUTE, json.dumps(payload).encode(), {**headers, "Content-Type": "application/json"})
        return status, json.loads(body) if status == 200 else body

    def test_marks_round_trip_without_sign_on_keyed_by_card_and_hunk_hash(self):
        card = review(self, lambda method, path: self.get(path))
        hashes = card["hunks"]["app.py"]
        self.assertEqual(self.marks({"card": card["id"], "record": hashes, "verdict": SEEN, "ask": []}, self.guard(self.host)), (200, {"seen": [], "verdicts": {}}))
        self.assertEqual(self.marks({"card": card["id"], "record": hashes, "verdict": "flag", "ask": hashes}, self.guard(self.host)), (200, {"seen": hashes, "verdicts": dict.fromkeys(hashes, "flag")}))
        self.assertEqual(self.marks({"card": "review:other", "record": [], "verdict": SEEN, "ask": hashes}, self.guard(self.host)), (200, {"seen": [], "verdicts": {}}))

    def test_a_card_sent_again_for_its_branch_brings_the_marks_back_and_another_branch_does_not(self):
        cards = [sent(self, lambda method, path: self.get(path), branch, age) for branch, age in (("feature/marks", 30), ("feature/marks", 20), ("feature/else", 10))]
        hashes = cards[0]["hunks"]["app.py"]
        self.marks({"card": cards[0]["id"], "record": hashes, "verdict": "fine", "ask": []}, self.guard(self.host))
        asked = [self.marks({"card": card["id"], "record": [], "verdict": SEEN, "ask": hashes}, self.guard(self.host))[1]["verdicts"] for card in cards]
        self.assertEqual(asked, [dict.fromkeys(hashes, "fine"), dict.fromkeys(hashes, "fine"), {}])

    def test_a_file_nobody_could_read_keeps_its_mark_only_while_the_content_is_the_very_same(self):
        def version(tree: str, age: float) -> dict:
            return listed(self, lambda method, path: self.get(path), requested(self, "feature/marks", tree, limits.EXTERNAL), age)

        first = version("a" * 40, 30)
        hashes = [value for path in ("app.py", "big.bin") for value in first["hunks"][path]]
        self.marks({"card": first["id"], "record": hashes, "verdict": "fine", "ask": []}, self.guard(self.host))
        asked = [self.marks({"card": version(tree, age)["id"], "record": [], "verdict": SEEN, "ask": hashes}, self.guard(self.host))[1]["verdicts"] for tree, age in (("a" * 40, 20), ("b" * 40, 10))]
        self.assertEqual(asked, [dict.fromkeys(hashes, "fine"), dict.fromkeys(first["hunks"]["app.py"], "fine")])

    def test_negative_control_a_post_without_the_host_guard_or_from_a_foreign_origin_is_refused_and_stores_nothing(self):
        payload = {"card": "review:1", "record": OTHER, "verdict": SEEN, "ask": []}
        for headers in ({"Host": self.host}, {**self.guard(self.host), "Origin": "http://evil.example"}):
            with self.subTest(headers=sorted(headers)):
                self.assertEqual(self.marks(payload, headers)[0], 403)
        self.assertFalse(self.httpd.hub.seen_hunks.marks.file.exists())

    def test_a_malformed_body_is_refused(self):
        self.assertEqual(self.marks({"card": "review:1", "record": OTHER, "verdict": "approved", "ask": []}, self.guard(self.host))[0], 400)


class TestMarksUnderSignOn(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        self.tab = self.login()

    def unsigned(self) -> int:
        payload = {"card": "review:1", "record": OTHER, "verdict": SEEN, "ask": OTHER}
        return self.call("POST", ROUTE, json.dumps(payload).encode(), {"Host": self.localhost, **self.guarded()})[0]

    def test_the_signed_in_operator_keeps_marks(self):
        card = review(self, lambda method, path: self.browse(method, path, self.tab, {}))
        hashes = card["hunks"]["app.py"]
        status, _, body = self.browse("POST", ROUTE, self.tab, self.guarded(), json.dumps({"card": card["id"], "record": hashes, "verdict": SEEN, "ask": hashes}).encode())
        self.assertEqual((status, json.loads(body)), (200, {"seen": hashes, "verdicts": {}}))

    def test_a_post_without_a_session_is_refused_and_stores_nothing(self):
        self.assertEqual(self.unsigned(), 401)
        self.assertFalse(self.hub.seen_hunks.marks.file.exists())

    def test_negative_control_a_local_route_bound_to_no_operator_stores_an_unsigned_mark(self):
        with mock.patch.object(handler, "CLIENT_POSTS", (*handler.CLIENT_POSTS, ROUTE)), mock.patch.object(handler.Handler, "operator", lambda own: OPERATOR):
            self.assertEqual(self.unsigned(), 200)
        self.assertTrue(self.hub.seen_hunks.marks.file.exists())


if __name__ == "__main__":
    unittest.main()
