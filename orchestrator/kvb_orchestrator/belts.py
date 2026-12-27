from __future__ import annotations

import json
import math
import os
import re
import stat
import threading
from bisect import bisect_left
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .clientfacts import BOTS, LOGIN, RECORD_ID
from .council import HUMAN, agent
from .errors import ToolError
from .records import read_json, write_atomic

BELTS = ("White", "Yellow", "Orange", "Purple", "Blue", "Green", "Brown", "Red", "Black")
HUMANS = "humans"
AGENTS = "agents"
POOLS = (HUMANS, AGENTS)
DAY = 86400
ACTIVE_DAYS = 30
MONTH = 30 * DAY
FOREIGN_PR = 3
FOREIGN_REVIEW = 2
OWN_MERGE = 0.5
COMMIT = 1
DONE_TASK = 3
OVERRIDE_LINE = re.compile(r"(?P<key>(?:github:)?[^\s:#][^:#]*?)\s*:\s*(?P<belt>[A-Za-z]+)\s*")
SIGNED_FILE = "belts-signed.json"
BELT_KIND = "belt"
BELT_KEYS = ("kind", "principal", "key", "belt", "after")
BELT_AUDIT = "principal.belt"
GITHUB_KEY = "github:"
AGENT_PRINCIPAL = "agent:"
AGENT_KEY = re.compile(r"[^\x00-\x1f\x7f]{1,120}")


def belt_of(below: int, members: int) -> str:
    """Args:
        below: how many active members of the pool score lower.
        members: how many active members the pool holds.

    Returns:
        The belt at below × 8 / (members - 1), rounded half up, over the nine belts: White for the lowest and Black
        for the highest of a pool of two or more, the rest spread evenly between; White in a pool of one.
    """
    if members < 2:
        return BELTS[0]
    top = len(BELTS) - 1
    return BELTS[(2 * below * top + members - 1) // (2 * (members - 1))]


def ranked(scores: dict[str, float]) -> dict[str, str]:
    """Args:
        scores: the score of every active member of one pool.

    Returns:
        Each member's belt_of() its place, the count of members scoring lower; equal scores share that place and so
        a belt.
    """
    ordered = sorted(scores.values())
    return {key: belt_of(ordered.index(score), len(ordered)) for key, score in sorted(scores.items())}


def active(last_event: float | None, now: float) -> bool:
    """Returns:
        Whether a principal's newest event (a commit, a PR, a review, a task or a radio message) lies within ACTIVE_DAYS.
    """
    return last_event is not None and now - last_event <= ACTIVE_DAYS * DAY


def newest(events: Iterable[float], now: float) -> float | None:
    """Returns:
        The latest of the event times not later than now, None without one.
    """
    return max((ts for ts in events if ts <= now), default=None)


def agent_key(name: object) -> str:
    """Returns:
        The belt key of an agent: its name as council.agent() reads it, so "Skills session", "Skills (robot)" and
        "Skills" share one belt.
    """
    return agent(name)


def human_key(login: str, operator: bool) -> str:
    """Args:
        login: the human's GitHub login.
        operator: whether the human is the operator.

    Returns:
        The belt key of a human: HUMAN for the operator, whose avatar the page names so, `github:<login>` for a person.
    """
    return HUMAN if operator else f"{GITHUB_KEY}{login}"


def human_space(key: str) -> bool:
    """Returns:
        Whether key is one human_key() can give, which no agent may hold, whatever name its claim gives it.
    """
    return key == HUMAN or key.startswith(GITHUB_KEY)


def agent_principal(key: str) -> str:
    """Returns:
        The principal a signed belt names for the agent whose belt key is key (359): AGENT_PRINCIPAL before it, which
        no person record id can read as.
    """
    return f"{AGENT_PRINCIPAL}{key}"


def agent_problem(key: object) -> str | None:
    """Returns:
        Why key is no agent belt key a signed belt may name, or None: one line of 1 to 120 characters that agent_key()
        keeps as it is and that is no human key.
    """
    if not isinstance(key, str) or not AGENT_KEY.fullmatch(key) or agent_key(key) != key or human_space(key):
        return "an agent's belt key is its name without a session suffix, 1 to 120 characters, never a human key"
    return None


def search_query(login: str) -> str:
    """Returns:
        The GitHub search of every PR the login merged across all repositories: no repo: or org: qualifier;
        ValueError for anything but a GitHub login, which could carry one.
    """
    if not LOGIN.fullmatch(login):
        raise ValueError(f"{login[:60]!r} is no GitHub login")
    return f"author:{login} type:pr is:merged"


def human_score(login: str, merged: list[dict], reviews: list[dict]) -> float:
    """Args:
        login: the GitHub login.
        merged: the login's merged PRs, each {"owner", "month"}: the repository owner and the merge month "YYYY-MM".
        reviews: the login's reviews, each {"owner", "month"}: the month the review was submitted in.

    Returns:
        Foreign merged PRs × FOREIGN_PR + foreign reviews × FOREIGN_REVIEW + merges into own repositories × OWN_MERGE
        + the distinct months with a merged PR or a review; a repository is own when its owner is the login.
    """
    own = login.casefold()
    foreign = [entry for entry in merged if entry["owner"].casefold() != own]
    months = {entry["month"] for entry in (*merged, *reviews)}
    reviewed = sum(1 for entry in reviews if entry["owner"].casefold() != own)
    return len(foreign) * FOREIGN_PR + reviewed * FOREIGN_REVIEW + (len(merged) - len(foreign)) * OWN_MERGE + len(months)


def agent_score(commits: int, done_tasks: int, lifetime: float) -> float:
    """Args:
        commits: the agent's Co-Authored-By commits GitHub reports.
        done_tasks: its done tasks in the RASCI register.
        lifetime: seconds from its birth to its death or now.

    Returns:
        commits × COMMIT + done tasks × DONE_TASK + whole lifetime months.
    """
    return commits * COMMIT + done_tasks * DONE_TASK + math.floor(lifetime / MONTH)


def overrides(text: str) -> dict[str, str]:
    """Args:
        text: belts.yml: one `<github:login or agent name>: <belt>` per line, # comments and blank lines skipped.

    Returns:
        Each key's belt, an agent's under its agent_key(), so "Skills session" sets the belt of the scored "Skills";
        ToolError naming the line for anything else, an unknown belt, an agent name whose key is a human's and a key
        an earlier line set.
    """
    found = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0]
        if not line.strip():
            continue
        match = OVERRIDE_LINE.fullmatch(line)
        if match is None:
            raise ToolError(f"belts.yml line {number}: expected `<key>: <belt>`")
        belt = match["belt"].capitalize()
        if belt not in BELTS:
            raise ToolError(f"belts.yml line {number}: {match['belt']} is no belt; one of {', '.join(BELTS)}")
        named = match["key"].strip()
        key = named if human_space(named) else agent_key(named)
        if key != named and human_space(key):
            raise ToolError(f"belts.yml line {number}: the agent name {named} reads as the human key {key}")
        if key in found:
            raise ToolError(f"belts.yml line {number}: {key} is set by an earlier line")
        found[key] = belt
    return found


def overridden(found: dict[str, dict], chosen: dict[str, str], pool_of: Callable[[str], str]) -> dict[str, dict]:
    """Args:
        found: belts by key, as belts() ranks them or belts.json holds them.
        chosen: the belt the operator set per key.
        pool_of: the pool of a chosen key found holds no entry for.

    Returns:
        found with each chosen key's belt in place of its own and marked override, sorted by key; a chosen key found
        lacks gets pool_of() it and no score.
    """
    marked = {key: {**found.get(key, {"pool": pool_of(key), "score": None}), "belt": belt, "override": True} for key, belt in chosen.items()}
    return dict(sorted({**found, **marked}.items()))


def scored(entry: dict) -> bool:
    """Returns:
        Whether a belts entry holds a score, so it was ranked in its pool; a key only an override names holds none.
    """
    score = entry.get("score")
    return isinstance(score, int | float) and not isinstance(score, bool)


def standing(found: dict[str, dict]) -> dict[str, dict]:
    """Args:
        found: belts by key, as belts() ranks them or belts.json holds them, each key once.

    Returns:
        {key: {"below", "members", "next", "above"}} for every scored() key (359): below the members of its pool scoring
        lower, members the pool's size, next the belt its score earns next and above the score it must pass to earn it
        while the others keep theirs; both None at the top of its pool and in a pool of one.
    """
    pools: dict[str, list[float]] = {}
    for entry in found.values():
        if scored(entry):
            pools.setdefault(entry["pool"], []).append(entry["score"])
    placed = {}
    for key, entry in found.items():
        if not scored(entry):
            continue
        scores = sorted(pools[entry["pool"]])
        members = len(scores)
        below = bisect_left(scores, entry["score"])
        others = scores[:below] + scores[below + 1 :]
        belt = belt_of(below, members)
        rise = next((place for place in range(below + 1, members) if belt_of(place, members) != belt), None)
        placed[key] = {"below": below, "members": members, "next": None if rise is None else belt_of(rise, members), "above": None if rise is None else others[rise - 1]}
    return placed


@dataclass
class Member:
    """Args:
        key: human_key() for a human, agent_key() for an agent.
        pool: HUMANS or AGENTS.
        score: human_score() or agent_score().
        last_event: epoch seconds of its newest event, None without one.
    """

    key: str
    pool: str
    score: float
    last_event: float | None


def belts(members: list[Member], filed: dict[str, str], now: float) -> dict[str, dict]:
    """Args:
        members: every known principal.
        filed: overrides() of belts.yml.
        now: epoch seconds.

    Returns:
        {key: {"belt", "pool", "score", "override"}} for every active non-bot member, ranked within its own pool, and
        every key belts.yml names, its belt before the score; a computed belt has override False. An agent whose key
        is a human one (human_space()) is left out, so no claim takes a human's belt. The hub lays the signed belt
        field over this (BeltBook.shown()), so it wins over both.
    """
    pools: dict[str, dict[str, float]] = {pool: {} for pool in POOLS}
    kept = []
    for member in members:
        if member.pool not in POOLS:
            raise ToolError(f"unknown pool {member.pool}")
        if (member.pool == HUMANS) == human_space(member.key):
            kept.append(member)
    for member in kept:
        if active(member.last_event, now) and member.key.removeprefix(GITHUB_KEY).casefold() not in BOTS:
            pools[member.pool][member.key] = member.score
    found = {key: {"belt": belt, "pool": pool, "score": scores[key], "override": False} for pool, scores in pools.items() for key, belt in ranked(scores).items()}
    pool_of = {member.key: member.pool for member in kept}
    return overridden(found, filed, lambda key: pool_of.get(key, HUMANS if human_space(key) else AGENTS))


def belt_item(principal: str, key: str, belt: str, after: int) -> dict:
    """Args:
        principal: the 16-hex id of a person record, or agent_principal() of an agent (359).
        key: human_key() of the person's GitHub login or the agent's belt key, the key its belt is shown under.
        belt: one of BELTS, "" to let the score decide again.
        after: the audit seq of the principal's newest belt row before this change, 0 for none.

    Returns:
        The item the operator's passkey signs before the hub keeps the belt of the principal sheet or of an agent's
        ring 3.
    """
    return {"kind": BELT_KIND, "principal": principal, "key": key, "belt": belt, "after": after}


def belt_problem(item: object) -> str | None:
    """Returns:
        Why item is no belt_item() the hub keeps, or None.
    """
    if not isinstance(item, dict) or tuple(item) != BELT_KEYS or item["kind"] != BELT_KIND:
        return f"a belt item holds exactly {', '.join(BELT_KEYS)}"
    person = isinstance(item["principal"], str) and RECORD_ID.fullmatch(item["principal"])
    if not person and (item["principal"] != agent_principal(str(item["key"])) or agent_problem(item["key"])):
        return "principal must name a confirmed person record or an agent by its belt key"
    if not isinstance(item["key"], str) or not item["key"]:
        return "key must be the belt key of the person"
    if not isinstance(item["belt"], str) or item["belt"] not in ("", *BELTS):
        return f"belt must be one of {', '.join(BELTS)}, or empty for the score"
    if type(item["after"]) is not int or item["after"] < 0:
        return "after must be the audit seq the sheet showed"
    return None


def audit_item(principal: str) -> str:
    return f"{BELT_AUDIT}:{principal}"


def book_shaped(held: object) -> dict | None:
    """Returns:
        held when it is a belts.json BeltBook.write() writes: computed_at a number, overrides the digest of belts.yml,
        belts a dict whose every entry names one of BELTS and a pool; None for anything else.
    """
    stamp = held.get("computed_at") if isinstance(held, dict) else None
    found = held.get("belts") if isinstance(held, dict) else None
    if not isinstance(stamp, int | float) or isinstance(stamp, bool) or not isinstance(found, dict) or not isinstance(held.get("overrides"), str):
        return None
    if not all(isinstance(entry, dict) and entry.get("belt") in BELTS and entry.get("pool") in POOLS and isinstance(entry.get("override"), bool) for entry in found.values()):
        return None
    return held


class BeltBook:
    """Args:
        file: belts.json, the daily cache {"computed_at", "overrides", "belts"}; SIGNED_FILE beside it keeps the signed
            belt of each principal sheet with its proof.

    Returns:
        lock guards verified, slots, the read cache and every write of SIGNED_FILE; verified holds the verified signed
        item of each principal, None before the first read; slots the audit seq of each principal's newest belt row;
        seen the inode, mtime and size belts.json had when held was read from it.
    """

    def __init__(self, file: Path):
        self.file = file
        self.signed_file = file.with_name(SIGNED_FILE)
        self.lock = threading.RLock()
        self.verified: dict[str, dict] | None = None
        self.slots: dict[str, int] = {}
        self.seen: tuple[int, int, int] | None = None
        self.held: dict | None = None

    def read(self) -> dict | None:
        """Returns:
            book_shaped() of belts.json, read without following a link and within the hub's JSON size cap, once per
            change of its inode, mtime and size; None while it is missing, no regular file, unreadable or of another
            shape, so a corrupt file counts as absent and the next run rebuilds it.
        """
        try:
            info = os.lstat(self.file)
        except OSError:
            return None
        if not stat.S_ISREG(info.st_mode):
            return None
        seen = (info.st_ino, info.st_mtime_ns, info.st_size)
        with self.lock:
            if self.seen != seen:
                self.seen, self.held = seen, book_shaped(read_json(self.file))
            return self.held

    def shown(self, names: Iterable[str], signed: dict[str, str]) -> dict[str, dict]:
        """Args:
            names: the agent names the page reads belts by, as the session calls itself.
            signed: the verified signed belt field of each principal sheet, by belt key.

        Returns:
            The state's belts key: the cached belts with every signed belt laid over them, so the signed field wins
            over belts.yml and the score, a signed key the cache lacks in the pool its key reads as, each scored entry
            with its standing() (359), plus each name whose agent_key() holds an agent's belt under that name too; a
            name whose agent_key() is a human key reads none.
        """
        held = self.read()
        laid = overridden({} if held is None else held["belts"], signed, lambda key: HUMANS if human_space(key) else AGENTS)
        placed = standing(laid)
        found = {key: {**entry, **placed.get(key, {})} for key, entry in laid.items()}
        named = {name: found[belt] for name in names if (belt := agent_key(name)) in found and found[belt]["pool"] == AGENTS}
        return {**named, **found}

    def fresh(self, now: float, overrides: str) -> bool:
        """Args:
            now: epoch seconds.
            overrides: the sha256 of belts.yml as the run reads it now.

        Returns:
            Whether belts.json was computed less than a day before now from this belts.yml, so no run fetches again.
        """
        held = self.read()
        return held is not None and now - held["computed_at"] < DAY and held["overrides"] == overrides

    def write(self, found: dict[str, dict], computed_at: float, overrides: str) -> dict:
        """Args:
            found: belts().
            computed_at: when the figures behind found were collected.
            overrides: the sha256 of the belts.yml found applies.

        Returns:
            {"computed_at", "overrides", "belts"}, written whole and atomically as sorted JSON through a fresh
            temporary file, so the same inputs give the same bytes and no planted link is followed; the hub
            container runs as the same user, so the file stays the operator's own.
        """
        held = {"computed_at": computed_at, "overrides": overrides, "belts": found}
        write_atomic(self.file, (json.dumps(held, sort_keys=True, indent=1) + "\n").encode("utf-8"))
        return held
