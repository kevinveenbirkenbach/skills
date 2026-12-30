from __future__ import annotations

import json
import math
import os
import secrets
import sys
import threading
import time
from collections.abc import Callable, Iterable
from functools import cached_property
from pathlib import Path

from .diffs import drop_sealed
from .frozen import Rows, frozen
from .records import iso_epoch, read_json, stamp, write_atomic

LAPSE_WINDOW = 86400


def unused(items: dict[str, dict]) -> str:
    item_id = secrets.token_hex(8)
    while item_id in items:
        item_id = secrets.token_hex(8)
    return item_id


def lines_of(records: Iterable[dict]) -> bytes:
    return "".join(f"{json.dumps(record, sort_keys=True)}\n" for record in records).encode("utf-8")


class Shelf:
    def __init__(self, items: dict[str, dict]) -> None:
        """Args:
            items: a ledger's items mapping; every record in it is frozen() and the mapping itself never changes.
        """
        self.items = items
        self.rows = Rows(sorted(items.values(), key=lambda record: (record["created"], record["id"])))
        self.open: tuple[float, float, list[dict]] = (math.inf, -math.inf, [])

    @cached_property
    def pending(self) -> list[dict]:
        return [record for record in self.rows if record.get("status") == "pending"]

    def waiting(self, now: float) -> list[dict]:
        """Args:
            now: the current time in epoch seconds.

        Returns:
            pending without the records whose expires passed longer than
            LAPSE_WINDOW ago; one without expires stays. The last list is
            kept as long as time neither takes the next record out nor
            brings one back.
        """
        since = now - LAPSE_WINDOW
        after, until, found = self.open
        if not after < since <= until:
            gone = [record["expires"] for record in self.pending if "expires" in record and record["expires"] < since]
            found = [record for record in self.pending if "expires" not in record or record["expires"] >= since]
            self.open = (max(gone, default=-math.inf), min((record["expires"] for record in found if "expires" in record), default=math.inf), found)
        return found

    @cached_property
    def earliest(self) -> float | None:
        moments = map(iso_epoch, {record["created"] for record in self.rows})
        return min((moment for moment in moments if moment is not None), default=None)


class Ledger:
    def __init__(self, file: Path) -> None:
        """Args:
            file: the JSON file that holds every record by id. In memory each
                record is frozen(): a write puts a new record and a new items
                mapping in place of the old ones, so a record already handed
                out never changes, and no reader can change a stored one.
        """
        self.file = file
        self.changed = threading.Condition()
        self.items: dict[str, dict] = {}
        self.held = Shelf(self.items)
        self.moves = 0
        if file.is_file():
            self.items = json.loads(file.read_text(encoding="utf-8"), object_hook=frozen)

    def fresh(self) -> str:
        with self.changed:
            return unused(self.items)

    def batch(self, check: Callable[[list[dict]], None], changes: dict[str, dict], added: list[dict]) -> None:
        """Args:
            check: raises to refuse the whole batch; it sees every record
                under the lock the write holds.
            changes: fields merged into the record of each id, which keeps
                its id and created stamp.
            added: new records, each under a fresh id.
        """
        with self.changed:
            check(self.listed())
            items = {**self.items, **{item_id: {**self.items[item_id], **fields} for item_id, fields in changes.items()}}
            created = stamp()
            for fields in added:
                item_id = unused(items)
                items[item_id] = {**fields, "id": item_id, "created": created}
            self.write({item_id: frozen(record) for item_id, record in items.items()})

    def write(self, items: dict[str, dict]) -> None:
        self.store(items)
        self.items = items

    def store(self, records: dict[str, dict]) -> None:
        write_atomic(self.file, json.dumps(records, indent=1, sort_keys=True).encode("utf-8"))

    def insert(self, item_id: str, fields: dict) -> dict:
        return self.insert_for(item_id, fields, {})

    def insert_for(self, item_id: str, fields: dict, decided: dict[str, dict]) -> dict:
        """Args:
            fields: the record to add under item_id.
            decided: the changes of each pending record the new one takes the
                place of, by id; each is decided in the same write, so a stop
                in between leaves neither both nor none.
        """
        with self.changed:
            created = stamp()
            record = frozen({**fields, "id": item_id, "created": created})
            ended = {key: frozen({**self.items[key], **changes, "decided": created}) for key, changes in decided.items()}
            self.write({**self.items, **ended, item_id: record})
            if ended:
                self.moves += len(ended)
                self.changed.notify_all()
            return dict(record)

    def add(self, fields: dict) -> dict:
        with self.changed:
            return self.insert(self.fresh(), fields)

    def add_checked(self, fields: dict, check: Callable[[list[dict]], None]) -> dict:
        """Args:
            fields: the record to add.
            check: raises to refuse the record; it sees every record under
                the lock the add holds, so parallel callers cannot pass a
                cap together.
        """
        with self.changed:
            check(self.listed())
            return self.add(fields)

    def get(self, item_id: str) -> dict | None:
        with self.changed:
            record = self.items.get(item_id)
            return None if record is None else dict(record)

    def shelf(self) -> Shelf:
        """Returns:
            The records in listed() order, sorted once per items mapping,
            which every write and note replaces.
        """
        with self.changed:
            if self.held.items is not self.items:
                self.held = Shelf(self.items)
            return self.held

    def rows(self) -> Rows:
        """Returns:
            The records of listed() as the one list every reader shares until
            a write or note, which keeps what derived() computes from it.
        """
        return self.shelf().rows

    def listed(self) -> list[dict]:
        """Returns:
            Every record, oldest created first, then by id: a list of the
            caller's own that holds the stored records themselves, which
            nobody can change.
        """
        return list(self.shelf().rows)

    def pending(self) -> list[dict]:
        return list(self.shelf().pending)

    def waiting(self, now: float) -> list[dict]:
        """Args:
            now: the current time in epoch seconds.

        Returns:
            The pending() records an answer may still show: all but those
            whose expires passed longer than LAPSE_WINDOW ago, which stay
            pending in the store.
        """
        return list(self.shelf().waiting(now))

    def earliest(self) -> float | None:
        """Returns:
            The epoch second the oldest record was created, None without one.
        """
        return self.shelf().earliest

    def copied(self, wanted: Callable[[dict], bool]) -> list[dict]:
        """Args:
            wanted: picks a stored record.

        Returns:
            Each picked record in listed() order, as listed() hands it out.
        """
        return [record for record in self.shelf().rows if wanted(record)]

    def transition(self, item_id: str, before: str, changes: dict) -> tuple[dict | None, bool]:
        with self.changed:
            record = self.items.get(item_id)
            if record is None:
                return None, False
            if record.get("status") != before:
                return dict(record), False
            updated = frozen({**record, **changes})
            self.write({**self.items, item_id: updated})
            self.moves += 1
            self.changed.notify_all()
            return dict(updated), True

    def decide(self, item_id: str, changes: dict) -> tuple[dict | None, bool]:
        return self.transition(item_id, "pending", {**changes, "decided": stamp()})

    def change(self, item_id: str, changes: dict) -> dict | None:
        with self.changed:
            record = self.items.get(item_id)
            if record is None:
                return None
            updated = frozen({**record, **changes})
            self.write({**self.items, item_id: updated})
            return dict(updated)

    def once(self, item_id: str, name: str, key: str, value: object) -> tuple[object, bool]:
        """Args:
            name: the record's field that maps keys to values, each set once.
            key: the key to set.
            value: what is stored under key unless a call stored a value
                there before.

        Returns:
            (the value stored under key, whether this call stored it), read
            and written under one lock; (None, False) for no record.
        """
        with self.changed:
            record = self.items.get(item_id)
            if record is None:
                return None, False
            held = record.get(name, {})
            if key in held:
                return held[key], False
            self.change(item_id, {name: {**held, key: value}})
            return value, True

    def note(self, item_id: str, changes: dict) -> dict | None:
        """Returns:
            The record with changes applied in memory only; the next write of
            any record stores them, a restart before it loses them.
        """
        with self.changed:
            record = self.items.get(item_id)
            if record is None:
                return None
            self.items = {**self.items, item_id: frozen({**record, **changes})}
            return dict(self.items[item_id])

    def keep(self, wanted: Callable[[dict], bool]) -> None:
        with self.changed:
            kept = {key: record for key, record in self.items.items() if wanted(record)}
            if len(kept) != len(self.items):
                self.write(kept)

    def remove(self, item_id: str) -> bool:
        with self.changed:
            if item_id not in self.items:
                return False
            self.write({key: value for key, value in self.items.items() if key != item_id})
            return True

    def wait(self, item_id: str, timeout: float) -> dict | None:
        with self.changed:
            if item_id not in self.items:
                return None
            self.changed.wait_for(lambda: self.items[item_id].get("status") != "pending", timeout)
            return dict(self.items[item_id])


class Archived(Ledger):
    def __init__(self, file: Path, settled: Callable[[dict, float], bool]) -> None:
        """Args:
            file: the JSON file every write replaces whole. It keeps the
                records that may still change; a settled one leaves it for
                the archive beside it, one JSON line each. In memory both
                are one ledger, so no reader sees where a record lies.
            settled: whether a record may leave file at that epoch second.
        """
        super().__init__(file)
        self.archive = file.with_name(f"{file.stem}-archive.jsonl")
        self.settled = settled
        data = self.archive.read_bytes() if self.archive.is_file() else b""
        self.length = data.rfind(b"\n") + 1
        stored = [json.loads(line, object_hook=frozen) for line in data[: self.length].splitlines()]
        self.moved: dict[str, dict] = {record["id"]: record for record in stored}
        self.items = {**self.moved, **self.items}

    def write(self, items: dict[str, dict]) -> None:
        """Args:
            items: every record. Only the last step, the replacing of file,
                changes what a restart finds: before it an archived record
                that changes or goes returns to file, which counts over the
                archive, and a settled one file holds is copied there. One
                that cannot be copied stays in file.
        """
        self.pull(items)
        self.settle(items)
        self.store({item_id: record for item_id, record in items.items() if item_id not in self.moved})
        self.items = items

    def pull(self, items: dict[str, dict]) -> None:
        kept = {item_id: record for item_id, record in self.moved.items() if items.get(item_id) is record}
        if len(kept) < len(self.moved):
            self.store({item_id: record for item_id, record in self.items.items() if item_id not in kept})
        elif self.length == (self.archive.stat().st_size if self.archive.is_file() else 0):
            return
        self.replace(kept)

    def settle(self, items: dict[str, dict]) -> None:
        now = time.time()
        ready = {item_id: record for item_id, record in items.items() if item_id not in self.moved and self.items.get(item_id) is record and self.settled(record, now)}
        try:
            self.append(ready)
        except OSError as error:
            print(f"{self.archive.name}: {len(ready)} records stay in {self.file.name}: {error}; the next write tries again, check the disk and the rights of {self.archive} if this repeats", file=sys.stderr, flush=True)

    def ordered(self) -> None:
        """Returns:
            Once the names in the folder are on the disk, so that a power cut
            keeps no later step of a write without the ones before it.
        """
        fd = os.open(self.archive.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def replace(self, records: dict[str, dict]) -> None:
        data = lines_of(records.values())
        self.ordered()
        write_atomic(self.archive, data)
        self.length, self.moved = len(data), records
        self.ordered()

    def append(self, records: dict[str, dict]) -> None:
        if not records:
            return
        data = lines_of(records.values())
        fd = os.open(self.archive, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with open(fd, "ab") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        self.ordered()
        self.length, self.moved = self.length + len(data), {**self.moved, **records}


class Sealed(Ledger):
    def __init__(self, file: Path, pages: Path, kind_name: str) -> None:
        """Args:
            pages: the folder holding each item's sealed clear patches and
                whole files.
            kind_name: review or ask; drop_sealed() deletes both files of an
                item there once it leaves pending.
        """
        super().__init__(file)
        self.pages = pages
        self.kind_name = kind_name

    def transition(self, item_id: str, before: str, changes: dict) -> tuple[dict | None, bool]:
        record, changed = super().transition(item_id, before, changes)
        if changed and record is not None and record.get("status") != "pending":
            drop_sealed(self.pages, self.kind_name, item_id)
        return record, changed


class Reviews(Sealed):
    def __init__(self, state: Path) -> None:
        (state / "pages").mkdir(exist_ok=True)
        super().__init__(state / "reviews.json", state / "pages", "review")
        for newest in {(review["worktree"], review["branch"]): review for review in self.pending()}.values():
            self.supersede(newest)

    def stored(self, review_id: str, suffix: str) -> Path:
        return self.pages / f"{review_id}{suffix}"

    def supersede(self, newest: dict) -> None:
        """Args:
            newest: the review that replaces every other pending review of
                its worktree and branch; each is set superseded, with
                superseded_by naming it.
        """
        for review in self.pending():
            if review["id"] != newest["id"] and (review["worktree"], review["branch"]) == (newest["worktree"], newest["branch"]):
                self.decide(review["id"], {"status": "superseded", "superseded_by": newest["id"]})

    def submit(self, fields: dict[str, str], page: bytes, files: list[dict], attached: dict[str, bytes]) -> dict:
        """Args:
            attached: further files written before the review shows, by
                suffix.
        """
        with self.changed:
            review_id = self.fresh()
            write_atomic(self.stored(review_id, ".html"), page)
            write_atomic(self.stored(review_id, ".json"), json.dumps({"files": files}).encode("utf-8"))
            for suffix, data in attached.items():
                write_atomic(self.stored(review_id, suffix), data)
            review = self.insert(review_id, {**fields, "files": len(files), "status": "pending", "decided": None})
            self.supersede(review)
            return review


class Marks:
    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()
        data = read_json(file)
        self.items: dict[str, dict] = data if isinstance(data, dict) else {}

    def put(self, key: str, mark: dict) -> None:
        with self.lock:
            self.items = {**self.items, key: mark}
            write_atomic(self.file, json.dumps(self.items, sort_keys=True).encode("utf-8"))

    def get(self, key: str) -> dict:
        with self.lock:
            return dict(self.items.get(key, {"until": 0.0, "pinned": False}))
