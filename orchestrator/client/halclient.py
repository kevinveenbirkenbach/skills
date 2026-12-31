"""Args:
    The OpenProject Community API v3 over HTTP, for the host clients that
    read or write an instance: send_http() makes one request and follows no
    redirect, Client adds the base, the credential and the HAL headers.

Returns:
    Client, send_http(), ApiError and the readers of a HAL document:
    embedded(), embedded_one() and links(). The token stays in the request
    headers, never in an error or a repr.
"""

from __future__ import annotations

import base64
import contextlib
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from hub_api import NoRedirect

API = "/api/v3"
JSON_BYTES = 1 << 24
HTTP_SECONDS = 30
BEARER = "Bearer "
PAGE_SIZE = 100
MAX_PAGES = 20
ERROR_TEXT = 240
DONE_DAYS = 14
OPEN = [{"status": {"operator": "o", "values": []}}]
DONE = [{"status": {"operator": "c", "values": []}}, {"updatedAt": {"operator": ">t-", "values": [str(DONE_DAYS)]}}]
Send = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]
OPENER = urllib.request.build_opener(NoRedirect)


class ApiError(Exception):
    """Args:
        The message names the method, the API path and the HTTP status or
        the transport's reason, never a header or the token.
    """


def send_http(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
    """Returns:
        (status, body) of one request; a redirect is refused, so the token
        never follows one to another host. Raises ApiError when the
        instance is unreachable.
    """
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with OPENER.open(request, timeout=HTTP_SECONDS) as response:
            return response.status, response.read(JSON_BYTES + 1)
    except urllib.error.HTTPError as error:
        with contextlib.suppress(OSError, http.client.HTTPException):
            return error.code, error.read(ERROR_TEXT * 8)
        return error.code, b""
    except ValueError as error:
        raise ApiError(f"{type(error).__name__}: the address or a header cannot be sent; check the stored token") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", None) or error
        raise ApiError(first_line(str(reason)) or type(error).__name__) from None


def within(send: Send, seconds: float) -> Send:
    """Returns:
        send for the next seconds; a request that would begin later raises
        ApiError, so a reading of many requests ends in time.
    """
    end = time.monotonic() + seconds

    def timed(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        if time.monotonic() >= end:
            raise ApiError(f"the reading took longer than {seconds:g} seconds")
        return send(method, url, headers, body)

    return timed


def first_line(text: str) -> str:
    return next((line.strip()[:ERROR_TEXT] for line in text.splitlines() if line.strip()), "")


class Client:
    """Args:
        base: the instance's https base of openproject_sources.URL.
        token: the API token, sent as basic auth of the user apikey, or an
            OAuth access token prefixed with BEARER, sent as it is.
        send: send_http() or a stand-in with its signature.

    Returns:
        request() is the one call every read and later write goes through
        (requirements 151 to 153 add PATCH and POST bodies with a work
        package's lockVersion); the named reads below shape nothing,
        halrows.py does.
    """

    def __init__(self, base: str, token: str, send: Send) -> None:
        self.base = base
        self.send = send
        self.auth = token if token.startswith(BEARER) else "Basic " + base64.b64encode(f"apikey:{token}".encode()).decode("ascii")

    def __repr__(self) -> str:
        return f"Client({self.base})"

    def request(self, method: str, path: str, query: dict | None = None, body: dict | None = None) -> dict:
        address = f"{self.base}{API}{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = {"Authorization": self.auth, "Accept": "application/hal+json", **({"Content-Type": "application/json"} if body is not None else {})}
        status, data = self.send(method, address, headers, json.dumps(body).encode("utf-8") if body is not None else None)
        if not 200 <= status < 300:
            raise ApiError(f"{method} {path}: HTTP {status}{message_of(data)}")
        if method == "DELETE" and not data:
            return {}
        try:
            found = json.loads(data) if len(data) <= JSON_BYTES else None
        except (ValueError, RecursionError):
            found = None
        if not isinstance(found, dict):
            raise ApiError(f"{method} {path}: no JSON object")
        return found

    def get(self, path: str, query: dict | None = None) -> dict:
        return self.request("GET", path, query)

    def collection(self, path: str, query: dict | None = None) -> list[dict]:
        """Returns:
            The elements of every page of a HAL collection, at most
            MAX_PAGES pages of PAGE_SIZE.
        """
        found: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            data = self.get(path, {**(query or {}), "pageSize": PAGE_SIZE, "offset": page})
            elements = embedded(data, "elements")
            found += elements
            total = data.get("total")
            if not elements or not isinstance(total, int) or len(found) >= total:
                break
        return found

    def projects(self) -> list[dict]:
        return self.collection("/projects")

    def boards(self, project: dict) -> list[dict]:
        scope = f"/projects/{project['identifier'] or project['id']}/boards"
        return self.collection("/grids", {"filters": json.dumps([{"scope": {"operator": "=", "values": [scope]}}])})

    def board(self, board_id: int) -> dict:
        return self.get(f"/grids/{board_id}")

    def query_results(self, query_id: int) -> list[dict]:
        return embedded(embedded_one(self.get(f"/queries/{query_id}"), "results"), "elements")

    def statuses(self) -> list[dict]:
        return self.collection("/statuses")

    def work_packages(self, project_id: int) -> list[dict]:
        path = f"/projects/{project_id}/work_packages"
        return [*self.collection(path, {"filters": json.dumps(OPEN)}), *self.collection(path, {"filters": json.dumps(DONE)})]

    def versions(self, project_id: int) -> list[dict]:
        return self.collection(f"/projects/{project_id}/versions")

    def schema(self, project_id: int, type_id: int) -> dict:
        return self.get(f"/work_packages/schemas/{project_id}-{type_id}")

    def users(self) -> list[dict]:
        """Returns:
            The raw user principals the token may see; halrows.user()
            shapes them, requirement 148 reads them from there.
        """
        return self.collection("/principals", {"filters": json.dumps([{"type": {"operator": "=", "values": ["User"]}}])})

    def github_links(self, wp_id: int) -> list[dict]:
        return self.collection(f"/work_packages/{wp_id}/github_pull_requests")


def message_of(data: bytes) -> str:
    try:
        found = json.loads(data) if data else None
    except (ValueError, RecursionError):
        return ""
    text = found.get("message") if isinstance(found, dict) else None
    return f": {first_line(text)}" if isinstance(text, str) and first_line(text) else ""


def embedded(data: object, key: str) -> list[dict]:
    inner = data.get("_embedded") if isinstance(data, dict) else None
    found = inner.get(key) if isinstance(inner, dict) else None
    return [entry for entry in found if isinstance(entry, dict)] if isinstance(found, list) else []


def embedded_one(data: object, key: str) -> dict:
    inner = data.get("_embedded") if isinstance(data, dict) else None
    found = inner.get(key) if isinstance(inner, dict) else None
    return found if isinstance(found, dict) else {}


def links(raw: dict) -> dict:
    found = raw.get("_links")
    return found if isinstance(found, dict) else {}
