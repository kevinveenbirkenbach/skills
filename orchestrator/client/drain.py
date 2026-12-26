"""Args:
    set <approvals> <state> <pid>: the install <pid> takes the drain flag,
        <approvals>/FLAG; exit 1 while another live install holds it.
    clear <approvals> <state> <pid>: drops the flag while <pid> holds it.
    wait <approvals> <state> <pid>: waits until no hub row runs (survey()),
        naming the rows it waits for; exit 1 once <pid> no longer holds the
        flag or after LIMIT seconds.
    swap <approvals> <state> <pid>: writes the restart request
        <approvals>/SWAP and names the rows the runner holds; exit 1 without
        one, which leaves the restart to the install.
    <approvals> is the folder of the runner's replay store, which the hub
    container never mounts and which holds the flag, the request and the
    stamps (STAMPS); <state> the hub state dir holding MARKERS.

Returns:
    The runner drain of requirement 304, for orchestrator.sh install and
    runner.py: while a live install holds the flag the runner claims no job
    and runner-row starts no row the queue grants; rows that run end and
    keep their result; rows waiting in the queue stay held and do not delay
    the install.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import verifier

FLAG = "runner-drain.json"
SWAP = "runner-restart.json"
STAMPS = "runner-stamps"
MARKERS = "runner-jobs"
LEGACY = "runner-job.json"
MARKED = re.compile(r"[A-Za-z0-9_-]{1,64}")
LIMIT = 14400.0
POLL = 1.0
DRAINING = "draining"
SWAPPING = "swapping"
FLAG_ENV = "KVB_ROW_DRAIN"
STAMP_ENV = "KVB_ROW_STAMP"
UNREAD = object()


def stat_of(pid: int) -> list[str] | None:
    """Returns:
        The fields of /proc/<pid>/stat after its command name, the state
        first; None once pid is gone.
    """
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
    except (OSError, IndexError, ValueError):
        return None


def started(pid: int) -> int | None:
    """Returns:
        When pid started, in clock ticks after boot; None once it is gone.
    """
    fields = stat_of(pid)
    return int(fields[19]) if fields and len(fields) > 19 else None


def lineage(pid: int) -> set[int]:
    """Returns:
        pid and every live process above it.
    """
    found: set[int] = set()
    while pid > 1 and pid not in found:
        found.add(pid)
        fields = stat_of(pid)
        if not fields or len(fields) < 2:
            break
        pid = int(fields[1])
    return found


def alive(pid: object) -> bool:
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def read(name: str | Path, folder: int | None = None) -> object:
    """Args:
        name: the file, relative to folder or a path.
        folder: an open directory, or None.

    Returns:
        The JSON in the regular file; None when it is missing; UNREAD when
        it is a link, too large or no JSON.
    """
    try:
        return json.loads(verifier.read_regular(name, folder))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return UNREAD


def present(folder: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def holder(folder: int, now: float) -> dict | None:
    """Args:
        folder: the open folder of the flag.
        now: epoch seconds.

    Returns:
        The flag, {pid, start, at}, while it holds: its install pid runs
        with the start it names and at lies less than LIMIT seconds back. A
        flag that is no such JSON holds until LIMIT seconds after it was
        written, as {pid: None, start: None, at}. None without a flag or for
        a stale one.
    """
    try:
        written = os.stat(FLAG, dir_fd=folder, follow_symlinks=False).st_mtime
    except FileNotFoundError:
        return None
    flag = read(FLAG, folder)
    if not isinstance(flag, dict) or type(flag.get("pid")) is not int or type(flag.get("start")) is not int or type(flag.get("at")) not in (int, float):
        return {"pid": None, "start": None, "at": written} if now - written < LIMIT else None
    return flag if now - flag["at"] < LIMIT and started(flag["pid"]) == flag["start"] else None


@contextlib.contextmanager
def locked(approvals: Path, create: bool) -> Iterator[int]:
    """Args:
        approvals: the flag's folder; verifier.private_dir() refuses it
            unless it is this uid's and no one else can write it.
        create: make it with mode 0700 when missing.

    Returns:
        The open folder, under an exclusive lock until the block ends.
    """
    with verifier.private_dir(approvals, create) as folder:
        fcntl.flock(folder, fcntl.LOCK_EX)
        yield folder


def take(approvals: Path, pid: int, now: float) -> str | None:
    """Returns:
        Why install pid cannot drain the runner: another live install holds
        the flag, the flag is unreadable, or pid is no running process; None
        once the flag, written by rename with mode 0600, names pid, its start
        and now. A stale flag is replaced.
    """
    start = started(pid)
    if start is None:
        return f"skills: pid {pid} is no running process; nothing drains the runner"
    with locked(approvals, True) as folder:
        held = holder(folder, now)
        if held is not None and held["pid"] is None:
            return f"skills: {approvals / FLAG} is no drain flag; remove it once no install runs"
        if held is not None and held["pid"] != pid:
            since = time.strftime("%H:%M:%S", time.localtime(held["at"]))
            return f"skills: another install drains the runner (pid {held['pid']}, since {since}); run this one once it ended"
        verifier.write_at(folder, FLAG, {"pid": pid, "start": start, "at": now})
    return None


def holds(approvals: Path, pid: int, now: float) -> bool:
    try:
        with verifier.private_dir(approvals, False) as folder:
            held = holder(folder, now)
    except (verifier.Refused, OSError):
        return False
    return held is not None and held["pid"] == pid


def clear(approvals: Path, pid: int) -> None:
    with locked(approvals, False) as folder:
        flag = read(FLAG, folder)
        if isinstance(flag, dict) and flag.get("pid") == pid:
            verifier.remove_at(folder, FLAG)


def state(approvals: Path | None, now: float) -> str | None:
    """Args:
        approvals: the folder of the runner's replay store, None for a
            runner without a drain.
        now: epoch seconds.

    Returns:
        DRAINING while a live install holds the flag, SWAPPING while the
        restart request stands, else None, also for a folder others can
        write. Removes a stale flag.
    """
    if approvals is None:
        return None
    try:
        with locked(approvals, False) as folder:
            if holder(folder, now) is not None:
                return DRAINING
            verifier.remove_at(folder, FLAG)
            return SWAPPING if present(folder, SWAP) else None
    except (verifier.Refused, OSError):
        return None


def resume(approvals: Path | None) -> None:
    if approvals is not None:
        with contextlib.suppress(verifier.Refused, OSError), locked(approvals, False) as folder:
            verifier.remove_at(folder, SWAP)
            verifier.remove_at(folder, STAMPS)


def marker_of(markers: Path, job_id: object) -> Path | None:
    """Returns:
        runner-jobs/<job id>.json of the job, None for an id that is no
        plain file name (MARKED).
    """
    return markers / f"{job_id}.json" if isinstance(job_id, str) and MARKED.fullmatch(job_id) else None


def mark(markers: Path, job: dict) -> str | None:
    """Args:
        markers: runner-jobs/ in the hub state dir, made with mode 0700 when
            missing.
        job: the claimed job about to run, with id and task.

    Returns:
        Why the job must not run: its marker (marker_of()), {pid, job, task,
        started} with the runner's pid, cannot be written; None once it is.
    """
    marker = marker_of(markers, job["id"])
    if marker is None:
        return f"refused: the job id {job['id']!r} names no marker file"
    try:
        verifier.write_private(marker, {"pid": os.getpid(), "job": job["id"], "task": job["task"], "started": time.time()})
    except OSError as error:
        return f"refused: the runner cannot write {marker}, which keeps an install from stopping it under this job: {error}"
    return None


def unmark(markers: Path, approvals: Path | None, job: dict) -> None:
    marker = marker_of(markers, job["id"])
    if marker is not None:
        marker.unlink(missing_ok=True)
        unstamp(approvals, job["id"])


def reset(markers: Path) -> None:
    (markers.parent / LEGACY).unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        for leftover in markers.glob("*.json"):
            leftover.unlink(missing_ok=True)


def stamp_of(approvals: Path, job_id: str) -> Path:
    return approvals / STAMPS / f"{job_id}.json"


def stamp(approvals: Path | None, job_id: str, pid: int | None) -> str | None:
    """Args:
        approvals: the flag's folder, None for a runner without a drain.
        job_id: a MARKED job id.
        pid: the process that runs the job, None while it waits in the
            queue.

    Returns:
        Why its stamp (stamp_of()), {"pid"}, could not be written; None once
        it is, or without approvals.
    """
    if approvals is None:
        return None
    path = stamp_of(approvals, job_id)
    try:
        if read(path) != {"pid": pid}:
            verifier.write_private(path, {"pid": pid})
    except OSError as error:
        return f"{path}: {error}"
    return None


def unstamp(approvals: Path | None, job_id: str) -> None:
    if approvals is not None:
        stamp_of(approvals, job_id).unlink(missing_ok=True)


def gate(approvals: Path | None, job_id: str) -> dict[str, str] | str:
    """Args:
        approvals: the flag's folder, None for a runner without a drain.
        job_id: the row held in the queue, a MARKED name.

    Returns:
        The environment runner-row waits on the flag with, FLAG_ENV and
        STAMP_ENV, once the row's stamp says it waits in the queue,
        {"pid": null}; {} without approvals or for a folder others can
        write; why the row must not run when the stamp cannot be written.
    """
    if approvals is None:
        return {}
    try:
        with verifier.private_dir(approvals, False):
            pass
    except (verifier.Refused, OSError):
        return {}
    error = stamp(approvals, job_id, None)
    if error is not None:
        return f"refused: the runner cannot write {error}, which tells an install that this row only waits in the queue"
    return {FLAG_ENV: str(approvals / FLAG), STAMP_ENV: str(stamp_of(approvals, job_id))}


def admitted(approvals: Path | None, job_id: str, grant: Path, pid: int, now: float) -> bool:
    """Args:
        approvals: the flag's folder, None for a runner without a drain.
        job_id: the Docker job whose queue slot the runner holds.
        grant: the file runner-admit writes on the queue's grant.
        pid: the hold's pid.
        now: epoch seconds.

    Returns:
        Whether the hub may hear of the grant: grant exists, no live install
        drains the runner and the job's stamp names pid.
    """
    if not grant.exists() or state(approvals, now) == DRAINING:
        return False
    return stamp(approvals, job_id, pid) is None


def pid_of(found: object) -> object:
    """Returns:
        The pid a stamp names, None for {"pid": null}, UNREAD for no stamp
        or any other content.
    """
    if not isinstance(found, dict) or "pid" not in found:
        return UNREAD
    pid = found["pid"]
    return pid if pid is None or (type(pid) is int and pid > 0) else UNREAD


def entries(folder: Path) -> list[Path]:
    try:
        return sorted(path for path in folder.iterdir() if path.suffix == ".json")
    except OSError:
        return []


def survey(approvals: Path, state_dir: Path, own: set[int]) -> tuple[list[str], list[str]]:
    """Args:
        approvals: the folder of the stamps.
        state_dir: the hub state dir.
        own: pids whose rows never count, the install's own lineage.

    Returns:
        (the rows that run, the rows that wait in the queue), each as
        "<task>, job <id>", in name order. A marker names a row while its
        runner pid lives: it waits while its stamp names no pid, it runs
        without a stamp, an unreadable stamp or one naming a pid outside
        own. A stamp without a marker, a Docker job's queue slot, waits
        while it names no pid and runs while the pid it names lives.
    """
    stamps = {path.stem: read(path) for path in entries(approvals / STAMPS)}
    running: list[str] = []
    waiting: list[str] = []
    for path in [state_dir / LEGACY, *entries(state_dir / MARKERS)]:
        marker, pid = read(path), pid_of(stamps.pop(path.stem, UNREAD))
        if not isinstance(marker, dict) or not alive(marker.get("pid")):
            continue
        row = f"{marker.get('task')}, job {marker.get('job')}"
        if pid is None:
            waiting.append(row)
        elif pid not in own:
            running.append(row)
    for job_id, found in stamps.items():
        pid = pid_of(found)
        if pid is None:
            waiting.append(f"Docker job, job {job_id}")
        elif pid not in own and alive(pid):
            running.append(f"Docker job, job {job_id}")
    return running, waiting


def wait(approvals: Path, state_dir: Path, pid: int, now: Callable[[], float], sleep: Callable[[float], None]) -> int:
    """Returns:
        0 once no row runs outside pid's lineage, 1 once pid no longer holds
        the flag or LIMIT seconds passed; each change of the running rows is
        printed.
    """
    own, since, told = lineage(pid), now(), None
    while True:
        if not holds(approvals, pid, now()):
            print("skills: the drain ended before the running hub rows did; the install stops", file=sys.stderr)
            return 1
        running, waiting = survey(approvals, state_dir, own)
        if not running:
            print(f"skills: drained the runner; {len(waiting)} hub rows waiting in the queue stay queued", flush=True)
            return 0
        if running != told:
            print(f"skills: draining the runner: waits for {len(running)} running hub rows ({'; '.join(running)}); {len(waiting)} waiting in the queue stay queued", flush=True)
            told = running
        if now() - since > LIMIT:
            print(f"skills: the running hub rows did not end within {LIMIT:g} s; the install stops", file=sys.stderr)
            return 1
        sleep(POLL)


def swap(approvals: Path, state_dir: Path, now: float) -> int:
    """Returns:
        0 once the restart request is written for the rows the runner holds,
        which it names; 1 when the runner holds none.
    """
    running, waiting = survey(approvals, state_dir, set())
    if not running and not waiting:
        return 1
    with locked(approvals, True) as folder:
        verifier.write_at(folder, SWAP, {"at": now})
    print(f"skills: the runner holds {len(running) + len(waiting)} hub rows ({'; '.join(running + waiting)}); it claims no new one and restarts itself on the new code once they ended")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 4 or argv[0] not in ("set", "clear", "wait", "swap") or not argv[3].isdigit():
        print("usage: drain.py set|clear|wait|swap <approvals> <state> <pid>", file=sys.stderr)
        return 2
    verb, approvals, state_dir, pid = argv[0], Path(argv[1]), Path(argv[2]), int(argv[3])
    try:
        if verb == "set":
            refusal = take(approvals, pid, time.time())
            if refusal:
                print(refusal, file=sys.stderr)
            return 1 if refusal else 0
        if verb == "clear":
            clear(approvals, pid)
            return 0
        if verb == "wait":
            return wait(approvals, state_dir, pid, time.time, time.sleep)
        return swap(approvals, state_dir, time.time())
    except (verifier.Refused, OSError) as error:
        print(f"skills: the runner drain failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
