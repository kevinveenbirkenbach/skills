from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from pathlib import Path

from ..council import NEWS
from ..github import GITHUB_FILE, VERSION, entry
from ..harbour_release import CI_STATES, RELEASE, homes, mine
from ..machine import number
from ..records import epoch, iso_epoch, read_json
from ..register import OPERATOR
from ..sharedrows import read_rows

WINDOW = 86400
STATES = {"SUCCESS": "green", "FAILURE": "red", "ERROR": "red", "PENDING": "pending", "EXPECTED": "pending"}
LIGHTS = {"running": "pending", "done": "green", "failed": "red"}
OPEN = "open"
NAME_CHARS = r"[\w.-]"
FORGE_CACHED = 2


def windowed(stamps: Iterable[float | None], now: float) -> int:
    """Returns:
        How many stamps lie in the WINDOW seconds up to now, both ends in.
    """
    return sum(1 for ts in stamps if ts is not None and now - WINDOW <= ts <= now)


def activity(sources: Iterable[Iterable[float | None]], now: float) -> int:
    """Args:
        sources: the stamps of one planet per source: its commits, queue
            jobs, task changes and radio posts.
        now: the moment, epoch seconds.

    Returns:
        windowed() over every source: the planet's activity of the last 24
        hours.
    """
    return sum(windowed(stamps, now) for stamps in sources)


def planet_ci(release: object) -> str | None:
    """Returns:
        The CI state of a planet's release facts (harbour_release.releases()
        of its name), one of CI_STATES; None while they hold none.
    """
    ci = release.get("ci") if isinstance(release, dict) else None
    state = ci.get("state") if isinstance(ci, dict) else None
    return state if state in CI_STATES else None


def release_light(register: dict[str, dict], runner: list[dict], repo: dict) -> str | None:
    """Returns:
        The light of a planet's newest release run (397 decision 2): of the
        runner jobs of the operator rows running pkgmgr release in its
        homes (harbour_release.changelog_of()'s rows) the latest started,
        pending while it runs, green once done, red once failed; None
        without one.
    """
    places = homes(repo)
    rows = {task for task, row in register.items() if task.startswith(OPERATOR) and RELEASE.search(str(row.get("title"))) and mine(row.get("workdir"), places)}
    runs = [(when, job["status"]) for job in runner if job.get("task") in rows and job.get("status") in LIGHTS and (when := epoch(job.get("started"))) is not None]
    return LIGHTS[max(runs)[1]] if runs else None


def heat_of(temp: float | None, limits: object) -> dict | None:
    """Args:
        temp: the package temperature of the host sampler's newest row in
            °C, None without one.
        limits: the load_limits `queue.py learned` prints, None unread.

    Returns:
        {temp, light, cap, held} of 408 decision 9: the temperature, the
        queue's light step (temp_cap_c less light_span_c) and its cap, held
        once temp reaches the light step, from where the queue's thermal
        admission holds jobs; None while any of them is unknown.
    """
    cap = number(limits.get("temp_cap_c")) if isinstance(limits, dict) else None
    span = number(limits.get("light_span_c")) if isinstance(limits, dict) else None
    if temp is None or cap is None or span is None:
        return None
    return {"temp": temp, "light": cap - span, "cap": cap, "held": temp >= cap - span}


def checks_state(pr: dict | None) -> str | None:
    """Returns:
        The CI state of a pull request's check rollup, green, red or
        pending; None without a run, never a guess.
    """
    rollup = pr.get("checks") if pr else None
    return STATES.get(rollup)


def moon_ci(branch: str, default: object, planet_state: str | None, pr: dict | None) -> str | None:
    """Args:
        branch: the moon's branch.
        default: the planet's default branch.
        planet_state: planet_ci() of the planet, the default branch's run.
        pr: the open pull request whose head is the branch, None without.

    Returns:
        The default branch's state for the default branch, else the state of
        the branch's open pull request's checks; None for a branch without a
        run.
    """
    return planet_state if branch == default else checks_state(pr)


def owner_of(name: object) -> str:
    return name.split("/", 1)[0].lower() if isinstance(name, str) and "/" in name else ""


def items_of(data: dict, name: str, kind: str) -> list[dict]:
    rows = data.get(name)
    return [found for raw in rows if (found := entry(raw, kind, "")) is not None] if isinstance(rows, list) else []


def lowered(values: object, kind: type) -> list[str]:
    """Returns:
        The strings of values, a list or the keys of a dict as kind says,
        in lower case; [] for values of another type.
    """
    return [value.lower() for value in values if isinstance(value, str)] if isinstance(values, kind) else []


def forge_of(data: dict) -> dict:
    """Args:
        data: a GitHub sample of VERSION, {} for none.

    Returns:
        {viewer, owners, repos, prs, issues}: the login the sampler reads
        as, the owners its account reads (the viewer, the owners it covers
        and the owners of the repositories it may read), those
        repositories as owner/name, and the pull requests and issues
        github.entry() keeps; logins and names in lower case.
    """
    viewer = data["viewer"].lower() if isinstance(data.get("viewer"), str) else ""
    repos = lowered(data.get("repos"), dict)
    owners = {*lowered(data.get("owners"), list), *map(owner_of, repos), viewer} - {""}
    return {"viewer": viewer, "owners": owners, "repos": set(repos), "prs": items_of(data, "prs", "pr"), "issues": items_of(data, "issues", "issue")}


@functools.lru_cache(maxsize=FORGE_CACHED)
def forge_read(path: str, mtime_ns: int, size: int) -> dict:
    """Returns:
        forge_of() the GitHub sample at path, parsed once per change of its
        mtime and size; shared, read only.
    """
    data = read_json(Path(path))
    return forge_of(data if isinstance(data, dict) and data.get("version") == VERSION else {})


def forge_view(folder: Path) -> dict:
    """Args:
        folder: the kept directory the host GitHub sampler writes
            GITHUB_FILE into; the hub only reads it.

    Returns:
        forge_read() of the sample; forge_of({}) while it is missing.
    """
    path = folder / GITHUB_FILE
    try:
        info = path.stat()
    except OSError:
        return forge_of({})
    return forge_read(str(path), info.st_mtime_ns, info.st_size)


def short_name(name: str) -> str:
    """Returns:
        The owner/name of a planet id host/owner/name, in lower case.
    """
    return name.split("/", 1)[1].lower() if name.count("/") == 2 else ""


def open_prs(prs: list[dict], name: str) -> dict[str, dict]:
    """Returns:
        The open pull requests of the planet name by head branch, the
        newest update winning.
    """
    found: dict[str, dict] = {}
    for pr in sorted(prs, key=lambda one: one.get("updated", "")):
        if pr["repo"].lower() == short_name(name) and str(pr.get("state", "")).lower() == OPEN and isinstance(pr.get("head"), str):
            found[pr["head"]] = pr
    return found


def job_stamps(history: list[dict], now: float) -> list[tuple[str, float]]:
    """Returns:
        (workdir, start) of every queue history run that started in the
        window up to now.
    """
    rows = ((row.get("workdir"), epoch(row.get("start"))) for row in history)
    return [(workdir, start) for workdir, start in rows if isinstance(workdir, str) and start is not None and now - WINDOW <= start <= now]


def planet_jobs(stamps: list[tuple[str, float]], repo: dict) -> list[float]:
    places = homes(repo)
    return [start for workdir, start in stamps if mine(workdir, places)]


def task_stamps(tasks: list[tuple[str, dict, str | None]]) -> list[float | None]:
    """Args:
        tasks: a planet's (slug, row, branch) of sites.grouped().

    Returns:
        The last change of each of its register tasks, None for a row
        without a readable one.
    """
    return [iso_epoch(row.get("updated")) for _, row, _ in tasks]


def post_stamps(council: Path, now: float) -> list[tuple[str, float]]:
    """Returns:
        (text, ts) of every radio row sent in the window up to now.
    """
    rows = ((row.get("text"), epoch(row.get("ts"))) for row in read_rows(council / NEWS))
    return [(text, ts) for text, ts in rows if isinstance(text, str) and ts is not None and now - WINDOW <= ts <= now]


def naming(name: str) -> re.Pattern:
    """Returns:
        The pattern of a radio text that names the planet: its owner/name
        as a word of its own, in any letter case.
    """
    return re.compile(rf"(?<!{NAME_CHARS}){re.escape(short_name(name))}(?!{NAME_CHARS})", re.IGNORECASE)


def planet_posts(stamps: list[tuple[str, float]], name: str) -> list[float]:
    if not short_name(name):
        return []
    pattern = naming(name)
    return [ts for text, ts in stamps if pattern.search(text)]
