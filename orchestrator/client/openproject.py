#!/usr/bin/env python3
"""Args:
    sample --out DIR --config FILE: DIR receives openproject.json, the unit
        passes ${KVB_ORCHESTRATOR_KEPT}/openproject in the kept root the hub
        mounts read-only; FILE is the host file of openproject_sources.py.
    pick --file FILE --url URL [--projects ID ...] [--boards ID ...]: the
        operator row the hub's discovery menu shows, the only writer of
        FILE.

Returns:
    sample runs on the host every 5 minutes through
    kvb-orchestrator-openproject.timer and reads the OpenProject Community
    API v3 with the token the operator's keyring holds for the url
    (openproject_sources.lookup_argv()); the token stays in this process,
    never in the file, a log line or an error. openproject.json holds
    {version, t, checked, url, config, error, store, sources, discovered,
    statuses, schema, users, work_packages, versions}: t the epoch of the
    last run that reached the instance; config the ticked project and
    board ids; store the operator row that stores the token; sources one
    {id, kind, name, error, t, count} per ticked project or board, a source
    that failed keeps its last items and its error until a later run
    reaches it; discovered the instance's projects and boards for the
    menu; schema the merged work package fields, custom fields included
    ({key: {name, type, custom, values}}); work_packages and versions the
    items of the ticked sources. The exit code is 0.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

import openproject_sources

VERSION = 1
OUTPUT = "openproject.json"
API = "/api/v3"
JSON_BYTES = 1 << 24
FILE_BYTES = 1 << 16
HTTP_SECONDS = 30
KEYRING_SECONDS = 10
BEARER = "Bearer "
PAGE_SIZE = 100
MAX_PAGES = 20
TEXT = 300
BODY_TEXT = 2000
ERROR_TEXT = 240
DONE_DAYS = 14
SCHEMAS_LIMIT = 40
LINKS_LIMIT = 200
DISCOVERY_LIMIT = 50
LIST_LIMIT = 20
OPEN = [{"status": {"operator": "o", "values": []}}]
DONE = [{"status": {"operator": "c", "values": []}}, {"updatedAt": {"operator": ">t-", "values": [str(DONE_DAYS)]}}]
LINK_ID = re.compile(r"/([0-9]{1,10})$")
GITHUB_URL = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100})/(?:pull|issues)/([0-9]{1,9})")
SKIPPED = ("_type", "_links", "_embedded", "id", "lockVersion")
VERSION_STATES = ("open", "locked", "closed")
Send = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


class ApiError(Exception):
    """Args:
        The message names the method, the API path and the HTTP status or
        the transport's reason, never a header or the token.
    """


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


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
        with contextlib.suppress(OSError):
            return error.code, error.read(ERROR_TEXT * 8)
        return error.code, b""
    except (urllib.error.URLError, OSError, ValueError) as error:
        reason = getattr(error, "reason", None) or error
        raise ApiError(first_line(str(reason)) or type(error).__name__) from None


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
        package's lockVersion); the named reads below shape nothing, the
        normalizers of this module do.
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
            The raw user principals the token may see; users() of this
            module shapes them, requirement 148 reads them from there.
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


def text(value: object, limit: int = TEXT) -> str:
    return value[:limit] if isinstance(value, str) else ""


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def links(raw: dict) -> dict:
    found = raw.get("_links")
    return found if isinstance(found, dict) else {}


def link_id(link: object) -> int | None:
    found = LINK_ID.search(link.get("href") or "") if isinstance(link, dict) and isinstance(link.get("href"), str) else None
    return int(found[1]) if found else None


def named_link(link: object) -> dict | None:
    """Returns:
        {id, name} of a HAL link with a title; None for an empty one.
    """
    if not isinstance(link, dict) or not isinstance(link.get("title"), str):
        return None
    return {"id": link_id(link), "name": text(link["title"])}


def shown_value(value: object) -> list[str]:
    """Returns:
        The display strings of a field value: a scalar as text, a
        formattable by its raw text, a link or a list of links by their
        titles; [] for an empty value.
    """
    if isinstance(value, bool):
        return ["true" if value else "false"]
    if isinstance(value, int | float):
        return [str(value)]
    if isinstance(value, str):
        return [value[:TEXT]] if value else []
    if isinstance(value, dict):
        found = value.get("raw") if "raw" in value else value.get("title")
        return [found[:TEXT]] if isinstance(found, str) and found else []
    if isinstance(value, list):
        return [entry for item in value[:LIST_LIMIT] for entry in shown_value(item)]
    return []


def schema_fields(raw: object) -> dict[str, dict]:
    """Args:
        raw: one work package schema of the API.

    Returns:
        {key: {name, type, custom, values}} of every field the schema
        names, custom fields (customFieldN) included; values the titles of
        its allowed values where the schema lists them.
    """
    if not isinstance(raw, dict):
        return {}
    fields = {}
    for key, entry in raw.items():
        if key.startswith("_") or not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        allowed = [*embedded(entry, "allowedValues"), *(link for link in links(entry).get("allowedValues") or [] if isinstance(link, dict))]
        values = sorted({name for value in allowed for name in shown_value(value.get("name") if "name" in value else value.get("title") or value.get("value"))})
        fields[key] = {"name": text(entry["name"]), "type": text(entry.get("type")), "custom": key.startswith("customField"), "values": values[:LIST_LIMIT * 5]}
    return fields


def merged_schema(schemas: list[dict]) -> dict[str, dict]:
    """Returns:
        The fields of every schema under their key, the allowed values of
        one key united, in key order.
    """
    merged: dict[str, dict] = {}
    for schema in schemas:
        for key, field in schema_fields(schema).items():
            known = merged.get(key)
            merged[key] = {**field, "values": sorted({*known["values"], *field["values"]})} if known else field
    return dict(sorted(merged.items()))


def epoch_day(value: object) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else ""


def status(raw: dict) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    return {"id": raw["id"], "name": text(raw["name"]), "closed": raw.get("isClosed") is True, "default": raw.get("isDefault") is True, "position": whole(raw.get("position")) or 0}


def project(raw: dict) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    return {"id": raw["id"], "identifier": text(raw.get("identifier")), "name": text(raw["name"])}


def board(raw: dict, owner: dict) -> dict | None:
    """Returns:
        {id, name, project, queries}: a board grid of owner's project with
        the query ids of its columns; None for anything else.
    """
    if whole(raw.get("id")) is None:
        return None
    widgets = raw.get("widgets") if isinstance(raw.get("widgets"), list) else embedded(raw, "widgets")
    queries = [query for widget in widgets if (query := query_id(widget)) is not None]
    return {"id": raw["id"], "name": text(raw.get("name")) or f"Board {raw['id']}", "project": owner["id"], "queries": queries}


def query_id(widget: object) -> int | None:
    """Returns:
        The query id a board column widget shows, which the API gives as a
        string; None for a widget without one.
    """
    options = widget.get("options") if isinstance(widget, dict) else None
    found = options.get("queryId") if isinstance(options, dict) else None
    if isinstance(found, str) and found.isdigit() and len(found) <= 10:
        return int(found)
    return whole(found)


def version(raw: dict, project_id: int, base: str) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    state = raw.get("status") if raw.get("status") in VERSION_STATES else "open"
    return {"id": raw["id"], "name": text(raw["name"]), "project": project_id, "start": epoch_day(raw.get("startDate")), "due": epoch_day(raw.get("endDate")), "status": state, "url": f"{base}/versions/{raw['id']}"}


def user(raw: dict) -> dict | None:
    """Returns:
        {id, name, login} of a user principal; never an email.
    """
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str) or raw.get("_type", "User") != "User":
        return None
    return {"id": raw["id"], "name": text(raw["name"]), "login": text(raw.get("login"))}


def github_link(raw: dict) -> dict | None:
    """Returns:
        {repo, number, url} of a pull request OpenProject's GitHub
        integration linked; None for one without a GitHub url.
    """
    url = raw.get("htmlUrl") if isinstance(raw.get("htmlUrl"), str) else text(links(raw).get("htmlUrl", {}).get("href") if isinstance(links(raw).get("htmlUrl"), dict) else "")
    found = GITHUB_URL.match(url or "")
    return {"repo": found[1], "number": int(found[2]), "url": found[0]} if found else None


def work_package(raw: dict, base: str, keys: list[str]) -> dict | None:
    """Args:
        raw: one work package element of the API.
        base: the instance base, for its url.
        keys: the schema field keys whose values the row carries.

    Returns:
        {id, subject, lock_version, project, type, status, assignee,
        priority, version, start, due, created, updated, url, description,
        fields, github}; a milestone's date is its start and due. None for
        an element without id or subject.
    """
    if whole(raw.get("id")) is None or not isinstance(raw.get("subject"), str):
        return None
    own = links(raw)
    date = epoch_day(raw.get("date"))
    description = raw.get("description")
    fields = {key: values for key in keys if (values := shown_value(raw[key] if key in raw else own.get(key)))}
    return {
        "id": raw["id"], "subject": text(raw["subject"]), "lock_version": whole(raw.get("lockVersion")) or 0,
        **{name: named_link(own.get(name)) for name in ("project", "type", "status", "assignee", "priority", "version")},
        "start": epoch_day(raw.get("startDate")) or date, "due": epoch_day(raw.get("dueDate")) or date,
        "created": text(raw.get("createdAt")), "updated": text(raw.get("updatedAt")), "url": f"{base}/work_packages/{raw['id']}",
        "description": text(description.get("raw"), BODY_TEXT) if isinstance(description, dict) else "", "fields": fields, "github": [],
    }


def read_json(path: Path) -> object:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return None
            data = handle.read(JSON_BYTES + 1)
        return None if len(data) > JSON_BYTES else json.loads(data)
    except (OSError, ValueError, RecursionError):
        return None


def replace(path: Path, content: str, mode: int) -> None:
    """Args:
        path: the file, replaced through a fresh temp file beside it, so a
            reader sees the old or the new file whole.
        content: the new content.
        mode: the new file's mode.
    """
    temp = path.with_name(f".{path.name}.{os.urandom(8).hex()}")
    try:
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode), "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


def host_config(path: Path) -> tuple[dict, str]:
    """Returns:
        (config, error): HOST_DEFAULTS and "" while the host file is
        missing, its sources when openproject_sources.host_problem()
        accepts them, else HOST_DEFAULTS and why the file is refused.
    """
    defaults = {key: list(value) if isinstance(value, list) else value for key, value in openproject_sources.HOST_DEFAULTS.items()}
    if not path.exists():
        return defaults, ""
    raw = read_json(path) if path.is_file() and path.stat().st_size <= FILE_BYTES else None
    found = openproject_sources.host_problem(raw)
    return (defaults, f"{path}: {found}") if found else (raw, "")


def keyring_token(url: str) -> tuple[str, str]:
    """Returns:
        (token, "") from the operator's keyring for url; ("", why) when
        secret-tool is missing or holds none. secret-tool's output never
        reaches the error.
    """
    if shutil.which("secret-tool") is None:
        return "", "secret-tool not found: install libsecret's secret-tool"
    try:
        token = looked_up(openproject_sources.lookup_argv(url))
        tokens = None if token else oauth_tokens(url)
    except (OSError, subprocess.SubprocessError) as error:
        return "", f"secret-tool failed: {type(error).__name__}"
    if token:
        return token, ""
    if tokens is not None:
        return f"{BEARER}{tokens['access_token']}", ""
    return "", f"no OpenProject token in the keyring for {url}: run {openproject_sources.store_command(url)} or connect with OAuth in the account popup"


def looked_up(argv: list[str]) -> str:
    """Returns:
        What secret-tool prints for argv, stripped, "" when it finds none;
        its output never reaches an error.
    """
    done = subprocess.run(argv, capture_output=True, text=True, timeout=KEYRING_SECONDS, check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def oauth_tokens(url: str) -> dict | None:
    """Returns:
        The OAuth tokens client/connections.py stored for url (requirement
        191): {access_token, refresh_token, client_id, expires}, None while
        none or a malformed object is stored.
    """
    raw = looked_up(["secret-tool", "lookup", *openproject_sources.oauth_attributes(url)])
    try:
        tokens = json.loads(raw) if raw else None
    except ValueError:
        return None
    shaped = isinstance(tokens, dict) and all(isinstance(tokens.get(key), str) for key in ("access_token", "refresh_token", "client_id")) and isinstance(tokens.get("expires"), int | float)
    return tokens if shaped and tokens["access_token"].isprintable() and " " not in tokens["access_token"] else None


def board_items(client: Client, entry: dict) -> list[dict]:
    """Returns:
        The work package elements of a board's column queries, each once.
    """
    found: dict[int, dict] = {}
    for query in entry["queries"]:
        for element in client.query_results(query):
            if whole(element.get("id")) is not None:
                found.setdefault(element["id"], element)
    return list(found.values())


def discover(client: Client) -> tuple[list[dict], list[dict]]:
    """Returns:
        (projects, boards) of the instance for the discovery menu, the
        boards of the first DISCOVERY_LIMIT projects.
    """
    projects = [found for raw in client.projects() if (found := project(raw)) is not None]
    boards = [found for entry in projects[:DISCOVERY_LIMIT] for raw in client.boards(entry) if (found := board(raw, entry)) is not None]
    return projects, boards


def fetched(client: Client, config: dict, known: dict[str, dict], previous: dict, now: float) -> tuple[list[dict], dict[int, dict], dict[int, set[str]], list[dict]]:
    """Args:
        known: the discovered boards and projects by "board:<id>" and
            "project:<id>".
        previous: the last openproject.json, whose items a failing source
            keeps.

    Returns:
        (sources, elements, found_by, versions): one source entry per
        ticked project and board; the raw work package elements by id;
        which sources found each id; the versions of the ticked projects.
    """
    sources, elements, found_by, versions = [], {}, {}, []
    kept = {entry.get("id"): entry for entry in previous.get("sources") or [] if isinstance(entry, dict)}
    for kind, ids in (("project", config["projects"]), ("board", config["boards"])):
        for ident in ids:
            key = f"{kind}:{ident}"
            entry = known.get(key)
            name = entry["name"] if entry else key
            try:
                if kind == "project":
                    raws = client.work_packages(ident)
                    versions += [found for raw in client.versions(ident) if (found := version(raw, ident, client.base)) is not None]
                else:
                    raws = board_items(client, entry or board(client.board(ident), {"id": 0}) or {"queries": []})
            except ApiError as error:
                before = kept.get(key) or {}
                sources.append({"id": key, "kind": kind, "name": name, "error": str(error), "t": before.get("t"), "count": before.get("count") or 0})
                for item in previous.get("work_packages") or []:
                    if isinstance(item, dict) and key in (item.get("sources") or []) and whole(item.get("id")) is not None:
                        found_by.setdefault(item["id"], set()).add(key)
                        elements.setdefault(item["id"], {"kept": item})
                versions += [item for item in previous.get("versions") or [] if kind == "project" and isinstance(item, dict) and item.get("project") == ident]
                continue
            for raw in raws:
                if whole(raw.get("id")) is not None:
                    elements[raw["id"]] = raw
                    found_by.setdefault(raw["id"], set()).add(key)
            sources.append({"id": key, "kind": kind, "name": name, "error": "", "t": int(now), "count": len(raws)})
    return sources, elements, found_by, versions


def schemas_of(client: Client, elements: dict[int, dict]) -> list[dict]:
    pairs = sorted({(link_id(links(raw).get("project")), link_id(links(raw).get("type"))) for raw in elements.values() if "kept" not in raw})
    found = []
    for project_id, type_id in [pair for pair in pairs if None not in pair][:SCHEMAS_LIMIT]:
        with contextlib.suppress(ApiError):
            found.append(client.schema(project_id, type_id))
    return found


def linked(client: Client, items: list[dict], raws: dict[int, dict]) -> None:
    """Fills each item's github with the pull requests OpenProject's GitHub
    integration links to it, for the items whose element offers the link,
    at most LINKS_LIMIT requests per run.
    """
    asked = 0
    for item in items:
        raw = raws.get(item["id"]) or {}
        if "kept" in raw or "github_pull_requests" not in links(raw) or asked >= LINKS_LIMIT:
            continue
        asked += 1
        with contextlib.suppress(ApiError):
            item["github"] = [found for element in client.github_links(item["id"]) if (found := github_link(element)) is not None][:LIST_LIMIT]


def sample(out: Path, config_path: Path, token_of: Callable[[str], tuple[str, str]], send: Send, now: float) -> dict:
    """Args:
        token_of: keyring_token() or a stand-in.
        send: send_http() or a stand-in.

    Returns:
        The openproject.json this run wrote into out.
    """
    config, problem = host_config(config_path)
    raw = read_json(out / OUTPUT)
    previous = raw if isinstance(raw, dict) and raw.get("version") == VERSION else {}
    keep = {key: previous.get(key) for key in ("t", "discovered", "statuses", "schema", "users", "work_packages", "versions")}
    result = {"version": VERSION, **keep, "checked": int(now), "url": config["url"], "config": {"projects": config["projects"], "boards": config["boards"]}, "error": problem, "store": openproject_sources.store_command(config["url"]), "sources": previous.get("sources") or []}
    token, failure = ("", problem or "no OpenProject url: run the pick row with --url") if problem or not config["url"] else token_of(config["url"])
    if not token:
        return written(out, {**result, "error": failure})
    client = Client(config["url"], token, send)
    try:
        statuses = [found for raw in client.statuses() if (found := status(raw)) is not None]
        projects, boards = discover(client)
    except ApiError as error:
        unreachable = [{**entry, "error": str(error)} for entry in result["sources"] if isinstance(entry, dict)]
        return written(out, {**result, "error": str(error), "sources": unreachable})
    known = {**{f"project:{entry['id']}": entry for entry in projects}, **{f"board:{entry['id']}": entry for entry in boards}}
    sources, elements, found_by, versions = fetched(client, config, known, previous, now)
    schema = merged_schema(schemas_of(client, elements)) or (previous.get("schema") if isinstance(previous.get("schema"), dict) else {})
    keys = list(schema)
    items = []
    for ident, raw in elements.items():
        item = raw["kept"] if "kept" in raw else work_package(raw, config["url"], keys)
        if item is not None:
            boards_of = sorted(int(key.split(":")[1]) for key in found_by.get(ident, ()) if key.startswith("board:"))
            items.append({**item, "sources": sorted(found_by.get(ident, ())), "boards": boards_of})
    linked(client, items, elements)
    try:
        users = [found for raw in client.users() if (found := user(raw)) is not None]
    except ApiError:
        users = previous.get("users") or []
    items.sort(key=lambda entry: entry["id"])
    return written(out, {
        **result, "t": int(now), "error": "", "statuses": statuses, "discovered": {"projects": projects, "boards": [{key: entry[key] for key in ("id", "name", "project")} for entry in boards]},
        "sources": sources, "schema": schema, "users": users, "work_packages": items, "versions": versions,
    })


def written(out: Path, result: dict) -> dict:
    full = {**result, **{key: result.get(key) or [] for key in ("statuses", "users", "work_packages", "versions")}, "schema": result.get("schema") or {}, "discovered": result.get("discovered") or {"projects": [], "boards": []}}
    replace(out / OUTPUT, json.dumps(full, sort_keys=True, separators=(",", ":")), 0o644)
    return full


def pick(path: Path, url: str, projects: list[int], boards: list[int]) -> int:
    config = {"url": url, "projects": projects, "boards": boards}
    found = openproject_sources.host_problem(config)
    if found:
        print(f"refused: {found}", file=sys.stderr)
        return 2
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    replace(path, json.dumps(config, indent=1, sort_keys=True) + "\n", 0o600)
    print(json.dumps(config, sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read OpenProject work packages for the Orchestrator, or write the ticked sources.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("sample", help=f"write {OUTPUT} into --out")
    run.add_argument("--out", type=Path, required=True, help=f"the directory that receives {OUTPUT}; created when missing")
    run.add_argument("--config", type=Path, required=True, help=f"the host file {openproject_sources.HOST_PATH}, which the hub cannot write")
    chosen = commands.add_parser("pick", help="write the host file; the hub shows this row from its discovery menu")
    chosen.add_argument("--file", type=Path, required=True)
    chosen.add_argument("--url", required=True)
    chosen.add_argument("--projects", nargs="*", type=int, default=[])
    chosen.add_argument("--boards", nargs="*", type=int, default=[])
    args = parser.parse_args()
    if args.command == "pick":
        return pick(args.file.expanduser(), args.url, args.projects, args.boards)
    if args.out.exists() and not args.out.is_dir():
        parser.error(f"--out must be a directory that receives {OUTPUT}, not the file {args.out}")
    args.out.mkdir(parents=True, exist_ok=True)
    sample(args.out, args.config.expanduser(), keyring_token, send_http, time.time())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
