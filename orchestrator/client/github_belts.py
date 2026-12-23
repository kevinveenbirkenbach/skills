from __future__ import annotations

import datetime
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

OUTPUT = "belts-commits.json"
VERSION = 1
TRAILER = "Co-Authored-By:"
BATCH = 10
PER_PAGE = 100
REQUESTS = 10
RESERVE = 500
FRESH = 6 * 3600
STALE = 2 * 86400
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

Run = Callable[[dict], tuple[dict | None, str]]
Commit = tuple[str, float, str]
Page = tuple[str | None, list[Commit], str | None]


@dataclass(frozen=True, slots=True)
class Sampler:
    """Args:
        out: the sampler's directory, where OUTPUT lives.
        repos: the repositories the sampler holds, by owner/name.
        run: the sampler's GraphQL runner: (response, "") or (None, error).
        now: epoch seconds of the run.
        read: reads a JSON file, None for a missing or broken one.
        write: replaces a file with a text atomically.
    """

    out: Path
    repos: dict[str, str]
    run: Run
    now: float
    read: Callable[[Path], object]
    write: Callable[[Path, str], None]


def trailer_lines(message: str) -> str:
    """Returns:
        The newline-separated lines of a commit message that start with
        TRAILER in any case, joined by newlines; "" without one.
    """
    return "\n".join(line for line in message.split("\n") if line[: len(TRAILER)].casefold() == TRAILER.casefold())


def trailer_commits(messages: list[str], agent: str) -> int:
    """Returns:
        How many commit messages, or their trailer_lines(), carry a TRAILER
        line naming exactly the agent: "Stage" counts no trailer of
        "Stage 2.0".
    """
    trailer = re.compile(rf"^{re.escape(TRAILER)}[ \t]*{re.escape(agent)}[ \t]*(?:<|$)", re.IGNORECASE | re.MULTILINE)
    return sum(1 for message in messages if trailer.search(message))


def is_oid(value: object) -> bool:
    return isinstance(value, str) and OID.fullmatch(value) is not None


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def fact_shaped(held: object) -> bool:
    """Returns:
        Whether held is the [time, trailer lines] kept of one commit.
    """
    return isinstance(held, list) and len(held) == 2 and is_number(held[0]) and held[0] >= 0 and isinstance(held[1], str)


def commits_of(raw: object) -> dict[str, list] | None:
    """Returns:
        raw when it is {oid: [time, trailer lines]}, else None.
    """
    if not isinstance(raw, dict):
        return None
    return raw if all(is_oid(oid) and fact_shaped(held) for oid, held in raw.items()) else None


def walk_shaped(walk: object) -> bool:
    """Returns:
        Whether walk is None or the {"tip", "cursor", "commits"} of a read
        under way.
    """
    return walk is None or (isinstance(walk, dict) and is_oid(walk.get("tip")) and isinstance(walk.get("cursor"), str) and commits_of(walk.get("commits")) is not None)


def entry_of(raw: object) -> dict:
    """Returns:
        A repository's kept facts {"t", "head", "commits", "walk", "error"}:
        t when its default branch was last read whole, head the tip read
        then, commits commits_of() of every commit read with trailer lines,
        walk {"tip", "cursor", "commits"} of a read under way, error the
        last failure; an empty entry for anything of another shape.
    """
    empty = {"t": None, "head": None, "commits": {}, "walk": None, "error": ""}
    if not isinstance(raw, dict):
        return empty
    t, head, commits, walk, error = raw.get("t"), raw.get("head"), commits_of(raw.get("commits")), raw.get("walk"), raw.get("error")
    shaped = commits is not None and walk_shaped(walk) and (t is None or is_number(t)) and (head is None or is_oid(head)) and isinstance(error, str)
    return {"t": t, "head": head, "commits": commits, "walk": walk, "error": error} if shaped else empty


def query(pending: list[tuple[str, dict | None]]) -> dict:
    """Args:
        pending: (owner/name, walk) of each repository whose next history
            page is wanted: the newest page of its default branch while
            walk is None, else the page after walk's cursor below walk's tip.

    Returns:
        The GraphQL body asking each page under the alias r<index>, with the
        rate limit.
    """
    params, fields, variables = [], [], {}
    for at, (name, walk) in enumerate(pending):
        owner, repo = name.split("/", 1)
        history = f"oid history(first: {PER_PAGE}, after: $c{at}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ oid committedDate message }} }}"
        variables.update({f"o{at}": owner, f"n{at}": repo, f"c{at}": None if walk is None else walk["cursor"]})
        if walk is None:
            params.append(f"$o{at}: String!, $n{at}: String!, $c{at}: String")
            fields.append(f"r{at}: repository(owner: $o{at}, name: $n{at}) {{ defaultBranchRef {{ target {{ ... on Commit {{ {history} }} }} }} }}")
        else:
            params.append(f"$o{at}: String!, $n{at}: String!, $c{at}: String, $t{at}: GitObjectID!")
            fields.append(f"r{at}: repository(owner: $o{at}, name: $n{at}) {{ object(oid: $t{at}) {{ ... on Commit {{ {history} }} }} }}")
            variables[f"t{at}"] = walk["tip"]
    return {"query": f"query({', '.join(params)}) {{ {' '.join(fields)} rateLimit {{ remaining }} }}", "variables": variables}


def epoch_of(stamp: object) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo is not None else None


def history_of(value: dict) -> tuple[str, dict, list] | None:
    """Returns:
        (tip, pageInfo, nodes) of the commit an alias of query()'s answer
        holds, its default branch's or the walk's; None for another shape.
    """
    ref = value.get("defaultBranchRef")
    commit = ref.get("target") if isinstance(ref, dict) else value.get("object")
    history = commit.get("history") if isinstance(commit, dict) else None
    if not isinstance(history, dict):
        return None
    tip, info, nodes = commit.get("oid"), history.get("pageInfo"), history.get("nodes")
    return (tip, info, nodes) if is_oid(tip) and isinstance(info, dict) and isinstance(nodes, list) else None


def commit_of(node: object) -> Commit | None:
    """Returns:
        (oid, time, message) of one history node, None for anything of
        another shape or a time before 1970.
    """
    if not isinstance(node, dict):
        return None
    oid, ts, message = node.get("oid"), epoch_of(node.get("committedDate")), node.get("message")
    return (oid, ts, message) if is_oid(oid) and ts is not None and ts >= 0 and isinstance(message, str) else None


def page_of(value: object) -> Page | None:
    """Returns:
        (tip, [(oid, time, message)], next cursor) of one alias of query()'s
        answer, newest first; (None, [], None) for a repository without a
        default branch; None for anything of another shape.
    """
    if not isinstance(value, dict):
        return None
    if "defaultBranchRef" in value and value["defaultBranchRef"] is None:
        return None, [], None
    history = history_of(value)
    if history is None:
        return None
    tip, info, nodes = history
    found = [commit_of(node) for node in nodes]
    more = info.get("hasNextPage") is True
    after = info.get("endCursor") if more else None
    return None if None in found or (more and not isinstance(after, str)) else (tip, found, after)


def step(entry: dict, page: Page, now: float) -> None:
    """Args:
        entry: entry_of() of the repository, changed in place.
        page: page_of() of its answer.
        now: epoch seconds of the run; a commit time after it is kept as now.
    """
    tip, nodes, after = page
    if entry["walk"] is None and tip == entry["head"]:
        entry.update(t=now, error="")
        return
    walk = entry["walk"] or {"tip": tip, "cursor": "", "commits": {}}
    for oid, ts, message in nodes:
        if oid == entry["head"]:
            entry.update(commits={**entry["commits"], **walk["commits"]}, head=walk["tip"], t=now, walk=None, error="")
            return
        if lines := trailer_lines(message):
            walk["commits"][oid] = [min(ts, now), lines]
    if after is None:
        entry.update(commits=walk["commits"], head=walk["tip"], t=now, walk=None, error="")
    else:
        entry.update(walk={**walk, "cursor": after}, error="")


def due(entry: dict, now: float) -> bool:
    return entry["walk"] is not None or entry["t"] is None or bool(entry["error"]) or now - entry["t"] >= FRESH


def held_repos(raw: object) -> dict | None:
    """Returns:
        The repos of OUTPUT's content, None for anything but its shape.
    """
    shaped = isinstance(raw, dict) and raw.get("version") == VERSION and isinstance(raw.get("repos"), dict)
    return raw["repos"] if shaped else None


def next_batch(entries: dict[str, dict], asked: set[str], now: float) -> list[str]:
    """Args:
        entries: entry_of() per repository.
        asked: the repositories this run asked for already.
        now: epoch seconds of the run.

    Returns:
        At most BATCH due() repositories, those not asked yet first; one
        asked already only while a walk of it is under way.
    """
    waiting = [name for name, entry in entries.items() if due(entry, now) and (entry["walk"] is not None or name not in asked)]
    return sorted(waiting, key=lambda name: name in asked)[:BATCH]


def take_pages(entries: dict[str, dict], pending: list[str], data: dict, now: float) -> None:
    """Args:
        entries: entry_of() per repository; those of pending are changed in
            place.
        pending: the repositories query() asked for, in its order.
        data: the answer's data.
        now: epoch seconds of the run.
    """
    for at, name in enumerate(pending):
        page = page_of(data.get(f"r{at}"))
        if page is None:
            entries[name].update(walk=None, error="GitHub sent no history of its default branch")
        else:
            step(entries[name], page, now)


def budget_left(data: dict) -> bool:
    rate = data.get("rateLimit")
    return isinstance(rate, dict) and isinstance(rate.get("remaining"), int) and rate["remaining"] >= RESERVE


def read_due(entries: dict[str, dict], sampler: Sampler) -> None:
    """Args:
        entries: entry_of() per repository; each due() one is read on, or
            its error named, in place.
        sampler: whose runner is asked, at most REQUESTS times.
    """
    asked: set[str] = set()
    for _ in range(REQUESTS):
        pending = next_batch(entries, asked, sampler.now)
        if not pending:
            break
        asked.update(pending)
        response, error = sampler.run(query([(name, entries[name]["walk"]) for name in pending]))
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict):
            for name in pending:
                entries[name]["error"] = error or "no answer"
            break
        take_pages(entries, pending, data, sampler.now)
        if not budget_left(data):
            break


# Exception: quoted, as Python 3.10 cannot parse the star and the timer jobs github.py and belts.py start there too.
def sync(*sampled: "*tuple[Path, dict[str, str], Run, float, Callable[[Path], object], Callable[[Path, str], None]]") -> dict:
    """Args:
        sampled: the fields of Sampler in their order, by position only.

    Returns:
        What OUTPUT now holds: {"version", "checked", "repos"}, an entry_of()
        per repository of repos. Each due() repository's default branch is
        read page by page, at most REQUESTS requests of BATCH repositories a
        run and none once fewer than RESERVE points of the rate limit remain;
        a failed request keeps every fact it would have changed and names
        the failure.
    """
    sampler = Sampler(*sampled)
    held = held_repos(sampler.read(sampler.out / OUTPUT)) or {}
    entries = {name: entry_of(held.get(name)) for name in sorted(sampler.repos)}
    read_due(entries, sampler)
    kept = {"version": VERSION, "checked": sampler.now, "repos": entries}
    sampler.write(sampler.out / OUTPUT, json.dumps(kept, sort_keys=True, separators=(",", ":")))
    return kept


def commit_facts(raw: object, now: float) -> tuple[list[tuple[float, str]], list[str]]:
    """Returns:
        (time, trailer lines) of every commit OUTPUT holds, once per oid,
        and the repositories whose facts are not current: never read whole,
        failed or under way since, or read whole last more than STALE before
        now. ValueError for anything but OUTPUT's shape.
    """
    repos = held_repos(raw)
    if repos is None:
        raise ValueError(f"{OUTPUT} holds no commit facts")
    found: dict[str, list] = {}
    unknown = []
    for name, held in sorted(repos.items()):
        entry = entry_of(held)
        found.update(entry["commits"])
        if entry["t"] is None or entry["error"] or entry["walk"] is not None or now - entry["t"] > STALE:
            unknown.append(str(name))
    return [(float(ts), lines) for ts, lines in found.values()], unknown
