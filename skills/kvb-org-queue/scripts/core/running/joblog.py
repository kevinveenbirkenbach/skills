from __future__ import annotations

import contextlib
import fcntl
import os
import select
import selectors
import signal
import sys
import termios
import time
from typing import NoReturn

from kvbq_common import (
    FORWARDED,
    LOG_CAP,
    LOG_CHUNK,
    LOG_GENERATION,
    LOG_NAME,
    LOG_SUFFIX,
    LOGS,
    PUMP_SECONDS,
    READY,
    nofollow,
    watch,
)
from kvbq_store import log_path
from kvbq_waitmark import WaitMark


class JobLog:
    """The job log of one hold: the command's combined output, at most cap bytes.

    Args:
        name: the log's LOG_NAME; the file is log_path(name), created new
            below watch.ROOT with mode 0600 without following a link.
        cap: the most bytes the file holds; a write past it keeps the
            newest cap // 2 bytes from the first line start in them in a new
            file renamed over the log (renew()), then appends, so a reader
            sees another inode exactly when bytes were dropped
            (joblogs.py reports that as truncated).
    """

    def __init__(self, name: str, cap: int) -> None:
        self.fd: int | None = nofollow.open_below(watch.ROOT, log_path(name), os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        self.name = name
        self.cap = cap
        self.size = 0
        self.generation = 0
        self.waits = WaitMark()

    def renew(self, tail: bytes) -> None:
        """Args:
            tail: the bytes the log keeps, written to a fresh file beside
                it that replaces the log's name and carries the count of
                renewals so far as its LOG_GENERATION xattr, which an
                inode the filesystem reuses cannot repeat (no xattr where
                the filesystem refuses them: the inode alone then tells);
                a log whose name was dropped meanwhile (drop_log()) keeps
                its unnamed file, cut to tail in place, and gets no name
                back.
        """
        if os.fstat(self.fd).st_nlink == 0:
            put(self.fd, tail, 0)
            os.ftruncate(self.fd, len(tail))
            return
        folder = nofollow.directory(watch.ROOT, nofollow.parts_below(watch.ROOT, LOGS), False)
        try:
            temp = f".{self.name}.{os.urandom(8).hex()}"
            fd = os.open(temp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=folder)
            try:
                put(fd, tail, 0)
                with contextlib.suppress(OSError):
                    os.setxattr(fd, LOG_GENERATION, str(self.generation + 1).encode())
                os.replace(temp, f"{self.name}{LOG_SUFFIX}", src_dir_fd=folder, dst_dir_fd=folder)
            except OSError:
                os.close(fd)
                with contextlib.suppress(OSError):
                    os.unlink(temp, dir_fd=folder)
                raise
        finally:
            os.close(folder)
        os.close(self.fd)
        self.fd = fd
        self.generation += 1
        if self.waits.since is not None:
            self.waits.kept(fd)

    def write(self, data: bytes) -> None:
        if self.fd is None:
            return
        try:
            if self.size + len(data) <= self.cap:
                put(self.fd, data, self.size)
                self.size += len(data)
                self.waits.noted(self.fd, data)
                return
            keep = self.cap // 2
            tail = (os.pread(self.fd, keep, max(0, self.size - keep)) + data)[-keep:]
            tail = tail[tail.find(b"\n") + 1:] or tail
            self.renew(tail)
            self.size = len(tail)
            self.waits.noted(self.fd, data)
        except OSError as error:
            # A full disk ends the log; the command's output must still reach the agent.
            print(f"queue: the job log stopped: {error.strerror}", file=sys.stderr, flush=True)
            self.close()

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def put(fd: int, data: bytes, at: int) -> None:
    view = memoryview(data)
    while view:
        done = os.pwrite(fd, view, at)
        view, at = view[done:], at + done


def forward(fd: int, data: bytes) -> bool:
    """Returns:
        Whether every byte of data reached fd; a refusing fd (closed pipe,
        any OSError) answers False, waiting while a non-blocking one is full.
    """
    view = memoryview(data)
    try:
        while view:
            try:
                view = view[os.write(fd, view):]
            except BlockingIOError:
                select.select([], [fd], [])
    except OSError:
        return False
    return True


def shut(chosen: selectors.BaseSelector, sources: dict[int, int | None], source: int) -> None:
    chosen.unregister(source)
    del sources[source]
    os.close(source)


def take(chosen: selectors.BaseSelector, sources: dict[int, int | None], source: int, size: int, log: JobLog | None) -> int:
    """Move one read of at most size bytes of source to its destination and the log.

    Args:
        chosen: the selector source is registered with.
        sources: the open channels, each mapped to its destination.
        source: a channel of sources holding data or at its end.
        size: the most bytes to read.
        log: the job's log, or None.

    Returns:
        The bytes moved; 0 once source ended (EOF, or EIO after the last
        writer of a pty left) or its destination refused them (the reader
        left: EPIPE, EIO), either of which shut() the channel, so its
        writer meets EPIPE or SIGPIPE, or EIO for a pty, on its next write.
    """
    try:
        data = os.read(source, size)
    except OSError:
        data = b""
    if not data:
        shut(chosen, sources, source)
        return 0
    sink = sources[source]
    refused = sink is not None and not forward(sink, data)
    if log is not None:
        log.write(data)
    if refused:
        shut(chosen, sources, source)
        return 0
    return len(data)


def queued(fd: int) -> int:
    try:
        return int.from_bytes(fcntl.ioctl(fd, termios.FIONREAD, bytes(4)), sys.byteorder, signed=True)
    except OSError:
        return 0


def drain(chosen: selectors.BaseSelector, sources: dict[int, int | None], log: JobLog | None) -> None:
    """Args:
        chosen: the selector the channels are registered with.
        sources: the open channels; every byte each holds now (queued())
            moves by take(), no byte a process writes meanwhile beyond
            them, so a writer that never stops cannot keep it going.
        log: the job's log, or None.
    """
    for source in list(sources):
        left = queued(source)
        while left > 0 and source in sources:
            moved = take(chosen, sources, source, min(left, LOG_CHUNK), log)
            left = left - moved if moved else 0


def pump(sources: dict[int, int | None], log: JobLog | None, control: int | None, ack: int | None) -> None:
    """Copy the command's output where it went before and into its log.

    Args:
        sources: the read end of each output channel of the command (pipe
            or pty master), mapped to the descriptor its bytes go to, None
            for none; each is read to its end (take()), so the command never
            blocks on a channel nobody reads.
        log: the job's log, written in arrival order, or None; closed at
            the end.
        control: where hold asks, once its command ended, for every byte
            already written: each byte read there drains the channels
            (drain()) and answers one byte on ack; its end (hold left or was
            killed) changes nothing else. None for no control.
        ack: the answer's descriptor, None without control.
    """
    with selectors.DefaultSelector() as chosen:
        for source in sources:
            chosen.register(source, selectors.EVENT_READ)
        if control is not None:
            chosen.register(control, selectors.EVENT_READ)
        while sources:
            for key, _ in chosen.select():
                if key.fd == control:
                    try:
                        asked = os.read(control, LOG_CHUNK)
                    except OSError:
                        asked = b""
                    if not asked:
                        chosen.unregister(control)
                        control = None
                        continue
                    drain(chosen, sources, log)
                    with contextlib.suppress(OSError):
                        os.write(ack, b"\n")
                elif key.fd in sources:
                    take(chosen, sources, key.fd, LOG_CHUNK, log)
    if log is not None:
        log.close()


def forwarded() -> tuple[int, ...]:
    """Returns:
        FORWARDED but SIGHUP while this process ignores it (nohup), which
        hold then leaves ignored, as its command inherits it.
    """
    return tuple(signum for signum in FORWARDED if signum != signal.SIGHUP or signal.getsignal(signum) is not signal.SIG_IGN)


def pty_pair() -> tuple[int, int]:
    """Returns:
        (master, slave) of a new pty, the slave opened with O_NOCTTY, both
        closed on exec.
    """
    if not hasattr(os, "posix_openpt"):
        return os.openpty()
    master = os.posix_openpt(os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    try:
        os.grantpt(master)
        os.unlockpt(master)
        return master, os.open(os.ptsname(master), os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    except OSError:
        os.close(master)
        raise


def terminal(sink: int) -> tuple[int, int]:
    """Returns:
        (master, slave) of a new pty (pty_pair()) for a stream whose
        destination sink is a terminal, sized like it and translating no
        newline on output, so its bytes reach sink and the log as the
        command wrote them; a pipe when no pty can be opened.
    """
    try:
        master, slave = pty_pair()
    except OSError:
        return os.pipe()
    with contextlib.suppress(OSError, termios.error):
        fcntl.ioctl(slave, termios.TIOCSWINSZ, fcntl.ioctl(sink, termios.TIOCGWINSZ, bytes(8)))
    with contextlib.suppress(OSError, termios.error):
        mode = termios.tcgetattr(slave)
        mode[1] &= ~termios.ONLCR
        termios.tcsetattr(slave, termios.TCSANOW, mode)
    return master, slave


def same_sink(first: int | None, second: int | None) -> bool:
    if first is None or second is None:
        return False
    try:
        return os.path.samestat(os.fstat(first), os.fstat(second))
    except OSError:
        return False


def channels(sinks: tuple[int | None, int | None]) -> tuple[dict[int, int | None], list[int]]:
    """Args:
        sinks: where the command's stdout and stderr went before hold
            logged them, None for nowhere.

    Returns:
        (each read end mapped to its sink, the write end stdout and stderr
        each get): one channel for both when both sinks are the same file
        (same_sink(): `2>&1`, a terminal, --log), so their bytes keep the
        order the command wrote them in, else one each; a pty (terminal())
        for the first sink that is a terminal, a pipe otherwise, also for
        a second, different terminal, since the copier can claim only one
        pty as its controlling terminal (detach()). OSError leaves nothing
        open.
    """
    sources: dict[int, int | None] = {}
    given: list[int] = []
    try:
        for index, sink in enumerate(sinks):
            if index and same_sink(sinks[0], sink):
                given.append(given[0])
                continue
            first_terminal = sink is not None and os.isatty(sink) and not any(os.isatty(fd) for fd in given)
            read_end, write_end = terminal(sink) if first_terminal else os.pipe()
            sources[read_end] = sink
            given.append(write_end)
    except OSError:
        for fd in {*sources, *given}:
            os.close(fd)
        raise
    return sources, given


def isolate(kept: set[int]) -> None:
    """Args:
        kept: the descriptors the copier keeps open; each of 0, 1 and 2
            outside them points to /dev/null, so a message the copier prints
            goes nowhere, and every other descriptor is closed: the queue
            lock above all, which the copier must not hold.
    """
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        if fd not in kept:
            os.dup2(null, fd)
    low = 3
    for fd in sorted(fd for fd in kept if fd >= 3):
        os.closerange(low, fd)
        low = fd + 1
    os.closerange(low, os.sysconf("SC_OPEN_MAX"))


def detach(sources: dict[int, int | None], log: JobLog | None, terminals: list[int]) -> tuple[int, int, int]:
    """Fork the copier: a session of its own running pump() over sources
    and log with only their descriptors and its control pair, so it outlives
    hold, a signal to hold's process group or terminal never reaches it, and
    it ends once every channel ended.

    Args:
        sources: channels() of the job.
        log: the job's log, or None.
        terminals: the pty slaves the command gets; the copier makes the
            first its controlling terminal, so no process of the command
            can (an open of /dev/stdout by a session leader would), and
            /dev/tty stays ENXIO there as with hold's own terminal; it
            ignores the SIGHUP its closing master then sends it. Returns
            once the copier holds it, or after PUMP_SECONDS when the
            copier is slower, so the command starts after it unless the
            copier takes longer than that.

    Returns:
        (its pid, the write end of its control, the read end of its ack),
        for flushed(); OSError when it cannot be forked.
    """
    control_read, control = os.pipe()
    ack, ack_write = os.pipe()
    try:
        pid = os.fork()
    except OSError:
        for fd in (control_read, control, ack, ack_write):
            os.close(fd)
        raise
    if pid == 0:
        run_copier(sources, log, terminals, (control_read, ack_write))
    os.close(control_read)
    os.close(ack_write)
    await_ready(ack)
    return pid, control, ack


def run_copier(sources: dict[int, int | None], log: JobLog | None, terminals: list[int], ends: tuple[int, int]) -> NoReturn:
    """Args:
        sources: channels() of the job.
        log: the job's log, or None.
        terminals: the pty slaves the command gets; the first becomes the
            copier's controlling terminal.
        ends: (the read end of its control, the write end of its ack).

    Returns:
        Never: the forked copier runs pump() in a session of its own, then
        exits.
    """
    control_read, ack_write = ends
    try:
        for signum in forwarded():
            signal.signal(signum, signal.SIG_DFL)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        signal.set_wakeup_fd(-1)
        os.setsid()
        for slave in terminals[:1]:
            with contextlib.suppress(OSError):
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        os.write(ack_write, READY)
        sinks = {sink for sink in sources.values() if sink is not None}
        isolate({*sources, *sinks, control_read, ack_write, *(() if log is None or log.fd is None else (log.fd,))})
        pump(dict(sources), log, control_read, ack_write)
    finally:
        os._exit(0)


def await_ready(ack: int) -> None:
    """Args:
        ack: the read end of the copier's ack, which writes READY once it
            holds the job's terminal; read PUMP_SECONDS at most.
    """
    with contextlib.suppress(OSError):
        if readable(ack, PUMP_SECONDS):
            os.read(ack, len(READY))


def readable(fd: int, seconds: float) -> bool:
    """Returns:
        Whether fd turns readable within seconds; poll(), not select(), so a
        descriptor above FD_SETSIZE works.
    """
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(max(0.0, seconds) * 1000))


def outlet(sinks: tuple[int | None, int | None], log: JobLog | None) -> tuple[list[int], tuple[int, int, int]]:
    """Returns:
        (the write end stdout and stderr each get, which hold closes once
        the command holds them; detach() of their channels()); hold keeps
        no read end, so only the copier reads them. OSError leaves nothing
        open.
    """
    sources, given = channels(sinks)
    try:
        copier = detach(sources, log, [fd for fd in dict.fromkeys(given) if os.isatty(fd)])
    except OSError:
        for fd in set(given):
            os.close(fd)
        raise
    finally:
        for fd in sources:
            os.close(fd)
    return given, copier


def flushed(copier: tuple[int, int, int]) -> None:
    """Ask the copier for what the command wrote, wait PUMP_SECONDS at most
    for its answer and leave it to copy on alone: what a process left in
    the background writes later, and a destination too slow to take it all
    by then.

    Args:
        copier: detach() of the job.
    """
    pid, control, ack = copier
    with contextlib.suppress(OSError):
        os.write(control, b"\n")
    deadline = time.monotonic() + PUMP_SECONDS
    with contextlib.suppress(OSError):
        while readable(ack, deadline - time.monotonic()):
            if os.read(ack, 1) in (b"\n", b""):
                break
    os.close(control)
    os.close(ack)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)


def stream_fd(stream: object) -> int | None:
    try:
        return stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None


def job_log(entry_id: str, cap: int = LOG_CAP) -> tuple[str, JobLog | None]:
    """Args:
        cap: the most bytes the log keeps, policy.log_cap_mb.

    Returns:
        The log name of a job of entry_id, unique by the clock, and its
        open JobLog; None when the name is no LOG_NAME or the file cannot be
        made, which the hold reports and runs the command without a log.
    """
    name = f"{entry_id}-{time.time_ns()}"
    if not LOG_NAME.fullmatch(name):
        return name, None
    try:
        return name, JobLog(name, cap)
    except OSError as error:
        print(f"queue: no job log for {entry_id}: {error.strerror}", file=sys.stderr, flush=True)
        return name, None
