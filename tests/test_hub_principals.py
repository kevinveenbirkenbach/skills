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
from kvb_orchestrator import graph, humans, names, people

TEMPLATES = HUB / "templates"
ALICE = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "", "matrix": ""}
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": [], "error": "", "skipped": "", "rate": {},
          "prs": [{"kind": "pr", "author": "bob"}, {"kind": "pr", "author": "alice"}], "issues": []}
OLD_SCHEMA = (
    "CREATE TABLE people (id TEXT PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL, created_ts REAL NOT NULL, proof TEXT NOT NULL)",
    ("CREATE TABLE identities (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, value TEXT NOT NULL, folded TEXT NOT NULL, "
     "person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, UNIQUE (kind, folded))"),
    "INSERT INTO people VALUES ('0123456789abcdef', 'Alma', '2026-12-01T00:00:00+00:00', 1.0, 'null')",
    "INSERT INTO identities (kind, value, folded, person) VALUES ('github', 'alma', 'alma', '0123456789abcdef')",
)
MARK_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [agentsFile, constantsFile, layoutFile, chartsFile] = process.argv.slice(1);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join(""); }
}
const build = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const context = vm.createContext({h: build, s: build, HumanAgents: require(agentsFile), talking: () => false, Faces: {SIZE: 64}, faceParts: () => [], nodeFace: () => null, presenceGlyph: () => null,
  labelOf: (key) => key, fixed: (value) => value.toFixed(1), Shortcuts: {hint: (id, title) => title}, Nav: {viewsOf: () => []}, window: {}, document: {}, matchMedia: () => ({matches: false})});
const constants = fs.readFileSync(constantsFile, "utf8").match(/const (?:LEGEND|NODE_KINDS|RADIUS) = [^\\n]*;/g).join("\\n");
vm.runInContext(`${constants}\\n${fs.readFileSync(layoutFile, "utf8")}\\n${fs.readFileSync(chartsFile, "utf8")}\\nthis.nodeMark = nodeMark; this.legend = legend;`, context);
const mark = (node) => {
  const g = context.nodeMark({claims: [], tasks: [], parent: null, ...node}, {x: 0, y: 0, angle: 0}, 24);
  return {ring: g.all().some((kid) => kid.attrs.class === "scope-ring"), title: g.all().find((kid) => kid.tag === "title").text(), scope: g.attrs["data-scope"] || null};
};
const legend = context.legend();
const key = legend.all().find((kid) => kid.attrs.class === "scope-key");
console.log(JSON.stringify({
  external: mark({id: "participant:github:bob", kind: "person", label: "Bob", scope: "external"}),
  internal: mark({id: "person:0123456789abcdef", kind: "person", label: "Alma", scope: "internal"}),
  session: mark({id: "s1", kind: "session", label: "Skills", scope: "internal"}),
  legend: key ? key.attrs.title : "", legendText: key ? key.text() : "",
}));
"""


def probe(script: str) -> object:
    done = subprocess.run(["node", "-e", f"const A = require(process.argv[1]); console.log(JSON.stringify(({script})(A)));", str(TEMPLATES / "humanagents.js")],
                          capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def marks() -> dict:
    files = [TEMPLATES / name for name in ("humanagents.js", "page-constants.js", "page-graph-layout.js", "page-graph-charts.js")]
    done = subprocess.run(["node", "-e", MARK_PROBE, *map(str, files)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestMigration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def old_store(self) -> people.People:
        file = self.base / people.PEOPLE_DB
        with sqlite3.connect(file) as db:
            for statement in OLD_SCHEMA:
                db.execute(statement)
        return people.People(file, self.base / "humans.json")

    def test_todays_people_migrate_to_internal_guests(self):
        store = self.old_store()
        [record] = store.listed()
        self.assertEqual((record["id"], record["scope"], record["roles"], record["github"]), ("0123456789abcdef", "internal", ["guest"], "alma"))
        self.assertEqual([record["scope"] for record in people.People(store.file, self.base / "humans.json").listed()], ["internal"])

    def test_the_old_person_ledger_moves_in_as_internal(self):
        legacy = self.base / "humans.json"
        legacy.write_text(json.dumps({"0123456789abcdef": {"id": "0123456789abcdef", "name": "Alma", "github": "alma", "openproject": "", "matrix": "", "proof": None, "created_ts": 1.0}}), encoding="utf-8")
        [record] = people.People(self.base / people.PEOPLE_DB, legacy).listed()
        self.assertEqual((record["scope"], record["roles"]), ("internal", ["guest"]))

    def test_todays_agents_and_the_operator_are_internal(self):
        claims = [{"office": "chair", "session": "c1", "agent": "Chair"}, {"office": "line", "session": "s1", "agent": "Line"}]
        served = graph.graph(graph.Scene([], [], {}, claims, (0.0, 10.0), names.Directory([])))
        found = {node["id"]: (node["scope"], node["roles"]) for node in served["nodes"]}
        self.assertEqual(found, {"Operator": ("internal", ["operator"]), "c1": ("internal", ["agent"]), "s1": ("internal", ["agent"])})

    def test_negative_control_a_new_record_and_an_unknown_outside_account_are_external(self):
        store = self.old_store()
        fresh = store.add({"name": "Bob", "github": "bob", "openproject": "", "matrix": "", "proof": None, "created_ts": 2.0})
        self.assertEqual((fresh["scope"], fresh["roles"]), ("external", ["guest"]))
        rows = humans.participants(store.listed(), {"alma": 1, "carol": 1}, [], [])
        self.assertEqual({row["value"]: row["scope"] for row in rows}, {"alma": "internal", "bob": "external", "carol": "external"})

    def test_negative_control_the_database_refuses_a_third_scope(self):
        store = self.old_store()
        with self.assertRaises(sqlite3.IntegrityError), store.transaction() as db:
            db.execute("UPDATE people SET scope = 'human' WHERE id = '0123456789abcdef'")
        self.assertEqual(store.get("0123456789abcdef")["scope"], "internal")


class TestRoles(unittest.TestCase):
    def test_valid_pairs(self):
        for scope, roles in (("internal", ["operator"]), ("internal", ["operator", "agent"]), ("internal", ["guest"]), ("external", ["guest"])):
            with self.subTest(scope=scope, roles=roles):
                self.assertIsNone(people.roles_problem(scope, roles))

    def test_negative_control_refused_pairs(self):
        cases = {"human scope": ("human", ["guest"]), "no role": ("internal", []), "unknown role": ("internal", ["admin"]), "twice": ("internal", ["agent", "agent"]),
                 "order": ("internal", ["agent", "operator"]), "external agent": ("external", ["agent"]), "external operator": ("external", ["operator", "guest"]), "text": ("internal", "agent")}
        for name, (scope, roles) in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(people.roles_problem(scope, roles))
        self.assertIsNotNone(humans.principal_problem("person:0123456789abcdef", "internal", ["guest"]))
        self.assertEqual(humans.principal_item("0123456789abcdef", "internal", ["operator", "agent"])["roles"], "operator,agent")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestViews(unittest.TestCase):
    def test_the_switch_offers_all_internal_and_external_only(self):
        self.assertEqual(probe("(A) => A.FILTERS.map(([id]) => id)"), ["all", "internal", "external"])
        self.assertEqual(probe("(A) => [A.scopeNote({scope: 'external'}), A.scopeNote({scope: 'internal'}), A.scopeNote(undefined)]"), [" · External", "", ""])
        self.assertEqual(probe("(A) => A.names([{id: 'person:x', label: 'X', names: ['X'], scope: 'external'}])['person:x'].scope"), "external")

    def test_an_external_node_carries_the_quiet_ring_and_the_legend_names_it(self):
        found = marks()
        self.assertEqual(found["external"], {"ring": True, "title": "Bob · Principal · External", "scope": "external"})
        self.assertIn("Dashed ring", found["legend"])
        self.assertIn("External", found["legendText"])

    def test_negative_control_an_internal_node_and_a_session_carry_no_mark(self):
        found = marks()
        self.assertEqual(found["internal"], {"ring": False, "title": "Alma · Principal", "scope": None})
        self.assertEqual(found["session"], {"ring": False, "title": "Skills · Session", "scope": None})


class TestPrincipalHub(HubCase):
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

    def principal(self) -> tuple[str, list[str]]:
        status, _, body = self.get("/api/humans")
        self.assertEqual(status, 200, body)
        [node] = json.loads(body)["people"]
        return node["scope"], node["roles"]

    def test_the_people_api_serves_scope_and_roles_and_a_signed_change_moves_them(self):
        signer = self.pin()
        _, body = self.signed("/api/humans", ALICE, signer)
        alice = json.loads(body)["id"]
        self.assertEqual(self.principal(), ("external", ["guest"]))
        status, _, body = self.get("/api/state")
        served = json.loads(body)
        self.assertEqual({row["value"]: row["scope"] for row in served["humans"]["participants"]}, {"alice": "external", "bob": "external"})
        self.assertEqual({node["id"]: node["scope"] for node in served["graph"]["nodes"]}, {"Operator": "internal"})
        status, body = self.signed("/api/humans/principal", {"id": alice, "scope": "internal", "roles": ["agent"]}, signer)
        self.assertEqual((status, json.loads(body)), (200, {"id": alice, "scope": "internal", "roles": ["agent"], "before": {"scope": "external", "roles": ["guest"]}}), body)
        self.assertEqual(self.principal(), ("internal", ["agent"]))

    def test_negative_control_a_role_change_needs_the_operators_signature(self):
        signer = self.pin()
        _, body = self.signed("/api/humans", ALICE, signer)
        alice = json.loads(body)["id"]
        fields = {"id": alice, "scope": "internal", "roles": ["operator"]}
        status, _, body = self.post_json("/api/humans/principal", {**fields, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"not signed", body)
        status, body = self.signed("/api/humans/principal", fields, key(-8, "stranger"))
        self.assertEqual(status, 400, body)
        for refused in ({**fields, "scope": "external"}, {**fields, "id": "fedcba9876543210"}, {**fields, "roles": ["root"]}):
            with self.subTest(refused=refused):
                self.assertEqual(self.signed("/api/humans/principal", refused, signer)[0], 400)
        self.assertEqual(self.principal(), ("external", ["guest"]))


if __name__ == "__main__":
    unittest.main()
