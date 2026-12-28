from __future__ import annotations

import hashlib
import json
import sqlite3
import unittest

from hub_case import HubCase
from kvb_orchestrator import datapages

STORES = ["audit", "gates", "review", "security-accepted", "aware", "flows", "people", "jobs", "register"]


def digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestDataStores(HubCase):
    def fixtures(self) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.council / "review.sqlite3") as db:
            db.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, verdict TEXT, note TEXT)")
            db.executemany("INSERT INTO records (verdict, note) VALUES (?, ?)", [("pass", "first"), ("fail", None), ("pass", "third")])
        lines = [json.dumps({"finding": "B101", "by": "Skills"}), json.dumps({"finding": "B602"}), "[1, 2]"]
        (self.council / "security-accepted.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.council / "rasci.json").write_text(json.dumps({"t1": {"status": "open"}, "t2": {"status": "done"}, "broken": "not a row"}), encoding="utf-8")
        self.httpd.hub.jobs.add({"command": "true", "status": "queued"})

    def listed(self) -> dict:
        status, _, body = self.get("/api/data")
        self.assertEqual(status, 200, body)
        return {store["name"]: store for store in json.loads(body)["stores"]}

    def opened(self, name: str) -> dict:
        status, _, body = self.get(f"/api/data?db={name}")
        self.assertEqual(status, 200, body)
        return json.loads(body)["tables"]

    def paged(self, query: str) -> dict:
        status, _, body = self.get(f"/api/data?db=audit&table=audit&{query}")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def count(self, file, table: str) -> int:
        with sqlite3.connect(file) as db:
            return db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

    def test_every_store_is_listed_in_order_and_a_missing_one_names_its_creator(self):
        self.fixtures()
        stores = self.listed()
        self.assertEqual(list(stores), STORES)
        missing = {name: store["created_by"] for name, store in stores.items() if "created_by" in store}
        self.assertEqual(missing, {"gates": "kvb-check-gate gates.py", "aware": "kvb-git-merge-fix aware.py"})
        for name in missing:
            with self.subTest(store=name):
                self.assertEqual((stores[name]["rows"], stores[name]["changed"]), (0, None))
        for name in set(STORES) - set(missing):
            with self.subTest(store=name):
                self.assertIsInstance(stores[name]["changed"], float)

    def test_row_counts_match_the_fixture(self):
        self.fixtures()
        hub = self.httpd.hub
        stores = self.listed()
        expected = {
            "review": 3, "security-accepted": 2, "register": 2, "jobs": 1,
            "audit": self.count(hub.audit.file, "audit"), "flows": datapages.sqlite_rows(hub.flows.file), "people": datapages.sqlite_rows(hub.humans.file), "gates": 0, "aware": 0,
        }
        self.assertEqual({name: store["rows"] for name, store in stores.items()}, expected)

    def test_a_store_opens_newest_first_with_its_count_keys_and_keeps_an_absent_value_absent(self):
        self.fixtures()
        records = self.opened("review")["records"]
        self.assertEqual((records["columns"], records["count"], records["matched"]), (["id", "verdict", "note"], 3, 3))
        self.assertEqual(records["rows"], [[3, "pass", "third"], [2, "fail", None], [1, "pass", "first"]])
        self.assertEqual(records["keys"], ["3", "2", "1"])
        accepted = self.opened("security-accepted")["rows"]
        self.assertEqual((accepted["columns"], accepted["count"]), (["by", "finding"], 2))
        self.assertEqual((accepted["rows"], accepted["keys"]), ([[None, "B602"], ["Skills", "B101"]], ["2", "1"]))
        register = self.opened("register")["rows"]
        self.assertEqual((register["rows"], register["keys"]), ([["t2", "done"], ["t1", "open"]], ["t2", "t1"]))
        self.assertEqual(self.opened("gates"), {})

    def test_the_review_store_without_rowid_loads_its_rows(self):
        self.council.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.council / "review.sqlite3") as db:
            db.execute("CREATE TABLE records (section TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, level TEXT, at REAL NOT NULL, PRIMARY KEY (section, key)) WITHOUT ROWID")
            db.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?)", [("stamp", "a", "1", None, 1.0), ("stamp", "b", "2", "high", 2.0), ("verdict", "a", "3", None, 3.0)])
        store = self.listed()["review"]
        self.assertNotIn("problem", store)
        self.assertEqual(store["rows"], 3)
        records = self.opened("review")["records"]
        self.assertEqual(records["keys"], ['["verdict","a"]', '["stamp","b"]', '["stamp","a"]'])
        self.assertEqual(records["rows"][0], ["verdict", "a", "3", None, 3.0])

    def test_a_store_the_tab_cannot_read_says_why_in_its_row(self):
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / "aware.sqlite3").write_bytes(b"not a database at all" * 64)
        store = self.listed()["aware"]
        self.assertNotIn("created_by", store)
        self.assertIn("not a database", store["problem"])
        self.assertEqual(self.get("/api/data?db=aware")[0], 400)

    def test_pages_differ_and_a_filter_finds_a_row_past_the_first_two_pages(self):
        audit = self.httpd.hub.audit
        audit.append("decision.created", "Skills", "decision:feedfacefeedface", {"question": "old"})
        audit.extend("bulk", "Skills", [(f"item:{number}", {"n": number}) for number in range(450)])
        total = self.count(audit.file, "audit")
        first, second = self.paged(""), self.paged("offset=200")
        self.assertEqual((first["count"], len(first["rows"]), len(second["rows"]), second["offset"]), (total, 200, 200, 200))
        self.assertFalse(set(first["keys"]) & set(second["keys"]))
        self.assertGreater(int(first["keys"][-1]), int(second["keys"][0]))
        found = self.paged("f.kind=decision.created")
        self.assertEqual([row[found["columns"].index("item")] for row in found["rows"]], ["decision:feedfacefeedface"])
        self.assertEqual(found["matched"], 1)
        searched = self.paged("q=FEEDFACE")
        self.assertEqual(searched["keys"], found["keys"])
        old = found["keys"][0]
        reached = self.paged(f"key={old}")
        self.assertEqual(reached["keys"][reached["found"]], old)
        self.assertEqual((reached["offset"], len(reached["rows"]) % 200 == 0 or len(reached["rows"]) == total), (0, True))

    def test_negative_control_a_key_no_row_holds_reaches_nothing_and_bad_queries_are_refused(self):
        self.httpd.hub.audit.append("decision.created", "Skills", "decision:feedfacefeedface", {"question": "old"})
        self.assertIsNone(self.paged("key=999999")["found"])
        for query in ("offset=-1", "f.nosuchcolumn=x", f"q={'x' * 201}"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"/api/data?db=audit&table=audit&{query}")[0], 400)
        self.assertEqual(self.get("/api/data?db=audit&table=nosuchtable")[0], 400)

    def test_an_unknown_store_is_refused(self):
        self.assertEqual(self.get("/api/data?db=../secrets")[0], 400)
        self.assertEqual(self.get("/api/data?db=review.sqlite3")[0], 400)

    def test_reading_never_writes_a_store_nor_creates_a_missing_one(self):
        self.fixtures()
        hub = self.httpd.hub
        files = [file for file, _ in hub.stores().values() if file.is_file()]
        before = {file: (digest(file), file.stat().st_mtime_ns) for file in files}
        self.listed()
        for name in STORES:
            self.get(f"/api/data?db={name}")
        self.paged("q=x&offset=200")
        self.assertEqual({file: (digest(file), file.stat().st_mtime_ns) for file in files}, before)
        self.assertFalse((self.kept / "gates.db").exists())
        self.assertFalse((self.council / "aware.sqlite3").exists())


class TestDataPaging(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE audit (seq INTEGER PRIMARY KEY, kind TEXT, note TEXT)")
        self.db.executemany("INSERT INTO audit (kind, note) VALUES (?, ?)", [("decision.created" if number == 3 else "bulk", None if number % 2 else f"n{number}") for number in range(1, 501)])

    def page(self, **wanted) -> dict:
        return datapages.sqlite_page(self.db, "audit", datapages.Wanted(**wanted), 2000)

    def test_offset_pages_newest_first_and_filters_run_over_every_row(self):
        first, third = self.page(), self.page(offset=400)
        self.assertEqual((first["keys"][0], first["keys"][-1], len(first["rows"])), ("500", "301", 200))
        self.assertEqual((third["keys"][0], third["keys"][-1], len(third["rows"])), ("100", "1", 100))
        filtered = self.page(filters={"kind": "DECISION"})
        self.assertEqual((filtered["keys"], filtered["matched"], filtered["count"]), (["3"], 1, 500))
        self.assertEqual(self.page(q="n498")["keys"], ["498"])

    def test_negative_control_an_absent_value_matches_no_search(self):
        self.assertEqual(self.page(q="none")["keys"], [])
        self.assertEqual(self.page(filters={"note": "n"})["matched"], 250)

    def test_a_key_reaches_every_page_through_its_own(self):
        reached = self.page(key="150")
        self.assertEqual((reached["offset"], len(reached["rows"]), reached["found"]), (0, 400, 350))
        self.assertIsNone(self.page(key="9999")["found"])

    def test_json_records_page_by_their_id_key_or_line(self):
        records = [{"id": "a", "status": "open"}, {"key": "b", "status": "done"}, {"status": "open"}]
        found = datapages.json_page(records, datapages.Wanted(filters={"status": "OPEN"}), 2000)
        self.assertEqual((found["columns"], found["keys"], found["matched"], found["count"]), (["id", "key", "status"], ["3", "a"], 2, 3))
        with self.assertRaises(datapages.ToolError):
            datapages.json_page(records, datapages.Wanted(filters={"nope": "x"}), 2000)

    def test_the_query_parses_offset_search_key_and_column_filters(self):
        parsed = datapages.wanted({"offset": ["200"], "q": [" x "], "key": ["4680"], "f.kind": ["decision.created"], "f.item": ["  "]})
        self.assertEqual(parsed, datapages.Wanted(200, "x", {"kind": "decision.created"}, "4680"))
        for query in ({"offset": ["-1"]}, {"offset": ["x"]}, {"key": ["k" * 201]}):
            with self.subTest(query=query), self.assertRaises(datapages.ToolError):
                datapages.wanted(query)


if __name__ == "__main__":
    unittest.main()
