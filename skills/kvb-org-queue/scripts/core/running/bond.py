from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import re
import select
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from kvbq_common import (
    ALONE,
    DOCKER,
    SANDBOX,
    SESSION,
    SESSION_GRACE,
    STOPPED,
    TIE,
    UNTOLD,
    Stale,
    cores,
    nofollow,
    standstill,
)
from kvbq_hold import stop
from kvbq_store import alive, read_store, update

DOCKER_WORD = re.compile(r"\bdocker(?:-compose)?\b")
DOCKER_PROGRAMS = frozenset({b"docker", b"docker-compose"})
BWRAP = "bwrap"
DIES = "--die-with-parent"
LOOK_SECONDS = 0.1
TOLD_BYTES = 64
KEEPER = "keeper"
CODE_TOLD = "code"


class Caller(io.RawIOBase):
    """Args:
        fd: the descriptor of the caller a hold reports to. Once the caller
            closed it, every later line goes to /dev/null (hushed()), so a
            hold whose session is gone does not end on its own message.
    """

    def __init__(self, fd: int) -> None:
        super().__init__()
        self.fd = fd

    def fileno(self) -> int:
        return self.fd

    def writable(self) -> bool:
        return True

    def write(self, data: bytes) -> int:
        try:
            return os.write(self.fd, data)
        except OSError:
            hushed()
            return len(data)


def hushed() -> None:
    null = os.open(os.devnull, os.O_WRONLY)
    for fd in (1, 2):
        os.dup2(null, fd)
    os.close(null)


@dataclass
class Bond:
    """Args:
        session: (pid, start time) of the process of the hold's session,
            None when this process cannot see it.
        stays: why the job ends with its session (DOCKER, SANDBOX, SESSION),
            None for one that goes on without it.
        tie: (the read end of the pipe the front holds open while it lives,
            the write end the exit code goes to), None without a front.
        alone: whether the hold found its session gone.
    """

    session: tuple[int, str] | None
    stays: str | None
    tie: tuple[int, int] | None = None
    alone: bool = False

    def gone(self) -> bool:
        return self.session is not None and not alive(*self.session)

    def left(self) -> bool:
        """Returns:
            Whether the session is gone, waited for SESSION_GRACE at most: a
            session that closes ends its commands a moment before itself.
        """
        deadline = time.monotonic() + SESSION_GRACE
        while not self.gone():
            if self.session is None or time.monotonic() >= deadline:
                return False
            time.sleep(LOOK_SECONDS)
        return True

    def cut(self) -> bool:
        return self.tie is not None and bool(select.select([self.tie[0]], [], [], 0)[0])

    def tell(self, word: str, number: int) -> None:
        if self.tie is not None:
            with contextlib.suppress(OSError):
                os.write(self.tie[1], f"{word} {number}\n".encode())


def session_process(session: str) -> tuple[int, str] | None:
    """Returns:
        (pid, start time) of the running process that registered session in
        ~/.claude/sessions, as Claude Code does; None when no record names a
        process this one can see, as for a runtime that writes none.
    """
    folder = Path.home() / ".claude" / "sessions"
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(nofollow.read_text(folder, path))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(data, dict) or data.get("sessionId") != session:
            continue
        pid, start = data.get("pid"), data.get("procStart")
        if isinstance(pid, int) and not isinstance(pid, bool) and isinstance(start, str) and alive(pid, start):
            return pid, start
    return None


def above(pid: int) -> list[int]:
    """Returns:
        pid and every process above it, the nearest first, as far as /proc
        shows them.
    """
    found = [pid]
    while (process := standstill.read(str(found[-1]))) is not None and process.parent > 0:
        found.append(process.parent)
    return found


def words_of(pid: int) -> list[str]:
    try:
        return Path(f"/proc/{pid}/cmdline").read_text(encoding="utf-8", errors="replace").split("\0")
    except OSError:
        return [""]


def boxed(pids: list[int]) -> bool:
    return any(os.path.basename(words[0]) == BWRAP and DIES in words for words in map(words_of, pids))


def resumed() -> Bond | None:
    """Returns:
        The Bond another version of this hold left in the environment
        (handed()), the variable gone so the command never sees it; None for
        a hold that starts.
    """
    kept = os.environ.pop(TIE, None)
    if kept is None:
        return None
    life, tell, pid, start = kept.split(":")
    bond = Bond((int(pid), start), None, (int(life), int(tell)))
    for fd in bond.tie:
        os.set_inheritable(fd, False)
    listened(bond)
    return bond


def bound(command: list[str], session: str) -> Bond:
    """Args:
        command: the command as held.
        session: the session of the hold.

    Returns:
        The Bond of the hold: a command that names Docker, one whose sandbox
        ends with its parent and one whose session is not above this hold
        stay with their session, every other one goes on without it. The
        command reads the processes above its hold in cores.ABOVE, as the
        keeper has none of them above it.
    """
    if (kept := resumed()) is not None:
        return kept
    pids = above(os.getpid())
    os.environ[cores.ABOVE] = ",".join(map(str, pids))
    process = session_process(session)
    if process is not None and process[0] not in pids:
        process = None
    if DOCKER_WORD.search(shlex.join(command)):
        return Bond(process, DOCKER)
    if process is None:
        return Bond(None, SESSION)
    return Bond(process, SANDBOX if boxed(pids) else None)


def listened(bond: Bond) -> None:
    life = bond.tie[0]
    signal.signal(signal.SIGIO, lambda *_: None)
    fcntl.fcntl(life, fcntl.F_SETOWN, os.getpid())
    fcntl.fcntl(life, fcntl.F_SETFL, fcntl.fcntl(life, fcntl.F_GETFL) | os.O_ASYNC)
    sys.stderr = io.TextIOWrapper(Caller(2), encoding="utf-8", errors="backslashreplace", write_through=True)


def parted(bond: Bond, armed: Callable[[Callable[[int, object], None]], int]) -> int | None:
    """Args:
        bond: bound() of the hold; the keeper gets its tie here. The front
            stays the child of the caller, passes signals on and ends with
            the job's exit code; the keeper leaves the caller's session and
            process tree, takes the hold's lock, waits and runs the command.
        armed: holder.armed().

    Returns:
        In the front the exit code to end with, in the keeper, and for a job
        that stays with its session, None.
    """
    if bond.stays is not None or bond.tie is not None:
        return None
    life, held = os.pipe()
    told, tell = os.pipe()
    sys.stdout.flush()
    sys.stderr.flush()
    caught: list[int] = []
    wake = armed(lambda signum, _frame: caught.append(signum))
    middle = os.fork()
    if middle:
        os.close(life)
        os.close(tell)
        os.waitpid(middle, 0)
        return front(bond, (told, wake), caught)
    os.setsid()
    if os.fork():
        os._exit(0)
    for fd in (held, told, wake, signal.set_wakeup_fd(-1)):
        os.close(fd)
    bond.tie = life, tell
    listened(bond)
    return None


def heard_words(told: int, rest: bytes, said: dict[str, int]) -> bytes | None:
    """Args:
        told: the read end of what the keeper tells.
        rest: the begun line of the read before.
        said: gets each word the keeper told, with its number.

    Returns:
        The begun line this read left; None once the keeper ended.
    """
    data = os.read(told, TOLD_BYTES)
    if not data:
        return None
    *lines, rest = (rest + data).split(b"\n")
    said.update((word, int(number)) for word, number in (line.decode("ascii").split() for line in lines))
    return rest


def front(bond: Bond, ends: tuple[int, int], caught: list[int]) -> int:
    """Args:
        bond: of the hold.
        ends: (the read end of what the keeper tells, that of the signal
            wakeup pipe).
        caught: the signals the front caught.

    Returns:
        The exit code the keeper told; 128+N for a signal N other than
        SIGINT once the session is gone (Bond.left()), as nobody waits for
        the front then and the job goes on; UNTOLD when the keeper ended
        without a word. Every other signal goes to the keeper.
    """
    told, wake = ends
    heard: bytes | None = b""
    said: dict[str, int] = {}
    while heard is not None:
        ready = select.select([told, wake], [], [])[0]
        if wake in ready:
            os.read(wake, TOLD_BYTES)
        if told in ready:
            heard = heard_words(told, heard, said)
        while heard is not None and KEEPER in said and caught:
            signum = caught.pop(0)
            if signum != signal.SIGINT and bond.left():
                return 128 + signum
            with contextlib.suppress(ProcessLookupError):
                os.kill(said[KEEPER], signum)
    if CODE_TOLD in said:
        return said[CODE_TOLD]
    print("queue: the keeper of this job ended without an exit code; run `queue.py list` to see whether the job still runs", file=sys.stderr, flush=True)
    return UNTOLD


def kept_run(bond: Bond, run: Callable[[], int]) -> int:
    """Args:
        bond: of the hold, parted() already.
        run: the rest of the hold.

    Returns:
        What run returns, told to the front whichever way run ends; a Stale
        hold that restarts with the installed code hands its tie on instead.
    """
    if bond.tie is None:
        return run()
    bond.tell(KEEPER, os.getpid())
    code = UNTOLD
    try:
        code = run()
        return code
    except Stale as stale:
        caught = stale.args[1]
        code = 128 + caught[0] if caught else None
        raise
    except SystemExit as ended:
        code = ended.code if isinstance(ended.code, int) else UNTOLD
        raise
    finally:
        if code is None:
            handed(bond)
        else:
            bond.tell(CODE_TOLD, code)


def handed(bond: Bond) -> None:
    life = bond.tie[0]
    fcntl.fcntl(life, fcntl.F_SETFL, fcntl.fcntl(life, fcntl.F_GETFL) & ~os.O_ASYNC)
    for fd in bond.tie:
        os.set_inheritable(fd, True)
    os.environ[TIE] = ":".join(map(str, (*bond.tie, *bond.session)))


def uses_docker(child: subprocess.Popen) -> bool:
    """Returns:
        Whether a process of the child's tree is a Docker client now.
    """
    processes = standstill.table()
    return processes is not None and child.pid in processes and any(member.comm in DOCKER_PROGRAMS for member in standstill.tree(processes, child.pid))


def looked(bond: Bond, entry_id: str, running: list[subprocess.Popen], caught: list[int]) -> None:
    """Args:
        bond: of the hold.
        entry_id: its entry, which gets ALONE once the session is gone.
        running: the started command, once it runs.
        caught: the signals the hold caught; a waiting hold that ends gets
            SIGTERM here.

    Returns:
        None. The job ends here when it stays with a session that is gone,
        when it turns to Docker without its session, when only its front was
        ended while the session lives on, as a killed command of the agent,
        and when the operator stops a job without a session (STOPPED).
    """
    if not bond.alone:
        cut = bond.cut()
        gone = bond.left() if cut else bond.gone()
        if not gone and not cut:
            return
        if gone and bond.stays is None:
            bond.alone = True
            hushed()
            update(entry_id, **{ALONE: True})
        else:
            ended(running, caught)
            return
    if running and (uses_docker(running[0]) or stopped(entry_id)):
        ended(running, caught)


def stopped(entry_id: str) -> bool:
    return any(entry["id"] == entry_id and STOPPED in entry for entry in read_store()["entries"])


def ended(running: list[subprocess.Popen], caught: list[int]) -> None:
    if running:
        stop(running[0])
    else:
        caught.append(signal.SIGTERM)

