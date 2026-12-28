from __future__ import annotations

import contextlib
import json
import random
import statistics
from collections.abc import Iterator
from unittest import mock

from kvb_org_queue import support as fixtures

SHIPPED = fixtures.REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json"
CORES = 16
RAM_BYTES = 64 * 1024**3
STEP = 5
POLL = 20
RAMP = 300
START = fixtures.NOW
BASELINE = {"ram": 25.0, "cpu": 5.0}
SHORT, LONG = "short", "long"
Taught = tuple[object, tuple[dict, dict, dict]]
Cooling = tuple[dict[str, str], float]


def job(seq: int, group: str, kind: str, at: float, size: tuple[float, float, float]) -> dict:
    """Args:
        seq: its arrival.
        group: SHORT or LONG, what the waits are counted under.
        kind: its queue kind.
        at: seconds after START it is queued.
        size: (how long it runs in seconds, the RAM and the CPU it takes
            while it runs, in percent of the host).
    """
    seconds, ram, cpu = size
    name = f"{group}-{kind}"
    return fixtures.job(seq, id=f"{kind}-{seq}", kind=kind, workdir=f"/w{seq}", need_gb=0, enqueued=START + at, aliases=[f"w: {name}"], command_id=name, cmd=name, claims=[f"/w{seq}"],
                        polled=START + at, granted=None, session="s1", group=group, seconds=seconds, took={"ram": ram, "cpu": cpu})


def mixed_day(seed: int, hours: float) -> list[dict]:
    """Returns:
        The jobs of hours of work drawn with seed: long ones of 10 to 45
        minutes, two and a half an hour and one in five of the exclusive
        kind test, and short ones of 5 to 50 seconds, in bursts of one to
        four, sixteen bursts an hour.
    """
    draw = random.Random(seed)
    arrivals = [(draw.uniform(0, hours * 3600), LONG, draw.choice(("iteration", "docker", "iteration", "docker", "test"))) for _ in range(round(2.5 * hours))]
    for _ in range(round(16 * hours)):
        at = draw.uniform(0, hours * 3600)
        arrivals += [(at + draw.uniform(0, 30), SHORT, draw.choice(("iteration", "docker", "test-nostack"))) for _ in range(draw.randint(1, 4))]
    jobs = []
    for seq, (at, group, kind) in enumerate(sorted(arrivals), 1):
        size = (draw.uniform(600, 2700), draw.uniform(15, 30), draw.uniform(25, 50)) if group == LONG else (draw.uniform(5, 50), draw.uniform(0.2, 1.4), draw.uniform(1, 6))
        jobs.append(job(seq, group, kind, at, size))
    return jobs


def history(jobs: list[dict]) -> list[dict]:
    """Returns:
        Five finished runs of every command of jobs from the day before.
    """
    first = {entry["aliases"][0]: entry for entry in reversed(jobs)}
    rows = []
    for name, entry in first.items():
        long = entry["group"] == LONG
        seconds, ram, cpu = (1500, 22.0, 35.0) if long else (25, 1.0, 4.0)
        for n in range(5):
            end = START - 86400 + 60 * n
            rows.append(fixtures.history_row(len(rows), kind=entry["kind"], signature=name, command_id=entry["command_id"], start=end - seconds, end=end, minutes=round(seconds / 60, 2), tree_ram=ram, tree_cpu=cpu,
                                             tree_rss_max=ram / 100 * RAM_BYTES, tree_cpu_s=cpu / 100 * CORES * seconds))
    return rows


@contextlib.contextmanager
def host(queue: object, rows: list[dict]) -> Iterator[tuple[dict, dict, dict]]:
    """Args:
        queue: the loaded queue.py.
        rows: the council's history.

    Yields:
        (the shipped config, the learned signatures, the learned kinds) on a
        host of CORES cores and RAM_BYTES without a register.
    """
    cfg = json.loads(SHIPPED.read_text(encoding="utf-8"))
    memory = {"available": 60.0, "swap_free": None, "psi_some": 0.0, "psi_full": 0.0, "swap_out_mb_min": 0.0, "container_swap_gb": 0.0}
    with contextlib.ExitStack() as stack:
        for name, value in {"history_rows": rows, "host_ram": RAM_BYTES, "register_ranks": {}, "agent_ranks": {}, "after_waits": {}, "stage": "ok", "silenced": False}.items():
            stack.enter_context(fixtures.everywhere(queue, name, return_value=value))
        stack.enter_context(mock.patch.object(queue.watch, "core_times", return_value=dict.fromkeys(range(CORES), (0, 0))))
        stack.enter_context(mock.patch.object(queue.watch, "memory", return_value=memory))
        yield cfg, *queue.taught(cfg, START)


class Day:
    """Args:
        taught: (the loaded queue.py, inside host(); what host() yields).
        jobs: the jobs of the day.
        cooling: ({group: a reason for every job of it while a job runs that
            started through the lane or ended less than linger seconds ago},
            linger), a cause no load shows, such as heat; None for none.
        baseline: the load beside the queue's jobs.
    """

    def __init__(self, taught: Taught, jobs: list[dict], baseline: dict[str, float], cooling: Cooling | None) -> None:
        self.queue, self.learned = taught
        self.baseline = baseline
        self.held, self.linger = cooling if cooling is not None else ({}, 0.0)
        self.pending = sorted(({**entry} for entry in jobs), key=lambda entry: entry["enqueued"])
        self.entries: list[dict] = []
        self.data: dict = {}
        self.waited: dict[str, list[float]] = {SHORT: [], LONG: []}
        self.most = 0
        self.cooled = 0.0

    def load(self) -> dict[str, float]:
        active = [entry for entry in self.entries if entry["status"] == "active"]
        return {resource: used + sum(entry["took"][resource] for entry in active) for resource, used in self.baseline.items()}

    def poll(self, own: dict, now: float) -> None:
        """Args:
            own: the waiting job this poll decides for as passed() does,
                started in place when granted. Every job of a day decides
                for itself; the turns of real holds are not played.
            now: epoch seconds.
        """
        queue, (cfg, signatures, kinds) = self.queue, self.learned
        load = self.load()
        own["polled"] = now
        live = queue.Live(cpu=min(load["cpu"], 100.0), mem=load["ram"], admitted=0.0, now=now, ramp=RAMP)
        loaded = queue.held_back(cfg, self.entries, signatures, kinds, live)
        if now < self.cooled:
            loaded |= {entry["id"]: self.held[entry["group"]] for entry in self.entries if entry["status"] == "waiting" and entry["group"] in self.held}
        if not (longer := queue.longer_waits(self.entries, (signatures, kinds), now)):
            self.data.pop(queue.shortlane.SINCE, None)
        poll = queue.Poll(free_gb=500.0, now=now, signatures=signatures, kinds=kinds, loaded=loaded, load=load, drain=self.data.get(queue.DRAIN), target=None,
                          memory=None, granted=None, since=self.data.get(queue.shortlane.SINCE))
        verdicts, drain, _ = queue.decide(cfg, self.entries, poll)
        self.data[queue.DRAIN] = queue.latched(self.data, drain, now)
        if verdicts[own["id"]] is not None:
            own["reason"] = verdicts[own["id"]]
            return
        own.update(status="active", granted=now, granted_mem=load["ram"], granted_cpu=load["cpu"], footprint=queue.need_of(cfg, own, signatures, kinds))
        if own["id"] in poll.lanes:
            own.update(footprint=queue.lane_share(), lane=0)
            if longer:
                self.data.setdefault(queue.shortlane.SINCE, now)
        self.most = max(self.most, sum("lane" in entry for entry in self.entries))
        self.waited[own["group"]].append(now - own["enqueued"])

    def waiting(self) -> list[dict]:
        return [entry for entry in self.entries if entry["status"] == "waiting"]

    def turned(self, now: float) -> None:
        """Args:
            now: epoch seconds the day reached: jobs that ended leave, those
                queued by then arrive.
        """
        if any("lane" in entry for entry in self.entries):
            self.cooled = now + self.linger
        self.entries = [entry for entry in self.entries if entry["status"] == "waiting" or entry["granted"] + entry["seconds"] > now]
        while self.pending and self.pending[0]["enqueued"] <= now:
            self.entries.append(self.pending.pop(0))

    def run(self, hours: float) -> dict[str, list[float]]:
        """Returns:
            {group: the seconds each of its jobs waited}; a job still waiting
            hours after START counts with what it waited until then.
        """
        end = START + hours * 3600
        now = START
        while now < end and (self.pending or self.waiting()):
            self.turned(now)
            for own in self.waiting():
                if (now - own["enqueued"]) % POLL < STEP:
                    self.poll(own, now)
            now += STEP
        for entry in self.waiting():
            self.waited[entry["group"]].append(end - entry["enqueued"])
        return self.waited


def summary(waited: dict[str, list[float]]) -> dict[str, tuple[int, float, float, float]]:
    """Returns:
        {group: (its jobs, their median and longest wait in minutes, the
        share in percent that waited more than ten minutes)}.
    """
    return {group: (len(found), round(statistics.median(found) / 60, 1), round(max(found) / 60, 1), round(100 * sum(wait > 600 for wait in found) / len(found), 1))
            for group, found in waited.items() if found}
