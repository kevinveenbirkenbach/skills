"""Returns:
    What the hub runs for a POST of a runner (run_of()) and whether that POST
    needs the signature of the paired host client (signed()). A hub without a
    paired host client takes them as before; the rootless Docker runner holds
    no host key, so its own calls pass without one.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from . import galaxy
from .admitting import ADMISSION_ROUTE
from .containers import CONTAINERS_POST
from .errors import ToolError
from .fields import decode
from .signed import signing

JOB_ROUTE = re.compile(r"/api/runner/([0-9a-f]{16})/(claim|report|admit)")
PREVIEWS_ROUTE = "/api/runner/previews"
RESTART_ROUTE = "/api/runner/restart"
RECORDS = {RESTART_ROUTE: "restart_runner", CONTAINERS_POST: "record_containers", "/api/runner/harnesses": "record_harnesses", "/api/sources/details": "record_details", PREVIEWS_ROUTE: "record_preview", "/api/runner/places": "record_places", "/api/runner/checks": "record_checks"}
JOB_CALLS = {"claim": "claim", "report": "report", "admit": "runner_admit"}


def taken(path: str) -> bool:
    return path in RECORDS or path == galaxy.FACTS_ROUTE or any(route.fullmatch(path) for route in (JOB_ROUTE, ADMISSION_ROUTE))


def run_of(hub: object, path: str, body: bytes) -> Callable[[], dict]:
    """Args:
        hub: the Hub that answers.
        path: a path taken() names.
    """
    if path == galaxy.FACTS_ROUTE:
        return lambda: galaxy.record(hub, body)
    if path in RECORDS:
        return lambda: getattr(hub, RECORDS[path])(body)
    if (job := JOB_ROUTE.fullmatch(path)) is not None:
        return lambda: getattr(hub, JOB_CALLS[job.group(2)])(job.group(1), body)
    admission, verb = ADMISSION_ROUTE.fullmatch(path).groups()
    if verb == "hold":
        return lambda: hub.admission_hold(admission)
    return lambda: getattr(hub, f"admission_{verb}")(admission, body)


def docker_restart(body: bytes) -> bool:
    try:
        return "scope" in decode(body)
    except ToolError:
        return False


def from_docker(hub: object, path: str, body: bytes) -> bool:
    """Returns:
        Whether the call can only touch what the Docker runner owns: its
        container list, the restart of its scope, or a Docker job.
    """
    if path == RESTART_ROUTE:
        return docker_restart(body)
    route = JOB_ROUTE.fullmatch(path)
    job = hub.jobs.get(route.group(1)) if route else None
    return path == CONTAINERS_POST or (job is not None and not job.get("kind") and signing.docker_row(job.get("command")))


def signed(hub: object, path: str, body: bytes) -> bool:
    return path == galaxy.FACTS_ROUTE or (hub.paired_host() is not None and not from_docker(hub, path, body))
