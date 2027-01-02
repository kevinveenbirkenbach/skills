#!/usr/bin/env python3
"""Args:
    sample --out DIR --config FILE --state DIR: the first DIR receives
        openproject.json, the unit passes ${KVB_ORCHESTRATOR_KEPT}/openproject
        in the kept root the hub mounts read-only; FILE is the host file of
        openproject_sources.py; --state is the hub's own folder.
    pick --file FILE --url URL [--projects ID ...] [--boards ID ...]
        [--name NAME]: the operator row the hub's discovery menu shows, the
        only writer of FILE. The first NAME of a further instance moves FILE
        into the list of openproject_instances.py (375).

Returns:
    sample runs on the host every 5 minutes through
    kvb-orchestrator-openproject.timer and reads the OpenProject Community
    API v3 with the token the operator's keyring holds for the url
    (openproject_sources.lookup_argv()); the token stays in this process,
    never in the file, a log line or an error. openproject.json holds
    {version, t, checked, url, items_url, config, error, store, sources,
    discovered, statuses, schema, schema_reads, users, groups, groups_error,
    mirror_error, work_packages, versions}: t the epoch of the last run that reached the instance;
    items_url the instance the kept items come from; config the ticked project and
    board ids; store the operator row that stores the token; sources one
    {id, kind, name, error, t, count} per ticked project or board, a source
    that failed keeps its last items and its error until a later run
    reaches it; a run reads the sources for SOURCES_SECONDS and asks nothing new
    after READING_SECONDS, so it writes before the unit's limit, and begins
    with what was read longest ago; discovered the instance's projects and boards for the
    menu; schema the merged work package fields, custom fields included
    ({key: {name, type, custom, values}}); schema_reads when each of them was
    read and which fields it listed; work_packages and versions the
    items of the ticked sources. Each further instance gets a file of its
    own, and one that fails keeps none of the others waiting. The exit code is 0.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import openproject_hosts
import openproject_instances as instances
import openproject_sources
import packagereads
from halclient import (
    API,
    BEARER,
    JSON_BYTES,
    ApiError,
    Client,
    Send,
    embedded,
    links,
    send_http,
    within,
)
from halrows import (
    board,
    link_id,
    project,
    schema_fields,
    shaped,
    status,
    user,
    version,
    whole,
    work_package,
)
from openproject_groups import Mirrored, groups_of, kept, mirrored, users_of

__all__ = ["API", "embedded", "link_id", "links", "schema_fields", "user"]

VERSION = 1
OUTPUT = "openproject.json"
NAMES = "instances.json"
FILE_BYTES = 1 << 16
KEYRING_SECONDS = 10
DISCOVERY_LIMIT = 50
READING_SECONDS = 200
SOURCES_SECONDS = 140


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
    if any(openproject_hosts.rows_of(path)):
        return openproject_hosts.config_of(path, instances.DEFAULT)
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
    projects = shaped(client.projects(), project)
    listed = projects[:DISCOVERY_LIMIT]
    boards = [found for entry, raws in zip(listed, packagereads.together(client.boards, listed), strict=True) for raw in raws if (found := board(raw, entry)) is not None]
    return projects, boards


class Source(NamedTuple):
    """Args:
        kind: project or board.
        ident: its id at the instance.
        entry: the discovered project() or board() row, None for one the
            discovery did not list.
    """

    kind: str
    ident: int
    entry: dict | None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.ident}"


class Fetched(NamedTuple):
    """Args:
        sources: one source entry per ticked project and board.
        elements: the raw work package elements by id, {"kept": item} for
            an item of the last run whose source failed.
        found_by: which sources found each id.
        versions: the versions of the ticked projects.
    """

    sources: list[dict]
    elements: dict[int, dict]
    found_by: dict[int, set[str]]
    versions: list[dict]

    def fill(self, key: str, raws: list[dict]) -> None:
        for raw in raws:
            if whole(raw.get("id")) is not None:
                self.elements[raw["id"]] = raw
                self.found_by.setdefault(raw["id"], set()).add(key)

    def keep(self, source: Source, previous: dict) -> None:
        """Args:
            source: a ticked source this run could not read.
            previous: the last openproject.json, whose work packages and
                versions of the source stay.
        """
        for item in previous.get("work_packages") or []:
            if isinstance(item, dict) and source.key in (item.get("sources") or []) and whole(item.get("id")) is not None:
                self.found_by.setdefault(item["id"], set()).add(source.key)
                self.elements.setdefault(item["id"], {"kept": item})
        self.versions.extend(kept_versions(source, previous))

    def items(self, base: str, keys: list[str]) -> list[dict]:
        """Args:
            base: the instance base, for the url of an item.
            keys: the schema field keys whose values an item carries.

        Returns:
            One work_package() row per element, or the row the last run
            kept, each with the sources and boards that found it.
        """
        rows = []
        for ident, raw in self.elements.items():
            item = raw["kept"] if "kept" in raw else work_package(raw, base, keys)
            if item is not None:
                sources = sorted(self.found_by[ident])
                rows.append({**item, "sources": sources, "boards": sorted(int(key.split(":")[1]) for key in sources if key.startswith("board:"))})
        return rows


def kept_versions(source: Source, previous: dict) -> list[dict]:
    """Returns:
        The versions of a ticked project in the last openproject.json; []
        for a board.
    """
    return [item for item in previous.get("versions") or [] if source.kind == "project" and isinstance(item, dict) and item.get("project") == source.ident]


def read_source(client: Client, source: Source) -> tuple[list[dict], list[dict]]:
    """Returns:
        (work package elements, versions) of one ticked source; a board
        carries no versions.

    Raises:
        ApiError when a read of the source fails.
    """
    if source.kind == "project":
        raws = client.work_packages(source.ident)
        return raws, shaped(client.versions(source.ident), lambda raw: version(raw, source.ident, client.base))
    return board_items(client, source.entry or board(client.board(source.ident), {"id": 0}) or {"queries": []}), []


def tried(client: Client, source: Source) -> tuple[list[dict], list[dict]] | ApiError:
    try:
        return read_source(client, source)
    except ApiError as error:
        return error


def ticked(config: dict, projects: list[dict], boards: list[dict]) -> list[Source]:
    """Returns:
        The ticked projects, then the ticked boards of the host file, each
        with its row of the discovered projects and boards.
    """
    known = {"project": {entry["id"]: entry for entry in projects}, "board": {entry["id"]: entry for entry in boards}}
    return [Source(kind, ident, known[kind].get(ident)) for kind, ids in (("project", config["projects"]), ("board", config["boards"])) for ident in ids]


def answered(client: Client, sources: list[Source], kept: dict[str, dict]) -> dict[str, object]:
    """Args:
        kept: the source rows of the last openproject.json by their id.

    Returns:
        tried() of every source by its key, asked in the order of
        packagereads.longest_ago(), so a deadline cuts others each run.
    """
    turns = packagereads.longest_ago(sources, lambda source: kept[source.key].get("t") if source.key in kept else None)
    return dict(zip((source.key for source in turns), packagereads.together(lambda source: tried(client, source), turns), strict=True))


def fetched(client: Client, sources: list[Source], previous: dict, now: float) -> Fetched:
    """Args:
        sources: the ticked projects and boards.
        previous: the last openproject.json, whose items a failing source
            keeps.
    """
    found = Fetched([], {}, {}, [])
    kept = {entry.get("id"): entry for entry in previous.get("sources") or [] if isinstance(entry, dict)}
    answers = answered(client, sources, kept)
    for source in sources:
        answer = answers[source.key]
        row = {"id": source.key, "kind": source.kind, "name": source.entry["name"] if source.entry else source.key}
        if isinstance(answer, ApiError):
            before = kept.get(source.key) or {}
            found.sources.append({**row, "error": str(answer), "t": before.get("t"), "count": before.get("count") or 0})
            found.keep(source, previous)
            continue
        raws, versions = answer
        found.versions.extend(versions)
        found.fill(source.key, raws)
        found.sources.append({**row, "error": "", "t": int(now), "count": len(raws)})
    return found


def last_run(out: Path) -> dict:
    raw = read_json(out / OUTPUT)
    return raw if isinstance(raw, dict) and raw.get("version") == VERSION else {}


def items_url(previous: dict) -> object:
    """Returns:
        The instance the items of the last openproject.json come from, also
        when the run that wrote it named no url.
    """
    return previous["items_url"] if "items_url" in previous else previous.get("url")


def carried(config: dict, problem: str, previous: dict, now: float) -> dict:
    """Returns:
        The openproject.json of a run that reaches no instance: the items
        and sources of the last run under the host file's config, checked
        now, with problem as its error.
    """
    keep = {key: previous.get(key) for key in ("t", "discovered", "statuses", "schema", "schema_reads", "users", "work_packages", "versions")}
    return {"version": VERSION, **keep, "checked": int(now), "url": config["url"], "items_url": config["url"] or items_url(previous), "config": {"projects": config["projects"], "boards": config["boards"]}, "error": problem, "store": openproject_sources.store_command(config["url"]), "sources": previous.get("sources") or []}


def token_for(url: str, problem: str, token_of: Callable[[str], tuple[str, str]]) -> tuple[str, str]:
    """Args:
        problem: why host_config() refused the host file, "" for none.

    Returns:
        (token, "") of the keyring, or ("", why) without asking it when the
        host file is refused or names no url.
    """
    if problem or not url:
        return "", problem or "no OpenProject url: run the pick row with --url"
    return token_of(url)


def sample(out: Path, config_path: Path, token_of: Callable[[str], tuple[str, str]], send: Send, now: float) -> dict:
    return sampled(out, (*host_config(config_path), Mirrored(frozenset(), "")), token_of, send, now)


def sampled(out: Path, host: tuple[dict, str, Mirrored], token_of: Callable[[str], tuple[str, str]], send: Send, now: float) -> dict:
    """Args:
        host: (config, error, mirror) of the instance this run reads, mirror
            the groups whose members it keeps, those a circle mirrors.
        token_of: keyring_token() or a stand-in.
        send: send_http() or a stand-in.

    Returns:
        The openproject.json this run wrote into out; what a failed read
        keeps of the last run is never that of another instance.
    """
    config, problem, mirror = host
    url, previous = config["url"], last_run(out)
    if url and items_url(previous) != url:
        previous = {}
    wanted = mirror.wanted(previous)
    result = {**carried(config, problem, previous, now), "groups": kept(previous.get("groups") or [], wanted), "mirror_error": mirror.problem}
    token, failure = token_for(url, problem, token_of)
    if not token:
        return written(out, {**result, "error": failure})
    bounded = within(send, READING_SECONDS)
    client = Client(url, token, bounded)
    try:
        statuses = shaped(client.statuses(), status)
        projects, boards = discover(client)
    except ApiError as error:
        unreachable = [{**entry, "error": str(error)} for entry in result["sources"] if isinstance(entry, dict)]
        return written(out, {**result, "error": str(error), "sources": unreachable})
    found = fetched(Client(url, token, within(bounded, SOURCES_SECONDS)), ticked(config, projects, boards), previous, now)
    schema, schema_reads = packagereads.schemas(client, found.elements, previous, now)
    items = found.items(url, list(schema))
    users = users_of(client, previous)
    packagereads.linked(client, items, found.elements, previous, now)
    return written(out, {
        **result, "t": int(now), "error": "", "statuses": statuses, "discovered": {"projects": projects, "boards": [{key: entry[key] for key in ("id", "name", "project")} for entry in boards]},
        "sources": found.sources, "schema": schema, "schema_reads": schema_reads, "users": users, **groups_of(client, previous, wanted), "work_packages": sorted(items, key=lambda entry: entry["id"]), "versions": found.versions,
    })


def written(out: Path, result: dict) -> dict:
    full = {**result, **{key: result.get(key) or [] for key in ("statuses", "users", "groups", "work_packages", "versions")}, "schema": result.get("schema") or {}, "discovered": result.get("discovered") or {"projects": [], "boards": []}}
    replace(out / OUTPUT, json.dumps(full, sort_keys=True, separators=(",", ":")), 0o644)
    return full


def every(out: Path, given: tuple[Path, Path], token_of: Callable[[str], tuple[str, str]], send: Send, now: float) -> list[str]:
    """Args:
        given: the host file and the state folder of the hub, whose circles
            mirror groups of the default instance only.

    Returns:
        The names of the further instances, each read into a folder of its own
        below out; they are kept in NAMES for the hub.
    """
    config_path, state = given

    def run(folder: Path, name: str) -> dict:
        host = (*host_config(config_path), mirrored(state)) if name == instances.DEFAULT else (*openproject_hosts.config_of(config_path, name), Mirrored(frozenset(), ""))
        return sampled(folder, host, token_of, send, now)

    names = openproject_hosts.every(out / OUTPUT, config_path, run)
    replace(out / NAMES, json.dumps({"version": VERSION, "names": names}), 0o644)
    return names


def pick(path: Path, url: str, projects: list[int], boards: list[int]) -> int:
    return picked(path, {"name": instances.DEFAULT, "url": url, "projects": projects, "boards": boards})


def picked(path: Path, row: dict) -> int:
    """Args:
        row: an instance with its name; the first further one moves path into
            the list as the default instance and leaves it as .imported.
    """
    config = {key: row[key] for key in openproject_sources.HOST_KEYS}
    listed, broken = openproject_hosts.listed(path, row, host_config)
    found = openproject_sources.host_problem(config) or broken
    if found:
        print(f"refused: {found}", file=sys.stderr)
        return 2
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    file, content = (path.with_name(instances.LIST_FILE), listed) if listed else (path, config)
    moving = listed is not None and not file.exists() and path.exists()
    replace(file, json.dumps(content, indent=1, sort_keys=True) + "\n", 0o600)
    if moving:
        path.rename(path.with_name(path.name + instances.IMPORTED))
    print(json.dumps(content, sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read OpenProject work packages for the Orchestrator, or write the ticked sources.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("sample", help=f"write {OUTPUT} into --out")
    run.add_argument("--out", type=Path, required=True, help=f"the directory that receives {OUTPUT}; created when missing")
    run.add_argument("--config", type=Path, required=True, help=f"the host file {openproject_sources.HOST_PATH}, which the hub cannot write")
    run.add_argument("--state", type=Path, required=True, help="the state folder of the hub, read for the groups its circles mirror")
    chosen = commands.add_parser("pick", help="write the host file; the hub shows this row from its discovery menu")
    chosen.add_argument("--file", type=Path, required=True)
    chosen.add_argument("--url", required=True)
    chosen.add_argument("--projects", nargs="*", type=int, default=[])
    chosen.add_argument("--boards", nargs="*", type=int, default=[])
    chosen.add_argument("--name", help="a further instance; without it the one the hub works with")
    args = parser.parse_args()
    if args.command == "pick":
        return picked(args.file.expanduser(), {"name": args.name or instances.DEFAULT, "url": args.url, "projects": args.projects, "boards": args.boards})
    if args.out.exists() and not args.out.is_dir():
        parser.error(f"--out must be a directory that receives {OUTPUT}, not the file {args.out}")
    args.out.mkdir(parents=True, exist_ok=True)
    every(args.out, (args.config.expanduser(), args.state), keyring_token, send_http, time.time())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
