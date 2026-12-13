from __future__ import annotations

import copy
import re

ME = "kevinveenbirkenbach"
OWNERS = ["infinito-nexus", "kevinveenbirkenbach"]
RATE = {"limit": 5000, "cost": 1, "remaining": 4990, "used": 10, "resetAt": "2099-01-01T00:00:00Z"}
ALIAS = re.compile(r"^  (\w+): search\(", re.MULTILINE)
PROBE = re.compile(r"^  (p\d+): search\(", re.MULTILINE)
MEMBERS = [("kevinveenbirkenbach/skills", "ADMIN"), ("infinito-nexus/core", "ADMIN"), ("guild/shared", "WRITE")]
THIRD_PR = "https://github.com/acme/widget/pull/5"
MEMBER_PR = "https://github.com/guild/shared/pull/9"
CORE_ISSUE = "https://github.com/infinito-nexus/core/issues/200"
SKILLS_PR = "https://github.com/kevinveenbirkenbach/skills/pull/55"
THIRD_ISSUE = "https://github.com/acme/widget/issues/6"


def repository(name: str, permission: str) -> dict:
    return {"nameWithOwner": name, "isFork": False, "parent": None, "viewerPermission": permission}


def pr(ident: str, repo: str, permission: str, number: int, author: str, updated: str, **extra) -> dict:
    """Args:
        extra: reviews [(login, state, submittedAt)], review_me (a review
            requested from ME), involved (ME commented), state.

    Returns:
        A PullRequest node as the detail pass answers it, with the _ fields
        search() reads.
    """
    return {
        "__typename": "PullRequest", "id": ident, "title": f"PR {number} of {repo}", "number": number, "url": f"https://github.com/{repo}/pull/{number}", "state": extra.get("state", "OPEN"),
        "createdAt": "2026-11-20T08:00:00Z", "updatedAt": updated, "isDraft": False, "reviewDecision": "REVIEW_REQUIRED", "baseRefName": "main", "headRefName": f"feature/{number}", "changedFiles": 1,
        "author": {"login": author}, "repository": repository(repo, permission), "labels": {"nodes": []},
        "reviewRequests": {"nodes": [{"requestedReviewer": {"__typename": "User", "login": ME}}] if extra.get("review_me") else []},
        "latestReviews": {"nodes": [{"author": {"login": who}, "state": state, "submittedAt": at} for who, state, at in extra.get("reviews", [])]},
        "commits": {"nodes": [{"commit": {"oid": "a" * 40, "committedDate": "2026-11-21T08:00:00Z", "statusCheckRollup": {"state": "SUCCESS"}}}]},
        "files": {"nodes": []}, "closingIssuesReferences": {"nodes": []},
        "_review_me": bool(extra.get("review_me")), "_involved": bool(extra.get("involved")), "_assignees": [],
    }


def issue(ident: str, repo: str, permission: str, number: int, author: str, updated: str, assignees: list[str], state: str = "OPEN") -> dict:
    return {
        "__typename": "Issue", "id": ident, "title": f"Issue {number} of {repo}", "number": number, "url": f"https://github.com/{repo}/issues/{number}", "state": state,
        "createdAt": "2026-11-19T08:00:00Z", "updatedAt": updated, "author": {"login": author}, "repository": repository(repo, permission), "labels": {"nodes": []},
        "assignees": {"nodes": [{"login": login} for login in assignees]}, "closedByPullRequestsReferences": {"nodes": []},
        "_review_me": False, "_involved": False, "_assignees": assignees,
    }


def world() -> dict[str, dict]:
    """Returns:
        The nodes by id: a PR of ME in acme/widget, a third owner, with a
        review of bob after its head commit; a PR of carol in guild/shared,
        a member repository without own items; an issue of infinito-nexus
        assigned to ME; a PR of kevinveenbirkenbach/skills with a review
        requested from ME.
    """
    return {
        "third_pr": pr("third_pr", "acme/widget", "READ", 5, ME, "2026-11-24T08:00:00Z", reviews=[("bob", "CHANGES_REQUESTED", "2026-11-24T08:00:00Z")]),
        "member_pr": pr("member_pr", "guild/shared", "WRITE", 9, "carol", "2026-11-23T08:00:00Z"),
        "core_issue": issue("core_issue", "infinito-nexus/core", "ADMIN", 200, "alice", "2026-11-22T08:00:00Z", [ME]),
        "skills_pr": pr("skills_pr", "kevinveenbirkenbach/skills", "ADMIN", 55, "dave", "2026-11-21T09:00:00Z", review_me=True),
    }


def holds(node: dict, term: str) -> bool | None:
    """Returns:
        Whether node holds the search qualifier term; None for a repo: or
        user: term, which search() reads as alternatives, and for terms that
        never narrow (archived:false, sort:).
    """
    kind = node["__typename"]
    involved = node["author"]["login"] == ME or ME in node["_assignees"] or node["_review_me"] or node["_involved"]
    checks = {
        "is:open": node["state"] == "OPEN", "is:pr": kind == "PullRequest", "is:issue": kind == "Issue", "review-requested:@me": node["_review_me"],
        "assignee:@me": ME in node["_assignees"], "mentions:@me": node["_involved"], "author:@me": node["author"]["login"] == ME,
        "involves:@me": involved,
    }
    if term in checks:
        return checks[term]
    if term.startswith("updated:>="):
        return node["updatedAt"] >= term.removeprefix("updated:>=")
    if term.startswith(("repo:", "user:", "archived:", "sort:")):
        return None
    raise AssertionError(f"the fake GitHub does not know {term}")


def search(nodes: dict[str, dict], query: str) -> list[dict]:
    """Returns:
        The nodes the query finds, newest first: each plain qualifier
        holds, and one of its repo: and user: terms names the node's
        repository or owner when it has any.
    """
    terms = query.split()
    places = [term for term in terms if term.startswith(("repo:", "user:"))]
    found = []
    for node in nodes.values():
        repo = node["repository"]["nameWithOwner"]
        placed = not places or any(term == f"repo:{repo}" or term == f"user:{repo.split('/')[0]}" for term in places)
        if placed and all(holds(node, term) is not False for term in terms):
            found.append(node)
    return sorted(found, key=lambda node: node["updatedAt"], reverse=True)


def public(node: dict) -> dict:
    return {key: value for key, value in copy.deepcopy(node).items() if key == "__typename" or not key.startswith("_")}


class FakeGitHub:
    """Args:
        nodes: world() or a changed copy.
        members: the viewer's repositories with the permission on each.
        branches: the default branch fields of members by name
            (defaultBranchRef, refs), answered only to a scope query that
            asks for defaultBranchRef.

    A stand-in for gh_graphql() that answers the scope pass, the search and
    detail passes and the probe from nodes, one page each, and keeps every
    request body in calls.
    """

    def __init__(self, nodes: dict[str, dict], members: list[tuple[str, str]], branches: dict[str, dict] | None = None) -> None:
        self.nodes, self.members, self.branches = nodes, members, branches or {}
        self.calls: list[dict] = []

    def __call__(self, body: dict) -> tuple[dict | None, str]:
        self.calls.append(body)
        query, values = body["query"], body["variables"]
        data: dict = {"rateLimit": RATE, "viewer": {"login": ME}}
        if "issueCount" in query:
            data.update({alias: {"issueCount": len(search(self.nodes, values[f"q_{alias}"]))} for alias in PROBE.findall(query)})
        elif "nodes(ids:" in query:
            data["nodes"] = [public(self.nodes[ident]) if ident in self.nodes else None for ident in values["ids"]]
        elif "members: repositories(" in query or "involved: search(" in query:
            if "members: repositories(" in query:
                data["viewer"]["members"] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                    {"nameWithOwner": name, "viewerPermission": permission, **(self.branches[name] if name in self.branches and "defaultBranchRef" in query else {})}
                    for name, permission in self.members]}
            if "involved: search(" in query:
                found = search(self.nodes, values["q_involved"])
                data["involved"] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"repository": {key: node["repository"][key] for key in ("nameWithOwner", "viewerPermission")}} for node in found]}
        else:
            for alias in ALIAS.findall(query):
                found = search(self.nodes, values[f"q_{alias}"])
                data[alias] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"__typename": node["__typename"], "id": node["id"], "updatedAt": node["updatedAt"]} for node in found]}
        return {"data": data}, ""

    def searched(self) -> dict[str, str]:
        """Returns:
            Each search alias of the search pass with its query.
        """
        return {name[2:]: value for call in self.calls if "pageInfo" in call["query"] and "members:" not in call["query"] and "involved:" not in call["query"] for name, value in call["variables"].items() if name.startswith("q_")}

    def searches_per_request(self) -> list[int]:
        return [len(ALIAS.findall(call["query"])) for call in self.calls if "pageInfo" in call["query"] and "members:" not in call["query"] and "involved:" not in call["query"]]

    def scope_calls(self) -> list[dict]:
        return [call for call in self.calls if "members: repositories(" in call["query"] or "involved: search(" in call["query"]]
