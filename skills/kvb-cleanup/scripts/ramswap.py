#!/usr/bin/env python3
"""What fills RAM and swap, and which old scratch on the RAM disk may go.

Args:
    report: print used swap, who holds it and the old scratch; changes nothing.
    expire: delete the scratch report offers, each entry looked at again right
        before, and print what went and what stayed. Refused in a sandbox,
        which hides the processes that may still use an entry.

    Old scratch is an own entry of /tmp, of /tmp/claude-<uid> or of a project
    folder there (one folder per session) of LEAST bytes or more that nobody
    read or wrote for DAYS days the machine was awake, and only where /tmp is
    a RAM disk: its files fill RAM and swap, so deleting them frees both at
    once and needs no root. Kept with the reason: a repository, a socket, a
    mount, what a process of this user holds open, runs, has loaded or was
    started with, the folder of a session that is open, what a task of the
    register names that has not ended, and what cannot be read or deleted
    whole. Where /tmp is mounted noatime nobody notes a reading, so only the
    folder of a session that has ended may go. A folder that only a container
    uses is not seen.

Exit codes:
    0 done, 1 an entry could not be deleted, 2 usage error, no register to
    ask, or expire in a sandbox.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import stat
import sys
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"))
import councilroot
import nofollow

DAYS = 2
LEAST = 1 << 20
HOLDERS = 5
SHOWN = 5
ENDED = ("done", "stopped", "stale")
SYSTEM = re.compile(r"\..*|(systemd-private|ssh|tmux|snap|dbus)-.*")
UNIT = re.compile(r"^app-(gnome-)?|(-\d+)?\.(scope|service|slice)$")
EVERY_PROCESS = "pid:[4026531836]"
SESSION = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
UNNOTED = "noatime"
AGAIN = 30


class Host(NamedTuple):
    """Args:
        tmp: the temp folder of the host.
        mounts: the mount table that says whether tmp is a RAM disk.
        proc: the process folder.
        groups: the root of the control groups.
        register: the rasci.json of the kvb-org-rasci skill.
        sessions: the folder where Claude Code names every open session.
    """

    tmp: Path
    mounts: Path
    proc: Path
    groups: Path
    register: Path
    sessions: Path


class Entry(NamedTuple):
    """Args:
        used: when somebody last read or wrote a file of it, epoch seconds.
        kept: why it stays, empty for one that may go.
    """

    path: Path
    size: int
    used: float
    kept: str


def host() -> Host:
    return Host(Path("/tmp"), Path("/proc/self/mounts"), Path("/proc"), Path("/sys/fs/cgroup"), councilroot.root() / "rasci.json", Path.home() / ".claude" / "sessions")  # nocheck: security.temp-path -- the RAM disk itself is the subject


def on_ram(here: Host) -> list[str]:
    """Returns:
        The mount options of tmp where it is a RAM disk, else none.
    """
    rows = (line.split() for line in here.mounts.read_text(encoding="utf-8").splitlines())
    found = [row[3].split(",") for row in rows if row[1:3] == [str(here.tmp), "tmpfs"]]
    return found[-1] if found else []


def asleep() -> float:
    """Returns:
        The seconds this machine was suspended since its start; nobody could
        use anything meanwhile, so they never make an entry old.
    """
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def sees_all(proc: Path) -> bool:
    """Returns:
        Whether proc shows every process of the machine; a sandbox has a
        process space of its own.
    """
    return os.readlink(proc / "self" / "ns" / "pid") == EVERY_PROCESS


def lost(error: OSError) -> None:
    raise error


def inside(path: Path) -> Iterator[str]:
    """Returns:
        path and everything below it, never through a symlink.

    Raises:
        OSError: a folder cannot be read.
    """
    yield str(path)
    if path.is_dir() and not path.is_symlink():
        for folder, folders, names in os.walk(path, onerror=lost):
            yield from (os.path.join(folder, name) for name in (*folders, *names))


def reason(path: str, mode: int) -> str:
    folder, name = os.path.split(path)
    if name == ".git" or (name == "objects" and os.path.isfile(os.path.join(folder, "HEAD"))):
        return "holds a repository"
    if stat.S_ISDIR(mode) and not os.access(path, os.W_OK | os.X_OK):
        return "holds a folder that is closed to deleting"
    return "holds a socket" if stat.S_ISSOCK(mode) or stat.S_ISFIFO(mode) else ""


def looked(path: Path, fresh: float) -> Entry:
    """Args:
        fresh: from when on an entry counts as used; the first such file ends
            the look, so the size of a used entry is not its whole size.
    """
    size, used, kept = 0, 0.0, ""
    try:
        disk = path.parent.lstat().st_dev
        for one in inside(path):
            found = os.lstat(one)
            if found.st_dev != disk:
                return Entry(path, size, used, "holds a mount")
            size += found.st_blocks * 512
            read = found.st_atime if stat.S_ISREG(found.st_mode) else 0.0
            used = max(used, found.st_mtime, found.st_ctime, read)
            if used >= fresh:
                break
            kept = kept or reason(one, found.st_mode)
    except OSError as error:
        return Entry(path, size, used, f"cannot be read whole: {error.strerror}")
    return Entry(path, size, used, kept)


def busy(here: Host) -> str:
    """Returns:
        Every path below tmp and every session a process of this user holds
        open, runs, stands in, has loaded or was started with, as one text;
        never printed, because a command line can hold a secret.
    """
    found = []
    for pattern in ("[0-9]*/fd/*", "[0-9]*/cwd", "[0-9]*/exe"):
        for link in here.proc.glob(pattern):
            with contextlib.suppress(OSError):
                found.append(os.readlink(link))
    for files in (here.proc.glob("[0-9]*/maps"), here.proc.glob("[0-9]*/cmdline"), here.sessions.glob("*.json")):
        for file in files:
            with contextlib.suppress(OSError):
                found += re.split(r"[\0\n]", file.read_text(encoding="utf-8", errors="surrogateescape"))
    return "\n".join(text for text in found if str(here.tmp) in text or SESSION.search(text))


def claimed(register: Path) -> str:
    """Returns:
        The tasks of the register that have not ended, as one text.

    Raises:
        OSError, ValueError: nobody can ask the register.
    """
    tasks = json.loads(register.read_text(encoding="utf-8")).values()
    return "\n".join(json.dumps(task, ensure_ascii=False) for task in tasks if task.get("status") not in ENDED)


def mine(path: Path) -> bool:
    try:
        return path.lstat().st_uid == os.getuid()
    except OSError:
        return False


def places(tmp: Path) -> list[Path]:
    """Returns:
        Every own entry that is judged as one: those of tmp and of this
        user's agent folder, and below a project folder one per session.
    """
    agents = tmp / f"claude-{os.getuid()}"
    projects = sorted(agents.glob("-*")) if agents.is_dir() else []
    single = [path for folder in (tmp, agents, *projects) if folder.is_dir() for path in folder.iterdir()]
    return [path for path in single if path != agents and path not in projects and not SYSTEM.fullmatch(path.name) and mine(path)]


def old(here: Host, now: float) -> list[Entry]:
    """Returns:
        The large entries nobody used for DAYS days, the largest first, each
        with the reason when it stays; none where tmp is no RAM disk.
    """
    if not on_ram(here):
        return []
    before = fresh(now)
    entries = [entry for path in places(here.tmp) if (entry := looked(path, before)).size >= LEAST and entry.used < before]
    known = asked(here)
    return sorted((judged(entry, known) for entry in entries), key=lambda entry: -entry.size)


def fresh(now: float) -> float:
    return now - DAYS * 86400 - asleep()


class Known(NamedTuple):
    """Args:
        tasks: claimed() of the register.
        used: busy() of the host.
        noted: whether the RAM disk notes a reading.
    """

    tasks: str
    used: str
    noted: bool


def asked(here: Host) -> Known:
    return Known(claimed(here.register), busy(here), UNNOTED not in on_ram(here))


def judged(entry: Entry, known: Known) -> Entry:
    session = entry.path.name if SESSION.fullmatch(entry.path.name) else ""
    named_there = re.compile(rf"{re.escape(str(entry.path))}(?![\w.-])" + (f"|{session}" if session else ""))
    if entry.kept:
        return entry
    if named_there.search(known.used):
        return entry._replace(kept="a running process uses it")
    if named_there.search(known.tasks):
        return entry._replace(kept="a task that has not ended names it")
    if not (known.noted or session):
        return entry._replace(kept=f"nobody knows whether it is read: {UNNOTED}")
    return entry


def named(folder: Path) -> str:
    if folder.name.startswith("docker-"):
        return "container"
    return UNIT.sub("", folder.name.replace("\\x2d", "-")).split("@")[0].rsplit(".", 1)[-1]


def number(folder: Path) -> int:
    try:
        return int((folder / "memory.swap.current").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0


def below(folder: Path) -> list[Path]:
    """Returns:
        The control groups inside of one, none when it ended meanwhile.
    """
    try:
        return [child for child in folder.iterdir() if child.is_dir()]
    except OSError:
        return []


def holders(groups: Path) -> list[str]:
    """Returns:
        The HOLDERS programs with the most swap, each as "name 1.2 GB": per
        control group what its children do not hold. Files on the RAM disk
        count for the program that wrote them.
    """
    found: Counter[str] = Counter()
    for reading in groups.rglob("memory.swap.current"):
        folder = reading.parent
        own = number(folder) - sum(map(number, below(folder)))
        found[named(folder)] += max(0, own)
    return [f"{name} {swap / (1 << 30):.1f} GB" for name, swap in found.most_common(HOLDERS) if swap >= LEAST]


def gone(tmp: Path, path: Path) -> bool:
    """Returns:
        Whether path below tmp was deleted; a folder on the way that is a
        link by now stops it.
    """
    try:
        folder = nofollow.directory(tmp, path.relative_to(tmp).parts[:-1], False)
        try:
            if stat.S_ISDIR(os.lstat(path.name, dir_fd=folder).st_mode):
                shutil.rmtree(path.name, dir_fd=folder)
            else:
                os.unlink(path.name, dir_fd=folder)
        finally:
            os.close(folder)
    except OSError as error:
        print(f"failed {path}: {error.strerror}", file=sys.stderr)
        return False
    return True


def stays(listed: Entry, known: Known, now: float) -> str:
    """Returns:
        Why an entry of the list stays after all, "" when it may go: it is
        looked at once more, because somebody may have taken it up since the
        list was made.
    """
    if listed.kept:
        return listed.kept
    again = judged(looked(listed.path, fresh(now)), known)
    return "used a moment ago" if not again.kept and again.used != listed.used else again.kept


def expire(here: Host, now: float) -> int:
    """Returns:
        The exit code. Each entry is judged by stays() right before it goes;
        the processes are asked again every AGAIN seconds, as asking takes
        long.
    """
    if not sees_all(here.proc):
        print("ramswap: a sandbox hides the processes that may use an entry; run expire on the host", file=sys.stderr)
        return 2
    freed, went, failed, at, known = 0, 0, False, 0.0, None
    for listed in old(here, now):
        if known is None or time.monotonic() - at > AGAIN:
            known, at = asked(here), time.monotonic()
        why = stays(listed, known, now)
        if why:
            print(f"kept    {listed.size >> 20:6} MiB  {listed.path}: {why}")
        elif gone(here.tmp, listed.path):
            freed, went = freed + listed.size, went + 1
            print(f"deleted {listed.size >> 20:6} MiB  {listed.path}")
        else:
            failed = True
    print(f"deleted {went} entries, {freed >> 20} MiB of RAM and swap")
    return 1 if failed else 0


def report(here: Host, now: float) -> int:
    entries, programs = old(here, now), holders(here.groups)
    print(f"swap held by: {', '.join(programs) if programs else 'nobody'}")
    for entry in entries:
        print(f"{'keep' if entry.kept else 'old ':4} {entry.size >> 20:6} MiB {(now - entry.used) / 86400:5.1f} days  {entry.path}{f': {entry.kept}' if entry.kept else ''}")
    going = [entry.size for entry in entries if not entry.kept]
    print(f"{len(going)} old entries, {sum(going) >> 20} MiB of RAM and swap{'' if sees_all(here.proc) else '; run in a sandbox, so a process may still use one'}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Show what fills RAM and swap and delete old scratch on the RAM disk.")
    parser.add_argument("command", choices=("report", "expire"))
    chosen = {"report": report, "expire": expire}[parser.parse_args(argv).command]
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        return chosen(host(), time.time())
    except (OSError, ValueError) as error:
        print(f"ramswap: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
