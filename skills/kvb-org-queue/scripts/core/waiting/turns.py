from __future__ import annotations

import contextlib
import copy
import errno
import os
import signal
import stat
import time
from collections.abc import Callable, Iterator
from typing import TextIO

from kvbq_common import (
    AFFINITY,
    BELL,
    EVALUATED,
    GRANTED,
    HOLDS,
    LEASE,
    LOCK,
    POLL_SECONDS,
    SAMPLE,
    TAG,
    cores,
    failsafe,
    nofollow,
    watch,
)
from kvbq_decision import labelled
from kvbq_reasons import rejoin, silent
from kvbq_store import read_store

Place = tuple[int | None, str | None]
LEFT = {"at": float, "turn": str | None, "since": float, "tried": list, "order": list}
MEASURED = {"at": float, "cpu": int | float, "mem": int | float, "busy": dict}


def at_bell(tag: object, act: Callable[[int, str], None]) -> None:
    """Args:
        tag: the lock tag of an entry; nothing happens for any other value.
        act: gets (the descriptor of HOLDS, the bell's name in it); a
            missing or refused bell is no error.
    """
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        return
    with contextlib.suppress(OSError):
        folder = nofollow.directory(watch.ROOT, nofollow.parts_below(watch.ROOT, HOLDS), False)
        try:
            act(folder, tag + BELL)
        finally:
            os.close(folder)


def opened(folder: int, name: str, access: int) -> int:
    """Returns:
        A descriptor of the FIFO name below folder, never waiting for its
        other end; OSError for a link or any other kind of file.
    """
    bell = os.open(name, access | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=folder)
    if stat.S_ISFIFO(os.fstat(bell).st_mode):
        return bell
    os.close(bell)
    raise OSError(errno.EINVAL, "not a bell", name)


def struck(folder: int, name: str) -> None:
    bell = opened(folder, name, os.O_WRONLY)
    try:
        os.write(bell, b"\0")
    finally:
        os.close(bell)


def ring(tag: object) -> None:
    """Args:
        tag: the lock tag of the entry whose hold shall look at the queue now.
    """
    at_bell(tag, struck)


def beat(tag: object) -> bool:
    """Args:
        tag: the lock tag of a hold's own entry; the access time of its bell
            becomes now, the sign of life heard() reads. A ring moves only
            the modification time, and the lock file keeps its own times,
            by which the queue cleanup knows it.

    Returns:
        Whether it has a bell; a hold without one gives no sign of life.
    """
    beaten: list[str] = []

    def touched(folder: int, name: str) -> None:
        os.utime(name, dir_fd=folder, follow_symlinks=False)
        beaten.append(name)

    at_bell(tag, touched)
    return bool(beaten)


def follows(own: dict) -> bool:
    """Returns: whether own holds the reason a pass left for it, and a bell it can beat()."""
    return own.get("reason") is not None and beat(own.get("lock"))


@contextlib.contextmanager
def belled(tag: str, wake: int) -> Iterator[int]:
    """Args:
        tag: the lock tag of the hold.
        wake: the read end of the signal wakeup pipe (armed()).

    Yields:
        The descriptor of the hold's own bell, a FIFO beside its lock, which
        a ring() of another hold and every forwarded signal make readable;
        wake where the council takes no FIFO, so the hold then evaluates at
        each poll (Share.followed()).
    """
    bells: list[int] = []

    def hung(folder: int, name: str) -> None:
        os.mkfifo(name, 0o600, dir_fd=folder)
        bells.append(opened(folder, name, os.O_RDWR))

    at_bell(tag, hung)
    alarms = [signal.set_wakeup_fd(bell, warn_on_full_buffer=False) for bell in bells]
    try:
        yield bells[0] if bells else wake
    finally:
        for bell, alarm in zip(bells, alarms, strict=True):
            signal.set_wakeup_fd(alarm, warn_on_full_buffer=False)
            os.close(bell)
        at_bell(tag, lambda folder, name: os.unlink(name, dir_fd=folder))


def sign_of_life(tag: object) -> float | None:
    """Returns:
        The access time of the bell of the lock tag tag (beat()), None
        without one.
    """
    seen: list[float] = []
    at_bell(tag, lambda folder, name: seen.append(os.stat(name, dir_fd=folder, follow_symlinks=False).st_atime))
    return seen[0] if seen else None


def heard(entries: list[dict], own: dict) -> None:
    """Args:
        entries: the queue's entries; each waiting one but own whose hold
            gave a sign of life (beat()) since it was marked polled is
            marked so at that time (rejoin()), so a hold that only follows
            never counts as silent and a stopped one does.
        own: the entry of the hold that evaluates.
    """
    for entry in entries:
        sign = None if entry["status"] != "waiting" or entry is own else sign_of_life(entry.get("lock"))
        if sign is not None and ("polled" not in entry or sign > entry["polled"]):
            rejoin(entry, sign)


def shaped(kept: object, kinds: dict[str, object]) -> bool:
    """Returns:
        Whether kept is an object that holds each key of kinds as its type.
    """
    return isinstance(kept, dict) and all(key in kept and isinstance(kept[key], kind) for key, kind in kinds.items())


def evaluation(data: dict) -> dict | None:
    """Returns:
        What the last pass left under EVALUATED: {at: its epoch seconds,
        turn: the id of the entry whose own pass comes next or None, since:
        when that turn began, tried: the ids that had theirs in this
        chain(), order: the waiting ids in grant order}; None without one or
        for one no pass wrote.
    """
    kept = data.get(EVALUATED)
    if not shaped(kept, LEFT):
        return None
    return kept if all(isinstance(name, str) for name in kept["tried"] + kept["order"]) else None


def chain(last: dict | None, entry_id: str, now: float) -> list[str]:
    """Args:
        last: evaluation() before this pass.
        entry_id: the entry whose hold evaluates.
        now: the time of this pass.

    Returns:
        The ids that had their turn since the last pass that gave none; a
        turn its hold did not take for a whole interval counts as had, so a
        hung hold never keeps the others from theirs, as does one that began
        after now, before the clock went back.
    """
    if last is None or last["turn"] is None:
        return []
    if last["turn"] == entry_id or 0 <= now - last["since"] < POLL_SECONDS:
        return last["tried"]
    return [*last["tried"], last["turn"]]


def candidates(view: dict, own: dict, verdicts: dict[str, str | None]) -> tuple[list[str], list[str], list[str]]:
    """Args:
        view, own, verdicts: as publish() takes them.

    Returns:
        (the ids of the waiting entries in grant order, those of them that
        had their turn in this chain(), those that poll and had none).
    """
    waiting = {e["id"]: e for e in view["entries"] if e["status"] == "waiting"}
    had = dict.fromkeys([*chain(evaluation(view), own["id"], own["polled"]), own["id"]])
    order, tried = [name for name in verdicts if name in waiting], [name for name in had if name in waiting]
    return order, tried, [name for name in order if name not in tried and not silent(waiting[name], own["polled"])]


def startable_turn(entries: list[dict], names: list[str], refused: Callable[[list[dict], dict], str | None]) -> tuple[str | None, dict[str, str]]:
    """Args:
        entries: the queue's entries, never changed here.
        names: the ids of those a pass lets start, in grant order.
        refused: as publish() takes it.

    Returns:
        (the first one its own pass would grant, or whose check raises, so
        its own pass meets that error; None without one, {id: refused()} of
        those before it).
    """
    lacking: dict[str, str] = {}
    for name in names:
        tried, why = copy.deepcopy(entries), None
        with contextlib.suppress(Exception):
            why = refused(tried, next(e for e in tried if e["id"] == name))
        if why is None:
            return name, lacking
        lacking[name] = why
    return None, lacking


def publish(view: dict, own: dict, verdicts: dict[str, str | None], refused: Callable[[list[dict], dict], str | None]) -> dict[str, str]:
    """Args:
        view: the store data of the pass, own granted in it or not;
            EVALUATED is set in place.
        own: the entry whose hold evaluates, marked polled by this pass.
        verdicts: decide()'s, in grant order.
        refused: (a copy of the entries, one of them) -> why that one lacks
            cores, None when its own pass would grant it (claimed()).

    Returns:
        {entry id: refused()} of the entries that decide() lets start and
        that lack cores. The turn goes to the first one that lacks none, of
        those that poll and had none in this chain(), so a chain of turns
        ends; a grant without such a one gives it to the first waiting
        entry, which measures the load after the grant; after a start in
        the lane for short jobs it may take over the sample before it.
    """
    last, now = evaluation(view), own["polled"]
    order, tried, left = candidates(view, own, verdicts)
    turn, lacking = startable_turn(view["entries"], [name for name in left if verdicts[name] is None], refused)
    if turn is None and own["status"] != "waiting":
        turn = next(iter(left), None)
    since = last["since"] if last is not None and last["turn"] == turn else now
    view[EVALUATED] = {"at": now, "turn": turn, "since": since, "tried": tried, "order": order}
    return lacking


def explain(view: dict, own: dict, known: dict[str, str | None], steps: dict[str, list[str]], fired: list[str] | None) -> str:
    """Args:
        view: the store data of the pass; each waiting entry whose hold
            polls gets the reason and the trace its own pass would keep, one
            that may start keeps those it has.
        own: the entry of the hold that evaluates.
        known: {waiting entry id: why it waits, None for one that may start}
            in grant order.
        steps: decide()'s trace.
        fired: the steps fired in the stall, for labelled(); None while the
            queue is paused.

    Returns:
        The reason own keeps.
    """
    shown = known if fired is None else labelled(known, fired)
    for entry in view["entries"]:
        if entry["status"] == "waiting" and known.get(entry["id"]) is not None and not silent(entry, own["polled"]):
            entry.update(reason=shown[entry["id"]], trace=steps[entry["id"]])
    return own["reason"]


def left_for(data: dict, entry_id: str) -> tuple[dict, dict] | None:
    """Returns:
        (evaluation(), the entry of entry_id); None where that entry needs a
        pass of its own: the last pass left nothing for it, the entry is
        gone or holds other cores than its hold may run on now, or its last
        grant raised (failsafe.UNGRANTED). data is the store as it lies
        there, broken entries among it.
    """
    last = evaluation(data)
    if last is None or entry_id not in last["order"]:
        return None
    own = next((e for e in data["entries"] if isinstance(e, dict) and e.get("id") == entry_id), None)
    return None if own is None or failsafe.UNGRANTED in own or own.get(AFFINITY) != cores.online() else (last, own)


def stands(sample: dict, data: dict, window: float) -> bool:
    """Args:
        sample: the load a pass measured, at: when.
        data: the store data now.
        window: load_limits.sample_seconds.

    Returns:
        Whether a turn may still be decided on sample: it is younger than
        window and no grant came after it. A start in the lane for short
        jobs is no such grant.
    """
    granted = data.get(GRANTED)
    return 0 <= time.time() - sample["at"] < window and (granted is None or isinstance(granted, int | float) and granted < sample["at"])


def sampled(data: dict, window: float) -> dict | None:
    """Args:
        data: the store data that gave a hold its turn.
        window: load_limits.sample_seconds.

    Returns:
        The SAMPLE of the pass that gave the turn, its busy cores by number,
        while it stands(), so the turn is decided on the load that opened
        it; else None, also for one no pass wrote.
    """
    kept = data.get(SAMPLE)
    if not shaped(kept, MEASURED) or not stands(kept, data, window):
        return None
    if not all(core.isdecimal() and isinstance(share, int | float) for core, share in kept["busy"].items()):
        return None
    return {**kept, "busy": {int(core): share for core, share in kept["busy"].items()}}


def named(lease: TextIO) -> bool:
    """Returns:
        Whether LEASE still names the open file lease.
    """
    try:
        return os.path.samestat(os.fstat(lease.fileno()), LEASE.lstat())
    except OSError:
        return False


def renewed() -> bool:
    """Returns:
        Whether LEASE was put in place within the last POLL_SECONDS
        (Share.seize()), so its hold is about to end its first pass.
    """
    try:
        return 0 <= time.time() - LEASE.lstat().st_mtime < POLL_SECONDS
    except OSError:
        return False


class Share:
    """Args:
        entry_id: the entry of the waiting hold. It evaluates every
            POLL_SECONDS while it keeps LEASE, which the kernel frees when
            its process ends, and else reads what the last pass left
            (followed()).
    """

    def __init__(self, entry_id: str) -> None:
        self.entry_id = entry_id
        self.lease: TextIO | None = None
        self.new = True
        self.rung = False
        self.at = 0.0
        self.sample: dict | None = None

    def leads(self) -> bool:
        """Returns:
            Whether this hold evaluates for all: it holds LEASE, taken now
            where it was free and renewed at once, or the council takes no
            such file. A lease another hold took over (seize()) is given up.
        """
        if self.lease is not None and named(self.lease):
            return True
        self.release()
        try:
            self.lease = os.fdopen(nofollow.open_below(watch.ROOT, LEASE, os.O_WRONLY | os.O_CREAT, 0o600), "w", encoding="utf-8")
            taken = nofollow.try_lock(self.lease)
            if taken:
                os.utime(self.lease.fileno())
                taken = named(self.lease)
        except OSError:
            self.release()
            return True
        if not taken:
            self.release()
        return taken

    def seize(self) -> bool:
        """Returns:
            leads(), after LEASE made way for a new one under the store
            lock; one that another hold renewed() before stays, so of
            several holds that found the same old lease one evaluates.
        """
        with contextlib.suppress(OSError), nofollow.locked(watch.ROOT, LOCK, 0o600, None):
            if not renewed():
                with contextlib.suppress(OSError):
                    nofollow.unlink(watch.ROOT, LEASE)
            return self.leads()
        return self.leads()

    def release(self) -> None:
        if self.lease is not None:
            self.lease.close()
            self.lease = None

    def close(self) -> None:
        if self.lease is None:
            return
        self.release()
        data = read_store()
        last = evaluation(data)
        others = [] if last is None else [name for name in last["order"] if name != self.entry_id]
        ring(next((e.get("lock") for name in others for e in data["entries"] if isinstance(e, dict) and e.get("id") == name), None))

    def followed(self, window: float) -> Place | None:
        """Args:
            window: load_limits.sample_seconds.

        Returns:
            (the entry's position, why it waits) as the last pass left them,
            None when this hold evaluates now: it is new, it leads, a pass
            gave it the turn, it has no reason or no bell (follows()), left_for() wants a
            pass of its own, or no pass ended for one and a half
            POLL_SECONDS and no other hold leads since, so it leads from
            now on (seize()).
        """
        leads, self.sample = self.leads(), None
        due, self.new = self.new or leads and not self.rung, False
        data = {} if due else read_store()
        left = left_for(data, self.entry_id)
        if left is None:
            return None
        last, own = left
        if last["turn"] == self.entry_id:
            self.sample = sampled(data, window)
            return None
        if not leads and not 0 <= time.time() - last["at"] < 1.5 * POLL_SECONDS and self.seize():
            return None
        if not follows(own):
            return None
        self.at = last["at"]
        return last["order"].index(self.entry_id) + 1, own.get("reason")

    def decided(self, last: dict | None) -> None:
        """Args:
            last: the EVALUATED of this hold's own pass; after None, a pass
                that raised or granted, another hold evaluates in its place.
        """
        if last is None:
            self.release()
        else:
            self.at = last["at"]

    def spent(self, window: float) -> float:
        """Args:
            window: load_limits.sample_seconds, which a pass measures before
                it decides.

        Returns:
            The seconds of the interval that are over for this hold: for the
            one that leads those since the last pass and window, so passes
            decide POLL_SECONDS apart; 0 for a follower.
        """
        return 0.0 if self.lease is None else time.time() - self.at + window
