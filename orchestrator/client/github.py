#!/usr/bin/env python3
"""Args:
    --out: the directory github.json and the sampler's state.json go to, the
        unit passes ~/.local/state/agents-council/github in the kept root the
        hub mounts read-only.
    --sources: the host file ~/.config/kvb-orchestrator/github-sources.json
        (see github_sources.py), which the hub mounts read-only; it picks the
        owners and the sources, HOST_DEFAULTS while it is missing or invalid.
    --port: the hub's port on 127.0.0.1; with it each run also fetches the
        diffs of the pull requests the hub's open Match cards name
        (github_diffs.sync(), requirement 135) into diffs.json beside
        github.json, and asks whether a check of a card's pull request or
        branch still runs (github_checks.sync(), requirement 387) into
        checks.json.
    --council, --cloudstat: the council root and cloudstat.py of the
        installed kvb-org-parallel; with both each run also writes the list
        of the cloud agents (cloud_agents.sync(), requirement 423) into
        cloud-agents.json beside github.json, then runs cloudparts.sync() and
        twice an hour backlog.sync(). With --council alone each run counts the jobs of the runs and pull
        requests the hub's rows wait for (github_waits.sync(), requirement
        474) into waits.json beside github.json.

Returns:
    Runs on the host every 5 minutes through kvb-orchestrator-github.timer
    and asks GitHub through `gh api graphql` with the operator's own gh login;
    it never reads, stores or passes a token. github.json holds {version, t,
    checked, viewer, owners, scope, sources, rate, error, skipped, prs,
    issues, repos, events, history}: t the epoch of the last full sample,
    checked of this run; scope the host file's (github_sources.SCOPES): all
    runs the searches on the operator (review requested, assigned,
    mentioned, own) across GitHub and the repository-wide ones (open PRs,
    admin issues) on the owners, the repositories the operator owns,
    administers or is a member of and those of an involves:@me search;
    all also reads the open PRs and issues of the owners and member
    repositories by default (source member), newest updated first while
    the rate budget lasts, cut naming the ones it left out;
    owned keeps only owned and administered repositories and the owners;
    owners limits every search to the owners as before requirement 144;
    repos the repositories of that scope pass, split into searches of at
    most SEARCH_LIMIT characters; events the last EVENTS_LIMIT changes a
    full sample saw against the one before (news()), one per item and
    updated time;
    history one [t, prs, issues, waiting, oldest created epoch or 0] point
    per hour, the last HISTORY_LIMIT, for the Resources panel; prs and issues
    the open items of the enabled sources, each with sources (the switches
    that found it) and waits (why it waits on the operator: review_requested,
    assigned, mentioned, new_review, red_checks). A run first sends a probe
    for anything the owners updated since t; without a change, a settings
    change or FULL_SECONDS since t it keeps the items. A full sample batches
    all searches per page for ids only, then fetches the details in batches
    of DETAIL_BATCH ids, halving a batch once on a 502. The run spends at most SHARE of
    the hourly GraphQL limit per rate window, counted in state.json, and
    skips with skipped "rate budget" before it would cross it. A failed run
    keeps the items and records error. The exit code is 0.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import backlog
import backlog_scanners
import checkruns
import cloud_agents
import cloudparts
import github_belts
import github_checks
import github_ci
import github_diffs
import github_owners
import github_sources
import github_waits

VERSION = 1
OUTPUT = "github.json"
STATE = "state.json"
JSON_BYTES = 1 << 24
GH_SECONDS = 60
PAGE = 50
MAX_PAGES = 10
FULL_SECONDS = 900
SHARE = 0.10
DEFAULT_LIMIT = 5000
PROBE_COST = 1
PROBE_MARGIN = 60
TEXT = 300
ERROR_TEXT = 240
LIST_LIMIT = 10
THREADS_LIMIT = 100
COLOR = re.compile(r"[0-9A-Fa-f]{6}")
FILES_LIMIT = 50
CHANGES = {"ADDED": "A", "DELETED": "D", "MODIFIED": "M", "CHANGED": "M", "RENAMED": "R", "COPIED": "A"}
DETAIL_BATCH = 20
TRANSIENT = ("HTTP 502", "HTTP 503", "HTTP 504")
HOUR = 3600
POINT = 5
HISTORY_LIMIT = 9000
SEARCH_NODE = "__typename ... on PullRequest { id updatedAt } ... on Issue { id updatedAt }"
INFINITO = "infinito-nexus/core"
RED = ("FAILURE", "ERROR")
REVIEWED = ("APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED")
GH_ENV = {"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}
SEARCHES = (
    ("review", "waits", "review_requested", "is:open is:pr review-requested:@me"),
    ("assigned", "waits", "assigned", "is:open assignee:@me"),
    ("mentioned", "waits", "mentioned", "is:open mentions:@me"),
    ("mine", "waits", "", "is:open is:pr author:@me"),
    ("prs", "open_prs", "", "is:open is:pr"),
    ("admin", "admin_issues", "", "is:open is:issue"),
    ("created", "created", "", "is:open author:@me"),
)
REPO_WIDE = ("prs", "admin")
SEARCH_LIMIT = 256
REPO_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}")
SEARCH_BATCH = 20
SCOPE_PAGE = 100
ADMIN = "ADMIN"
AFFILIATIONS = "[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]"
INVOLVED = "involves:@me sort:updated-desc archived:false"
PROBES = ("involves:@me", "review-requested:@me")
MEMBER = ("member", "member", "", "is:open")
MEMBER_ESTIMATE = 2
GONE = {"MERGED": "merged", "CLOSED": "closed"}
VANISHED_LIMIT = 40
EVENTS_LIMIT = 500
RATE = "rateLimit { limit cost remaining used resetAt }"
REPOSITORY = "repository { nameWithOwner isFork parent { nameWithOwner } viewerPermission }"
SCOPE_NODE = "repository { nameWithOwner viewerPermission }"
MEMBERS = f"members: repositories(first: {SCOPE_PAGE}, after: $a_member, affiliations: {AFFILIATIONS}, ownerAffiliations: {AFFILIATIONS}, isArchived: false, orderBy: {{field: UPDATED_AT, direction: DESC}}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ nameWithOwner viewerPermission {github_ci.FIELDS} }} }}"
INVOLVES = f"involved: search(type: ISSUE, query: $q_involved, first: {PAGE}, after: $a_involved) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ ... on PullRequest {{ {SCOPE_NODE} }} ... on Issue {{ {SCOPE_NODE} }} }} }}"
REFERENCE = "nodes { number url repository { nameWithOwner } }"
FRAGMENTS = f"""
fragment Pr on PullRequest {{
  id title number url state createdAt updatedAt isDraft reviewDecision baseRefName headRefName isCrossRepository changedFiles
  author {{ login }}
  {REPOSITORY}
  labels(first: {LIST_LIMIT}) {{ nodes {{ name color }} }}
  reviewThreads(first: {THREADS_LIMIT}) {{ nodes {{ isResolved }} }}
  reviewRequests(first: {LIST_LIMIT}) {{ nodes {{ requestedReviewer {{ __typename ... on User {{ login }} ... on Team {{ slug }} ... on Bot {{ login }} ... on Mannequin {{ login }} }} }} }}
  latestReviews(first: {LIST_LIMIT}) {{ nodes {{ author {{ login }} state submittedAt }} }}
  commits(last: 1) {{ nodes {{ commit {{ oid committedDate statusCheckRollup {{ state {checkruns.FIELDS} }} }} }} }}
  files(first: {FILES_LIMIT}) {{ nodes {{ path additions deletions changeType }} }}
  closingIssuesReferences(first: {LIST_LIMIT}) {{ {REFERENCE} }}
}}
fragment Issue on Issue {{
  id title number url state createdAt updatedAt
  author {{ login }}
  {REPOSITORY}
  labels(first: {LIST_LIMIT}) {{ nodes {{ name color }} }}
  assignees(first: {LIST_LIMIT}) {{ nodes {{ login }} }}
  closedByPullRequestsReferences(first: {LIST_LIMIT}, includeClosedPrs: false) {{ {REFERENCE} }}
}}
"""


def read_json(path: Path) -> object:
    """Returns:
        The parsed JSON of path, read without following a link and only
        from a regular file of at most JSON_BYTES; None when that fails.
    """
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return None
            data = handle.read(JSON_BYTES + 1)
        return None if len(data) > JSON_BYTES else json.loads(data)
    except (OSError, ValueError, RecursionError):
        return None


def replace(path: Path, text: str) -> None:
    """Args:
        path: the file, replaced through a fresh temp file beside it, so a
            reader sees the old or the new file whole; a link at its
            directory raises OSError.
        text: the new content.
    """
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    temp = f".{path.name}.{os.urandom(8).hex()}"
    try:
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=parent), "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temp, path.name, src_dir_fd=parent, dst_dir_fd=parent)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp, dir_fd=parent)
        raise
    finally:
        os.close(parent)


def first_line(text: str) -> str:
    return next((line.strip()[:ERROR_TEXT] for line in text.splitlines() if line.strip()), "")


def chosen(sources: Path) -> dict:
    """Returns:
        The owners and sources of the host file sources
        (github_owners.host_config()); HOST_DEFAULTS when it is missing or
        invalid. The hub settings never pick them.
    """
    return github_owners.host_config(sources)[0]


def digest(config: dict) -> str:
    picked = {key: config[key] for key in ("owners", github_sources.SCOPE, *github_sources.SOURCES)}
    return hashlib.sha256(json.dumps(picked, sort_keys=True).encode("utf-8")).hexdigest()


def owner_terms(owners: list[str]) -> str:
    return " ".join(f"user:{owner}" for owner in owners)


def owner_of(repo: str) -> str:
    return repo.split("/", 1)[0].lower()


def packed(terms: list[str], room: int) -> list[str]:
    """Returns:
        terms joined by spaces into the fewest consecutive chunks of at most
        room characters, a term longer than room alone in its chunk; GitHub
        reads repo: and user: terms of one query as alternatives.
    """
    chunks: list[str] = []
    for term in terms:
        if chunks and len(chunks[-1]) + 1 + len(term) <= room:
            chunks[-1] = f"{chunks[-1]} {term}"
        else:
            chunks.append(term)
    return chunks


def scope_terms(config: dict, repos: dict[str, str], name: str) -> list[str]:
    """Args:
        repos: each repository of the scope pass with the operator's
            permission on it.
        name: the search the terms limit; admin takes only the ADMIN
            repositories.

    Returns:
        A user: term per owner, then a repo: term per repository of repos
        outside the owners.
    """
    owners = {owner.lower() for owner in config["owners"]}
    picked = [repo for repo, permission in sorted(repos.items()) if owner_of(repo) not in owners and (name != "admin" or permission == ADMIN)]
    return [f"user:{owner}" for owner in config["owners"]] + [f"repo:{repo}" for repo in picked]


def wide(config: dict) -> bool:
    return config[github_sources.SCOPE] != "owners" and any(config[source] for name, source, _, _ in SEARCHES if name in REPO_WIDE)


def touched(config: dict) -> bool:
    """Returns:
        Whether the sample needs the scope pass: scope all always, as it
        reads the member repositories by default (member_pass()), scope
        owned while a REPO_WIDE source is on.
    """
    return config[github_sources.SCOPE] == "all" or wide(config)


def member_terms(config: dict, members: list[str]) -> list[str]:
    """Returns:
        A user: term per owner, then a repo: term per member repository
        outside the owners in the order of members, newest updated first.
    """
    owners = {owner.lower() for owner in config["owners"]}
    return [f"user:{owner}" for owner in config["owners"]] + [f"repo:{repo}" for repo in members if owner_of(repo) not in owners]


def searches(config: dict, repos: dict[str, str]) -> list[tuple[str, str, str, str, str]]:
    """Args:
        repos: the scope pass of scope_pass(), {} without one.

    Returns:
        (alias, name, source, reason, query) of each search an enabled
        source needs: scope owners limits each query to the owners; else a
        search on the operator runs across GitHub and a REPO_WIDE search
        once per packed() chunk of scope_terms(), alias <name>_<n>, so no
        query passes SEARCH_LIMIT characters unless one term alone does.
    """
    found = []
    for name, source, reason, terms in SEARCHES:
        if not config[source]:
            continue
        if config[github_sources.SCOPE] == "owners":
            found.append((name, name, source, reason, f"{terms} {owner_terms(config['owners'])} archived:false"))
        elif name in REPO_WIDE:
            room = SEARCH_LIMIT - len(f"{terms}  archived:false")
            found += [(f"{name}_{index}", name, source, reason, f"{terms} {chunk} archived:false") for index, chunk in enumerate(packed(scope_terms(config, repos, name), room))]
        else:
            found.append((name, name, source, reason, f"{terms} archived:false"))
    return found


def probe_queries(config: dict, repos: dict[str, str]) -> list[str]:
    """Returns:
        What the probe counts updates of: the owners for scope owners; else
        PROBES, which cover the searches on the operator, and, while
        touched(), each chunk of the scope terms.
    """
    if config[github_sources.SCOPE] == "owners":
        return [owner_terms(config["owners"])]
    chunks = packed(scope_terms(config, repos, "prs"), SEARCH_LIMIT - len(f" updated:>={iso(0)}")) if touched(config) else []
    return [*PROBES, *chunks]


def scope_body(pending: list[tuple[str, str | None]]) -> dict:
    """Args:
        pending: (part, cursor) of the scope pass: member for a page of the
            viewer's repositories of AFFILIATIONS, involved for one of the
            INVOLVED search; cursor None for the first page.

    Returns:
        The body asking one page of each part beside viewer and rateLimit.
    """
    cursors = dict(pending)
    member, involved = "member" in cursors, "involved" in cursors
    variables = [*(["$a_member: String"] if member else []), *(["$q_involved: String!", "$a_involved: String"] if involved else [])]
    fields = [f"viewer {{ login {MEMBERS} }}" if member else "viewer { login }", RATE, *([INVOLVES] if involved else [])]
    values = {**({"a_member": cursors["member"]} if member else {}), **({"q_involved": INVOLVED, "a_involved": cursors["involved"]} if involved else {})}
    head = f"query({', '.join(variables)})" if variables else "query"
    return {"query": head + " {\n  " + "\n  ".join(fields) + "\n}", "variables": values}


def scope_nodes(data: dict, part: str) -> dict | None:
    viewer = data.get("viewer")
    found = (viewer.get("members") if isinstance(viewer, dict) else None) if part == "member" else data.get("involved")
    return found if isinstance(found, dict) else None


def scope_pass(config: dict, run: Callable[[dict], tuple[dict | None, str]], spend: Spend, now: float, rates: list[dict]) -> tuple[dict[str, str] | None, list[str], dict[str, dict], str, str]:
    """Returns:
        (repos, members, ci, error, skipped): repos maps each repository of
        the scope to the operator's permission on it: the viewer's
        repositories of AFFILIATIONS and, for scope all with open_prs on,
        those of the INVOLVED search, at most MAX_PAGES pages each, scope
        owned keeping the ADMIN ones; members the viewer's repositories of
        repos, newest updated first; ci github_ci.of() of each member that
        has one; None when a request fails or the budget would be crossed.
    """
    involved = config[github_sources.SCOPE] == "all" and config["open_prs"]
    pending: list[tuple[str, str | None]] = [("member", None), *([("involved", None)] if involved else [])]
    found, members, ci, error = {}, [], {}, ""
    for _ in range(MAX_PAGES):
        if not pending:
            break
        responses, failure, skipped = ask(run, scope_body, pending, spend, now, rates)
        if responses is None:
            return None, [], {}, failure, skipped
        following = []
        for response in responses:
            error = error or errors_of(response)
            for part, _ in pending:
                result = scope_nodes(response["data"], part)
                if result is None:
                    continue
                for node in nodes(result):
                    repository = node if part == "member" else node.get("repository")
                    name = repository.get("nameWithOwner") if isinstance(repository, dict) else None
                    if isinstance(name, str) and REPO_NAME.fullmatch(name):
                        found[name] = found.get(name) or text(repository.get("viewerPermission"))
                        members += [name] if part == "member" and name not in members else []
                        ci.update({name: shown} if part == "member" and (shown := github_ci.of(repository)) else {})
                page = result.get("pageInfo")
                if isinstance(page, dict) and page.get("hasNextPage") is True and isinstance(page.get("endCursor"), str):
                    following.append((part, page["endCursor"]))
        pending = following
    owned = config[github_sources.SCOPE] == "owned"
    repos = {name: permission for name, permission in found.items() if not owned or permission == ADMIN}
    return repos, [name for name in members if name in repos], {name: state for name, state in ci.items() if name in repos}, error, ""


def batch(pending: list[tuple[str, str, str | None]]) -> dict:
    """Args:
        pending: (alias, query, cursor) of each search page this request
            asks for; cursor None for the first page.

    Returns:
        The cheap search pass body: viewer, rateLimit and one aliased search
        per entry asking only each node's type, id and update time, its
        query and cursor passed as variables.
    """
    variables = ", ".join(f"$q_{alias}: String!, $a_{alias}: String" for alias, _, _ in pending)
    fields = "\n".join(f"  {alias}: search(type: ISSUE, query: $q_{alias}, first: {PAGE}, after: $a_{alias}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {SEARCH_NODE} }} }}" for alias, _, _ in pending)
    query = f"query({variables}) {{\n  viewer {{ login }}\n  {RATE}\n{fields}\n}}"
    values = {name: value for alias, text, cursor in pending for name, value in ((f"q_{alias}", text), (f"a_{alias}", cursor))}
    return {"query": query, "variables": values}


def details(ids: list[str]) -> dict:
    """Returns:
        The detail pass body: rateLimit and the PR and issue fields of the
        nodes with ids, at most DETAIL_BATCH of them.
    """
    query = f"query($ids: [ID!]!) {{\n  {RATE}\n  nodes(ids: $ids) {{ __typename ...Pr ...Issue }}\n}}\n{FRAGMENTS}"
    return {"query": query, "variables": {"ids": ids}}


def iso(moment: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))


def probe(queries: list[str], since: float) -> dict:
    """Args:
        queries: probe_queries(), each counted by its own alias p<n>.

    Returns:
        The request body that counts the issues and PRs of each query
        updated since PROBE_MARGIN seconds before since, the margin covering
        the lag of GitHub's search index.
    """
    stamp = iso(since - PROBE_MARGIN)
    variables = ", ".join(f"$q_p{index}: String!" for index in range(len(queries)))
    fields = "\n".join(f"  p{index}: search(type: ISSUE, query: $q_p{index}, first: 1) {{ issueCount }}" for index in range(len(queries)))
    return {"query": f"query({variables}) {{\n  {RATE}\n{fields}\n}}", "variables": {f"q_p{index}": f"{terms} updated:>={stamp}" for index, terms in enumerate(queries)}}


def gh_graphql(body: dict) -> tuple[dict | None, str]:
    """Returns:
        (response, "") once `gh api graphql --input -` printed a response with
        data, errors kept in the response; else (None, error): the first line
        of gh's stderr, else of its stdout, else its exit code. gh reads its
        own login; GH_ENV only silences its prompts.
    """
    if shutil.which("gh") is None:
        return None, "gh not found"
    try:
        done = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=json.dumps(body), capture_output=True, text=True, timeout=GH_SECONDS, check=False, env={**os.environ, **GH_ENV})
    except (OSError, subprocess.SubprocessError) as error:
        return None, first_line(str(error)) or type(error).__name__
    try:
        response = json.loads(done.stdout) if done.stdout.strip() else None
    except (ValueError, RecursionError):
        response = None
    if isinstance(response, dict) and isinstance(response.get("data"), dict):
        return response, ""
    return None, first_line(done.stderr) or first_line(done.stdout) or f"gh exited {done.returncode}"


def gh_rest(argv: list[str]) -> tuple[object, str]:
    """Args:
        argv: the arguments after gh, `api <path>` of github_diffs.sync(),
            run without a shell.

    Returns:
        (parsed JSON, "") once gh exits 0 with JSON on stdout; else (None,
        error): the first line of gh's stderr, else its exit code.
    """
    if shutil.which("gh") is None:
        return None, "gh not found"
    try:
        done = subprocess.run(["gh", *argv], capture_output=True, text=True, timeout=GH_SECONDS, check=False, env={**os.environ, **GH_ENV})
    except (OSError, subprocess.SubprocessError) as error:
        return None, first_line(str(error)) or type(error).__name__
    if done.returncode != 0:
        return None, first_line(done.stderr) or f"gh exited {done.returncode}"
    try:
        return json.loads(done.stdout), ""
    except (ValueError, RecursionError):
        return None, "gh printed no JSON"


def text(value: object) -> str:
    return value[:TEXT] if isinstance(value, str) else ""


def login(value: object) -> str:
    return text(value.get("login")) if isinstance(value, dict) else ""


def nodes(value: object) -> list[dict]:
    found = value.get("nodes") if isinstance(value, dict) else None
    return [node for node in found if isinstance(node, dict)] if isinstance(found, list) else []


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def points(value: object) -> int:
    """Returns:
        value as rate points when it is a whole number of at least 0; 0 for
        anything else, since a fresh state.json has spent nothing and a
        failed request reports no cost.
    """
    found = whole(value)
    return found if found is not None and found >= 0 else 0


def references(value: object) -> list[dict]:
    return [{"repo": text((node.get("repository") or {}).get("nameWithOwner")), "number": whole(node.get("number")), "url": text(node.get("url"))} for node in nodes(value) if isinstance(node.get("repository"), dict)]


def reviewer(node: dict) -> str:
    who = node.get("requestedReviewer")
    if not isinstance(who, dict):
        return ""
    return text(who.get("slug")) if who.get("__typename") == "Team" else login(who)


def infinito(repository: dict) -> bool:
    parent = repository.get("parent")
    return repository.get("nameWithOwner") == INFINITO or (repository.get("isFork") is True and isinstance(parent, dict) and parent.get("nameWithOwner") == INFINITO)


def head_commit(node: dict) -> dict:
    found = nodes(node.get("commits"))
    commit = found[-1].get("commit") if found else None
    return commit if isinstance(commit, dict) else {}


def new_review(node: dict, viewer: str) -> bool:
    """Returns:
        Whether someone other than viewer submitted a review after the PR's
        head commit, so the operator has not answered it with a push yet.
    """
    since = head_commit(node).get("committedDate")
    return any(
        login(review.get("author")) not in ("", viewer) and review.get("state") in REVIEWED and isinstance(review.get("submittedAt"), str) and (not isinstance(since, str) or review["submittedAt"] > since)
        for review in nodes(node.get("latestReviews"))
    )


def changed_files(node: dict) -> list[dict]:
    """Returns:
        The PR's first FILES_LIMIT changed files as {path, status, additions,
        deletions}, status the diff letter of CHANGES; GraphQL serves no
        patch, so focus mode pages through them without one.
    """
    return [
        {"path": text(file.get("path")), "status": CHANGES.get(file.get("changeType"), "M"), "additions": whole(file.get("additions")) or 0, "deletions": whole(file.get("deletions")) or 0}
        for file in nodes(node.get("files"))[:FILES_LIMIT]
        if text(file.get("path"))
    ]


def reviews_of(node: dict) -> list[dict]:
    """Returns:
        The PR's latest review per reviewer as {author, state, at}, at the
        submitted time, oldest first; a review without one is left out.
    """
    found = [{"author": login(review.get("author")), "state": text(review.get("state")), "at": text(review.get("submittedAt"))} for review in nodes(node.get("latestReviews")) if isinstance(review.get("submittedAt"), str)]
    return sorted(found, key=lambda review: review["at"])


def label_colors(node: dict) -> dict[str, str]:
    """Returns:
        Each label's name with its GitHub colour, six hex digits lower-cased;
        a label without such a colour is left out.
    """
    return {text(label.get("name")): label["color"].lower() for label in nodes(node.get("labels")) if text(label.get("name")) and isinstance(label.get("color"), str) and COLOR.fullmatch(label["color"])}


def open_threads(node: dict) -> int:
    """Returns:
        How many of the PR's first THREADS_LIMIT review threads are still
        unresolved, bot threads such as CodeRabbit's included; a thread
        without isResolved false counts as resolved.
    """
    return sum(1 for thread in nodes(node.get("reviewThreads")) if thread.get("isResolved") is False)


def own_reasons(node: dict, viewer: str) -> list[str]:
    return [reason for reason, holds in (("new_review", new_review(node, viewer)), ("red_checks", checkruns.rollup(head_commit(node)) in RED)) if holds]


def item(node: dict) -> dict | None:
    """Returns:
        The stored fields of a search node: a PR or an issue whose repository,
        number and url are present; None for anything else.
    """
    repository = node.get("repository")
    kind = {"PullRequest": "pr", "Issue": "issue"}.get(node.get("__typename"))
    if kind is None or not isinstance(repository, dict) or not isinstance(repository.get("nameWithOwner"), str) or whole(node.get("number")) is None or not isinstance(node.get("url"), str):
        return None
    shared = {
        "kind": kind, "repo": text(repository["nameWithOwner"]), "number": node["number"], "title": text(node.get("title")), "author": login(node.get("author")),
        "labels": [text(label.get("name")) for label in nodes(node.get("labels"))], "label_colors": label_colors(node), "created": text(node.get("createdAt")), "updated": text(node.get("updatedAt")),
        "url": text(node["url"]), "infinito": infinito(repository), "node": text(node.get("id")), "state": text(node.get("state")), "permission": text(repository.get("viewerPermission")),
    }
    if kind == "issue":
        return {**shared, "assignees": [login(person) for person in nodes(node.get("assignees"))], "prs": references(node.get("closedByPullRequestsReferences"))}
    return {
        **shared, "reviews": reviews_of(node), "draft": node.get("isDraft") is True, "review_decision": text(node.get("reviewDecision")), "reviewers": [name for name in map(reviewer, nodes(node.get("reviewRequests"))) if name],
        "checks": checkruns.rollup(head_commit(node)), "runs": checkruns.runs(head_commit(node)), "open_threads": open_threads(node), "base": text(node.get("baseRefName")), "head": text(node.get("headRefName")), "fork": node.get("isCrossRepository") is not False, "files": whole(node.get("changedFiles")),
        "paths": changed_files(node), "pushed": text(head_commit(node).get("committedDate")), "sha": text(head_commit(node).get("oid")), "closes": references(node.get("closingIssuesReferences")),
    }


def kept(name: str, node: dict, viewer: str) -> tuple[bool, list[str]]:
    """Returns:
        Whether the node of search name belongs to its source, and the wait
        reasons it adds: own PRs only with a new review or red checks, admin
        issues only where the operator is admin.
    """
    if name == "mine":
        reasons = own_reasons(node, viewer)
        return bool(reasons), reasons
    if name == "admin":
        repository = node.get("repository")
        return node.get("__typename") == "Issue" and isinstance(repository, dict) and repository.get("viewerPermission") == "ADMIN", []
    return True, []


def merge(found: dict[str, dict], name: str, source: str, reason: str, node: dict, viewer: str) -> None:
    """Args:
        found: the items by url; an item two searches find is stored once
            with the union of their sources and waits.
        name, source, reason: the search, its source switch and its wait
            reason ("" for none).
    """
    belongs, reasons = kept(name, node, viewer)
    shown = item(node) if belongs else None
    if shown is None:
        return
    entry = found.setdefault(shown["url"], {**shown, "sources": [], "waits": []})
    entry["sources"] = sorted({*entry["sources"], source})
    entry["waits"] = sorted({*entry["waits"], *([reason] if reason else []), *reasons})


def rate_of(response: dict) -> dict:
    data = response.get("data") if isinstance(response, dict) else None
    rate = data.get("rateLimit") if isinstance(data, dict) else None
    if not isinstance(rate, dict):
        return {}
    return {key: rate[field] for key, field in (("limit", "limit"), ("cost", "cost"), ("remaining", "remaining"), ("used", "used"), ("reset_at", "resetAt")) if field in rate}


def errors_of(response: dict) -> str:
    errors = response.get("errors") if isinstance(response, dict) else None
    messages = [first_line(error.get("message")) for error in errors if isinstance(error, dict) and isinstance(error.get("message"), str)] if isinstance(errors, list) else []
    return messages[0] if messages else ""


class Spend:
    """Args:
        window: resetAt of the rate window the spend counts in.
        spent: the points this sampler used in that window.
        limit: the last hourly limit GitHub reported.
        full_cost: the points the last full sample cost, what the next one
            is expected to cost.
    """

    def __init__(self, stored: dict) -> None:
        self.window = text(stored.get("window"))
        self.spent = points(stored.get("spent"))
        self.limit = whole(stored.get("limit")) or DEFAULT_LIMIT
        self.full_cost = whole(stored.get("full_cost")) or PROBE_COST

    def budget(self) -> int:
        return int(self.limit * SHARE)

    def allows(self, cost: int, now: float) -> bool:
        """Returns:
            Whether spending cost more points keeps this window's spend within
            budget(); a window whose resetAt passed counts from zero.
        """
        current = self.spent if self.window and self.window > iso(now) else 0
        return current + cost <= self.budget()

    def add(self, rate: dict) -> None:
        if isinstance(rate.get("reset_at"), str) and rate["reset_at"] != self.window:
            self.window, self.spent = rate["reset_at"], 0
        self.spent += points(rate.get("cost"))
        self.limit = whole(rate.get("limit")) or self.limit

    def stored(self) -> dict:
        return {"window": self.window, "spent": self.spent, "limit": self.limit, "full_cost": self.full_cost}

    def shown(self, rate: dict) -> dict:
        return {**rate, "spent": self.spent, "budget": self.budget()}


Run = Callable[[dict], tuple[dict | None, str]]


def search_ids(pending: list[tuple[str, str, str | None]], run: Run, spend: Spend, now: float, rates: list[dict]) -> tuple[dict | None, str, str]:
    """Args:
        pending: (alias, query, None) of each search.

    Returns:
        ({hits, viewer, error}, failure, skipped): hits the node ids each
        alias found, the searches batched per page for ids only,
        SEARCH_BATCH per request, at most MAX_PAGES pages each; None with
        the failure or skipped "rate budget" when a request fails.
    """
    hits: dict[str, list[str]] = {alias: [] for alias, _, _ in pending}
    viewer, error = "", ""
    for _ in range(MAX_PAGES):
        if not pending:
            break
        following = []
        for start in range(0, len(pending), SEARCH_BATCH):
            group = pending[start : start + SEARCH_BATCH]
            responses, failure, skipped = ask(run, batch, group, spend, now, rates)
            if responses is None:
                return None, failure, skipped
            for response in responses:
                data = response["data"]
                error = error or errors_of(response)
                viewer = viewer or login(data.get("viewer"))
                for alias, query, _ in group:
                    result = data.get(alias)
                    if not isinstance(result, dict):
                        continue
                    hits[alias] += [node["id"] for node in nodes(result) if isinstance(node.get("id"), str)]
                    page = result.get("pageInfo")
                    if isinstance(page, dict) and page.get("hasNextPage") is True and isinstance(page.get("endCursor"), str):
                        following.append((alias, query, page["endCursor"]))
        pending = following
    return {"hits": hits, "viewer": viewer, "error": error}, "", ""


def detail_nodes(wanted: list[str], run: Run, spend: Spend, now: float, rates: list[dict]) -> tuple[dict | None, str, str]:
    """Returns:
        ({nodes, error}, failure, skipped): nodes the detail fields by id of
        wanted, DETAIL_BATCH ids per request; None with the failure or
        skipped "rate budget" when a request fails.
    """
    found_nodes: dict[str, dict] = {}
    error = ""
    for start in range(0, len(wanted), DETAIL_BATCH):
        responses, failure, skipped = ask(run, details, wanted[start : start + DETAIL_BATCH], spend, now, rates)
        if responses is None:
            return None, failure, skipped
        for response in responses:
            error = error or errors_of(response)
            found = response["data"].get("nodes")
            found_nodes.update({node["id"]: node for node in found if isinstance(node, dict) and isinstance(node.get("id"), str)} if isinstance(found, list) else {})
    return {"nodes": found_nodes, "error": error}, "", ""


def member_pass(config: dict, members: list[str], known: set[str], run: Run, spend: Spend, now: float, rates: list[dict]) -> tuple[dict | None, str]:
    """Args:
        members: the viewer's repositories newest updated first.
        known: the node ids the detail pass already holds.

    Returns:
        ({hits, nodes, cut, error}, failure) of the default read of scope
        all: the open PRs and issues of the owners and member repositories,
        packed() into searches of member_terms(), SEARCH_BATCH chunks per
        group with the details of their new ids; before each group it
        checks that the group's estimated points (the last group's spend,
        MEMBER_ESTIMATE before the first) stay within the rate budget, and
        cuts that group and every older one instead, cut naming their
        repositories; a request the budget refuses cuts the same way. None
        when a request fails otherwise.
    """
    chunks = packed(member_terms(config, members), SEARCH_LIMIT - len(f"{MEMBER[3]}  archived:false"))
    hits: dict[str, list[str]] = {}
    found_nodes: dict[str, dict] = {}
    estimate, error = MEMBER_ESTIMATE, ""
    for start in range(0, len(chunks), SEARCH_BATCH):
        group = [(f"member_{index}", f"{MEMBER[3]} {chunk} archived:false", None) for index, chunk in enumerate(chunks[start : start + SEARCH_BATCH], start)]
        spent = len(rates)
        searched, failure, skipped = search_ids(group, run, spend, now, rates) if spend.allows(estimate, now) else (None, "", "rate budget")
        fresh = [ident for found in (searched or {"hits": {}})["hits"].values() for ident in found if ident not in known and ident not in found_nodes]
        detailed, failure, skipped = detail_nodes(list(dict.fromkeys(fresh)), run, spend, now, rates) if searched is not None else (None, failure, skipped)
        if detailed is None and skipped:
            cut = [term.removeprefix("repo:") for chunk in chunks[start:] for term in chunk.split() if term.startswith("repo:")]
            return {"hits": hits, "nodes": found_nodes, "cut": cut, "error": error}, ""
        if detailed is None:
            return None, failure
        hits.update(searched["hits"])
        found_nodes.update(detailed["nodes"])
        error = error or searched["error"] or detailed["error"]
        estimate = max(sum(points(rate.get("cost")) for rate in rates[spent:]), PROBE_COST)
    return {"hits": hits, "nodes": found_nodes, "cut": [], "error": error}, ""


def fetch(config: dict, run: Run, spend: Spend, now: float, vanished: list[str]) -> tuple[dict | None, str, str]:
    """Args:
        vanished: the node ids of the previous sample's items; the ones no
            search finds again, at most VANISHED_LIMIT, join the detail pass
            to learn whether they were merged or closed.

    Returns:
        ({viewer, items, rate, repos, ci, gone, cut}, error, skipped) of one
        full sample, items by url: the scope pass of scope_pass() with its ci
        while touched(), else ci empty, the searches of searches() through
        search_ids(), the details through detail_nodes(), each request retried
        once in halves after a TRANSIENT failure, then for scope all
        member_pass(); scope owned keeps the items of ADMIN repositories and
        of the owners; gone the vanished items GONE names; cut the member
        repositories the rate budget left out; None when a request fails or
        the budget would be crossed before member_pass(), so a cut sample
        never replaces a whole one; error the first GraphQL error GitHub sent
        beside the data. The full cost kept for the next run leaves
        member_pass() out, which limits itself.
    """
    if not spend.allows(spend.full_cost, now):
        return None, "", "rate budget"
    rates: list[dict] = []
    repos, members, ci, error = {}, [], {}, ""
    if touched(config):
        found_repos, members, ci, error, skipped = scope_pass(config, run, spend, now, rates)
        if found_repos is None:
            return None, error, skipped
        repos = found_repos
    plan = searches(config, repos)
    meta = {alias: (name, source, reason) for alias, name, source, reason, _ in plan}
    searched, failure, skipped = search_ids([(alias, query, None) for alias, _, _, _, query in plan], run, spend, now, rates)
    if searched is None:
        return None, failure, skipped
    hits, viewer, error = searched["hits"], searched["viewer"], error or searched["error"]
    unique = list(dict.fromkeys(ident for found in hits.values() for ident in found))
    gone_ids = [ident for ident in dict.fromkeys(vanished) if ident not in set(unique)][:VANISHED_LIMIT]
    detailed, failure, skipped = detail_nodes(unique + gone_ids, run, spend, now, rates)
    if detailed is None:
        return None, failure, skipped
    detail, error = detailed["nodes"], error or detailed["error"]
    spend.full_cost = max(sum(points(rate.get("cost")) for rate in rates), PROBE_COST)
    cut: list[str] = []
    if config[github_sources.SCOPE] == "all":
        read, failure = member_pass(config, members, set(detail), run, spend, now, rates)
        if read is None:
            return None, failure, ""
        hits = {**hits, **read["hits"]}
        meta.update({alias: MEMBER[:3] for alias in read["hits"]})
        detail = {**detail, **read["nodes"]}
        cut, error = read["cut"], error or read["error"]
    items: dict[str, dict] = {}
    for alias, idents in hits.items():
        for ident in idents:
            if ident in detail:
                merge(items, *meta[alias], detail[ident], viewer)
    items = {url: entry for url, entry in items.items() if in_scope(config, entry)}
    gone_found = [shown for ident in gone_ids if ident in detail and (shown := item(detail[ident])) is not None and shown["state"] in GONE]
    gone = [shown for shown in gone_found if in_scope(config, shown) and shown["url"] not in items]
    return {"viewer": viewer, "items": items, "rate": rates[-1] if rates else {}, "repos": repos, "ci": ci, "gone": gone, "cut": cut}, error, ""


def in_scope(config: dict, entry: dict) -> bool:
    """Returns:
        False only for scope owned and an item of a repository the operator
        does not administer outside the owners, which a search on the
        operator across GitHub may find.
    """
    return config[github_sources.SCOPE] != "owned" or entry["permission"] == ADMIN or owner_of(entry["repo"]) in {owner.lower() for owner in config["owners"]}


def transient(failure: str) -> bool:
    return any(code in failure for code in TRANSIENT)


def once(run: Callable[[dict], tuple[dict | None, str]], body: dict, spend: Spend, now: float, rates: list[dict]) -> tuple[dict | None, str, str]:
    """Returns:
        (response, error, skipped) of one request, its rate counted into
        spend and appended to rates; skipped "rate budget" without a request
        when even PROBE_COST would cross the budget.
    """
    if not spend.allows(PROBE_COST, now):
        return None, "", "rate budget"
    response, failure = run(body)
    if response is not None:
        rate = rate_of(response)
        spend.add(rate)
        rates.append(rate)
    return response, failure, ""


def ask(run: Callable[[dict], tuple[dict | None, str]], build: Callable[[list], dict], parts: list, spend: Spend, now: float, rates: list[dict]) -> tuple[list[dict] | None, str, str]:
    """Args:
        build: batch() or details(), the body for a list of parts.
        parts: the searches or node ids of this request.

    Returns:
        (responses, error, skipped): the one response for parts, or, after a
        TRANSIENT failure (GitHub's answer to a query too slow to finish),
        the responses of one retry with each half of parts; None with the
        error when that retry fails too or anything else fails.
    """
    response, failure, skipped = once(run, build(parts), spend, now, rates)
    if response is not None:
        return [response], "", ""
    if skipped or not transient(failure):
        return None, failure, skipped
    middle = len(parts) // 2
    found = []
    for half in [parts[:middle], parts[middle:]] if middle else [parts]:
        response, failure, skipped = once(run, build(half), spend, now, rates)
        if response is None:
            return None, failure, skipped
        found.append(response)
    return found, "", ""


def ordered(items: dict[str, dict], kind: str) -> list[dict]:
    return sorted((entry for entry in items.values() if entry["kind"] == kind), key=lambda entry: entry["updated"], reverse=True)


def changed(config: dict, previous: dict, run: Callable[[dict], tuple[dict | None, str]], spend: Spend, now: float) -> tuple[bool, dict, str, str]:
    """Returns:
        (full, rate, error, skipped): whether a full sample is due, since
        the settings changed, the last one is FULL_SECONDS old or the probe
        saw an update since it; the probe's rate; error when the probe
        failed; skipped "rate budget" when even the probe would cross it.
    """
    since = previous.get("t")
    if previous.get("digest") != digest(config) or not isinstance(since, int | float) or now - since >= FULL_SECONDS:
        return True, {}, "", ""
    if not spend.allows(PROBE_COST, now):
        return False, {}, "", "rate budget"
    queries = probe_queries(config, stored_repos(previous.get("repos")))
    response, failure = run(probe(queries, since))
    if response is None:
        return False, {}, failure, ""
    rate = rate_of(response)
    spend.add(rate)
    results = [response["data"].get(f"p{index}") for index in range(len(queries))]
    counts = [whole(result.get("issueCount")) if isinstance(result, dict) else None for result in results]
    return any(count != 0 for count in counts), rate, errors_of(response), ""


def stored_repos(raw: object) -> dict[str, str]:
    return {name: permission for name, permission in raw.items() if isinstance(name, str) and REPO_NAME.fullmatch(name) and isinstance(permission, str)} if isinstance(raw, dict) else {}


def epoch_of(stamp: object) -> int | None:
    return created_epoch({"created": stamp})


def change(row: dict, event: str, review: dict | None, now: float) -> dict:
    """Returns:
        The Stream change of row: id url@updated, ts its updated epoch (now
        without one), event, the item's kind, repo, number, title and url,
        actor the reviewer of a review, else the item's author, state the
        review's or the item's, and head a PR's head branch, None for an issue.
    """
    return {
        "id": f"{row['url']}@{row['updated']}", "ts": epoch_of(row["updated"]) or int(now), "event": event, "kind": row["kind"], "repo": row["repo"], "number": row["number"],
        "title": row["title"], "url": row["url"], "actor": review["author"] if review else row["author"], "state": review["state"] if review else row.get("state", ""), "head": row.get("head"),
    }


def listed(raw: object) -> list[dict]:
    return [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []


def news(previous: dict, items: dict[str, dict], gone: list[dict], viewer: str, now: float) -> list[dict]:
    """Args:
        previous: the github.json before this full sample.
        items: this sample's items by url.
        gone: the vanished items fetch() found merged or closed.
        viewer: the operator's login, whose own reviews are no news.

    Returns:
        change() of each item the previous sample lacks (new) or holds with
        another updated time (review when someone else submitted a review
        after the previous updated time, else updated), then of each gone
        item (merged or closed).
    """
    before = {row["url"]: row for row in listed(previous.get("prs")) + listed(previous.get("issues")) if isinstance(row.get("url"), str)}
    found = []
    for url, row in sorted(items.items()):
        old = before.get(url)
        if old is not None and old.get("updated") == row["updated"]:
            continue
        since = old.get("updated") if old is not None and isinstance(old.get("updated"), str) else None
        reviews = [review for review in row.get("reviews", []) if review["author"] not in ("", viewer) and review["at"] > since] if since is not None else []
        found.append(change(row, "new" if old is None else "review" if reviews else "updated", reviews[-1] if reviews else None, now))
    return found + [change(row, GONE[row["state"]], None, now) for row in gone]


def logged(kept: object, fresh: list[dict]) -> list[dict]:
    """Returns:
        kept's events with an id, then the fresh ones whose id kept lacks,
        the last EVENTS_LIMIT.
    """
    rows = [row for row in listed(kept) if isinstance(row.get("id"), str)]
    ids = {row["id"] for row in rows}
    return [*rows, *(row for row in fresh if row["id"] not in ids)][-EVENTS_LIMIT:]


def created_epoch(entry: dict) -> int | None:
    created = entry.get("created")
    with contextlib.suppress(ValueError):
        return int(datetime.datetime.fromisoformat(created).timestamp()) if isinstance(created, str) else None
    return None


def history(kept: object, prs: list[dict], issues: list[dict], now: float) -> list[list[int]]:
    """Args:
        kept: the history of the previous github.json, any shape.
        prs: the open PRs this run keeps.
        issues: the open issues this run keeps.

    Returns:
        kept's well-formed points before the hour of now and this run's
        [t, prs, issues, waiting, oldest] as the point of its hour, the last
        HISTORY_LIMIT; waiting counts the items with a wait, oldest is the
        created epoch of the oldest item, 0 for none.
    """
    rows = [point for point in kept if isinstance(point, list) and len(point) == POINT and all(whole(value) is not None for value in point)] if isinstance(kept, list) else []
    hour = int(now) // HOUR
    created = [epoch for epoch in map(created_epoch, prs + issues) if epoch is not None]
    point = [int(now), len(prs), len(issues), sum(1 for entry in prs + issues if entry.get("waits")), min(created) if created else 0]
    return [*(row for row in rows if row[0] // HOUR < hour), point][-HISTORY_LIMIT:]


def sample(out: Path, sources: Path, run: Callable[[dict], tuple[dict | None, str]], now: float) -> dict:
    """Args:
        sources: the host file of github_owners.host_config().
        run: gh_graphql() or a stand-in: (response, "") for a GraphQL answer
            with data, (None, error line) for a failed request.

    Returns:
        The github.json this run wrote into out.
    """
    config = github_sources.scoped(chosen(sources))
    stored = read_json(out / STATE)
    spend = Spend(stored if isinstance(stored, dict) else {})
    raw = read_json(out / OUTPUT)
    previous = raw if isinstance(raw, dict) and raw.get("version") == VERSION else {}
    full, rate, error, skipped = changed(config, previous, run, spend, now)
    keep = {key: previous.get(key) for key in ("t", "viewer", "rate", "prs", "issues", "digest", "repos", "ci", "events", "cut")}
    switches = {source: config[source] for source in github_sources.SOURCES}
    result = {"version": VERSION, **keep, "checked": int(now), "owners": config["owners"], "scope": config[github_sources.SCOPE], "sources": switches, "error": error, "skipped": skipped}
    if not full and rate:
        result["rate"] = spend.shown(rate)
    if full:
        same = previous.get("t") is not None and previous.get("digest") == digest(config)
        vanished = [row["node"] for row in listed(previous.get("prs")) + listed(previous.get("issues")) if isinstance(row.get("node"), str) and row["node"]] if same else []
        sampled, error, skipped = fetch(config, run, spend, now, vanished)
        result = {**result, "error": error, "skipped": skipped}
        if sampled is not None:
            items = sampled["items"]
            fresh = news(previous, items, sampled["gone"], sampled["viewer"], now) if same else []
            result = {
                **result, "t": int(now), "viewer": sampled["viewer"], "rate": spend.shown(sampled["rate"]), "prs": ordered(items, "pr"), "issues": ordered(items, "issue"), "digest": digest(config),
                "repos": sampled["repos"], "ci": sampled["ci"], "events": logged(previous.get("events"), fresh), "cut": sampled["cut"],
            }
            if sampled["cut"]:
                print(f"github: rate budget cut {len(sampled['cut'])} member repositories, the oldest updated: {' '.join(sampled['cut'])}", file=sys.stderr)
    result = {**result, "prs": result.get("prs") or [], "issues": result.get("issues") or [], "repos": stored_repos(result.get("repos")), "ci": github_ci.stored(result.get("ci"), REPO_NAME), "events": logged(result.get("events"), []), "cut": [name for name in result.get("cut") or [] if isinstance(name, str)]}
    result["history"] = history(previous.get("history"), result["prs"], result["issues"], now) if result.get("t") is not None else previous.get("history") or []
    replace(out / STATE, json.dumps(spend.stored(), sort_keys=True))
    replace(out / OUTPUT, json.dumps(result, sort_keys=True, separators=(",", ":")))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Sample the operator's GitHub PRs, issues and waits for the Orchestrator.")
    parser.add_argument("--out", type=Path, required=True, help=f"the directory, not a file, that receives {OUTPUT} and {STATE}; created when missing")
    parser.add_argument("--sources", type=Path, required=True, help=f"the host file {github_sources.HOST_PATH}, which picks owners and sources and which the hub cannot write")
    parser.add_argument("--port", type=int, help=f"the hub's port on 127.0.0.1, whose open Match cards name the pull requests whose diffs go to {github_diffs.OUTPUT}; none without it")
    parser.add_argument("--council", type=Path, help="the council root, whose rows/cloud-*/ are the rounds of cloud agents")
    parser.add_argument("--cloudstat", type=Path, help=f"cloudstat.py of the installed kvb-org-parallel, whose list goes to {cloud_agents.OUTPUT}; none without it and --council")
    args = parser.parse_args()
    if args.out.exists() and not args.out.is_dir():
        parser.error(f"--out must be a directory that receives {OUTPUT}, not the file {args.out}")
    args.out.mkdir(parents=True, exist_ok=True)
    github_belts.sync(github_belts.Sampler(out=args.out, repos=sample(args.out, args.sources, gh_graphql, time.time())["repos"], run=gh_graphql, now=time.time(), read=read_json, write=replace))
    if args.port is not None:
        pr_diffs(args.out, args.port)
        card_checks(args.out, args.port)
    if args.council is not None and args.cloudstat is not None:
        paths = (args.out, args.council, args.cloudstat)
        cloud_agents.sync(paths, time.time(), read_json, cloudparts.packed(read_json, replace))
        cloudparts.sync(paths, time.time(), read_json, replace)
        backlog.sync(backlog.Places(args.out, args.council), backlog.Asks(counting(args.out, gh_graphql), backlog_scanners.gh_page), time.time(), read_json, replace)
    if args.council is not None:
        github_waits.sync(github_waits.Sync(
            out=args.out, council=args.council, run=gh_rest, now=time.time(), read=read_json,
            write=lambda path, data: replace(path, json.dumps(data, sort_keys=True, separators=(",", ":"))),
        ))
    return 0


def counting(out: Path, run: Run) -> Run:
    """Args:
        out: the directory that holds STATE.
        run: gh_graphql() or a stand-in.

    Returns:
        run, with every answer counted into the SHARE of the hourly limit all
        requests of this host spend together, and refused past it.
    """

    def counted(body: dict) -> tuple[dict | None, str]:
        stored = read_json(out / STATE)
        spend = Spend(stored if isinstance(stored, dict) else {})
        response, error, skipped = once(run, body, spend, time.time(), [])
        replace(out / STATE, json.dumps(spend.stored(), sort_keys=True))
        return response, error or skipped

    return counted


def pr_diffs(out: Path, port: int) -> None:
    """Args:
        out: the directory github_diffs.OUTPUT goes to.
        port: the hub's port on 127.0.0.1; while the hub cannot list its
            wanted refs the file stays as it is.
    """
    try:
        raw = github_diffs.wanted(port)
    except (OSError, ValueError, TypeError) as error:
        print(f"github: no pull request diffs: {error}", file=sys.stderr)
        return
    github_diffs.sync(out, raw, gh_rest, time.time(), read_json, stored_whole)


def stored_whole(path: Path, data: dict) -> None:
    replace(path, json.dumps(data, sort_keys=True, separators=(",", ":")))


def card_checks(out: Path, port: int) -> None:
    """Args:
        out: the directory github_checks.OUTPUT goes to, which holds the
            pull request heads pr_diffs() read.
        port: the hub's port on 127.0.0.1; while the hub cannot list its
            branches the file stays as it is.
    """
    try:
        raw = github_checks.wanted(port)
    except (OSError, ValueError, TypeError) as error:
        print(f"github: no check runs of the cards: {error}", file=sys.stderr)
        return
    heads = [*github_checks.pull_heads(github_diffs.stored(out, read_json)["heads"]), *(head for head in map(github_checks.branch, raw) if head is not None)]
    github_checks.sync(out, heads, gh_rest, time.time(), github_checks.Files(read_json, stored_whole))


if __name__ == "__main__":
    raise SystemExit(main())
