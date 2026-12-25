from __future__ import annotations

import time
from pathlib import Path

from .. import galaxy_hosts, timing
from ..crons import OUTCOME, queue_entries
from ..harbour_release import homes
from ..joblogs import JOBS_SHOWN, entry_job, named, row_job
from ..records import epoch, read_json
from . import facts, orbits, world
from .deploys import deploying, planet_at, target_of

HEALTH_FILE = "hosts-health.json"
TARGET = "deploy_target"
CONFIGURED = "ok"
NOT_CONFIGURED = "not configured"
LAMPS = {"done": "green", "failed": "red", "running": "amber", "none": "dark"}
UNKNOWN = "target-unknown"
ACTIVE = "active"
RUNNING = "running"


def running(entry: dict) -> bool:
    return entry.get(OUTCOME) is None and entry.get("status") == ACTIVE


def finished_to(host: str, history: list[dict], seen: set[str]) -> list[dict]:
    """Returns:
        The finished deploy jobs of the queue history whose row names host
        as its TARGET, the target queue.py hold recorded from the command
        when it queued, so the row alone attributes it, whenever it ran.
    """
    rows = [row for row in history if deploying(row) and named(row, None) and row["log"] not in seen and row.get(TARGET) == host and epoch(row.get("end")) is not None]
    return [{**row_job(row), "cmd": host} for row in sorted(rows, key=lambda row: -row["end"])]


def desk_of(host: str, entries: list[dict], history: list[dict]) -> list[dict]:
    """Returns:
        The log desk of a station (406 decision 8): its running deploy jobs,
        then the finished ones of the queue history, newest first, at most
        JOBS_SHOWN, each {job, kind, cmd, status, exit, start, end} as the
        queue's log list gives it, job its unique log name, cmd the host, so
        no command reaches the feed.
    """
    live = sorted((entry for entry in entries if running(entry) and named(entry, None) and epoch(entry.get("granted")) is not None and target_of(entry.get("cmd")) == host), key=lambda entry: -epoch(entry["granted"]))
    jobs = [{**entry_job(entry), "cmd": host} for entry in live]
    return (jobs + finished_to(host, history, {job["job"] for job in jobs}))[:JOBS_SHOWN]


def lamp_of(desk: list[dict], now: float) -> dict:
    """Returns:
        {state, age} of a station's health lamp (406 decision 7): amber while
        its newest deploy job runs, green once it ended with exit 0, red
        once it failed, dark without a record; age the seconds since it
        ended or, while it runs, since it started, None for none.
    """
    if not desk:
        return {"state": LAMPS["none"], "age": None}
    newest = desk[0]
    state = LAMPS[RUNNING] if newest["status"] == RUNNING else LAMPS["done"] if newest["exit"] == 0 else LAMPS["failed"]
    stamp = epoch(newest["end"]) if newest["end"] is not None else epoch(newest["start"])
    return {"state": state, "age": None if stamp is None else max(0, int(now - stamp))}


def probes_of(council: Path) -> dict:
    """Returns:
        The probe results of HEALTH_FILE, which the host client writes into
        the council directory: per host per application {ok, status, ts};
        {} without the file.
    """
    data = read_json(council / HEALTH_FILE)
    probes = data.get("probes") if isinstance(data, dict) else None
    return probes if isinstance(probes, dict) else {}


def probe_of(found: object, now: float) -> dict | None:
    if not isinstance(found, dict) or type(found.get("ok")) is not bool:
        return None
    stamp, status = epoch(found.get("ts")), found.get("status")
    return {"ok": found["ok"], "status": status if type(status) is int else None, "age": None if stamp is None else max(0, int(now - stamp))}


def bays_of(station: dict, probes: dict, now: float) -> list[dict]:
    """Returns:
        One bay per application of the host {application, probe}: probe its
        last probe_of() result with its age, None for an application without
        one.
    """
    own = probes.get(station["name"])
    found = own if isinstance(own, dict) else {}
    return [{"application": name, "probe": probe_of(found.get(name), now)} for name in station["applications"]]


def station_view(station: dict, desk: list[dict], probes: dict, now: float) -> dict:
    lamp = lamp_of(desk, now)
    kept = {key: station[key] for key in ("id", "sun", "type", "groups", "applications", "hardware")}
    return {**kept, "health": lamp["state"], "lamp": lamp, "bays": bays_of(station, probes, now), "desk": desk}


def waiting_ships(entries: list[dict], repos: dict[str, dict]) -> list[dict]:
    """Returns:
        A ship per running deploy job whose target target_of() cannot read
        (406 decision 9): it waits at its planet's release harbour, to None,
        flagged UNKNOWN; a job outside every planet has none.
    """
    places = {name: homes(repo) for name, repo in repos.items()}
    unread = [entry for entry in entries if running(entry) and target_of(entry.get("cmd")) is None]
    found = [(entry, planet_at(entry.get("workdir"), places)) for entry in unread]
    return [{"id": f"deploy:{entry['id']}", "kind": "deploy", "from": planet, "to": None, "sails": [], "flag": UNKNOWN, "progress": 0.0} for entry, planet in found if planet is not None]


def deploy_entries(sources: world.Sources) -> list[dict]:
    history = sources.history
    return [entry for entry, _ in queue_entries(sources.council, lambda: history) if deploying(entry) and isinstance(entry.get("id"), str)]


def hosts_read(setting: dict | None) -> dict:
    return galaxy_hosts.stations_of(setting) if setting is not None else {"stations": [], "hosts_errors": []}


def complete(feed: dict, sources: world.Sources, setting: dict | None, now: float) -> dict:
    """Args:
        feed: world.view()'s galaxy.
        sources: what it read.
        setting: galaxy_hosts.configured(), None without the signed setting.
        now: the moment of the read, epoch seconds.

    Returns:
        feed with its stations (406): station_view() of each host of
        galaxy_hosts.stations_of(), each with its stored slot on the inner
        orbit of its sun, a sun added for an inventory's sun no planet
        brought; the waiting_ships(); hosts CONFIGURED or NOT_CONFIGURED and
        hosts_errors, the inventory files that did not parse.
    """
    entries = deploy_entries(sources)
    read = hosts_read(setting)
    probes = probes_of(sources.council)
    stations = [station_view(raw, desk_of(raw["name"], entries, sources.history), probes, now) for raw in read["stations"]]
    known = [sun["id"] for sun in feed["suns"]]
    forge = facts.forge_view(sources.github)
    added = [world.sun_of(sun, forge) for sun in sorted({one["sun"] for one in stations} - set(known))]
    store = orbits.orbits(sources.council, {"suns": {world.HOME: known + [sun["id"] for sun in added]}, "stations": world.by_parent(stations, "sun")})
    return {
        **feed, "suns": feed["suns"] + world.orbited(added, "suns", None, store), "stations": world.orbited(stations, "stations", "sun", store),
        "ships": feed["ships"] + waiting_ships(entries, world.repos_of(sources.tree.get())), "hosts": CONFIGURED if setting is not None else NOT_CONFIGURED,
        "hosts_errors": read["hosts_errors"],
    }


def read(handler: object) -> dict:
    hub = handler.server.hub
    now = time.time()
    with timing.phase("sources"):
        sources = world.sources_of(hub)
    feed = world.view(sources, now)
    with timing.phase("stations"):
        return complete(feed, sources, galaxy_hosts.configured(hub), now)
