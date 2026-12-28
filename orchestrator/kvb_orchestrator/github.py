from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError
from .records import read_json
from .signed import client_module

sources = client_module("github_sources", {})

GITHUB = "github"
GITHUB_FILE = "github.json"
VERSION = 1
ITEMS_LIMIT = 5000
TEXT_CHARS = 300
LIST_LIMIT = 20
GITHUB_URL = "https://github.com/"
KINDS = {"prs": "pr", "issues": "issue"}
WAITS = ("review_requested", "assigned", "mentioned", "new_review", "red_checks")
SHARED = {"repo": str, "title": str, "author": str, "created": str, "updated": str, "state": str}
FIELDS = {
    "pr": {**SHARED, "draft": bool, "review_decision": str, "checks": str, "base": str, "head": str, "pushed": str, "sha": str},
    "issue": SHARED,
}
FILES_LIMIT = 50
STATUSES = ("A", "M", "D", "R")
SKIPS_LIMIT = 40
SKIP_NAME = 120
SKIP_QUERY = 500
TITLE_LIMIT = 120
UNTILS = ("", "green", "review", "news", "commit")
UNTIL_DAYS = re.compile(r"([1-9][0-9]{0,2})d")
DAYS_LIMIT = 365
SINCE_LIMIT = 4102444800
LINE = re.compile(r"[^\x00-\x1f\x7f]*")
QUANTIFIERS = ("*", "+", "?", "{")
BACKREFERENCES = tuple("123456789k")
SKIP_KEYS = ("name", "q", "title", "until", "on", "since")
SKIPS = [
    {"name": "Bot PRs", "q": "kind:pr author:dependabot,renovate,github-actions", "title": "", "until": "green", "on": True, "since": 0},
    {"name": "Drafts", "q": "kind:pr draft:true", "title": "", "until": "", "on": True, "since": 0},
    {"name": "My PRs without news", "q": "kind:pr author:me", "title": "", "until": "news", "on": True, "since": 0},
]
LISTS = {"pr": ("labels", "reviewers"), "issue": ("labels", "assignees")}
LABEL_COLOR = re.compile(r"[0-9a-f]{6}")
BLOCKING = ["blocked", "do not merge", "wip"]
BLOCKING_LIMIT = 20
LABEL_LIMIT = 50
LINKS = {"pr": "closes", "issue": "prs"}
RATE = ("limit", "cost", "remaining", "used", "spent", "budget")
POINT = 5
HISTORY_LIMIT = 9000
EVENTS_LIMIT = 500
EVENT_WORDS = {"new": "new", "updated": "updated", "review": "reviewed", "merged": "merged", "closed": "closed"}
ITEM_WORDS = {"pr": "PR", "issue": "Issue"}


def github_setting(raw: object) -> dict:
    """Returns:
        The github section of the settings, checked by github_sources.problem():
        mig only; the owners and sources live in the host file the hub cannot
        write.
    """
    found = sources.problem(raw)
    if found:
        raise ToolError(found)
    return sources.section(raw)


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def link(value: object) -> str:
    return value if isinstance(value, str) and value.startswith(GITHUB_URL) and len(value) <= TEXT_CHARS else ""


def strings(value: object) -> list[str]:
    return [entry[:TEXT_CHARS] for entry in value[:LIST_LIMIT] if isinstance(entry, str)] if isinstance(value, list) else []


def text(value: object) -> str:
    return value[:TEXT_CHARS] if isinstance(value, str) else ""


def one_line(value: object, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and LINE.fullmatch(value) is not None


def addressed(raw: object) -> bool:
    """Returns:
        Whether raw names one PR or issue: an object with a GitHub url, a
        repo and a number.
    """
    return isinstance(raw, dict) and link(raw.get("url")) != "" and isinstance(raw.get("repo"), str) and whole(raw.get("number")) is not None


def references(value: object) -> list[dict]:
    rows = value[:LIST_LIMIT] if isinstance(value, list) else []
    return [{"repo": row["repo"][:TEXT_CHARS], "number": row["number"], "url": row["url"]} for row in rows if addressed(row)]


def paths(value: object) -> list[dict]:
    """Returns:
        The well-formed changed files of a PR, {path, status, additions,
        deletions}, at most FILES_LIMIT.
    """
    rows = value[:FILES_LIMIT] if isinstance(value, list) else []
    return [
        {"path": row["path"][:TEXT_CHARS], "status": row["status"], "additions": row["additions"], "deletions": row["deletions"]}
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("path"), str) and row["path"] and row.get("status") in STATUSES and whole(row.get("additions")) is not None and whole(row.get("deletions")) is not None
    ]


@dataclass(slots=True)
class TitleGroups:
    """Args:
        repeating: per open group, the whole pattern first, whether it holds
            a quantifier or an alternation.
        klass: whether the next character stands in a [ ] class.
    """

    repeating: list[bool] = field(default_factory=lambda: [False])
    klass: bool = False

    def take(self, char: str, ahead: str) -> tuple[str, int]:
        """Args:
            char: the next character of the pattern.
            ahead: the two characters after it, fewer at the end.

        Returns:
            Why title_problem() refuses the pattern here, "" when it does
            not, and how many characters are read.
        """
        if char == "\\":
            return "the title regex may hold no backreference" if ahead[:1] in BACKREFERENCES else "", 2
        if self.klass:
            self.klass = char != "]"
        elif char == "(":
            return self.opened(ahead)
        elif char == ")":
            return self.closed(ahead[:1]), 1
        elif char == "[":
            self.klass = True
        elif char in (*QUANTIFIERS, "|"):
            self.repeating[-1] = True
        return "", 1

    def opened(self, ahead: str) -> tuple[str, int]:
        if ahead[:1] == "?" and ahead != "?:":
            return "the title regex may group with ( ) and (?: ) only", 1
        self.repeating.append(False)
        return "", 3 if ahead == "?:" else 1

    def closed(self, following: str) -> str:
        if len(self.repeating) < 2:
            return "the title regex closes a group it never opened"
        inner = self.repeating.pop()
        repeated = following in QUANTIFIERS
        if repeated and following != "?" and inner:
            return "the title regex may not repeat a group that repeats or alternates, such as (a+)+"
        self.repeating[-1] = self.repeating[-1] or inner or repeated
        return ""


def groups_problem(pattern: str) -> str:
    """Returns:
        The first reason of TitleGroups against the title regex, or a group
        or class it leaves open; "" for none.
    """
    groups, at = TitleGroups(), 0
    while at < len(pattern):
        problem, read = groups.take(pattern[at], pattern[at + 1 : at + 3])
        if problem:
            return problem
        at += read
    return "the title regex leaves a group or a class open" if groups.klass or len(groups.repeating) > 1 else ""


def title_problem(pattern: object) -> str:
    """Returns:
        Why the guard refuses a skip rule's title regex, "" when it may run:
        the same guard as titleProblem() of templates/githubmatch.js, which
        runs it in the page: one line of at most TITLE_LIMIT characters, no
        backreference, no group but (?:, no quantified group that holds a
        quantifier or an alternation (the shape of catastrophic
        backtracking such as (a+)+), and it compiles; no timeout needed.
    """
    if not one_line(pattern, TITLE_LIMIT):
        return f"the title regex must be one line of at most {TITLE_LIMIT} characters"
    problem = groups_problem(pattern)
    if problem:
        return problem
    try:
        re.compile(pattern, re.IGNORECASE)
    except re.error as error:
        return f"the title regex does not compile: {error}"
    return ""


def until_known(until: object) -> bool:
    found = UNTIL_DAYS.fullmatch(until) if isinstance(until, str) else None
    return until in UNTILS or (found is not None and int(found[1]) <= DAYS_LIMIT)


def matching_problem(query: object, title: object) -> str:
    """Returns:
        Why q and title of a skip_rule() pick no item, worded to follow the
        rule's name; "" when they do.
    """
    if not one_line(query, SKIP_QUERY):
        return f".q must be one line of at most {SKIP_QUERY} characters"
    found = title_problem(title)
    if found:
        return f".title: {found}"
    return "" if query.strip() or title else " needs a filter q, a title regex or both"


def lasting_problem(rule: dict) -> str:
    """Returns:
        Why until, on or since of a skip_rule() do not say how long it
        holds, worded to follow the rule's name; "" when they do.
    """
    if not until_known(rule["until"]):
        return f".until must be one of {', '.join(repr(until) for until in UNTILS)} or N days such as 3d"
    if not isinstance(rule["on"], bool):
        return ".on must be true or false"
    since = whole(rule["since"])
    return "" if since is not None and 0 <= since <= SINCE_LIMIT else f".since must be whole epoch seconds from 0 to {SINCE_LIMIT}"


def skip_rule(raw: object, index: int) -> dict:
    """Args:
        raw: one skip rule of requirement 125: name one line of 1 to
            SKIP_NAME characters; q a 128 filter query, one line of at most
            SKIP_QUERY characters the page parses; title a regex title_problem()
            passes, "" for none, at least one of q and title set; until "",
            green, review, news, commit or N days as 3d (1 to DAYS_LIMIT); on
            true or false; since the epoch seconds the skip counts from for
            commit and N days, 0 for the item's creation.
    """
    name = f"skips[{index}]"
    if not isinstance(raw, dict) or set(raw) != set(SKIP_KEYS):
        raise ToolError(f"{name} must be an object with {', '.join(SKIP_KEYS)}")
    if not one_line(raw["name"], SKIP_NAME) or not raw["name"].strip():
        raise ToolError(f"{name}.name must be one line of 1 to {SKIP_NAME} characters")
    problem = matching_problem(raw["q"], raw["title"]) or lasting_problem(raw)
    if problem:
        raise ToolError(f"{name}{problem}")
    return {key: raw[key] for key in SKIP_KEYS}


def skips_setting(raw: object) -> list[dict]:
    """Returns:
        The skip rules of the Match deck in their order, each checked by
        skip_rule(), at most SKIPS_LIMIT with distinct names.
    """
    if not isinstance(raw, list) or len(raw) > SKIPS_LIMIT:
        raise ToolError(f"skips must be a list of at most {SKIPS_LIMIT} rules")
    kept = [skip_rule(value, index) for index, value in enumerate(raw)]
    if len({rule["name"] for rule in kept}) != len(kept):
        raise ToolError("skips must have distinct names")
    return kept


def blocking_setting(raw: object) -> list[str]:
    """Args:
        raw: the labels whose PRs Merge asks about first (requirement 155),
            matched case-insensitively: at most BLOCKING_LIMIT, each one
            line of 1 to LABEL_LIMIT characters, distinct regardless of case,
            kept trimmed in their saved order.
    """
    if not isinstance(raw, list) or len(raw) > BLOCKING_LIMIT:
        raise ToolError(f"blocking_labels must be a list of at most {BLOCKING_LIMIT} labels")
    kept = [label.strip() if isinstance(label, str) else label for label in raw]
    if not all(one_line(label, LABEL_LIMIT) and label for label in kept):
        raise ToolError(f"blocking_labels must hold labels of one line of 1 to {LABEL_LIMIT} characters")
    if len({label.lower() for label in kept}) != len(kept):
        raise ToolError("blocking_labels must be distinct regardless of case")
    return kept


def label_colors(raw: object, labels: list[str]) -> dict[str, str]:
    """Returns:
        The GitHub colour of each label of labels the sampler wrote, six
        lower-case hex digits; others left out.
    """
    return {name: value for name, value in raw.items() if name in labels and isinstance(value, str) and LABEL_COLOR.fullmatch(value)} if isinstance(raw, dict) else {}


def typed(raw: dict, kind: str) -> dict:
    """Returns:
        The FIELDS of kind raw holds with their type.
    """
    return {name: text(raw[name]) if isinstance(raw[name], str) else raw[name] for name, wanted in FIELDS[kind].items() if isinstance(raw.get(name), wanted)}


def pull_fields(raw: dict) -> dict:
    """Returns:
        What entry() serves of a PR alone: open_threads, 0 when the sample
        holds none, files when it is a whole number, and its paths().
    """
    files = whole(raw.get("files"))
    return {"open_threads": max(whole(raw.get("open_threads")) or 0, 0), **({"files": files} if files is not None else {}), "paths": paths(raw.get("paths"))}


def entry(raw: object, kind: str, mig: str) -> dict | None:
    """Returns:
        The served fields of an item of kind the sampler wrote: its typed()
        ones, the lists of LISTS, label_colors(), its links, its sources and
        waits, a PR's pull_fields(), and mig, the MIG base, for an
        infinito-nexus/core or fork item while the setting holds one; None
        for an item that is not addressed().
    """
    if not addressed(raw):
        return None
    lists = {name: strings(raw.get(name)) for name in LISTS[kind]}
    infinito = raw.get("infinito") is True
    return {
        "kind": kind, "number": raw["number"], "url": raw["url"], **typed(raw, kind), **lists, "label_colors": label_colors(raw.get("label_colors"), lists["labels"]),
        LINKS[kind]: references(raw.get(LINKS[kind])),
        "sources": [name for name in strings(raw.get("sources")) if name in sources.SOURCES], "waits": [name for name in strings(raw.get("waits")) if name in WAITS], "infinito": infinito,
        **(pull_fields(raw) if kind == "pr" else {}),
        **({"mig": mig} if infinito and mig else {}),
    }


def rate_of(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {}
    numbers = {name: raw[name] for name in RATE if whole(raw.get(name)) is not None}
    return {**numbers, **({"reset_at": raw["reset_at"][:TEXT_CHARS]} if isinstance(raw.get("reset_at"), str) else {})}


def sampled(folder: Path) -> dict:
    """Args:
        folder: as for served().

    Returns:
        github.json as the sampler wrote it, {} while it is missing,
        unreadable or of another version.
    """
    data = read_json(folder / GITHUB_FILE)
    return data if isinstance(data, dict) and data.get("version") == VERSION else {}


def history_served(folder: Path, span: tuple[float, float]) -> dict:
    """Args:
        folder: as for served().
        span: (begin, end) of the page's time window in epoch seconds.

    Returns:
        {since, until, points}: the well-formed [t, prs, issues, waiting,
        oldest] points of github.json's history inside the span, at most
        HISTORY_LIMIT; no points while the file is missing or of another
        version.
    """
    begin, end = span
    rows = sampled(folder).get("history")
    points = [row for row in rows[-HISTORY_LIMIT:] if isinstance(row, list) and len(row) == POINT and all(whole(value) is not None for value in row) and begin <= row[0] <= end] if isinstance(rows, list) else []
    return {"since": begin, "until": end, "points": points}


def entries(rows: object, kind: str, mig: str) -> list[dict]:
    return [shown for raw in rows[:ITEMS_LIMIT] if (shown := entry(raw, kind, mig)) is not None] if isinstance(rows, list) else []


def host_sources(data: dict) -> dict:
    """Args:
        data: the sampled() file.

    Returns:
        {owners, scope, sources, command}: the host file's sources as the
        sampler used them, and the operator row that rewrites them, "" while
        there is no owner.
    """
    switches = data.get("sources") if isinstance(data.get("sources"), dict) else {}
    scope = data.get("scope") if data.get("scope") in sources.SCOPES else sources.SCOPES[0]
    owners = [owner for owner in strings(data.get("owners")) if sources.OWNER.fullmatch(owner)]
    config = {"owners": owners, **{source: switches.get(source) is True for source in sources.SOURCES}, sources.SCOPE: scope}
    return {"owners": owners, "scope": scope, "sources": [source for source in sources.SOURCES if config[source]], "command": sources.command(config) if owners else ""}


def served(folder: Path, mig: str) -> dict:
    """Args:
        folder: the kept directory client/github.py writes github.json into
            on the host; the hub only reads it and asks GitHub nothing.
        mig: the MIG base of the github settings, "" for no MIG links.

    Returns:
        {t, checked, viewer, error, skipped, rate, prs, issues, waiting,
        host}: the sample's times (None before the first), the items entry()
        keeps, at most ITEMS_LIMIT per kind, waiting, how many wait on the
        operator, and host, the host_sources(), read-only here; empty while
        the file is missing, unreadable or of another version.
    """
    data = sampled(folder)
    found = {name: entries(data.get(name), kind, mig) for name, kind in KINDS.items()}
    texts = {name: text(data.get(name)) for name in ("viewer", "error", "skipped")}
    times = {name: whole(data.get(name)) for name in ("t", "checked")}
    return {**times, **texts, "rate": rate_of(data.get("rate")), **found, "waiting": sum(1 for name in KINDS for row in found[name] if row["waits"]), "host": host_sources(data)}


def logged(raw: object) -> bool:
    """Returns:
        Whether raw is a change stream_event() can tell: a known event and
        kind, an id, and an addressed() item with an owner.
    """
    return isinstance(raw, dict) and raw.get("event") in EVENT_WORDS and raw.get("kind") in ITEM_WORDS and isinstance(raw.get("id"), str) and addressed(raw) and "/" in raw["repo"]


def inside(ts: object, span: tuple[float, float]) -> bool:
    return isinstance(ts, int | float) and not isinstance(ts, bool) and span[0] <= ts <= span[1]


def stream_event(raw: dict) -> dict:
    """Args:
        raw: a logged() change with its ts.

    Returns:
        The fields of its Stream event, as events_served() lists them.
    """
    repo, number, actor, title = text(raw["repo"]), raw["number"], text(raw.get("actor")), text(raw.get("title"))
    ref = {"url": raw["url"], "repo": repo, "owner": repo.split("/", 1)[0], "number": number, "item": raw["kind"], "event": raw["event"], "actor": actor, "state": text(raw.get("state"))}
    return {
        "id": f"github:{text(raw['id'])}", "ts": float(raw["ts"]), "kind": GITHUB, "part": raw["event"], "agent": "",
        "title": f"{ITEM_WORDS[raw['kind']]} {repo}#{number} {EVENT_WORDS[raw['event']]}", "text": f"{title} · {actor}" if actor else title, "ref": ref,
    }


def events_served(folder: Path, span: tuple[float, float]) -> list[dict]:
    """Args:
        folder: as for served().
        span: (begin, end) of the Stream's window in epoch seconds.

    Returns:
        The well-formed changes client/github.py logged into github.json
        (requirement 144) inside the span, the last EVENTS_LIMIT, each as
        the fields of a Stream event of kind github: id github:<url>@<updated>,
        so a change the sampler logs again is the same event, title the kind,
        repo#number and the change, text the item's title and who acted,
        ref {url, repo, owner, number, item, event, actor, state}.
    """
    rows = sampled(folder).get("events")
    return [stream_event(raw) for raw in rows[-EVENTS_LIMIT:] if logged(raw) and inside(raw.get("ts"), span)] if isinstance(rows, list) else []
