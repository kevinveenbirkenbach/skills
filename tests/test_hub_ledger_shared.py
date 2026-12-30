from __future__ import annotations

import copy
import json
import pickle
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path
from unittest import TestCase, main, mock

from hub_case import HubCase
from kvb_orchestrator import ledger
from kvb_orchestrator.frozen import FrozenDict, FrozenList, frozen
from kvb_orchestrator.records import iso_epoch
from kvb_orchestrator.register import read_register

NESTED = {"status": "pending", "options": [{"label": "Merge now", "rows": ["a"]}], "proof": {"payload": {"items": ["x"]}}, "place": ({"repo": "one"},)}
DICT_WRITES = {
    "set": lambda held: held.__setitem__("a", 2),
    "delete": lambda held: held.__delitem__("a"),
    "merge": lambda held: held.__ior__({"a": 2}),
    "clear": lambda held: held.clear(),
    "pop": lambda held: held.pop("a"),
    "popitem": lambda held: held.popitem(),
    "setdefault": lambda held: held.setdefault("b", 2),
    "update": lambda held: held.update(a=2),
}
LIST_WRITES = {
    "set": lambda held: held.__setitem__(0, 9),
    "delete": lambda held: held.__delitem__(0),
    "add": lambda held: held.__iadd__([9]),
    "multiply": lambda held: held.__imul__(2),
    "append": lambda held: held.append(9),
    "clear": lambda held: held.clear(),
    "extend": lambda held: held.extend([9]),
    "insert": lambda held: held.insert(0, 9),
    "pop": lambda held: held.pop(),
    "remove": lambda held: held.remove(2),
    "reverse": lambda held: held.reverse(),
    "sort": lambda held: held.sort(),
}
ROUNDS, WRITERS = 40, 4
HISTORY = 10000
ANSWER_LIMIT = 1 << 20


class TestFrozen(TestCase):
    def test_every_write_to_a_frozen_dict_or_list_is_refused_and_changes_nothing(self):
        for plain, writes in (({"a": 1}, DICT_WRITES), ([2, 1], LIST_WRITES)):
            for name, write in writes.items():
                with self.subTest(kind=type(plain).__name__, write=name):
                    held = frozen(plain)
                    with self.assertRaises(TypeError):
                        write(held)
                    self.assertEqual(held, plain)

    def test_a_frozen_value_equals_its_source_reads_alike_and_encodes_to_the_same_json(self):
        held = frozen(NESTED)
        self.assertEqual(held, NESTED)
        self.assertTrue(isinstance(held, dict) and isinstance(held["options"], list))
        for shape in ({}, {"indent": 1, "sort_keys": True}):
            self.assertEqual(json.dumps(held, **shape), json.dumps(NESTED, **shape))

    def test_a_frozen_value_keeps_no_tie_to_its_source_and_shares_what_was_frozen_before(self):
        source = copy.deepcopy(NESTED)
        held = frozen(source)
        source["options"][0]["rows"].append("b")
        source["place"][0]["repo"] = "two"
        self.assertEqual(held, NESTED)
        self.assertIs(frozen({**held, "status": "decided"})["options"], held["options"])

    def test_a_value_nested_deeper_than_calls_may_go_is_frozen_to_its_last_level(self):
        depth = 3 * sys.getrecursionlimit()
        for name, text in {"lists": "[" * depth + "]" * depth, "dicts": '{"a": ' * depth + "0" + "}" * depth}.items():
            with self.subTest(nested=name):
                level, levels = frozen(json.loads(text)), 0
                while level:
                    self.assertIsInstance(level, FrozenDict | FrozenList)
                    level, levels = level["a"] if isinstance(level, dict) else level[0], levels + 1
                self.assertGreaterEqual(levels, depth - 1)

    def test_a_copy_of_a_frozen_value_is_plain_and_the_callers_own(self):
        held = frozen(NESTED)
        for name, copied in {"deepcopy": copy.deepcopy(held), "pickle": pickle.loads(pickle.dumps(held))}.items():
            with self.subTest(way=name):
                copied["options"][0]["rows"].append("b")
                copied["place"][0]["repo"] = "two"
                self.assertEqual(held, NESTED)
        copy.copy(held)["status"] = "decided"
        self.assertEqual(held["status"], "pending")


class TestSharedRecords(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "items.json"
        self.store = ledger.Ledger(self.file)

    def stored(self) -> dict:
        return json.loads(self.file.read_text(encoding="utf-8"))

    def test_no_reader_changes_a_stored_record_through_anything_it_was_handed(self):
        fields = copy.deepcopy(NESTED)
        item = self.store.add(fields)["id"]
        fields["options"][0]["label"] = "changed by the writer afterwards"
        reopened = ledger.Ledger(self.file)
        for name, store in {"written": self.store, "reopened": reopened}.items():
            handed = {
                "get": store.get(item), "listed": store.listed()[0], "pending": store.pending()[0], "copied": store.copied(lambda _record: True)[0],
                "change": store.change(item, {"seen": True}), "note": store.note(item, {"seen": True}), "wait": store.wait(item, 0),
            }
            for way, record in handed.items():
                with self.subTest(store=name, way=way):
                    for write in (lambda record: record["options"].append({}), lambda record: record["options"][0].update(label="x"), lambda record: record["proof"]["payload"]["items"].clear()):
                        with self.assertRaises(TypeError):
                            write(record)
                    self.assertEqual({key: store.get(item)[key] for key in ("options", "proof")}, {key: NESTED[key] for key in ("options", "proof")})

    def test_the_first_caller_of_once_keeps_its_value_apart_from_the_stored_one(self):
        item = self.store.add({"status": "pending"})["id"]
        mine = {"by": ["one"]}
        self.assertEqual(self.store.once(item, "sent", "k", mine), (mine, True))
        mine["by"].append("two")
        self.assertEqual(self.store.once(item, "sent", "k", {}), ({"by": ["one"]}, False))
        self.assertEqual(self.stored()[item]["sent"], {"k": {"by": ["one"]}})

    def test_a_list_read_before_a_change_keeps_what_it_showed_and_the_next_read_shows_the_change(self):
        first, second = (self.store.add({"status": "pending", "name": name})["id"] for name in ("one", "two"))
        before, open_before = self.store.listed(), self.store.pending()
        self.store.decide(first, {"status": "decided"})
        self.assertEqual([record["status"] for record in before], ["pending", "pending"])
        self.assertEqual(sorted(record["id"] for record in open_before), sorted([first, second]))
        self.assertEqual([record["id"] for record in self.store.pending()], [second])
        self.assertEqual({record["id"]: record["status"] for record in self.store.listed()}, {first: "decided", second: "pending"})
        self.store.note(second, {"status": "noted"})
        self.assertEqual(self.store.pending(), [])

    def test_the_oldest_moment_follows_every_change_and_skips_a_stamp_that_names_none(self):
        self.assertIsNone(self.store.earliest())
        stamps = {"a": "2026-03-01T10:00:00+00:00", "b": "2026-03-01T10:30:00+02:00", "c": "never", "d": "2026-04-01T00:00:00+00:00"}
        for item, created in stamps.items():
            with mock.patch.object(ledger, "stamp", return_value=created):
                self.store.insert(item, {})
        self.assertEqual(self.store.earliest(), iso_epoch(stamps["b"]))
        self.store.remove("b")
        self.assertEqual(self.store.earliest(), iso_epoch(stamps["a"]))

    def halves(self, done: threading.Event, found: list[list[int]]) -> None:
        while not done.is_set():
            seen = [record["round"] for record in self.store.copied(lambda record: "round" in record)]
            if len(set(seen)) != 1:
                found.append(seen)

    def single(self, writer: int, item: str) -> None:
        for number in range(ROUNDS):
            self.store.add({"writer": writer, "number": number})
            self.store.once(item, "marks", f"{writer}-{number}", number)

    def batches(self, pair: list[str]) -> None:
        for number in range(1, ROUNDS + 1):
            self.store.batch(lambda _records: None, {item: {"round": number} for item in pair}, [{"batch": number}])

    def kept(self, records: dict[str, dict]) -> tuple[int, list[int]]:
        """Returns:
            How many different records of single() the ledger holds, and the numbers of the batches in it.
        """
        return len({(record["writer"], record["number"]) for record in records.values() if "writer" in record}), sorted(record["batch"] for record in records.values() if "batch" in record)

    def test_changes_at_the_same_moment_lose_nothing_and_no_reader_sees_half_of_a_batch(self):
        pair = [self.store.add({"round": 0})["id"] for _ in range(2)]
        found: list[list[int]] = []
        done = threading.Event()
        readers = [threading.Thread(target=self.halves, args=(done, found)) for _ in range(2)]
        changers = [*(threading.Thread(target=self.single, args=(writer, pair[0])) for writer in range(WRITERS)), threading.Thread(target=self.batches, args=(pair,))]
        for thread in (*readers, *changers):
            thread.start()
        for thread in changers:
            thread.join(60)
        done.set()
        for thread in readers:
            thread.join(60)
        self.assertEqual(found, [])
        for records in (self.store.items, self.stored()):
            with self.subTest(records=type(records).__name__):
                self.assertEqual(self.kept(records), (WRITERS * ROUNDS, list(range(1, ROUNDS + 1))))
                self.assertEqual((len(records[pair[0]]["marks"]), *(records[item]["round"] for item in pair)), (WRITERS * ROUNDS, ROUNDS, ROUNDS))


class TestAnswerOverALongHistory(HubCase):
    def redirects(self) -> object:
        now = time.time()
        rows = {}
        for number in range(HISTORY):
            item = f"{number:016x}"
            rows[item] = {"id": item, "created": "2026-01-01T00:00:00+00:00", "created_ts": now - HISTORY + number, "expires": now + 60, "status": "decided", "choice": "Wait", "decided": "2026-01-01T00:00:01+00:00", "proof": None, "question": f"Part {number}?", "options": [], "agent": "Skills", "recommended": ""}
        (self.state / "decisions.json").write_text(json.dumps(rows), encoding="utf-8")
        return super().redirects()

    def test_a_page_answer_over_10000_records_copies_none_and_sorts_them_only_after_a_change(self):
        hub = self.httpd.hub
        now = time.time()
        hub.state(now - 60, now, now, 0)
        with mock.patch.object(ledger, "Shelf", wraps=ledger.Shelf) as shelves:
            tracemalloc.start()
            try:
                hub.state(now - 60, now, now, 0)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            self.assertEqual(shelves.call_count, 0)
            self.assertLess(peak, ANSWER_LIMIT)
            asked = hub.decisions.add({"status": "pending", "question": "Ship it?", "options": [], "agent": "Skills", "recommended": "", "created_ts": now, "expires": now + 60})
            answer = hub.state(now - 60, now + 1, now, 0)
            self.assertEqual([row["id"] for row in answer["decisions"]], [asked["id"]])
            self.assertEqual(shelves.call_count, 1)


class TestSharedRegister(TestCase):
    def test_no_caller_changes_the_rows_the_others_read(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "rasci.json"
            stored = {"work/alpha": {"status": "running", "roles": {"Ada": "R"}, "options": ["Merge now"]}}
            file.write_text(json.dumps(stored), encoding="utf-8")
            row = read_register(file)["work/alpha"]
            for part, writes in ((row, DICT_WRITES), (row["roles"], DICT_WRITES), (row["options"], LIST_WRITES)):
                for name, write in writes.items():
                    with self.subTest(part=type(part).__name__, write=name), self.assertRaises(TypeError):
                        write(part)
            self.assertEqual(read_register(file), stored)


if __name__ == "__main__":
    main()
