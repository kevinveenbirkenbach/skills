from __future__ import annotations

import functools
import re
import shlex
import statistics
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from ..crons import OUTCOME, queue_entries
from ..github import GITHUB_FILE, VERSION
from ..harbour_release import DEPLOYS, GITHUB_HOST, homes, mine
from ..records import epoch, read_json
from ..signed import client_module
from . import facts

if TYPE_CHECKING:
    from .world import Sources

checks = client_module("checkruns", {})

PULL = "pull-request"
DEPLOY = "deploy"
SIGNALS = {checks.PASSED: "green", checks.FAILED: "red", checks.WAITING: "amber"}
RANK = ("green", "amber", "red")
FINISHED = (checks.PASSED, checks.FAILED)
NO_RUNS = {"first": [], "counts": {}}
REVIEWS = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes-requested"}
DRAFT = "draft"
WAITS = "review-pending"
GONE = {"merged": 1.0, "closed": 0.0}
LIMIT_FLAGS = ("-l", "--limit")
LIMIT_JOINED = re.compile(r"(?:--limit=|-l)(.+)")
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
STATION = "host:"
ACTIVE = "active"
RUNNING = "running"
FAILED = "failed"
GONE_HOLDER = "gone"


def whole_counts(counts: dict) -> bool:
    return all(state in checks.KNOWN and type(count) is int and count >= 0 for state, count in counts.items())


def runs_of(raw: object) -> dict | None:
    """Returns:
        A PR's checks as the host sampler wrote them (checkruns.runs()):
        {first, counts}, first at most SHOWN states of checkruns.KNOWN,
        counts a whole number of at least 0 per such state; None for
        anything else.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("first"), list) or not isinstance(raw.get("counts"), dict):
        return None
    first, counts = raw["first"], raw["counts"]
    sound = len(first) <= checks.SHOWN and all(state in checks.KNOWN for state in first) and whole_counts(counts)
    return {"first": list(first), "counts": dict(counts)} if sound else None


def gone_of(raw: object) -> dict | None:
    """Returns:
        {event, repo, number, head, ts} of a PR the host sampler logged as
        merged or closed with its head branch; None for any other event.
    """
    if not isinstance(raw, dict) or raw.get("kind") != "pr" or raw.get("event") not in GONE:
        return None
    repo, number, head, ts = raw.get("repo"), raw.get("number"), raw.get("head"), epoch(raw.get("ts"))
    if not isinstance(repo, str) or type(number) is not int or not isinstance(head, str) or not head or ts is None:
        return None
    return {"event": raw["event"], "repo": repo, "number": number, "head": head, "ts": ts}


def sample_of(data: dict) -> dict:
    """Args:
        data: a GitHub sample of VERSION, {} for none.

    Returns:
        {runs, gone}: runs_of() of each PR by its url, gone the gone_of()
        events in their logged order.
    """
    prs = data.get("prs") if isinstance(data.get("prs"), list) else []
    runs = {row["url"]: found for row in prs if isinstance(row, dict) and isinstance(row.get("url"), str) and (found := runs_of(row.get("runs"))) is not None}
    events = data.get("events") if isinstance(data.get("events"), list) else []
    return {"runs": runs, "gone": [found for found in map(gone_of, events) if found is not None]}


@functools.lru_cache(maxsize=facts.FORGE_CACHED)
def sample_read(path: str, mtime_ns: int, size: int) -> dict:
    """Returns:
        sample_of() the GitHub sample at path, parsed once per change of its
        mtime and size; shared, read only.
    """
    data = read_json(Path(path))
    return sample_of(data if isinstance(data, dict) and data.get("version") == VERSION else {})


def sample_view(folder: Path) -> dict:
    """Args:
        folder: the kept directory the host GitHub sampler writes
            GITHUB_FILE into; the hub only reads it.
    """
    path = folder / GITHUB_FILE
    try:
        info = path.stat()
    except OSError:
        return sample_of({})
    return sample_read(str(path), info.st_mtime_ns, info.st_size)


def sails(runs: dict) -> list[str]:
    """Returns:
        The sails of a PR's checks (395 decision 5): the signal of each of
        its first checks in GitHub's order, then, while it has more checks,
        one in the worst signal of the rest, red over amber over green.
    """
    rest = sorted({SIGNALS[state] for state in Counter(runs["counts"]) - Counter(runs["first"])}, key=RANK.index)
    return [SIGNALS[state] for state in runs["first"]] + rest[-1:]


def progress(runs: dict) -> float:
    """Returns:
        The share of a PR's checks that finished, passed or failed (395
        decision 6); 0 for a PR without a check.
    """
    total = sum(runs["counts"].values())
    done = sum(count for state, count in runs["counts"].items() if state in FINISHED)
    return done / total if total else 0.0


def flag_of(pr: dict) -> str:
    """Returns:
        The review flag of a PR: draft for a draft, approved or
        changes-requested by its review decision, else review-pending.
    """
    if pr.get("draft") is True:
        return DRAFT
    decision = pr.get("review_decision")
    if decision in REVIEWS:
        return REVIEWS[decision]
    return WAITS


def pull_ship(name: str, pr: dict, runs: dict | None) -> dict:
    """Returns:
        The ship of an open PR of the planet name, on the lane from the moon
        of its head branch to the planet: sails() and progress() of its
        checks, none without the sampler's checks, and flag_of() it.
    """
    found = runs if runs is not None else NO_RUNS
    return {"id": f"pr:{name}#{pr['number']}", "kind": PULL, "from": f"{name}@{pr['head']}", "to": name, "sails": sails(found), "flag": flag_of(pr), "progress": progress(found)}


def gone_ship(name: str, event: dict) -> dict:
    """Returns:
        The ship of a merged PR, docked at the planet, or of a closed one,
        back at its moon (395 decision 6); its sails are struck.
    """
    ship = {"id": f"pr:{name}#{event['number']}", "kind": PULL, "from": f"{name}@{event['head']}", "to": name, "sails": [], "flag": None, "progress": GONE[event["event"]]}
    return {**ship, event["event"]: True}


def planet_ships(name: str, forge: dict, sample: dict, now: float) -> list[dict]:
    """Returns:
        The PR ships of the planet name: gone_ship() of each PR merged or
        closed in the facts.WINDOW up to now, the newest event winning, and
        pull_ship() of each open PR, which wins over its own gone ship.
    """
    short = facts.short_name(name)
    gone = sorted((event for event in sample["gone"] if event["repo"].lower() == short and now - facts.WINDOW <= event["ts"] <= now), key=lambda event: event["ts"])
    opened = [pull_ship(name, pr, sample["runs"].get(pr["url"])) for pr in facts.open_prs(forge["prs"], name).values()]
    return list(({ship["id"]: ship for ship in (gone_ship(name, event) for event in gone)} | {ship["id"]: ship for ship in opened}).values())


def pull_ships(names: list[str], moons: set[str], forge: dict, sample: dict, now: float) -> list[dict]:
    """Returns:
        planet_ships() of every planet on GitHub, whose PRs the sampler
        reads, that sail from a moon of the feed.
    """
    return [ship for name in names if name.lower().startswith(GITHUB_HOST) for ship in planet_ships(name, forge, sample, now) if ship["from"] in moons]


def limit_of(words: list[str]) -> str | None:
    """Returns:
        The value of the first -l or --limit option of a command's words,
        given as its next word or joined to it; None without one.
    """
    for index, word in enumerate(words):
        if word in LIMIT_FLAGS:
            return words[index + 1] if index + 1 < len(words) else None
        joined = LIMIT_JOINED.fullmatch(word)
        if joined:
            return joined.group(1)
    return None


def target_of(cmd: object) -> str | None:
    """Returns:
        The host a deploy command names by its own host argument (406
        decision 9), its limit_of() when that is one host name; None for a
        command without one or naming a pattern, a list or a group
        expression.
    """
    try:
        words = shlex.split(cmd) if isinstance(cmd, str) else []
    except ValueError:
        return None
    found = limit_of(words)
    return found if found is not None and HOST.fullmatch(found) else None


def span_of(row: dict) -> float | None:
    start, end = epoch(row.get("start")), epoch(row.get("end"))
    return end - start if start is not None and end is not None and end > start else None


def deploying(row: dict) -> bool:
    """Returns:
        Whether row, a queue entry or history row, is of a deploy kind.
    """
    kind = row.get("kind")
    return isinstance(kind, str) and kind.startswith(DEPLOYS)


def expected(history: list[dict], places: list[str]) -> float | None:
    """Returns:
        The median run time in seconds of the deploy runs in places that
        ended with exit 0 (the queue history), what a running deploy there
        is expected to take; None without such a run.
    """
    spans = [span for row in history if deploying(row) and row.get("exit") == 0 and mine(row.get("workdir"), places) and (span := span_of(row)) is not None]
    return statistics.median(spans) if spans else None


def planet_at(workdir: object, places: dict[str, list[str]]) -> str | None:
    """Returns:
        The planet one of whose homes holds workdir, the deepest home
        winning; None for a workdir outside every planet.
    """
    found = [(len(place), name) for name, kept in places.items() for place in kept if mine(workdir, [place])]
    return max(found)[1] if found else None


def run_state(entry: dict) -> str | None:
    """Returns:
        RUNNING for an active queue entry without an OUTCOME, FAILED for one
        that ended with an exit code other than 0 or whose holder is gone;
        None for a waiting entry and one that ended with exit 0 or with an
        unreadable exit, since no failure is known then.
    """
    outcome = entry.get(OUTCOME)
    if outcome is None:
        return RUNNING if entry.get("status") == ACTIVE else None
    code = outcome.get("exit")
    return FAILED if outcome.get("state") == GONE_HOLDER or (type(code) is int and code != 0) else None


def share_of(granted: float | None, took: float | None, now: float) -> float | None:
    """Returns:
        The elapsed share, 0 to 1, of a run granted at granted that is
        expected to take took seconds; None while either is unknown.
    """
    if granted is None or not took:
        return None
    return min(1.0, max(0.0, (now - granted) / took))


def deploy_ship(entry: dict, lane: tuple[str, str], took: float | None, now: float) -> dict | None:
    """Args:
        entry: a queue.json entry of kind deploy, with its OUTCOME.
        lane: (planet, station) it deploys from and to.
        took: expected() of the planet.
        now: the moment of the read, epoch seconds.

    Returns:
        The deploy ship of its run_state() (395 decisions 5 and 6): a
        running one at share_of() its lane, a failed one at the lane's end,
        where the page keeps it waiting outside the station; None for any
        other entry.
    """
    state = run_state(entry)
    if state is None:
        return None
    share = 1.0 if state == FAILED else share_of(epoch(entry.get("granted")), took, now)
    ship = {"id": f"deploy:{entry['id']}", "kind": DEPLOY, "from": lane[0], "to": lane[1], "sails": [], "flag": None, "progress": share}
    return {**ship, "failed": True} if state == FAILED else ship


def lane_of(entry: dict, places: dict[str, list[str]]) -> tuple[str, str] | None:
    """Returns:
        (planet, station) of a queue entry of kind deploy whose workdir lies
        in a planet's homes and whose command names its target host; None
        for another entry, and for one whose target cannot be read, which
        the station reader of 406 shows.
    """
    if not deploying(entry) or not isinstance(entry.get("id"), str):
        return None
    planet, target = planet_at(entry.get("workdir"), places), target_of(entry.get("cmd"))
    return (planet, f"{STATION}{target}") if planet is not None and target is not None else None


def deploy_ships(repos: dict[str, dict], council: Path, history: list[dict], now: float) -> list[dict]:
    """Returns:
        deploy_ship() of every queue entry with a lane_of(), its planet's
        expected() run time read from the queue history.
    """
    places = {name: homes(repo) for name, repo in repos.items()}
    lanes = [(entry, lane) for entry, _ in queue_entries(council, lambda: history) if (lane := lane_of(entry, places)) is not None]
    found = [deploy_ship(entry, lane, expected(history, places[lane[0]]), now) for entry, lane in lanes]
    return [ship for ship in found if ship is not None]


def ships_of(repos: dict[str, dict], moons: list[dict], forge: dict, sources: Sources, now: float) -> list[dict]:
    """Args:
        repos: world.repos_of() the tree, the planets by name.
        moons: the moons of the feed.
        forge: facts.forge_view() of the GitHub sample.
        sources: what the galaxy reads; its GitHub folder, council and
            queue history.
        now: the moment of the read, epoch seconds.

    Returns:
        Every ship of the galaxy by id (395 decisions 5 and 6): pull_ships()
        and deploy_ships(). A queue job of another kind is a hull at the
        citadel's shipyard (396), never a ship.
    """
    found = [*pull_ships(list(repos), {moon["id"] for moon in moons}, forge, sample_view(sources.github), now), *deploy_ships(repos, sources.council, sources.history, now)]
    return sorted(found, key=lambda ship: ship["id"])
