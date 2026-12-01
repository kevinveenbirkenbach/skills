from __future__ import annotations

import re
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
QUANTIFIERS = "*+?{"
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


def references(value: object) -> list[dict]:
    rows = value[:LIST_LIMIT] if isinstance(value, list) else []
    return [{"repo": row["repo"][:TEXT_CHARS], "number": row["number"], "url": link(row.get("url"))} for row in rows if isinstance(row, dict) and isinstance(row.get("repo"), str) and whole(row.get("number")) is not None and link(row.get("url"))]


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


def title_problem(pattern: object) -> str:
    """Returns:
        Why the guard refuses a skip rule's title regex, "" when it may run:
        the same guard as titleProblem() of templates/githubmatch.js, which
        runs it in the page: one line of at most TITLE_LIMIT characters, no
        backreference, no group but (?:, no quantified group that holds a
        quantifier or an alternation (the shape of catastrophic
        backtracking such as (a+)+), and it compiles; no timeout needed.
    """
    if not isinstance(pattern, str) or len(pattern) > TITLE_LIMIT or not LINE.fullmatch(pattern):
        return f"the title regex must be one line of at most {TITLE_LIMIT} characters"
    groups = [False]
    klass = False
    at = 0
    while at < len(pattern):
        char = pattern[at]
        following = pattern[at + 1] if at + 1 < len(pattern) else ""
        if char == "\\":
            if following and following in "123456789k":
                return "the title regex may hold no backreference"
            at += 1
        elif klass:
            klass = char != "]"
        elif char == "[":
            klass = True
        elif char == "(":
            if following == "?" and pattern[at + 2 : at + 3] != ":":
                return "the title regex may group with ( ) and (?: ) only"
            at += 2 if following == "?" else 0
            groups.append(False)
        elif char == ")":
            if len(groups) < 2:
                return "the title regex closes a group it never opened"
            inner = groups.pop()
            repeated = bool(following) and following in QUANTIFIERS
            if repeated and following != "?" and inner:
                return "the title regex may not repeat a group that repeats or alternates, such as (a+)+"
            groups[-1] = groups[-1] or inner or repeated
        elif char in QUANTIFIERS or char == "|":
            groups[-1] = True
        at += 1
    if klass or len(groups) > 1:
        return "the title regex leaves a group or a class open"
    try:
        re.compile(pattern, re.IGNORECASE)
    except re.error as error:
        return f"the title regex does not compile: {error}"
    return ""


def until_known(until: object) -> bool:
    found = UNTIL_DAYS.fullmatch(until) if isinstance(until, str) else None
    return until in UNTILS or (found is not None and int(found[1]) <= DAYS_LIMIT)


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
    label, query, title = raw["name"], raw["q"], raw["title"]
    if not isinstance(label, str) or not label.strip() or len(label) > SKIP_NAME or not LINE.fullmatch(label):
        raise ToolError(f"{name}.name must be one line of 1 to {SKIP_NAME} characters")
    if not isinstance(query, str) or len(query) > SKIP_QUERY or not LINE.fullmatch(query):
        raise ToolError(f"{name}.q must be one line of at most {SKIP_QUERY} characters")
    found = title_problem(title)
    if found:
        raise ToolError(f"{name}.title: {found}")
    if not query.strip() and not title:
        raise ToolError(f"{name} needs a filter q, a title regex or both")
    if not until_known(raw["until"]):
        raise ToolError(f"{name}.until must be one of {', '.join(repr(until) for until in UNTILS)} or N days such as 3d")
    if not isinstance(raw["on"], bool):
        raise ToolError(f"{name}.on must be true or false")
    since = raw["since"]
    if isinstance(since, bool) or not isinstance(since, int) or not 0 <= since <= SINCE_LIMIT:
        raise ToolError(f"{name}.since must be whole epoch seconds from 0 to {SINCE_LIMIT}")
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
    if not all(isinstance(label, str) and 0 < len(label) <= LABEL_LIMIT and LINE.fullmatch(label) for label in kept):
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


def entry(raw: object, kind: str, mig: str) -> dict | None:
    """Returns:
        The served fields of an item of kind the sampler wrote: those of
        FIELDS with their type, the lists of LISTS, label_colors(), its
        links, its sources and waits, a PR's open_threads (0 when the
        sample holds none), and mig, the MIG base, for an
        infinito-nexus/core or fork item while the setting holds one; None
        for an item without a GitHub url, a repo or a number.
    """
    if not isinstance(raw, dict) or not link(raw.get("url")) or not isinstance(raw.get("repo"), str) or whole(raw.get("number")) is None:
        return None
    fields = {name: raw[name][:TEXT_CHARS] if isinstance(raw.get(name), str) else raw.get(name) for name, wanted in FIELDS[kind].items() if isinstance(raw.get(name), wanted)}
    lists = {name: strings(raw.get(name)) for name in LISTS[kind]}
    marks = {"sources": [name for name in strings(raw.get("sources")) if name in sources.SOURCES], "waits": [name for name in strings(raw.get("waits")) if name in WAITS]}
    infinito = raw.get("infinito") is True
    threads = whole(raw.get("open_threads"))
    return {
        "kind": kind, "number": raw["number"], "url": raw["url"], **fields, **lists, "label_colors": label_colors(raw.get("label_colors"), lists["labels"]),
        LINKS[kind]: references(raw.get(LINKS[kind])), **marks, "infinito": infinito,
        **({"open_threads": max(threads or 0, 0)} if kind == "pr" else {}),
        **({"files": raw["files"]} if kind == "pr" and whole(raw.get("files")) is not None else {}),
        **({"paths": paths(raw.get("paths"))} if kind == "pr" else {}),
        **({"mig": mig} if infinito and mig else {}),
    }


def rate_of(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {}
    numbers = {name: raw[name] for name in RATE if whole(raw.get(name)) is not None}
    return {**numbers, **({"reset_at": raw["reset_at"][:TEXT_CHARS]} if isinstance(raw.get("reset_at"), str) else {})}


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
    data = read_json(folder / GITHUB_FILE)
    rows = data.get("history") if isinstance(data, dict) and data.get("version") == VERSION else None
    points = [row for row in rows[-HISTORY_LIMIT:] if isinstance(row, list) and len(row) == POINT and all(whole(value) is not None for value in row) and begin <= row[0] <= end] if isinstance(rows, list) else []
    return {"since": begin, "until": end, "points": points}


def served(folder: Path, mig: str) -> dict:
    """Args:
        folder: the kept directory client/github.py writes github.json into
            on the host; the hub only reads it and asks GitHub nothing.
        mig: the MIG base of the github settings, "" for no MIG links.

    Returns:
        {t, checked, viewer, error, skipped, rate, prs, issues, waiting,
        host}: the sample's times (None before the first), the items entry()
        keeps, at most ITEMS_LIMIT per kind, waiting, how many wait on the
        operator, and host {owners, scope, sources, command}, the host file's
        sources as the sampler used them, read-only here, and the operator
        row that rewrites them; empty while the file is missing, unreadable
        or of another version.
    """
    data = read_json(folder / GITHUB_FILE)
    data = data if isinstance(data, dict) and data.get("version") == VERSION else {}
    found = {}
    for name, kind in KINDS.items():
        rows = data.get(name)
        found[name] = [shown for raw in rows[:ITEMS_LIMIT] if (shown := entry(raw, kind, mig)) is not None] if isinstance(rows, list) else []
    texts = {name: data[name][:TEXT_CHARS] if isinstance(data.get(name), str) else "" for name in ("viewer", "error", "skipped")}
    times = {name: whole(data.get(name)) for name in ("t", "checked")}
    switches = data.get("sources") if isinstance(data.get("sources"), dict) else {}
    scope = data.get("scope") if data.get("scope") in sources.SCOPES else sources.SCOPES[0]
    config = {"owners": [owner for owner in strings(data.get("owners")) if sources.OWNER.fullmatch(owner)], **{source: switches.get(source) is True for source in sources.SOURCES}, sources.SCOPE: scope}
    host = {"owners": config["owners"], "scope": scope, "sources": [source for source in sources.SOURCES if config[source]], "command": sources.command(config) if config["owners"] else ""}
    return {**times, **texts, "rate": rate_of(data.get("rate")), **found, "waiting": sum(1 for name in KINDS for row in found[name] if row["waits"]), "host": host}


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
    begin, end = span
    data = read_json(folder / GITHUB_FILE)
    rows = data.get("events") if isinstance(data, dict) and data.get("version") == VERSION else None
    found = []
    for raw in rows[-EVENTS_LIMIT:] if isinstance(rows, list) else []:
        if not isinstance(raw, dict) or raw.get("event") not in EVENT_WORDS or raw.get("kind") not in ITEM_WORDS or not isinstance(raw.get("id"), str) or not link(raw.get("url")):
            continue
        ts, number, repo = raw.get("ts"), whole(raw.get("number")), raw.get("repo")
        if isinstance(ts, bool) or not isinstance(ts, int | float) or not begin <= ts <= end or number is None or not isinstance(repo, str) or "/" not in repo:
            continue
        repo = repo[:TEXT_CHARS]
        actor = raw["actor"][:TEXT_CHARS] if isinstance(raw.get("actor"), str) else ""
        state = raw["state"][:TEXT_CHARS] if isinstance(raw.get("state"), str) else ""
        title = raw["title"][:TEXT_CHARS] if isinstance(raw.get("title"), str) else ""
        ref = {"url": raw["url"], "repo": repo, "owner": repo.split("/", 1)[0], "number": number, "item": raw["kind"], "event": raw["event"], "actor": actor, "state": state}
        found.append({
            "id": f"github:{raw['id'][:TEXT_CHARS]}", "ts": float(ts), "kind": GITHUB, "part": raw["event"], "agent": "",
            "title": f"{ITEM_WORDS[raw['kind']]} {repo}#{number} {EVENT_WORDS[raw['event']]}", "text": f"{title} · {actor}" if actor else title, "ref": ref,
        })
    return found
