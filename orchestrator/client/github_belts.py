from __future__ import annotations

import datetime
import json
import re
from collections.abc import Callable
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
Page = tuple[str | None, list[tuple[str, float, str]], str | None]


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


def commits_of(raw: object) -> dict[str, list] | None:
    """Returns:
        raw when it is {oid: [time, trailer lines]}, else None.
    """
    if not isinstance(raw, dict):
        return None
    for oid, held in raw.items():
        shaped = isinstance(held, list) and len(held) == 2 and isinstance(held[0], int | float) and not isinstance(held[0], bool) and held[0] >= 0 and isinstance(held[1], str)
        if not (isinstance(oid, str) and OID.fullmatch(oid) and shaped):
            return None
    return raw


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
    walked = walk is None or (isinstance(walk, dict) and isinstance(walk.get("tip"), str) and OID.fullmatch(walk["tip"]) and isinstance(walk.get("cursor"), str) and commits_of(walk.get("commits")) is not None)
    timed = t is None or (isinstance(t, int | float) and not isinstance(t, bool))
    if commits is None or not walked or not timed or not (head is None or (isinstance(head, str) and OID.fullmatch(head))) or not isinstance(error, str):
        return empty
    return {"t": t, "head": head, "commits": commits, "walk": walk, "error": error}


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
    ref = value.get("defaultBranchRef")
    commit = ref.get("target") if isinstance(ref, dict) else value.get("object")
    history = commit.get("history") if isinstance(commit, dict) else None
    info = history.get("pageInfo") if isinstance(history, dict) else None
    nodes = history.get("nodes") if isinstance(history, dict) else None
    tip = commit.get("oid") if isinstance(commit, dict) else None
    if not (isinstance(tip, str) and OID.fullmatch(tip) and isinstance(info, dict) and isinstance(nodes, list)):
        return None
    found = []
    for node in nodes:
        oid, ts, message = (node.get("oid"), epoch_of(node.get("committedDate")), node.get("message")) if isinstance(node, dict) else (None, None, None)
        if not (isinstance(oid, str) and OID.fullmatch(oid) and ts is not None and ts >= 0 and isinstance(message, str)):
            return None
        found.append((oid, ts, message))
    after = info.get("endCursor") if info.get("hasNextPage") is True else None
    if info.get("hasNextPage") is True and not isinstance(after, str):
        return None
    return tip, found, after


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


def sync(out: Path, repos: dict[str, str], run: Run, now: float, read: Callable[[Path], object], write: Callable[[Path, str], None]) -> dict:
    """Args:
        out: the sampler's directory, where OUTPUT lives.
        repos: the repositories the sampler holds, by owner/name.
        run: the sampler's GraphQL runner: (response, "") or (None, error).
        now: epoch seconds of the run.
        read: reads a JSON file, None for a missing or broken one.
        write: replaces a file with a text atomically.

    Returns:
        What OUTPUT now holds: {"version", "checked", "repos"}, an entry_of()
        per repository of repos. Each due() repository's default branch is
        read page by page, at most REQUESTS requests of BATCH repositories a
        run and none once fewer than RESERVE points of the rate limit remain;
        a failed request keeps every fact it would have changed and names
        the failure.
    """
    raw = read(out / OUTPUT)
    held = raw.get("repos") if isinstance(raw, dict) and raw.get("version") == VERSION and isinstance(raw.get("repos"), dict) else {}
    entries = {name: entry_of(held.get(name)) for name in sorted(repos)}
    asked: set[str] = set()
    for _ in range(REQUESTS):
        waiting = [name for name, entry in entries.items() if due(entry, now) and (entry["walk"] is not None or name not in asked)]
        pending = sorted(waiting, key=lambda name: name in asked)[:BATCH]
        if not pending:
            break
        asked.update(pending)
        response, error = run(query([(name, entries[name]["walk"]) for name in pending]))
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict):
            for name in pending:
                entries[name]["error"] = error or "no answer"
            break
        for at, name in enumerate(pending):
            page = page_of(data.get(f"r{at}"))
            if page is None:
                entries[name].update(walk=None, error="GitHub sent no history of its default branch")
            else:
                step(entries[name], page, now)
        rate = data.get("rateLimit")
        if not isinstance(rate, dict) or not isinstance(rate.get("remaining"), int) or rate["remaining"] < RESERVE:
            break
    kept = {"version": VERSION, "checked": now, "repos": entries}
    write(out / OUTPUT, json.dumps(kept, sort_keys=True, separators=(",", ":")))
    return kept


def commit_facts(raw: object, now: float) -> tuple[list[tuple[float, str]], list[str]]:
    """Returns:
        (time, trailer lines) of every commit OUTPUT holds, once per oid,
        and the repositories whose facts are not current: never read whole,
        failed or under way since, or read whole last more than STALE before
        now. ValueError for anything but OUTPUT's shape.
    """
    if not isinstance(raw, dict) or raw.get("version") != VERSION or not isinstance(raw.get("repos"), dict):
        raise ValueError(f"{OUTPUT} holds no commit facts")
    found: dict[str, list] = {}
    unknown = []
    for name, held in sorted(raw["repos"].items()):
        entry = entry_of(held)
        found.update(entry["commits"])
        if entry["t"] is None or entry["error"] or entry["walk"] is not None or now - entry["t"] > STALE:
            unknown.append(str(name))
    return [(float(ts), lines) for ts, lines in found.values()], unknown
