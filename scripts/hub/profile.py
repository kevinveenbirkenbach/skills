#!/usr/bin/env python3
"""Names the requests that cost a running hub the most processor time.

Args:
    port: the port the hub answers on.
    pid: the process of the hub on this computer.
    seconds: how long it watches the hub before it asks anything itself.
    log: the command that prints the log of the hub; {since} in it becomes the epoch second the watch began.
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import dataclasses
import http.client
import os
import re
import subprocess
import sys
import time
from pathlib import Path

GUARD = {"X-Kvb-Orchestrator": "1"}
ANSWERED = re.compile(r'"([A-Z]+) (/\S*)" [0-9]{3} ')
IDENT = re.compile(r"[0-9a-f]{16,}")
READS = frozenset((
    "/", "/api/accounts", "/api/audit", "/api/board", "/api/circles", "/api/cloud-agents", "/api/connections", "/api/containers", "/api/events", "/api/externals", "/api/firewall", "/api/flow", "/api/flows",
    "/api/galaxy", "/api/galaxy/citadel", "/api/github", "/api/harbour", "/api/humans", "/api/limits", "/api/machine", "/api/match", "/api/match/closed", "/api/models", "/api/notes",
    "/api/openproject", "/api/principals", "/api/queue", "/api/rates", "/api/resources", "/api/routing", "/api/scores", "/api/skills", "/api/slow", "/api/sources",
    "/api/state", "/api/stream", "/api/tree", "/api/view", "/api/wip",
))
ROUNDS = 3
SHARED_SECONDS = 2.2
PATIENCE = 60
MINUTE = 60
MILLIS = 1000
PERCENT = 100
ENDED_PROGRAMS = slice(13, 15)

Request = tuple[str, str]


@dataclasses.dataclass(frozen=True)
class Watched:
    """Args:
        asked: how often each (method, address) stood in the log of the hub.
        load: the processor seconds the hub used.
        seconds: how long the hub was watched.
    """

    asked: collections.Counter[Request]
    load: float
    seconds: float

    def per_minute(self, request: Request) -> float:
        return self.asked[request] * MINUTE / self.seconds


class Meter:
    def __init__(self, pid: int) -> None:
        """Args:
            pid: the process of the hub; any user may read its times.
        """
        found = ctypes.c_int()
        error = ctypes.CDLL(None).clock_getcpuclockid(pid, ctypes.byref(found))
        if error:
            raise ProcessLookupError(error, os.strerror(error), str(pid))
        self.clock = found.value
        self.stat = Path("/proc") / str(pid) / "stat"

    def seconds(self) -> float:
        """Returns:
            The processor seconds of all threads of the hub so far, and of the programs it started that ended.
        """
        ticks = self.stat.read_text(encoding="utf-8").rpartition(")")[2].split()[ENDED_PROGRAMS]
        return time.clock_gettime(self.clock) + sum(map(int, ticks)) / os.sysconf("SC_CLK_TCK")


def requests_of(log: str) -> collections.Counter[Request]:
    """Args:
        log: the log of the hub.

    Returns:
        How often each request stands in it, an id in an address written as *.
    """
    return collections.Counter((method, IDENT.sub("*", address)) for method, address in ANSWERED.findall(log))


def watch(meter: Meter, seconds: float, log: list[str]) -> Watched:
    began, used = time.time(), meter.seconds()
    time.sleep(seconds)
    load = meter.seconds() - used
    printed = subprocess.run([part.replace("{since}", str(int(began))) for part in log], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True)
    return Watched(requests_of(printed.stdout), load, seconds)


def ask(port: int, address: str) -> int:
    """Returns:
        The status of the answer, read to its end. The guard header marks a client of the host, so the hub does not take
        a read of the Match for the operator's.
    """
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=PATIENCE)
    try:
        link.request("GET", address, headers=GUARD)
        answer = link.getresponse()
        answer.read()
        return answer.status
    finally:
        link.close()


def costs(port: int, meter: Meter, addresses: list[str]) -> tuple[dict[str, float], dict[str, int]]:
    """Args:
        addresses: what to ask for, ROUNDS times each; before each request the time passes for which the hub shares one
            built answer, so each one is built anew as for an open page.

    Returns:
        The processor seconds of one answer per address, and the status of each address that did not answer 200.
    """
    spent, refused = dict.fromkeys(addresses, 0.0), {}
    for address in addresses * ROUNDS:
        if address not in refused:
            time.sleep(SHARED_SECONDS)
            before = meter.seconds()
            status = ask(port, address)
            spent[address] += meter.seconds() - before
            if status != http.HTTPStatus.OK:
                refused[address] = status
    return {address: used / ROUNDS for address, used in spent.items() if address not in refused}, refused


def unmeasured(watched: Watched, cost: dict[str, float], refused: dict[str, int]) -> list[str]:
    """Returns:
        A line for each request nobody measured with the reason, below their heading; none while all are measured.
    """
    left = sorted((request for request in watched.asked if request[0] != "GET" or request[1] not in cost), key=watched.per_minute, reverse=True)
    reasons = {request: f"answered {refused[request[1]]}" if request[0] == "GET" and request[1] in refused else "not asked" for request in left}
    lines = [f"{watched.per_minute(request):8.1f}  {' '.join(request)} ({reasons[request]})" for request in left]
    return ["Not measured, with how often each was asked per minute:", *lines] if lines else []


def report(watched: Watched, cost: dict[str, float], refused: dict[str, int]) -> list[str]:
    """Returns:
        The lines to print: the most expensive request first, then what the measured ones explain of the load, then
        those of unmeasured().
    """
    load = watched.load * MINUTE / watched.seconds
    paid = {address: watched.per_minute(("GET", address)) * each for address, each in cost.items()}
    rows = [f"{paid[address] * MILLIS:8.0f} {paid[address] / load * PERCENT:6.0f} {watched.per_minute(('GET', address)):9.1f} {cost[address] * MILLIS:9.1f}  GET {address}" for address in sorted(paid, key=paid.__getitem__, reverse=True)]
    return [
        f"The hub used {load * MILLIS:.0f} ms of processor time per minute, watched for {watched.seconds:.0f} s.",
        " ms/min  share %   per min   ms each  request",
        *rows,
        f"These requests explain {sum(paid.values()) / load * PERCENT:.0f} % of it.",
        *unmeasured(watched, cost, refused),
    ]


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Names the requests that cost a running hub the most processor time.")
    parser.add_argument("port", type=int)
    parser.add_argument("pid", type=int)
    parser.add_argument("seconds", type=float)
    parser.add_argument("log", nargs=argparse.REMAINDER)
    given = parser.parse_args(arguments)
    meter = Meter(given.pid)
    watched = watch(meter, given.seconds, given.log)
    if not watched.asked:
        print("orchestrator-profile: the log names no request; open the hub in a browser and try again", file=sys.stderr)
        return 1
    addresses = sorted(address for method, address in watched.asked if method == "GET" and address in READS)
    print("\n".join(report(watched, *costs(given.port, meter, addresses))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
