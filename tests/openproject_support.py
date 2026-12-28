"""Args:
    A stubbed OpenProject Community API v3 for the host client of
    requirement 145: Stub answers the requests client/openproject.py sends,
    from in-memory HAL documents, and records each one. TOKEN is the stub
    keyring's token; no test may find it in a written or served file.

Returns:
    client, the loaded host client module; Stub; keyring(); write_config();
    BASE and TOKEN.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
import urllib.parse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT = REPO_ROOT / "orchestrator" / "client"
sys.path.insert(0, str(CLIENT))
SPEC = importlib.util.spec_from_file_location("kvb_openproject_client", CLIENT / "openproject.py")
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)
halclient = importlib.import_module("halclient")

BASE = "https://op.example.org"
TOKEN = "op-token-4f1c9e2a7b"
API = "/api/v3"


def hal(elements: list[dict]) -> dict:
    return {"_type": "Collection", "total": len(elements), "count": len(elements), "_embedded": {"elements": elements}}


def link(kind: str, ident: int, title: str) -> dict:
    return {"href": f"{API}/{kind}/{ident}", "title": title}


def wp(ident: int, subject: str, status: tuple[int, str], **extra) -> dict:
    """Returns:
        A work package element of project 1, type 1 (Task); extra adds or
        replaces top level fields, extra _links merge into its links.
    """
    links = {"project": link("projects", 1, "Hub"), "type": link("types", 1, "Task"), "status": link("statuses", status[0], status[1]), "assignee": link("users", 7, "Ada Lovelace"),
             "priority": link("priorities", 8, "Normal"), "customField3": {"href": f"{API}/custom_options/2", "title": "High"}, **extra.pop("_links", {})}
    return {"_type": "WorkPackage", "id": ident, "subject": subject, "lockVersion": 3, "description": {"raw": extra.pop("description", "")}, "startDate": "2026-11-20", "dueDate": "2026-12-05",
            "createdAt": "2026-11-01T10:00:00Z", "updatedAt": "2026-11-29T10:00:00Z", "customField5": "Q4", **extra, "_links": links}


SCHEMA = {
    "_type": "Schema", "_links": {"self": {"href": f"{API}/work_packages/schemas/1-1"}},
    "subject": {"type": "String", "name": "Subject"},
    "status": {"type": "Status", "name": "Status", "_links": {"allowedValues": [link("statuses", 1, "New"), link("statuses", 7, "In progress"), link("statuses", 12, "Closed")]}},
    "assignee": {"type": "User", "name": "Assignee"},
    "priority": {"type": "Priority", "name": "Priority"},
    "customField3": {"type": "CustomOption", "name": "Risk level", "_embedded": {"allowedValues": [{"value": "Low", "name": "Low"}, {"value": "High", "name": "High"}]}},
    "customField5": {"type": "String", "name": "Quarter"},
}
STATUSES = [
    {"_type": "Status", "id": 1, "name": "New", "isClosed": False, "isDefault": True, "position": 1},
    {"_type": "Status", "id": 7, "name": "In progress", "isClosed": False, "isDefault": False, "position": 3},
    {"_type": "Status", "id": 9, "name": "On hold", "isClosed": False, "isDefault": False, "position": 4},
    {"_type": "Status", "id": 12, "name": "Closed", "isClosed": True, "isDefault": False, "position": 9},
]
PROJECTS = [{"_type": "Project", "id": 1, "identifier": "hub", "name": "Hub"}, {"_type": "Project", "id": 2, "identifier": "ops", "name": "Ops"}]
BOARD = {"_type": "Grid", "id": 4, "name": "Sprint board", "widgets": [{"identifier": "work_package_query", "options": {"queryId": "31"}}]}
OPEN_WPS = [
    wp(123, "Hub login loop", (7, "In progress"), description="Tracks kevinveenbirkenbach/skills#55 for the fix.", _links={"github_pull_requests": {"href": f"{API}/work_packages/123/github_pull_requests"}}),
    wp(124, "Docs for the board", (1, "New")),
]
DONE_WPS = [wp(125, "Old migration", (12, "Closed"))]
OPS_WPS = [wp(201, "Rotate keys", (9, "On hold"), _links={"project": link("projects", 2, "Ops")})]
QUERY = {"_type": "Query", "id": 31, "_embedded": {"results": hal([OPEN_WPS[1], wp(300, "Board only item", (1, "New"))])}}
VERSIONS = [{"_type": "Version", "id": 5, "name": "Sprint 48", "startDate": "2026-11-23", "endDate": "2026-12-06", "status": "open"}]
PRINCIPALS = [{"_type": "User", "id": 7, "name": "Ada Lovelace", "login": "ada", "email": "ada@example.org"}, {"_type": "Group", "id": 9, "name": "Team"}]
PULLS = [{"_type": "GithubPullRequest", "number": 101, "htmlUrl": "https://github.com/infinito-nexus/core/pull/101", "repository": "infinito-nexus/core", "state": "open"}]


class Stub:
    """Args:
        down: every request fails as an unreachable instance does.
        failing: API paths that answer HTTP 500.

    Returns:
        Called as client.send_http is: (status, body) per request, recorded
        in calls as (method, path, query, headers).
    """

    def __init__(self, down: bool = False, failing: tuple[str, ...] = ()) -> None:
        self.down, self.failing = down, failing
        self.calls: list[tuple[str, str, dict, dict]] = []
        self.routes = {
            "/statuses": hal(STATUSES), "/projects": hal(PROJECTS), "/projects/1/versions": hal(VERSIONS), "/projects/2/versions": hal([]),
            "/work_packages/schemas/1-1": SCHEMA, "/work_packages/schemas/2-1": {**SCHEMA, "customField3": {"type": "CustomOption", "name": "Risk level", "_embedded": {"allowedValues": [{"name": "Critical"}]}}},
            "/queries/31": QUERY, "/grids/4": BOARD, "/principals": hal(PRINCIPALS), "/work_packages/123/github_pull_requests": hal(PULLS),
        }

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        path = parts.path.removeprefix(API)
        query = dict(urllib.parse.parse_qsl(parts.query))
        self.calls.append((method, path, query, headers))
        if self.down:
            raise client.ApiError("[Errno 111] Connection refused")
        if path in self.failing:
            return 500, json.dumps({"_type": "Error", "message": "Internal error"}).encode()
        if path == "/grids":
            scope = json.loads(query["filters"])[0]["scope"]["values"][0]
            return 200, json.dumps(hal([BOARD] if scope == "/projects/hub/boards" else [])).encode()
        if path.endswith("/work_packages"):
            closed = '"c"' in query.get("filters", "")
            found = (DONE_WPS if closed else OPEN_WPS) if path == "/projects/1/work_packages" else ([] if closed else OPS_WPS)
            return 200, json.dumps(hal(found)).encode()
        if path not in self.routes:
            return 404, json.dumps({"_type": "Error", "message": f"{path} not found"}).encode()
        return 200, json.dumps(self.routes[path]).encode()

    def tokens(self) -> set[str]:
        return {base64.b64decode(headers["Authorization"].removeprefix("Basic ")).decode() for _, _, _, headers in self.calls}


def keyring(url: str) -> tuple[str, str]:
    return (TOKEN, "") if url == BASE else ("", "no token")


def write_config(path: Path, projects: list[int], boards: list[int], url: str = BASE) -> Path:
    path.write_text(json.dumps({"url": url, "projects": projects, "boards": boards}), encoding="utf-8")
    return path
