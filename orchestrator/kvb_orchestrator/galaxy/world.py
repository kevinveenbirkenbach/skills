from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path

from .. import harbour_release, machine, timing
from ..github import GITHUB
from ..harbour_steer import building
from ..register import REGISTER, read_register
from ..resources import RESOURCES, SAMPLES, rows_between
from ..tasks import worktrees
from ..tree import Tree
from . import facts, newborn, orbits, ships, sites

VIEW_ROUTE = "/api/galaxy"
SURFACE_ROUTE = "/api/galaxy/surface"
ROUTES = (VIEW_ROUTE, SURFACE_ROUTE)
HOME = "hub:home"
GALAXY = {"id": HOME, "label": "Orchestrator", "home": True}
NAME_PARTS = 3
GITHUB_HOST = "github.com"
PROVIDERS = {GITHUB_HOST: "github", "gitlab.com": "gitlab", "codeberg.org": "forgejo"}
GENERIC = "git"
KINDS = ("user", "organization", "unknown")


@dataclass(frozen=True)
class Sources:
    """Args:
        tree: the hub's pkgmgr tree.
        council: the council directory: register, radio and orbit store.
        github: the kept directory of the host GitHub sampler.
        history: the queue history rows.
        jobs: the runner jobs.
        heat: returns facts.heat_of() of the machine, read only for the
            feed.
        checkouts: per planet the newest facts the host client posted
            (checkouts.Checkouts.shown()); the hub reads no checkout itself.
    """

    tree: Tree
    council: Path
    github: Path
    history: list[dict]
    jobs: list[dict]
    heat: Callable[[], dict | None]
    checkouts: dict[str, dict]


@dataclass(frozen=True)
class Context:
    """Args:
        forge: facts.forge_view().
        releases: harbour_release.releases() by tree name.
        built: the repositories whose creation runs (harbour_steer).
        register: the register's task rows.
        tasks: sites.grouped() of the register.
        jobs: facts.job_stamps().
        runner: the runner jobs.
        posts: facts.post_stamps().
        checkouts: Sources.checkouts.
        now: the moment of the read, epoch seconds.
    """

    forge: dict
    releases: dict
    built: dict
    register: dict
    tasks: dict
    jobs: list
    runner: list
    posts: list
    checkouts: dict
    now: float


def machine_heat(hub: object, now: float) -> dict | None:
    """Returns:
        facts.heat_of() of the temp_c of the host sampler's newest row of the
        last machine.WINDOW seconds and of the load_limits `queue.py learned`
        prints, read as the Machine panel reads them; None without a
        temperature, before the queue is asked.
    """
    row = machine.latest(rows_between(hub.kept / RESOURCES / SAMPLES, now - machine.WINDOW, now, 0))
    temp = machine.number(row.get("temp_c"))
    if temp is None:
        return None
    learned = hub.queue_view().get("learned")
    return facts.heat_of(temp, learned.get("load_limits") if isinstance(learned, dict) else None)


def sources_of(hub: object) -> Sources:
    return Sources(hub.tree, hub.council, hub.kept / GITHUB, hub.history.rows(), hub.jobs.listed(), lambda: machine_heat(hub, time.time()), hub.galaxy_checkouts.shown())


def context_of(sources: Sources, tree: dict, now: float) -> Context:
    register = read_register(sources.council / REGISTER)
    return Context(
        forge=facts.forge_view(sources.github),
        releases=harbour_release.releases(sources.tree, sources.council, sources.history, sources.jobs, sources.github),
        built=building(sources.council),
        register=register,
        tasks=sites.grouped(register, worktrees(tree)),
        jobs=facts.job_stamps(sources.history, now),
        runner=sources.jobs,
        posts=facts.post_stamps(sources.council, now),
        checkouts=sources.checkouts,
        now=now,
    )


def name_parts(name: object) -> list[str] | None:
    """Returns:
        Host, owner and repository of a tree name; None for a name of
        another number of parts, an empty part or a dot part.
    """
    parts = name.split("/") if isinstance(name, str) else []
    return parts if len(parts) == NAME_PARTS and all(parts) and not {".", ".."} & set(parts) else None


def repos_of(tree: dict) -> dict[str, dict]:
    """Returns:
        Each repository of the pkgmgr tree once by its name, the first of a
        name; a name name_parts() refuses has no planet.
    """
    found: dict[str, dict] = {}
    for repo in tree.get("repos", []):
        name = repo.get("name") if isinstance(repo, dict) else None
        if name_parts(name) is not None and name not in found:
            found[name] = repo
    return found


def provider_of(host: str) -> str:
    if host in PROVIDERS:
        return PROVIDERS[host]
    return GENERIC


def sun_of(sun_id: str, forge: dict) -> dict:
    """Returns:
        The sun of host/owner: linked while the hub's GitHub account reads
        that owner (facts.forge_view()), its kind user for the account's own
        login, organization for another owner it reads and unknown for an
        unlinked one; provider by host, GENERIC for a host without a known
        forge.
    """
    host, owner = sun_id.split("/")
    linked = host == GITHUB_HOST and owner.lower() in forge["owners"]
    kind = KINDS[0] if linked and owner.lower() == forge["viewer"] else KINDS[1] if linked else KINDS[2]
    return {"id": sun_id, "galaxy": HOME, "provider": provider_of(host), "owner": owner, "kind": kind, "linked": linked}


def activity_of(name: str, repo: dict, commits: list[int], context: Context) -> int:
    tasks = facts.task_stamps(context.tasks.get(name, []))
    found = (commits, facts.planet_jobs(context.jobs, repo), tasks, facts.planet_posts(context.posts, name))
    return facts.activity(found, context.now)


def moon_facts(found: dict | None, branch: str) -> dict | None:
    """Returns:
        The host client's facts of a planet's branch, {ahead, behind,
        houses, requirements}; None without them.
    """
    return found["moons"].get(branch) if found is not None else None


def counts_of(moon: dict | None) -> tuple[int, int] | None:
    return (moon["behind"], moon["ahead"]) if moon is not None else None


def moon_of(name: str, row: dict, counts: tuple[int, int] | None, ci: str | None) -> dict:
    behind, ahead = counts if counts is not None else (None, None)
    distance = ahead + behind if counts is not None else None
    return {"id": f"{name}@{row['name']}", "planet": name, "branch": row["name"], "ahead": ahead, "behind": behind, "distance": distance, "ci": ci}


def moons_of(name: str, repo: dict, found: dict | None, state: str | None, forge: dict) -> list[dict]:
    """Returns:
        One moon per branch row of the repository: ahead and behind against
        the default branch's tip as the host client counted them (None
        without its facts), their sum as its distance, and facts.moon_ci().
    """
    default = repo.get("default")
    prs = facts.open_prs(forge["prs"], name)
    return [moon_of(name, row, counts_of(moon_facts(found, row["name"])), facts.moon_ci(row["name"], default, state, prs.get(row["name"]))) for row in repo.get("branches", [])]


def planet_of(name: str, repo: dict, context: Context) -> tuple[dict, list[dict]]:
    """Returns:
        (planet, moons): the planet {id, sun, size, activity, ci, building,
        sites}, size the bytes of the files its default branch tracks (None
        without the host client's facts) and sites its unfinished
        construction sites; and moons_of() it.
    """
    found = context.checkouts.get(name)
    state = facts.planet_ci(context.releases.get(name))
    built = sites.planet_sites(name, context.tasks.get(name, []), context.forge, found, [])
    commits = found["commits"] if found is not None else []
    planet = {
        "id": name, "sun": name.rsplit("/", 1)[0], "size": found["size"] if found is not None else None, "activity": activity_of(name, repo, commits, context),
        "ci": state, "building": name in context.built, "sites": sites.unfinished(built),
    }
    return planet, moons_of(name, repo, found, state, context.forge)


def by_parent(items: list[dict], parent: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for item in items:
        found.setdefault(item[parent], []).append(item["id"])
    return found


def orbited(items: list[dict], kind: str, parent: str | None, store: dict | None) -> list[dict]:
    """Returns:
        items, each with its orbit {slot} of store, a planet's with its
        ring; orbit None while store is the error state.
    """
    found = []
    for item in items:
        slot = store[kind][item[parent] if parent else HOME][item["id"]] if store is not None else None
        orbit = None if slot is None else {"ring": orbits.ring_of(slot), "slot": slot} if kind == "planets" else {"slot": slot}
        found.append({**item, "orbit": orbit})
    return found


def view(sources: Sources, now: float) -> dict:
    """Args:
        sources: what the galaxy reads.
        now: the moment of the read, epoch seconds.

    Returns:
        The whole galaxy in one answer (394 decision 5): the own hub as the
        one galaxy, a sun per host and owner, a planet per repository of the
        pkgmgr tree, a moon per branch row, each with its stored orbit
        (orbits.orbits(), orbits None in its error state), plots, the slots
        of the repositories whose creation failed (400), the ships of
        ships.ships_of() and hud heat, sources.heat() (408 decision 9);
        stations, heroes and the rest of hud stay empty until 406, 402 and
        404 fill them. Reads only: the orbit store is the one file it writes.
    """
    with timing.phase("repos"):
        tree = sources.tree.get()
    with timing.phase("context"):
        context = context_of(sources, tree, now)
    with timing.phase("planets"):
        found = [planet_of(name, repo, context) for name, repo in repos_of(tree).items()]
    planets, plots = newborn.grown([planet for planet, _ in found], context.built, sources.council)
    moons = [moon for _, listed in found for moon in listed]
    suns = [sun_of(sun_id, context.forge) for sun_id in sorted({one["sun"] for one in (*planets, *plots)})]
    wanted = {"suns": {HOME: [sun["id"] for sun in suns]}, "planets": by_parent([*planets, *plots], "sun"), "moons": by_parent(moons, "planet"), "stations": {}}
    with timing.phase("orbits"):
        store = orbits.orbits(sources.council, wanted)
    with timing.phase("ships"):
        sailing = ships.ships_of(repos_of(tree), moons, context.forge, sources, now)
    return {
        "galaxy": dict(GALAXY), "galaxies": [dict(GALAXY)], "suns": orbited(suns, "suns", None, store), "planets": orbited(planets, "planets", "sun", store), "plots": orbited(plots, "planets", "sun", store),
        "moons": orbited(moons, "moons", "planet", store), "stations": [], "ships": sailing, "heroes": [], "hud": {"heat": sources.heat()}, "orbits": "ok" if store is not None else None, "read_at": int(now),
    }


def read(handler: object) -> dict:
    with timing.phase("sources"):
        sources = sources_of(handler.server.hub)
    return view(sources, time.time())


def refused(handler: object, _path: str, _body: bytes) -> None:
    """Args:
        handler: the request's Handler. A galaxy read route only reads (394
            decision 7), so a POST to it answers 405 naming GET.
    """
    handler.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
    handler.send_header("Allow", "GET")
    handler.send_header("Content-Length", "0")
    handler.end_headers()
