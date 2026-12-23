from __future__ import annotations

import fcntl
import os
import re
from pathlib import Path
from types import ModuleType

CREATED_SECONDS = 10
STATUSES = ("waiting", "active")
DEAD, HELD, UNCLEAR = "dead", "held", "unclear"
GONE = "gone"
PROC = Path("/proc")
DEVICE = re.compile(r"(?<!\S)([0-9a-f]+):([0-9a-f]+):(\d+)(?!\S)")


def tagged(queue: ModuleType, tag: object) -> bool:
    return isinstance(tag, str) and bool(queue.TAG.fullmatch(tag))


def key(info: os.stat_result) -> tuple[int, int, int]:
    return os.major(info.st_dev), os.minor(info.st_dev), info.st_ino


def lock_lines(root: Path) -> set[tuple[int, int, int]] | None:
    """Returns:
        The (device major, minor, inode) of every line of locks below root,
        a /proc; None where it cannot be read or a line names not exactly one.
    """
    try:
        lines = (root / "locks").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None
    found = [DEVICE.findall(line) for line in lines]
    if any(len(names) != 1 for names in found):
        return None
    return {(int(major, 16), int(minor, 16), int(inode)) for [(major, minor, inode)] in found}


def holders(queue: ModuleType) -> set[tuple[int, int, int]] | None:
    """Returns:
        lock_lines of PROC, read under a shared flock of this process on
        <root>/holds; None unless they show that flock.
    """
    root, nofollow = queue.watch.ROOT, queue.nofollow
    try:
        fd = nofollow.directory(root, nofollow.parts_below(root, queue.HOLDS), False)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        found = lock_lines(PROC)
        return found if found is not None and key(os.fstat(fd)) in found else None
    except OSError:
        return None
    finally:
        os.close(fd)


def lock_file(queue: ModuleType, tag: object) -> tuple[int, int, int] | str | None:
    """Returns:
        HELD where a flock on the lock file of tag would block, GONE where it
        is missing, else its key; None for no lock tag or a file that cannot
        be opened, is no regular file with one link or changed more than
        CREATED_SECONDS away from its tag's time.
    """
    if not tagged(queue, tag):
        return None
    try:
        fd = queue.nofollow.open_below(queue.watch.ROOT, queue.HOLDS / f"{tag}.lock", os.O_RDONLY, 0)
    except FileNotFoundError:
        return GONE
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return HELD
    except OSError:
        return None
    finally:
        os.close(fd)
    made = abs(info.st_ctime_ns - int(tag.split("-")[1])) <= CREATED_SECONDS * 1_000_000_000
    return key(info) if made else None


def judge(queue: ModuleType, jobs: list[dict]) -> dict[str, list[dict]]:
    """Args:
        queue: queue.py of kvb-org-queue, here and in every function of this
            file: it names the council root, the lock folder and the shape
            of a lock tag.
        jobs: sound() entries of its store.

    Returns:
        The jobs by verdict: DEAD, HELD or UNCLEAR.
    """
    files = {job["lock"]: lock_file(queue, job["lock"]) for job in jobs}
    found = holders(queue)
    groups: dict[str, list[dict]] = {DEAD: [], HELD: [], UNCLEAR: []}
    for job in jobs:
        name = files[job["lock"]]
        if name == HELD or (found is not None and name in found):
            groups[HELD].append(job)
        else:
            groups[UNCLEAR if found is None or name is None else DEAD].append(job)
    return groups


def sound(entry: object) -> bool:
    return (isinstance(entry, dict) and all(isinstance(entry.get(field), str) for field in ("id", "status", "kind", "lock"))
            and entry["status"] in STATUSES)


def snapshot(queue: ModuleType) -> tuple[dict[str, list[dict]], int]:
    """Returns:
        (the jobs of the queue by verdict, the number of malformed entries).
    """
    with queue.store() as data:
        jobs = [entry for entry in data["entries"] if sound(entry)]
        groups = judge(queue, jobs)
    return groups, len(data["entries"]) - len(jobs)
