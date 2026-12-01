"""Exercise requirement 148: person records suggested from GitHub and OpenProject, confirmed with a passkey, served as agents with avatars."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, key
from kvb_orchestrator import humans

HUMAN_AGENTS = HUB / "templates" / "humanagents.js"
REPO = "infinito-nexus/core"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
ALICE = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "7", "matrix": "@alice:matrix.example"}


def pr(number: int, author: str) -> dict:
    return {"kind": "pr", "repo": REPO, "number": number, "url": f"https://github.com/{REPO}/pull/{number}", "title": f"PR {number}", "author": author, "labels": [],
            "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "pushed": "2026-11-28T10:00:00Z", "draft": False, "review_decision": "REVIEW_REQUIRED", "checks": "SUCCESS",
            "base": "main", "head": f"feature/{number}", "sha": "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d", "files": 1, "infinito": True, "sources": ["waits"], "waits": ["review_requested"], "paths": []}


def issue(number: int, author: str) -> dict:
    return {"kind": "issue", "repo": REPO, "number": number, "url": f"https://github.com/{REPO}/issues/{number}", "title": f"Issue {number}", "author": author, "labels": [],
            "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "infinito": True, "sources": ["waits"], "waits": ["assigned"], "assignees": [], "prs": []}


SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": ["infinito-nexus"], "error": "", "skipped": "", "rate": {},
          "prs": [pr(1, "alice"), pr(2, "alice"), pr(3, "dependabot"), pr(4, "operator-login")], "issues": [issue(5, "bob"), issue(6, "renovate")]}
OPENPROJECT = {"users": [{"id": 7, "name": "Alice Example", "login": "alice"}, {"id": 9, "name": "Carol", "login": "carol.op"}, {"id": "x", "name": "Broken"}, {"id": 10, "name": "\u0007bell"}]}


def probe(script: str) -> object:
    done = subprocess.run(["node", "-e", f"const A = require(process.argv[1]); console.log(JSON.stringify(({script})(A)));", str(HUMAN_AGENTS)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestSuggestions(unittest.TestCase):
    def test_github_authors_skip_bots_and_the_operator_and_count_items(self):
        view = {"viewer": "operator-login", "prs": SAMPLE["prs"], "issues": SAMPLE["issues"]}
        self.assertEqual(humans.github_authors(view), {"alice": 2, "bob": 1})

    def test_openproject_users_keep_only_well_formed_rows(self):
        self.assertEqual(humans.openproject_users(OPENPROJECT), [{"id": "7", "name": "Alice Example", "login": "alice"}, {"id": "9", "name": "Carol", "login": ""}])
        self.assertEqual(humans.openproject_users(None), [])

    def test_a_matching_login_merges_github_and_openproject_and_taken_ids_drop_out(self):
        found = humans.suggestions({"alice": 2, "bob": 1}, humans.openproject_users(OPENPROJECT), [])
        self.assertEqual([(row["name"], row["github"], row["openproject"], row["sources"]) for row in found], [
            ("Alice Example", "alice", "7", ["github", "openproject"]), ("bob", "bob", "", ["github"]), ("Carol", "", "9", ["openproject"])])
        taken = [{"github": "Alice", "openproject": "9", "matrix": ""}]
        self.assertEqual([row["name"] for row in humans.suggestions({"alice": 2, "bob": 1}, humans.openproject_users(OPENPROJECT), taken)], ["bob"])


class TestRecord(unittest.TestCase):
    def item(self, **changes: str) -> dict:
        fields = {**ALICE, **changes}
        return humans.person_item(fields["action"], fields["id"], fields["name"], fields["github"], fields["openproject"], fields["matrix"])

    def test_each_id_is_optional_but_one_is_needed(self):
        for changes in ({}, {"openproject": "", "matrix": ""}, {"github": "", "matrix": ""}, {"github": "", "openproject": ""}):
            with self.subTest(changes=changes):
                self.assertIsNone(humans.person_problem(self.item(**changes)))
        self.assertIn("at least one", humans.person_problem(self.item(github="", openproject="", matrix="")))

    def test_malformed_records_are_refused(self):
        cases = {
            "bad login": {"github": "a/b"}, "bad op id": {"openproject": "07"}, "bad matrix": {"matrix": "alice@matrix"}, "empty name": {"name": " "},
            "control name": {"name": "A\u0007"}, "bidi name": {"name": "Al\u202eice"}, "add with id": {"id": "0123456789abcdef"}, "remove without id": {"action": "remove"},
            "unknown action": {"action": "merge"},
        }
        for name, changes in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(humans.person_problem(self.item(**changes)))
        self.assertIsNotNone(humans.person_problem({**self.item(), "token": "x"}))


@unittest.skipUnless(__import__("shutil").which("node"), "no node")
class TestToggle(unittest.TestCase):
    GRAPH = "{nodes: [{id: 'Operator', kind: 'operator'}, {id: 's1', kind: 'session'}], layout: {order: ['s1'], orbit: {s1: {angle: 0, radius: 150}}}}"
    PEOPLE = "[{id: 'person:0123456789abcdef', kind: 'person', human: true, label: 'Alice', names: ['Alice', 'alice'], person: {github: 'alice', matrix: '@alice:m.example'}}]"

    def shown(self, mode: str) -> list[str]:
        return probe(f"(A) => A.merged({self.GRAPH}, {self.PEOPLE}, '{mode}', 'Operator', 300).nodes.map((node) => node.id)")

    def test_all_human_and_artificial(self):
        self.assertEqual(self.shown("all"), ["Operator", "s1", "person:0123456789abcdef"])
        self.assertEqual(self.shown("human"), ["Operator", "person:0123456789abcdef"])
        self.assertEqual(self.shown("artificial"), ["Operator", "s1"])

    def test_a_remerge_keeps_one_copy_and_places_people_on_the_ring(self):
        found = probe(f"(A) => {{ const once = A.merged({self.GRAPH}, {self.PEOPLE}, 'human', 'Operator', 300); const twice = A.merged(once, {self.PEOPLE}, 'all', 'Operator', 300); return [twice.everyone.length, twice.layout.order, twice.layout.orbit['person:0123456789abcdef'].radius]; }}")
        self.assertEqual(found, [3, ["s1", "person:0123456789abcdef"], 300])

    def test_account_lookup_and_matrix_recipients(self):
        self.assertEqual(probe(f"(A) => [A.byAccount({self.PEOPLE}, 'ALICE').label, A.byAccount({self.PEOPLE}, 'nobody'), A.recipients({self.PEOPLE})]"),
                         ["Alice", None, [["person:0123456789abcdef", "Alice (Matrix)"]]])

    def test_negative_control_an_unknown_mode_shows_everyone(self):
        self.assertEqual(self.shown("robots"), ["Operator", "s1", "person:0123456789abcdef"])
        self.assertFalse(probe("(A) => A.known('robots')"))


class TestPeopleHub(HubCase):
    def setUp(self):
        super().setUp()
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        (self.kept / "openproject").mkdir()
        (self.kept / "openproject" / "openproject.json").write_text(json.dumps(OPENPROJECT), encoding="utf-8")

    def people_page(self) -> dict:
        status, _, body = self.get("/api/humans")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def confirm(self, fields: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/humans/sign", fields, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/humans", {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def served_state(self) -> dict:
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_a_github_author_is_suggested_confirmed_and_served_with_its_avatar(self):
        self.assertIn("alice", [row["github"] for row in self.people_page()["suggestions"]])
        status, body = self.confirm(ALICE, self.pin())
        self.assertEqual(status, 200, body)
        record_id = json.loads(body)["id"]
        self.assertNotIn("alice", [row["github"] for row in self.people_page()["suggestions"]])
        [node] = self.served_state()["humans"]["people"]
        self.assertEqual((node["id"], node["kind"], node["human"], node["label"]), (f"person:{record_id}", "person", True, "Alice"))
        self.assertEqual(node["person"], {"id": record_id, "github": "alice", "openproject": "7", "matrix": "@alice:matrix.example", "avatar": False})
        self.assertEqual(set(node) - {"human", "person", "matrix"}, {"id", "kind", "parent", "label", "names", "timeline", "tasks", "claims"})
        (self.kept / "people").mkdir()
        (self.kept / "people" / "github-alice").write_bytes(PNG)
        self.assertTrue(self.served_state()["humans"]["people"][0]["person"]["avatar"])
        status, headers, body = self.get(f"/api/humans/{record_id}/avatar")
        self.assertEqual((status, headers["content-type"], body), (200, "image/png", PNG))

    def test_a_non_picture_or_a_link_is_never_served_as_avatar(self):
        _, body = self.confirm(ALICE, self.pin())
        record_id = json.loads(body)["id"]
        (self.kept / "people").mkdir()
        (self.kept / "people" / "github-alice").write_bytes(b"<svg onload=alert(1)>")
        self.assertEqual(self.get(f"/api/humans/{record_id}/avatar")[0], 404)
        (self.kept / "people" / "github-alice").unlink()
        (self.kept / "elsewhere.png").write_bytes(PNG)
        (self.kept / "people" / "github-alice").symlink_to(self.kept / "elsewhere.png")
        self.assertEqual(self.get(f"/api/humans/{record_id}/avatar")[0], 404)

    def test_negative_control_without_the_confirm_step_nothing_is_stored(self):
        status, _, body = self.post_json("/api/humans", {**ALICE, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"not signed", body)
        self.pin()
        stranger = key(-8, "stranger")
        status, body = self.confirm(ALICE, stranger)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.served_state()["humans"]["people"], [])
        with mock.patch.object(type(self.httpd.hub), "operator_proven", lambda _hub, proof, _item: proof):
            status, _, body = self.post_json("/api/humans", {**ALICE, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 200, body)

    def test_a_second_record_of_the_same_login_is_refused_and_remove_is_signed(self):
        signer = self.pin()
        status, body = self.confirm(ALICE, signer)
        record_id = json.loads(body)["id"]
        status, _, body = self.post_json("/api/humans/sign", {**ALICE, "name": "Alice 2", "openproject": "", "matrix": ""}, self.guard(self.host))
        self.assertEqual(status, 409, body)
        removal = {**ALICE, "action": "remove", "id": record_id}
        status, body = self.confirm(removal, signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.served_state()["humans"]["people"], [])

    def test_the_wanted_logins_reach_a_host_client_only(self):
        self.confirm(ALICE, self.pin())
        status, _, body = self.call("GET", "/api/humans/wanted", None, self.client())
        self.assertEqual((status, json.loads(body)), (200, {"github": ["alice"]}))
        status, _, _ = self.call("GET", "/api/humans/wanted", None, self.guard(self.host))
        self.assertEqual(status, 403)


class TestAvatarsClient(unittest.TestCase):
    def test_only_checked_logins_and_pictures_are_written(self):
        import tempfile

        import avatars

        calls = []

        def get(url: str) -> bytes:
            calls.append(url)
            if "broken" in url:
                raise ValueError("no picture")
            return PNG

        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch) / "people"
            wanted = avatars.logins({"github": ["alice", "../etc", "a/b", "broken", 5]})
            self.assertEqual(wanted, ["alice", "broken"])
            self.assertEqual(avatars.refresh(out, wanted, 0, get), ["alice"])
            self.assertEqual((out / "github-alice").read_bytes(), PNG)
            self.assertEqual(calls, ["https://avatars.githubusercontent.com/alice?size=96", "https://avatars.githubusercontent.com/broken?size=96"])
            self.assertEqual(avatars.refresh(out, ["alice"], (out / "github-alice").stat().st_mtime + 1, get), [])
        self.assertFalse(avatars.picture(b"<svg/>"))
        self.assertFalse(avatars.picture(PNG + b"\x00" * avatars.LIMIT))


if __name__ == "__main__":
    unittest.main()
