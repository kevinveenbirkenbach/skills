from __future__ import annotations

import re
import time

from .. import timing
from ..errors import Missing, ToolError
from ..fields import single
from . import facts, sites, world

ISSUE_TITLES = 20
TITLE_LIMIT = 120
ID_LIMIT = 600
PRINTABLE = re.compile(r"[^\x00-\x1f\x7f]+")
KEYS = ("planet", "moon")
UNLABELLED = ""
OPEN = "open"
BOOK = ("file", "number", "title", "open", "total")
ASKED = "name exactly one of planet=<host/owner/repository> and moon=<host/owner/repository@branch>, printable, at most 600 characters"
SEPARATORS = "a planet id is host/owner/repository: three name parts and no further path separator"


def asked(query: dict[str, list[str]]) -> tuple[str, str, str]:
    """Returns:
        (planet, branch, kind): the planet id and, for a moon, its branch,
        kind planet or moon. ToolError (400) unless exactly one of KEYS is
        given once, printable and at most ID_LIMIT characters, and for an id
        with other than three name parts or a moon without a branch.
    """
    named = [(key, value) for key in KEYS if (value := single(query, key)) is not None]
    if len(named) != 1 or not PRINTABLE.fullmatch(named[0][1]) or len(named[0][1]) > ID_LIMIT:
        raise ToolError(ASKED)
    kind, given = named[0]
    planet, _, branch = given.partition("@") if kind == KEYS[1] else (given, "", "")
    if world.name_parts(planet) is None or (kind == KEYS[1] and not branch):
        raise ToolError(SEPARATORS)
    return planet, branch, kind


def requirements_of(found: dict | None) -> list[dict] | None:
    """Returns:
        {file, number, title, open, total} of every requirement document of
        the default branch, one book of the library each; None without the
        host client's facts.
    """
    if found is None:
        return None
    return [{key: doc[key] for key in BOOK} for doc in found["requirements"]]


def issues_of(name: str, forge: dict) -> dict | None:
    """Returns:
        {open, stalls}: the planet's open issues of the GitHub sample, one
        stall {label, count, titles} per label, an issue without one under
        UNLABELLED, the largest first; None for a planet whose tracker the
        hub's GitHub account does not read.
    """
    short = facts.short_name(name)
    if not name.startswith(f"{world.GITHUB_HOST}/") or facts.owner_of(short) not in forge["owners"]:
        return None
    mine = [issue for issue in forge["issues"] if issue["repo"].lower() == short and str(issue.get("state", "")).lower() == OPEN]
    stalls: dict[str, list[str]] = {}
    for issue in mine:
        for label in issue["labels"] if issue["labels"] else [UNLABELLED]:
            stalls.setdefault(label, []).append(str(issue.get("title", ""))[:TITLE_LIMIT])
    ranked = sorted(stalls.items(), key=lambda item: (-len(item[1]), item[0]))
    return {"open": len(mine), "stalls": [{"label": label, "count": len(titles), "titles": titles[:ISSUE_TITLES]} for label, titles in ranked]}


def tags_of(found: dict | None, release: object) -> list[dict]:
    """Returns:
        {name, ts} of the planet's tags, newest first: the host client's,
        else those of its release facts.
    """
    if found is not None:
        return found["tags"]
    kept = release.get("tags") if isinstance(release, dict) else None
    return [{"name": version, "ts": ts} for ts, version in sorted(kept, reverse=True)] if isinstance(kept, list) else []


def workshop_of(name: str, repo: dict, state: str | None, forge: dict) -> list[dict]:
    """Returns:
        One bridge {moon, branch, ci, worktrees} per branch row, ci as
        facts.moon_ci() colours it, worktrees one bench each.
    """
    prs = facts.open_prs(forge["prs"], name)
    default = repo.get("default")
    return [
        {"moon": f"{name}@{row['name']}", "branch": row["name"], "ci": facts.moon_ci(row["name"], default, state, prs.get(row["name"])), "worktrees": [tree["path"] for tree in row["worktrees"]]}
        for row in repo.get("branches", [])
    ]


def labelled(district: dict, label: str) -> dict:
    if not district["root"]:
        return district
    return {**district, "name": label, "buildings": [{**building, "name": label} for building in district["buildings"]]}


def folders_of(name: str, found: dict | None) -> list[dict] | None:
    """Returns:
        The underground's districts the host client counted, the root's own
        files labelled with the repository's name; None without its facts.
    """
    if found is None:
        return None
    return [labelled(district, name.rsplit("/", 1)[-1]) for district in found["folders"]]


def planet_surface(name: str, repo: dict, context: world.Context) -> dict:
    """Returns:
        The town of a planet (397): readme, ci, release
        (facts.release_light()), requirements, issues, tags, workshop,
        folders and sites, of the host client's facts of its checkout and
        the hub's kept forge facts; checkout false and readme, requirements
        and folders None without the client's facts (397 decision 8).
    """
    found = context.checkouts.get(name)
    release = context.releases.get(name)
    state = facts.planet_ci(release)
    tags = tags_of(found, release)
    built = sites.planet_sites(name, context.tasks.get(name, []), context.forge, found, [tag["ts"] for tag in tags])
    return {
        "planet": name, "kind": KEYS[0], "checkout": found is not None, "readme": found["readme"] if found is not None else None, "ci": state,
        "release": facts.release_light(context.register, context.runner, repo), "requirements": requirements_of(found), "issues": issues_of(name, context.forge), "tags": tags,
        "workshop": workshop_of(name, repo, state, context.forge), "folders": folders_of(name, found), "sites": built, "read_at": int(context.now),
    }


def moon_surface(name: str, repo: dict, row: dict, context: world.Context) -> dict:
    """Returns:
        The moon of a branch row (397 decision 4): its workshop's worktrees,
        ahead and behind against the default branch, and houses, the newest
        commits it is ahead by, newest first, as the host client read them;
        checkout false and counts None without its facts.
    """
    found = world.moon_facts(context.checkouts.get(name), row["name"])
    counts = world.counts_of(found)
    pr = facts.open_prs(context.forge["prs"], name).get(row["name"])
    moon = world.moon_of(name, row, counts, facts.moon_ci(row["name"], repo.get("default"), facts.planet_ci(context.releases.get(name)), pr))
    shown = {key: value for key, value in moon.items() if key != "id"}
    return {
        "moon": moon["id"], **shown, "kind": KEYS[1], "checkout": counts is not None, "houses": found["houses"] if found is not None else [],
        "worktrees": [tree["path"] for tree in row["worktrees"]], "read_at": int(context.now),
    }


def surface(sources: world.Sources, query: dict[str, list[str]], now: float) -> dict:
    """Args:
        sources: what the galaxy reads.
        query: ?planet=<id> or ?moon=<id>, the one body the operator stands
            on (394 decision 5).
        now: the moment of the read, epoch seconds.

    Returns:
        planet_surface() or moon_surface(); ToolError (400) for a query
        asked() refuses, Missing (404) for a planet or branch the tree does
        not hold.
    """
    planet, branch, kind = asked(query)
    tree = sources.tree.get()
    repo = world.repos_of(tree).get(planet)
    if repo is None:
        raise Missing(planet)
    context = world.context_of(sources, tree, now)
    if kind == KEYS[0]:
        return planet_surface(planet, repo, context)
    row = next((one for one in repo.get("branches", []) if one["name"] == branch), None)
    if row is None:
        raise Missing(f"{planet}@{branch}")
    return moon_surface(planet, repo, row, context)


def read(handler: object) -> dict:
    """Returns:
        surface() of the request's query; its planet counts as read
        (checkouts.Checkouts.want()), so the host client reads the facts of
        its checkout within the minute.
    """
    hub = handler.server.hub
    now = time.time()
    with timing.phase("sources"):
        sources = world.sources_of(hub)
    with timing.phase("surface"):
        found = surface(sources, handler.query(), now)
    hub.galaxy_checkouts.want(found["planet"], now)
    return found
