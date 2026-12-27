from __future__ import annotations

import math
from collections.abc import Callable

QUARANTINED = "quarantined"
KEEP_SECONDS = 3600.0
ID = "quarantined-"
KIND = "quarantined"
REASON = "quarantined, its room stays booked: "
LABEL = "posted the quarantine of "
SHOWN = 64


def number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def text(value: object) -> bool:
    return isinstance(value, str)


def anything(_value: object) -> bool:
    return True


def optional(check: Callable[[object], bool]) -> Callable[[object], bool]:
    return lambda value: value is None or check(value)


def status(value: object) -> bool:
    return value in ("waiting", "active")


SCHEMA: dict[str, Callable[[object], bool]] = {
    "id": text, "seq": whole, "kind": text, "task": text, "need_gb": number, "hotfix": anything, "workdir": text,
    "session": text, "name": text, "status": status, "enqueued": number, "granted": optional(number), "cmd": text,
    "pid": optional(whole), "pid_start": optional(text), "child": optional(whole), "child_start": optional(text),
}
FILL = {"seq": 0, "kind": KIND, "task": "", "need_gb": 0, "workdir": "", "session": "", "name": "", "cmd": ""}


def fault(entry: object) -> str | None:
    """Returns:
        What keeps the evaluation from reading entry: `no object`, else each
        SCHEMA key it lacks (`<key> missing`) or holds in another shape and
        a lock that is no string (`<key> malformed`); None for a sound entry.
    """
    if not isinstance(entry, dict):
        return "no object"
    found = [f"{key} {'malformed' if key in entry else 'missing'}" for key, check in SCHEMA.items() if not (key in entry and check(entry[key]))]
    found += [] if text(entry.get("lock", "")) else ["lock malformed"]
    return ", ".join(found) or None


def named(entry: object) -> str:
    """Returns:
        `entry <id>` and ` of <name or session>` of entry, each cut to SHOWN
        characters, `an entry without an id` in place of a missing id.
    """
    raw = entry if isinstance(entry, dict) else {}
    holder = next((raw[key] for key in ("name", "session") if text(raw.get(key))), None)
    who = f"entry {raw['id'][:SHOWN]}" if text(raw.get("id")) else "an entry without an id"
    return who if holder is None else f"{who} of {holder[:SHOWN]}"


def stand_in(entry: object, seq: int, now: float, aliases: str) -> dict:
    """Args:
        entry: a broken entry (fault()).
        seq: the store's seq it is numbered by.
        now: epoch seconds of the pass.
        aliases: the key of the aliases the holder stored; the stand-in keeps
            a list of strings there, else none.

    Returns:
        The active entry that books the room of entry in its place: its
        other keys as they are, each SCHEMA key it holds sound, FILL or
        None for the rest, a lock only when it is a string, enqueued and
        granted at now unless it held them, the id ID<seq>, reason and
        trace REASON plus named() and fault(), and QUARANTINED {since: now,
        posted: False, entry: entry, text: that reason}.
    """
    raw = entry if isinstance(entry, dict) else {}
    kept = {key: value for key, value in raw.items() if key not in SCHEMA and key != "lock"}
    sound = {key: raw[key] if key in raw and check(raw[key]) else FILL.get(key) for key, check in SCHEMA.items()}
    line = f"{REASON}{named(entry)}: {fault(entry)}"
    shown = raw.get(aliases)
    return {
        **kept, **sound, **({"lock": raw["lock"]} if text(raw.get("lock")) else {}),
        aliases: shown if isinstance(shown, list) and all(map(text, shown)) else [], "id": f"{ID}{seq}", "status": "active",
        "enqueued": sound["enqueued"] if sound["enqueued"] is not None else now, "granted": sound["granted"] if sound["granted"] is not None else now,
        "reason": line, "trace": [line], QUARANTINED: {"since": now, "posted": False, "entry": entry, "text": line},
    }


def sound(data: object, now: float, aliases: str) -> list[dict]:
    """Args:
        data: the queue store under its lock; each entry fault() finds
            broken gives way to its stand_in(), numbered by the store's seq
            one up.
        now: epoch seconds of the pass.
        aliases: the key of the aliases the holder stored (stand_in()).

    Returns:
        The store's entries; [] for a store without an entry list or a
        whole seq, which stays as it is.
    """
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list) or not whole(data.get("seq")):
        return []
    for index, entry in enumerate(data["entries"]):
        if fault(entry) is not None:
            data["seq"] += 1
            data["entries"][index] = stand_in(entry, data["seq"], now, aliases)
    return data["entries"]


def posts(entries: list[dict], prefix: str) -> list[tuple[str, list[str]]]:
    """Returns:
        [(LABEL plus its id, the radio.py argv of one security message: prefix
        and its text)] for each stand-in of the sound() entries not posted
        yet, each now marked posted.
    """
    found = []
    for entry in entries:
        record = entry.get(QUARANTINED)
        if isinstance(record, dict) and record.get("posted") is False:
            record["posted"] = True
            found.append((LABEL + entry["id"], ["send", "security", prefix + record["text"]]))
    return found


def sent(failed: list[str], store: Callable) -> None:
    """Args:
        failed: the labels whose send failed; each stand-in posts() marked
            for one of them counts as not posted again.
        store: the queue store's context manager, entered only for a failure.
    """
    if not failed:
        return
    with store() as data:
        for entry in data["entries"]:
            if isinstance(entry, dict) and isinstance(entry.get(QUARANTINED), dict) and LABEL + str(entry.get("id")) in failed:
                entry[QUARANTINED]["posted"] = False


def kept(entry: dict, now: float) -> bool | None:
    """Returns:
        For a stand-in without a readable pid (no lock, no pid or child with
        its start), whether less than KEEP_SECONDS passed since its
        quarantine; None for every other entry, whose pids decide.
    """
    record = entry.get(QUARANTINED)
    if not isinstance(record, dict) or "lock" in entry:
        return None
    if None not in (entry["pid"], entry["pid_start"]) or None not in (entry["child"], entry["child_start"]):
        return None
    return now - record["since"] < KEEP_SECONDS
