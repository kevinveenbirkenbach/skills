from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .clientload import limits
from .diffs import MOVED
from .errors import ToolError
from .records import read_json, read_jsonl, write_atomic

HUNK_HEAD = "@@"
HASH = re.compile(r"[0-9a-f]{64}")
OPERATOR = "operator"
OPENED_ASK = 5000
OPENED_KEPT = 50000
SEEN = "seen"
REJECTED = "rejected"
VERDICTS = {"approved": SEEN, "allowed": SEEN, "rejected": REJECTED, "denied": REJECTED}
BARE_KEYS = ("sha256", "note", "mode", "status", "additions", "deletions")
MODE_CHANGE = " => "
HEAD_STATUSES = ("A", "D", "R")
MARKS_FILE = "hunk-marks.json"
MARKS_CARDS = 200
MARKS_HASHES = 2 * OPENED_ASK
MARKS_KEPT = 50000
VERDICT_MARKS = ("fine", "flag")
CARD = re.compile(r"[\x21-\x7e]{1,256}")


def hunk_hashes(path: str, patch: str) -> list[str]:
    """Args:
        path: the file the patch belongs to.
        patch: its unified diff text; every line starting with @@ opens a hunk.

    Returns:
        One sha256 per hunk, in order, over the path and the hunk's lines
        without its @@ line.
    """
    hunks: list[list[str]] = []
    for line in patch.split("\n"):
        if line.startswith(HUNK_HEAD):
            hunks.append([])
        elif hunks:
            hunks[-1].append(line)
    return [hashlib.sha256("\n".join([path, *lines]).encode("utf-8")).hexdigest() for lines in hunks]


def hunks_of(diff: list[dict]) -> dict[str, list[str]]:
    """Args:
        diff: a card's files, each with path and an optional patch; a path
            listed twice raises ToolError.

    Returns:
        Per path its hunk_hashes(), then head_hash() for a file whose mode
        changes or whose status is one of HEAD_STATUSES; a file without a
        hunk (binary, mode, empty, withheld, unshown or a payload file) gets
        bare_hash() alone.
    """
    found = {}
    for entry in diff:
        if entry["path"] in found:
            raise ToolError(f"the diff lists {entry['path']} twice")
        hashes = hunk_hashes(entry["path"], entry.get("patch") or "")
        found[entry["path"]] = [*hashes, *([head_hash(entry)] if headed(entry) else [])] if hashes else [bare_hash(entry)]
    return found


def whole(entry: dict) -> bool:
    """Returns:
        Whether a file's hashes change with its content: a binary by its
        note (hub_limits.BINARY), any other one without a note, not moved
        from another path and with its patch or no changed line. A masked,
        withheld, unshown or moved file can change under the same hash.
    """
    if entry.get("note"):
        return limits.BINARY.fullmatch(entry["note"]) is not None
    return MOVED not in entry and (bool(entry.get("patch")) or not entry["additions"] + entry["deletions"])


def whole_hunks(diff: list[dict]) -> set[str]:
    """Returns:
        The hashes of hunks_of() of the whole() files of a card's diff.
    """
    found = {entry["path"] for entry in diff if whole(entry)}
    return {value for path, hashes in hunks_of(diff).items() if path in found for value in hashes}


def headed(entry: dict) -> bool:
    return MODE_CHANGE in (entry.get("mode") or "") or entry.get("status") in HEAD_STATUSES


def head_hash(entry: dict) -> str:
    """Returns:
        The sha256 hex over a file's path, status and mode.
    """
    return hashlib.sha256(json.dumps([entry["path"], entry.get("status"), entry.get("mode")]).encode("utf-8")).hexdigest()


def bare_hash(entry: dict) -> str:
    """Args:
        entry: a card file without a hunk.

    Returns:
        The sha256 hex over its path and what it carries of BARE_KEYS: a
        payload file's content sha256, a binary file's note with its change,
        size and whole content sha256 (hub_limits.BINARY), its mode, status
        and line counts. A too large, denied, external or withheld file
        carries only its note, mode, status and counts.
    """
    return hashlib.sha256(json.dumps([entry["path"], *(entry.get(key) for key in BARE_KEYS)]).encode("utf-8")).hexdigest()


def verdict_of(entry: list) -> dict:
    """Args:
        entry: a stored value: [time, card] as 179 wrote it, or [time, card,
            title, verdict].

    Returns:
        {verdict, at, card, title}; a 179 entry is a seen one without title.
    """
    at, card, *rest = entry
    return {"verdict": rest[1] if len(rest) > 1 else SEEN, "at": at, "card": card, "title": rest[0] if rest else ""}


def opened_store(file: Path) -> tuple[dict[str, dict[str, float]], int]:
    """Args:
        file: the opened store, one JSON object {operator: {hash: time}} per
            line, a later line winning; a store written whole is one line, a
            malformed line counts nothing.

    Returns:
        Per operator its hashes with the time each was opened, oldest first,
        its newest OPENED_KEPT kept; and how many entries the file holds
        beyond those, the ones a whole write would drop.
    """
    items: dict[str, dict[str, float]] = {}
    read = 0
    for row in read_jsonl(file):
        for operator, hashes in row.items():
            if isinstance(hashes, dict):
                own = items.setdefault(operator, {})
                for value, at in hashes.items():
                    if isinstance(value, str) and HASH.fullmatch(value) and isinstance(at, int | float) and not isinstance(at, bool):
                        own.pop(value, None)
                        own[value] = at
                        read += 1
    kept = {operator: dict(sorted(own.items(), key=lambda pair: pair[1])[-OPENED_KEPT:]) for operator, own in items.items()}
    return kept, read - sum(map(len, kept.values()))


def checked(**lists: object) -> None:
    """Args:
        lists: hunk hash lists by the name a ToolError names; each must hold
            at most OPENED_ASK sha256 hex digests.
    """
    for name, hashes in lists.items():
        if not isinstance(hashes, list) or len(hashes) > OPENED_ASK or not all(isinstance(value, str) and HASH.fullmatch(value) for value in hashes):
            raise ToolError(f"{name} must list at most {OPENED_ASK} sha256 hex digests")


class HunkMarks:
    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()
        data = read_json(file)
        self.cards: dict[str, dict] = {card: kept for card, kept in data.items() if isinstance(kept, dict) and type(kept.get("at")) in (int, float)} if isinstance(data, dict) else {}

    def held(self, key: str) -> tuple[set[str], dict[str, str]]:
        """Returns:
            The hunk hashes went over under key (marks_key()) and the verdicts
            its hashes hold, both empty for a key without marks.
        """
        own = self.cards.get(key, {})
        seen = own.get("seen")
        verdicts = own.get("verdicts")
        return {value for value in seen if isinstance(value, str)} if isinstance(seen, list) else set(), {value: verdict for value, verdict in verdicts.items() if verdict in VERDICT_MARKS} if isinstance(verdicts, dict) else {}

    def mark(self, operator: str, card: str, record: list[str], verdict: str, ask: list[str]) -> dict:
        """Args:
            operator: the principal whose marks these are (seen.OPERATOR
                without SSO); another operator's marks never answer.
            card: the id of the Match card the marks belong to.
            record: hunk hashes of its files that take verdict.
            verdict: SEEN marks them went over, one of VERDICT_MARKS sets
                their verdict, "" takes it back; a verdict never marks a hash
                went over, nor does taking it back unmark one.
            ask: hunk hashes whose marks the page wants.

        Returns:
            {"seen": the hashes of ask went over on card, in the order of ask,
            "verdicts": {hash: verdict} of ask}; a hash of another card or a
            changed hunk is not among them. A malformed card, verdict or list,
            or a card past MARKS_HASHES hashes of either kind, raises ToolError
            and writes nothing. Only a change writes, the store keeping the
            cards marked last, at most MARKS_CARDS of them holding at most
            MARKS_KEPT hashes together.
        """
        if not isinstance(card, str) or not CARD.fullmatch(card):
            raise ToolError("card must be a Match card id")
        if verdict not in (SEEN, "", *VERDICT_MARKS):
            raise ToolError(f"verdict must be {SEEN}, {' or '.join(VERDICT_MARKS)}, or empty")
        checked(record=record, ask=ask)
        key = marks_key(operator, card)
        with self.lock:
            seen, verdicts = self.held(key)
            before = (set(seen), dict(verdicts))
            if verdict == SEEN:
                seen.update(record)
            elif verdict:
                verdicts.update(dict.fromkeys(record, verdict))
            else:
                for value in record:
                    verdicts.pop(value, None)
            if max(len(seen), len(verdicts)) > MARKS_HASHES:
                raise ToolError(f"a card keeps at most {MARKS_HASHES} marked hunks of each kind")
            if (seen, verdicts) != before:
                fresh = {**{other: kept for other, kept in self.cards.items() if other != key}, key: {"at": time.time(), "seen": sorted(seen), "verdicts": verdicts}}
                self.cards = newest(sorted(fresh.items(), key=lambda pair: pair[1]["at"]))
                write_atomic(self.file, json.dumps(self.cards, sort_keys=True).encode("utf-8"))
            return {"seen": [value for value in ask if value in seen], "verdicts": {value: verdicts[value] for value in ask if value in verdicts}}

    def inherit(self, operator: str, card: str, earlier: Callable[[], dict[str, set[str]]]) -> None:
        """Args:
            operator: the principal whose marks these are.
            card: the id of the Match card the page asks for.
            earlier: finds its earlier versions, newest first, each with the
                hashes of card's hunks whose marks from there still hold;
                called without the lock, only while card holds no marks.

        Returns:
            Nothing, once a card without marks holds those of its newest
            earlier version with any (376 decision 7), of the hashes earlier
            names alone, so the marks never outgrow the card's own hunks.
        """
        key = marks_key(operator, card)
        if key in self.cards:
            return
        versions = earlier()
        with self.lock:
            found = next(((*self.held(before), hashes) for other, hashes in versions.items() if (before := marks_key(operator, other)) in self.cards), None)
            if found is None or key in self.cards:
                return
            seen, verdicts, hashes = found
            own = {"at": time.time(), "seen": sorted(seen & hashes), "verdicts": {value: verdict for value, verdict in verdicts.items() if value in hashes}}
            if own["seen"] or own["verdicts"]:
                self.cards = newest([*sorted(self.cards.items(), key=lambda pair: pair[1]["at"]), (key, own)])
                write_atomic(self.file, json.dumps(self.cards, sort_keys=True).encode("utf-8"))


def marks_key(operator: str, card: str) -> str:
    return f"{operator}\n{card}"


def newest(ordered: list[tuple[str, dict]]) -> dict[str, dict]:
    """Args:
        ordered: the marked cards, oldest first.

    Returns:
        The newest of them, at most MARKS_CARDS holding at most MARKS_KEPT
        hashes together; the newest card alone always fits (MARKS_HASHES).
    """
    sizes = [len(entry.get("seen") or []) + len(entry.get("verdicts") or {}) for _, entry in ordered]
    start = next((index for index in range(len(ordered)) if len(ordered) - index <= MARKS_CARDS and sum(sizes[index:]) <= MARKS_KEPT), len(ordered) - 1)
    return dict(ordered[start:])


class OpenedHunks:
    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()
        self.items, self.appended = opened_store(file)

    def opened(self, operator: str, record: list[str], ask: list[str]) -> list[str]:
        """Args:
            operator: the signed-in operator's principal, or OPERATOR without SSO.
            record: hunk hashes of a file the operator just opened in the Match
                detail view; only these hashes are stored, never a path or a
                hunk's text.
            ask: hunk hashes the page wants marked.

        Returns:
            The hashes of ask this operator has opened, record included, in the
            order of ask; a malformed hash or more than OPENED_ASK of either
            list raises ToolError. Each operator keeps its newest OPENED_KEPT.
            Only a record holding a hash the store lacks writes, one line
            appended (store()).
        """
        checked(record=record, ask=ask)
        with self.lock:
            own = self.items.setdefault(operator, {})
            if any(value not in own for value in record):
                now = time.time()
                for value in record:
                    own.pop(value, None)
                    own[value] = now
                for stale in list(own)[: max(0, len(own) - OPENED_KEPT)]:
                    del own[stale]
                self.store({operator: dict.fromkeys(record, now)}, len(record))
            return [value for value in ask if value in own]

    def store(self, line: dict[str, dict[str, float]], count: int) -> None:
        """Args:
            line: the hashes one record adds, {operator: {hash: time}}.
            count: how many it holds.
        """
        self.appended += count
        if self.appended > OPENED_KEPT:
            write_atomic(self.file, json.dumps(self.items, sort_keys=True).encode("utf-8"))
            self.appended = 0
            return
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write("\n" + json.dumps(line, sort_keys=True))


class SeenHunks:
    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()
        data = read_json(file)
        self.items: dict[str, list] = data if isinstance(data, dict) else {}
        self.marks = HunkMarks(file.with_name(MARKS_FILE))

    def decide(self, card: str, title: str, diff: list[dict], verdict: str) -> None:
        """Args:
            card: kind:id of the decided card.
            title: its title, which the page names in the fold tooltip.
            diff: its stored diff.
            verdict: SEEN for an accepted card, REJECTED for a rejected one; a
                seen hunk keeps its first acceptance, while a hunk that was only
                rejected takes the newest verdict.
        """
        now = time.time()
        with self.lock:
            fresh = {digest: [now, card, title, verdict] for entry in diff for digest in hunk_hashes(entry["path"], entry.get("patch") or "") if digest not in self.items or verdict_of(self.items[digest])["verdict"] == REJECTED}
            if not fresh:
                return
            self.items = {**self.items, **fresh}
            write_atomic(self.file, json.dumps(self.items, sort_keys=True).encode("utf-8"))

    def of(self, card: str, diff: list[dict]) -> dict[str, list[dict | None]]:
        """Returns:
            Per path of diff with a decided hunk, per hunk in order its
            verdict_of() by another card or None, from one lookup per hunk; a
            card never marks its own hunks.
        """
        found = {}
        for entry in diff:
            marks = []
            for digest in hunk_hashes(entry["path"], entry.get("patch") or ""):
                stored = self.items.get(digest)
                mark = None if stored is None else verdict_of(stored)
                marks.append(None if mark is None or mark["card"] == card else mark)
            if any(marks):
                found[entry["path"]] = marks
        return found
