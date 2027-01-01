from __future__ import annotations

import contextlib
import fcntl
import json
import os
import stat
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

from kvbq_common import (
    AFFINITY,
    BELL,
    CLAIM_SECONDS,
    HANDOVER,
    HOLDS,
    LOCK,
    LOG,
    LOG_NAME,
    LOG_SECONDS,
    LOG_SUFFIX,
    LOG_TEMP,
    LOGS,
    PINS,
    STORE,
    TAG,
    TEMP_SECONDS,
    cores,
    fail,
    nofollow,
    sibling,
    watch,
)


def identity(pid: int) -> str | None:
    """Name a live process by its start time, so a reused pid does not match.

    Args:
      pid: the process id.

    Returns:
      The start time from /proc, `running` where /proc is unreadable, None for
      a gone or zombie process.
    """
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
    except OSError:
        return "running"
    return None if fields[0] == "Z" else fields[19]


def alive(pid: int | None, start: str | None) -> bool:
    return pid is not None and start is not None and identity(pid) == start


def seen_by(entry: dict) -> list[int]:
    """Returns:
        The cores the hold of entry may run on, fewer than the machine has
        where a pinned job started it: those of its process now, else, for a
        hold this process cannot tell by its pid, as in another PID
        namespace, the AFFINITY it stored, and every core of the machine for
        one that stored none. cores.online() for a job without a hold.
    """
    if "pid" not in entry:
        return cores.online()
    if alive(entry["pid"], entry["pid_start"]):
        with contextlib.suppress(ProcessLookupError):
            its = os.sched_getaffinity(entry["pid"])
            return cores.online() if its == os.sched_getaffinity(0) else sorted(its)
    kept = entry.get(AFFINITY)
    told = isinstance(kept, list) and kept and all(isinstance(core, int) for core in kept)
    return kept if told else sorted(watch.core_times())


def held(tag: object) -> bool:
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        return False
    path = HOLDS / f"{tag}.lock"
    try:
        fd = nofollow.open_below(watch.ROOT, path, os.O_RDONLY, 0)
    except FileNotFoundError:
        return False
    with open(fd, encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    for left in (path, HOLDS / f"{tag}{BELL}"):
        with contextlib.suppress(FileNotFoundError):
            nofollow.unlink(watch.ROOT, left)
    return False


@contextlib.contextmanager
def holding() -> Iterator[tuple[str, int]]:
    tag = f"{os.getpid()}-{time.time_ns()}"
    path = HOLDS / f"{tag}.lock"
    with nofollow.locked(watch.ROOT, path, 0o600, None) as handle:
        try:
            yield tag, handle.fileno()
        finally:
            with contextlib.suppress(OSError):
                nofollow.unlink(watch.ROOT, path)


def living(entry: dict) -> bool:
    kept = sibling("quarantine").kept(entry, time.time())
    if kept is not None:
        return kept
    if "lock" in entry:
        return held(entry["lock"])
    return alive(entry["pid"], entry["pid_start"]) or (entry["status"] == "active" and alive(entry["child"], entry["child_start"]))


def prune(entries: list[dict]) -> list[dict]:
    """Returns:
        The entries a living holder keeps; each other one's job log is
        removed (drop_log()).
    """
    kept = []
    for entry in entries:
        if living(entry):
            kept.append(entry)
        else:
            drop_log(entry)
    return kept


def log_path(name: str) -> Path:
    return LOGS / f"{name}{LOG_SUFFIX}"


def drop_log(entry: dict) -> None:
    """Args:
        entry: a queue entry; the log its LOG key names is removed, never
            followed; a name LOG_NAME does not match fully stays untouched.
    """
    name = entry.get(LOG)
    if isinstance(name, str) and LOG_NAME.fullmatch(name):
        with contextlib.suppress(OSError):
            nofollow.unlink(watch.ROOT, log_path(name))


def sweep_logs(entries: list[dict], now: float, age: float = LOG_SECONDS) -> int:
    """Args:
        entries: the queue's entries; the logs they name stay.
        now: epoch seconds.
        age: policy.log_age_hours in seconds, LOG_SECONDS by default.

    Returns:
        How many logs were removed: every regular file of LOGS named
        <LOG_NAME>LOG_SUFFIX that no entry names and nobody wrote for
        age, and every temp file of JobLog.renew() (LOG_TEMP) a
        killed copier left, once nobody wrote it for TEMP_SECONDS; a link
        or another kind of file stays.
    """
    named = {entry.get(LOG) for entry in entries if isinstance(entry, dict)}
    try:
        fd = nofollow.directory(watch.ROOT, nofollow.parts_below(watch.ROOT, LOGS), False)
    except OSError:
        return 0
    try:
        return sum(swept(fd, file, named, now, age) for file in os.listdir(fd))
    finally:
        os.close(fd)


def swept(fd: int, file: str, named: set, now: float, age: float) -> bool:
    """Returns:
        Whether sweep_logs() removed file of the LOGS directory fd, a log
        nobody wrote for age seconds.
    """
    name = file.removesuffix(LOG_SUFFIX)
    temp = LOG_TEMP.fullmatch(file) is not None
    if not temp and (name == file or not LOG_NAME.fullmatch(name) or name in named):
        return False
    with contextlib.suppress(OSError):
        info = os.stat(file, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISREG(info.st_mode) and now - info.st_mtime > (TEMP_SECONDS if temp else age):
            os.unlink(file, dir_fd=fd)
            return True
    return False


def unreadable() -> NoReturn:
    fail(f"{STORE} is not valid JSON; move it aside to start over")


def store_text() -> str | None:
    try:
        return STORE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except ValueError:
        unreadable()


def parsed(text: str | None) -> dict:
    if text is None:
        return {"seq": 0, "entries": []}
    try:
        return json.loads(text)
    except ValueError:
        unreadable()


def read_store() -> dict:
    return parsed(store_text())


@contextlib.contextmanager
def store() -> Iterator[dict]:
    watch.ROOT.mkdir(parents=True, exist_ok=True)
    with nofollow.locked(watch.ROOT, LOCK, 0o600, None):
        kept = store_text()
        data = parsed(kept)
        yield data
        text = json.dumps(data, indent=1, sort_keys=True)
        if text != kept:
            nofollow.replace(watch.ROOT, STORE, text, 0o600)


def enqueue(fields: dict) -> dict:
    """Returns:
        The entry of fields; a hold that hand_over() left for the installed
        code at most CLAIM_SECONDS before, of the same pid, session and
        command, keeps its id, seq, enqueue time and PINS (override, move,
        jump, barrier, parking).
    """
    with store() as data:
        kept = {pid: h for pid, h in data.get(HANDOVER, {}).items() if fields["enqueued"] - h["at"] <= CLAIM_SECONDS}
        mine = kept.pop(str(fields["pid"]), None)
        if mine is not None and (mine["session"], mine["cmd"]) == (fields["session"], fields["cmd"]):
            entry = {**fields, **{key: mine[key] for key in ("id", "seq", "enqueued", *PINS) if key in mine}}
        else:
            data["seq"] += 1
            entry = {"id": f"{fields['kind']}-{data['seq']}", "seq": data["seq"], **fields}
        data[HANDOVER] = kept
        data["entries"].append(entry)
    return entry


def hand_over(entry_id: str) -> None:
    with store() as data:
        for entry in [e for e in data["entries"] if e["id"] == entry_id]:
            data["entries"].remove(entry)
            data.setdefault(HANDOVER, {})[str(entry["pid"])] = {
                **{key: entry[key] for key in ("id", "seq", "enqueued", "session", "cmd", *PINS) if key in entry}, "at": time.time(),
            }


def handed_down(pid: int) -> None:
    """Args:
        pid: of the hold before parted() made this process its keeper. A
            version without a keeper left its hand_over() under that pid,
            which goes on under this one, so enqueue() finds it.
    """
    if str(pid) not in read_store().get(HANDOVER, {}):
        return
    with store() as data:
        left = data.get(HANDOVER, {})
        if str(pid) in left:
            left[str(os.getpid())] = left.pop(str(pid))


def update(entry_id: str, **fields: object) -> None:
    with store() as data:
        for entry in data["entries"]:
            if entry["id"] == entry_id:
                entry.update(fields)


def leave(entry_id: str) -> None:
    with store() as data:
        data["entries"] = [e for e in data["entries"] if e["id"] != entry_id]
