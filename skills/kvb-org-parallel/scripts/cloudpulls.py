"""What GitHub tells of the cloud agents, in at most two questions per run (requirements 423 and 438)."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from cloudtalk import WORD_CHARS, plain

LISTED = Path(__file__).resolve().parents[1] / "cloud-repositories.json"
GH_SECONDS = 40
FOUND = 60
COMMENTS = 100
LOGIN = re.compile(r"[A-Za-z0-9_-]{1,60}")
NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
AGENTS = ("cloud", "claude")
BRANCH = re.compile(rf"(?:{'|'.join(AGENTS)})/(.+)")
TELLS = re.compile(r"^(?:progress|subagent|needs-owner|hand-back):", re.IGNORECASE | re.MULTILINE)
AUDIT = re.compile(r"^[#*\s]*audit[*:\s]*(.*)$", re.IGNORECASE)
UNSEEN = {"first": None, "pushed": None, "branch": "", "told": None, "message": "", "pull": None, "over": "", "ended": None, "audit": "", "cloud": False, "head": ""}
RATE = "rateLimit { cost remaining }"
LANE = """{alias}: repository(owner: "{owner}", name: "{name}") {{
  defaultBranchRef {{ compare(headRef: "{branch}") {{
    first: commits(first: 1) {{ nodes {{ committedDate }} }}
    last: commits(last: 20) {{ nodes {{ committedDate message }} }}
  }} }}
  refs(refPrefix: "refs/heads/claude/", query: "{topic}-", first: 5) {{ nodes {{
    name target {{ ... on Commit {{ history(first: 20) {{ nodes {{ committedDate message }} }} }} }}
    associatedPullRequests(first: 1, orderBy: {{field: CREATED_AT, direction: DESC}}) {{ nodes {{ ...Pull }} }}
  }} }}
  pullRequests(headRefName: "{branch}", first: 1, orderBy: {{field: CREATED_AT, direction: DESC}}) {{ nodes {{ ...Pull }} }}
}}"""
SEARCH = """{alias}: search(type: ISSUE, first: {first}, query: "is:pr is:open {terms}") {{ issueCount nodes {{
  ...Pull ... on PullRequest {{ comments(first: 1, orderBy: {{field: UPDATED_AT, direction: DESC}}) {{ totalCount nodes {{ databaseId updatedAt }} }} }}
}} }}"""
PULL = """fragment Pull on PullRequest {
  number state isDraft url title body createdAt closedAt headRefName headRefOid isCrossRepository author { login } repository { nameWithOwner }
  commits(last: 1) { nodes { commit { committedDate message statusCheckRollup { state } } } }
}"""
TALK = """{alias}: repository(owner: "{owner}", name: "{name}") {{ pullRequest(number: {number}) {{
  comments(first: {first}, orderBy: {{field: UPDATED_AT, direction: DESC}}) {{ nodes {{ ...Comment }} }}
}} }}"""
COMMENT = """fragment Comment on IssueComment {
  databaseId createdAt updatedAt body author { login ... on User { databaseId } ... on Bot { databaseId } } editor { login }
}"""

Key = tuple[str, int]


class Listed(NamedTuple):
    """Args:
        cloud: the login of the cloud user.
        operator: the number of the operator's account.
        repositories: the lower-case names of the repositories agents work in.
    """

    cloud: str
    operator: int
    repositories: tuple[str, ...]


class Found(NamedTuple):
    """Args:
        lanes: what GitHub holds of each lane asked for, None without an
            answer.
        pulls: the open pull requests of cloud agents, by key_of().
        silent: whether a search got no answer.
        more: how many pull requests a search found and did not list.
        rate: {cost, remaining} of the question, {} without an answer.
    """

    lanes: list[dict | None]
    pulls: dict[Key, dict]
    silent: bool
    more: int
    rate: dict


def epoch(stamp: str | None) -> float | None:
    return datetime.fromisoformat(stamp).timestamp() if stamp else None


def listed_in(file: Path) -> Listed | None:
    """Returns:
        The list of repositories, None while file is missing or broken.
    """
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        found = Listed(data["cloud_login"], data["operator"]["id"], tuple(entry["name"].lower() for entry in data["repositories"]))
        fits = type(found.operator) is int and LOGIN.fullmatch(found.cloud) and all(map(NAME.fullmatch, found.repositories))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return found if fits else None


def answer(parts: list[str], fragment: str) -> dict:
    """Returns:
        The data GitHub answers one question of parts with, {} without any.
    """
    if not parts:
        return {}
    body = json.dumps({"query": f"query {{ {RATE} {' '.join(parts)} }} {fragment}"})
    try:
        done = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=body, capture_output=True, encoding="utf-8", timeout=GH_SECONDS, check=False)
        return json.loads(done.stdout)["data"] or {}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return {}


def terms(listed: Listed) -> list[str]:
    """Returns:
        The words of each search. GitHub takes several user: words of one
        search as alternatives, and matches head: with how a branch begins.
    """
    owners = " ".join(f"user:{owner}" for owner in sorted({name.split("/")[0] for name in listed.repositories}))
    return [f"author:{listed.cloud}", *(f"head:{word} {owners}" for word in AGENTS if owners)]


def key_of(pull: dict) -> Key:
    return pull["repository"]["nameWithOwner"].lower(), pull["number"]


def author_of(pull: dict) -> str:
    return pull["author"]["login"] if pull["author"] else ""


def of_cloud(pull: dict, listed: Listed | None) -> bool:
    return listed is not None and author_of(pull).lower() == listed.cloud.lower()


def of_agent(pull: dict, listed: Listed | None) -> bool:
    """Returns:
        Whether a cloud agent opened it: the cloud user did, or it comes from
        a branch of the agents in a listed repository. A fork proves nothing:
        anybody names a branch there as they like.
    """
    inside = not pull["isCrossRepository"] and BRANCH.fullmatch(pull["headRefName"]) is not None
    return listed is not None and (of_cloud(pull, listed) or (inside and key_of(pull)[0] in listed.repositories))


def parts_of(lanes: list[dict], searches: list[str]) -> list[str]:
    """Returns:
        The question for searches, aliased s0, s1 and so on, and for lanes,
        aliased l0, l1 and so on.
    """
    parts = [SEARCH.format(alias=f"s{index}", first=FOUND, terms=words) for index, words in enumerate(searches)]
    for index, lane in enumerate(lanes):
        owner, name = lane["repository"].split("/")
        parts.append(LANE.format(alias=f"l{index}", owner=owner, name=name, topic=lane["topic"], branch=lane["branch"]))
    return parts


def pulls_in(hits: list[dict], listed: Listed | None) -> dict[Key, dict]:
    """Returns:
        The pull requests of_agent() among the hits of the searches, sorted
        by key_of(), each once.
    """
    pulls = {key_of(pull): pull for hit in hits for pull in hit["nodes"] if pull and of_agent(pull, listed)}
    return dict(sorted(pulls.items()))


def found(lanes: list[dict], listed: Listed | None) -> Found:
    """Args:
        lanes: the lanes of the rounds, each with its topic, branch and
            repository.
        listed: None asks for the lanes alone.
    """
    searches = terms(listed) if listed else []
    data = answer(parts_of(lanes, searches), PULL)
    answers = [data.get(f"s{index}") for index in range(len(searches))]
    hits = [hit for hit in answers if hit]
    more = sum(hit["issueCount"] - len(hit["nodes"]) for hit in hits)
    return Found([data.get(f"l{index}") for index in range(len(lanes))], pulls_in(hits, listed), None in answers, more, data.get("rateLimit") or {})


def stamp_of(pull: dict) -> list:
    """Returns:
        What differs once a comment came, went or was edited: how many there
        are, and number and time of the one changed last.
    """
    held = pull["comments"]
    return [held["totalCount"], *(part for node in held["nodes"] for part in (node["databaseId"], node["updatedAt"]))]


def comments_of(keys: list[Key]) -> tuple[dict[Key, list[dict]], dict]:
    """Returns:
        (the COMMENTS comments of each pull request that changed last, for
        those GitHub answers for; {cost, remaining} of the question).
    """
    parts = [TALK.format(alias=f"t{index}", owner=name.split("/")[0], name=name.split("/")[1], number=number, first=COMMENTS) for index, (name, number) in enumerate(keys)]
    data = answer(parts, COMMENT)
    pulls = {key: (data.get(f"t{index}") or {}).get("pullRequest") for index, key in enumerate(keys)}
    return {key: [node for node in pull["comments"]["nodes"] if node] for key, pull in pulls.items() if pull}, data.get("rateLimit") or {}


def audit_line(body: str) -> str:
    """Returns:
        The first words of the body's Audit section, "" without one.
    """
    lines = body.splitlines()
    for number, line in enumerate(lines):
        match = AUDIT.match(line)
        if match:
            return next((text.strip() for text in (match.group(1), *lines[number + 1:]) if text.strip()), "")
    return ""


def pull_of(pull: dict, listed: Listed | None) -> dict:
    """Returns:
        {pull, over, ended, audit, cloud, head} of GitHub's newest pull
        request of an agent; over is merged or closed once it is, else "",
        cloud whether the cloud user opened it, and head its last commit.
    """
    rollup = next((node["commit"]["statusCheckRollup"] for node in pull["commits"]["nodes"]), None)
    audit = plain(audit_line(pull["body"]), WORD_CHARS)
    return {
        "pull": {"number": pull["number"], "url": pull["url"], "draft": pull["isDraft"], "checks": rollup["state"].lower() if rollup else "none"},
        "over": "" if pull["state"] == "OPEN" else pull["state"].lower(), "ended": epoch(pull["closedAt"]),
        "audit": audit if audit else "missing", "cloud": of_cloud(pull, listed), "head": pull["headRefOid"],
    }


def ahead_of(repository: dict) -> list[dict]:
    """Returns:
        The last commits of the branch of a lane the default branch lacks,
        newest first, none without such a branch.
    """
    base = repository["defaultBranchRef"]
    return base["compare"]["last"]["nodes"][::-1] if base and base["compare"] else []


def branches_of(lane: dict, repository: dict, named: list[dict]) -> dict[str, list[dict]]:
    """Args:
        named: the branches claude/<topic>-<suffix> of the lane.

    Returns:
        The commits a lane's agent made after its start, newest first, by
        branch, without the branches that hold none: of its own branch
        ahead_of(), of its session's own names the last ones, only the newest
        while no log tells the start.
    """
    start = lane["start"]
    held = {lane["branch"]: ahead_of(repository)} | {f"claude/{branch['name']}": branch["target"]["history"]["nodes"][:None if start else 1] for branch in named}
    own = {name: [commit for commit in commits if start is None or epoch(commit["committedDate"]) > start] for name, commits in held.items()}
    return {name: commits for name, commits in own.items() if commits}


def pushed_of(repository: dict, branches: dict[str, list[dict]]) -> dict:
    """Args:
        branches: branches_of(), at least one.

    Returns:
        {pushed, branch} of the branch with the newest own commit, first when
        it is the branch of the lane, and told and message once a commit of it tells
        something.
    """
    name = max(branches, key=lambda branch: epoch(branches[branch][0]["committedDate"]))
    report = next((commit for commit in branches[name] if TELLS.search(commit["message"])), None)
    seen = {"pushed": epoch(branches[name][0]["committedDate"]), "branch": plain(name, WORD_CHARS)}
    if not name.startswith("claude/"):
        seen["first"] = epoch(repository["defaultBranchRef"]["compare"]["first"]["nodes"][0]["committedDate"])
    if report:
        seen.update(told=epoch(report["committedDate"]), message=report["message"])
    return seen


def linked(repository: dict, named: list[dict], listed: Listed | None) -> list[dict]:
    """Args:
        named: as branches_of() takes them.

    Returns:
        The pull requests GitHub holds for the branches of a lane: those
        of_agent(), and one from the branch of the lane in the repository
        itself, whose name alone no longer tells an agent.
    """
    own = [pull for pull in repository["pullRequests"]["nodes"] if of_agent(pull, listed) or (listed is not None and not pull["isCrossRepository"] and key_of(pull)[0] in listed.repositories)]
    return [*own, *(pull for branch in named for pull in branch["associatedPullRequests"]["nodes"] if of_agent(pull, listed))]


def seen_of(lane: dict, repository: dict, pulls: list[dict], listed: Listed | None) -> dict:
    """Args:
        repository: GitHub's answer to the lane's LANE.
        pulls: the open pull requests of the lane the searches found.

    Returns:
        The keys of UNSEEN: pushed_of() its branches, and the newest pull
        request of_agent(), unless the lane went on after that one ended.
    """
    named = [branch for branch in repository["refs"]["nodes"] if re.fullmatch(rf"{re.escape(lane['topic'])}-[A-Za-z0-9]+", branch["name"])]
    branches = branches_of(lane, repository, named)
    seen = {**UNSEEN, **(pushed_of(repository, branches) if branches else {})}
    known = [*pulls, *linked(repository, named, listed)]
    if not known:
        return seen
    newest = pull_of(max(known, key=lambda pull: pull["number"]), listed)
    went_on = seen["pushed"] if branches else lane["start"]
    return seen if newest["ended"] and went_on and newest["ended"] < went_on else {**seen, **newest}


def seen_alone(pull: dict, listed: Listed) -> dict:
    """Returns:
        The keys of UNSEEN of an agent no round of this laptop knows, as its
        open pull request tells them.
    """
    last = next((node["commit"] for node in pull["commits"]["nodes"]), {"committedDate": None, "message": ""})
    pushed, tells = epoch(last["committedDate"]), bool(TELLS.search(last["message"]))
    told = {"told": pushed, "message": last["message"]} if tells else {}
    return {**UNSEEN, "first": epoch(pull["createdAt"]), "pushed": pushed, "branch": plain(pull["headRefName"], WORD_CHARS), **told, **pull_of(pull, listed)}
