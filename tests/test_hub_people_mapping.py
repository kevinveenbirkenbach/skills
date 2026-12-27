from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, key
from kvb_orchestrator import audit, humans, people, sqlitedb

HUMAN_AGENTS = HUB / "templates" / "humanagents.js"
ALICE = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "", "matrix": ""}
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": [], "error": "", "skipped": "", "rate": {},
          "prs": [{"kind": "pr", "author": "bob"}, {"kind": "pr", "author": "alice"}], "issues": []}


def probe(script: str) -> object:
    done = subprocess.run(["node", "-e", f"const A = require(process.argv[1]); console.log(JSON.stringify(({script})(A)));", str(HUMAN_AGENTS)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestPeopleStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store = people.People(self.base / people.PEOPLE_DB, self.base / "humans.json")

    def test_audit_and_people_share_one_sqlite_module(self):
        self.assertIsInstance(self.store, sqlitedb.Database)
        self.assertIsInstance(audit.Audit(self.base / audit.AUDIT_DB), sqlitedb.Database)
        self.assertEqual(self.store.file.parent, self.base)

    def test_a_record_keeps_the_ledger_shape_and_lists_its_identities(self):
        record = self.store.add({"name": "Alice", "github": "alice", "openproject": "7", "matrix": "", "proof": None, "created_ts": 1.0})
        self.assertEqual((record["github"], record["openproject"], record["matrix"]), ("alice", "7", ""))
        self.assertEqual(record["identities"], [{"kind": "github", "value": "alice"}, {"kind": "openproject", "value": "7"}])
        self.assertEqual(self.store.listed(), [record])
        self.assertTrue(self.store.remove(record["id"]))
        self.assertIsNone(self.store.holder("github", "alice"))

    def test_assign_moves_an_identity_so_it_belongs_to_one_person(self):
        alice = self.store.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": "", "proof": None, "created_ts": 1.0})["id"]
        carol = self.store.add({"name": "Carol", "github": "carol", "openproject": "", "matrix": "", "proof": None, "created_ts": 2.0})["id"]
        self.assertIsNone(self.store.assign("git_email", "a@example.org", alice, None))
        self.assertEqual(self.store.assign("git_email", "A@Example.org", carol, None), alice)
        self.assertEqual(self.store.holder("git_email", "a@example.org"), carol)
        self.assertNotIn("git_email", [row["kind"] for row in self.store.get(alice)["identities"]])
        self.assertEqual(self.store.release("git_email", "a@example.org"), carol)
        self.assertIsNone(self.store.release("git_email", "a@example.org"))
        with self.assertRaises(KeyError):
            self.store.assign("github", "bob", "0123456789abcdef", None)

    def test_negative_control_the_database_refuses_a_second_holder(self):
        alice = self.store.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": "", "proof": None, "created_ts": 1.0})["id"]
        carol = self.store.add({"name": "Carol", "github": "carol", "openproject": "", "matrix": "", "proof": None, "created_ts": 2.0})["id"]
        with self.assertRaises(sqlite3.IntegrityError), self.store.transaction() as db:
            db.execute("INSERT INTO identities (kind, value, folded, person) VALUES ('github', 'Alice', 'alice', ?)", (carol,))
        self.assertEqual(self.store.holder("github", "ALICE"), alice)

    def test_the_old_person_ledger_moves_in_once(self):
        legacy = self.base / "old" / "humans.json"
        legacy.parent.mkdir()
        legacy.write_text(json.dumps({"0123456789abcdef": {"id": "0123456789abcdef", "name": "Alice", "github": "alice", "openproject": "", "matrix": "@a:hs.test", "proof": None, "created_ts": 1.0, "created": "2026-12-01T00:00:00+00:00"}}), encoding="utf-8")
        store = people.People(legacy.parent / people.PEOPLE_DB, legacy)
        self.assertEqual([(record["id"], record["matrix"]) for record in store.listed()], [("0123456789abcdef", "@a:hs.test")])
        self.assertFalse(legacy.exists())
        self.assertTrue(legacy.with_name("humans.json" + people.IMPORTED).is_file())


class TestParticipants(unittest.TestCase):
    def test_every_sampled_and_mapped_identity_is_one_row_with_its_person(self):
        record = {"id": "0123456789abcdef", "identities": [{"kind": "github", "value": "alice"}, {"kind": "git_email", "value": "alice@example.org"}], "scope": "internal", "roles": ["guest"]}
        rows = humans.participants([record], {"Alice": 2, "bob": 1}, [{"id": "9", "name": "Carol", "login": ""}], ["me@example.org"])
        found = [(row["kind"], row["value"], row["person"], row["items"], row["scope"]) for row in rows]
        self.assertEqual(found, [("git_email", "alice@example.org", "0123456789abcdef", 0, "internal"), ("github", "alice", "0123456789abcdef", 2, "internal"), ("github", "bob", "", 1, "external"),
                                 ("openproject", "9", "", 0, "external"), ("claude", "me@example.org", "", 0, "external")])
        self.assertEqual(rows[1]["sources"], ["mapping", "github"])

    def test_identity_shapes_and_the_signed_item(self):
        for kind, value in (("git_email", "a@example.org"), ("claude", "a@example.org"), ("github", "bob"), ("openproject", "42"), ("matrix", "@bob:hs.test")):
            with self.subTest(kind=kind):
                self.assertIsNone(humans.identity_problem(kind, value))
        self.assertIsNotNone(humans.identity_problem("git_email", "bob"))
        self.assertIsNotNone(humans.identity_problem("slack", "bob"))
        self.assertIsNone(humans.identity_item_problem(humans.identity_item("assign", "github", "bob", "0123456789abcdef")))
        self.assertIsNone(humans.identity_item_problem(humans.identity_item("release", "github", "bob", "")))
        self.assertIsNotNone(humans.identity_item_problem(humans.identity_item("release", "github", "bob", "0123456789abcdef")))
        self.assertIsNotNone(humans.identity_item_problem(humans.identity_item("assign", "github", "bob", "")))
        self.assertIsNotNone(humans.identity_item_problem(humans.identity_item("assign", "github", "b" + chr(0x202E) + "ob", "0123456789abcdef")))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestOrbit(unittest.TestCase):
    GRAPH = "{nodes: [{id: 'Operator', kind: 'operator', scope: 'internal'}, {id: 's1', kind: 'session', scope: 'internal'}], layout: {order: ['s1'], orbit: {s1: {angle: 0, radius: 150}}}}"
    PEOPLE = "[{id: 'person:0123456789abcdef', kind: 'person', scope: 'internal', roles: ['guest'], label: 'Alice', names: ['Alice'], person: {github: 'alice', matrix: ''}}]"
    ROWS = ("[{kind: 'github', value: 'alice', label: 'alice', person: '0123456789abcdef', sources: ['mapping'], items: 0, scope: 'internal', roles: ['guest']},"
            " {kind: 'github', value: 'Bob', label: 'Bob', person: '', sources: ['github'], items: 1, scope: 'external', roles: ['guest']}]")

    def shown(self, mode: str) -> list[str]:
        return probe(f"(A) => A.merged({self.GRAPH}, {self.PEOPLE}, '{mode}', 'Operator', [150, 300], {self.ROWS}).nodes.map((node) => node.id)")

    def test_unmapped_participants_join_their_scope_under_each_filter(self):
        self.assertEqual(self.shown("all"), ["Operator", "s1", "person:0123456789abcdef", "participant:github:bob"])
        self.assertEqual(self.shown("internal"), ["Operator", "s1", "person:0123456789abcdef"])
        self.assertEqual(self.shown("external"), ["Operator", "participant:github:bob"])

    def test_internal_records_sit_on_the_inner_ring_external_on_the_outer(self):
        found = probe(f"(A) => {{ const graph = A.merged({self.GRAPH}, {self.PEOPLE}, 'all', 'Operator', [150, 300], {self.ROWS}); return [graph.layout.order, graph.layout.orbit['person:0123456789abcdef'].radius, graph.layout.orbit['participant:github:bob'].radius, A.heldBy({self.ROWS}, '0123456789abcdef').map((row) => row.value)]; }}")
        self.assertEqual(found, [["s1", "person:0123456789abcdef", "participant:github:bob"], 150, 300, ["alice"]])
        self.assertTrue(probe("(A) => A.isParticipant('participant:github:bob') && A.isListed('participant:github:bob') && !A.isPerson('participant:github:bob')"))


class TestMappingHub(HubCase):
    def setUp(self):
        super().setUp()
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")

    def signed(self, path: str, fields: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def participants(self) -> dict[str, str]:
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        return {f"{row['kind']}:{row['value']}": row["person"] for row in json.loads(body)["humans"]["participants"]}

    def test_a_mapping_round_trip_moves_bob_to_alice_and_back(self):
        signer = self.pin()
        status, body = self.signed("/api/humans", ALICE, signer)
        self.assertEqual(status, 200, body)
        alice = json.loads(body)["id"]
        self.assertEqual(self.participants(), {"github:alice": alice, "github:bob": ""})
        status, body = self.signed("/api/humans/identities", {"action": "assign", "identity": "github", "value": "bob", "person": alice}, signer)
        self.assertEqual((status, json.loads(body)), (200, {"identity": "github", "value": "bob", "person": alice, "before": ""}), body)
        self.assertEqual(self.participants(), {"github:alice": alice, "github:bob": alice})
        self.assertEqual([row["value"] for row in self.httpd.hub.humans.get(alice)["identities"]], ["alice", "bob"])
        status, body = self.signed("/api/humans/identities", {"action": "release", "identity": "github", "value": "bob", "person": ""}, signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.participants()["github:bob"], "")

    def test_negative_control_an_unsigned_or_foreign_signature_changes_nothing(self):
        signer = self.pin()
        _, body = self.signed("/api/humans", ALICE, signer)
        alice = json.loads(body)["id"]
        fields = {"action": "assign", "identity": "github", "value": "bob", "person": alice}
        status, _, body = self.post_json("/api/humans/identities", {**fields, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"not signed", body)
        status, body = self.signed("/api/humans/identities", fields, key(-8, "stranger"))
        self.assertEqual(status, 400, body)
        status, body = self.signed("/api/humans/identities", {**fields, "person": "fedcba9876543210"}, signer)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.participants()["github:bob"], "")


if __name__ == "__main__":
    unittest.main()
