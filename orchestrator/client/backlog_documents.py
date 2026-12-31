"""Reads the requirement documents of the repositories for the backlog (requirement 497)."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

FOLDER = "docs/requirements"
REPOSITORIES = 20
BLOBS = 20
REQUESTS = 25
RATE = "rateLimit { limit cost remaining used resetAt }"
NAME = re.compile(r"([0-9]{1,5})-[A-Za-z0-9._-]{1,100}\.md")
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
BOX = re.compile(r"^[ \t]*[-*+] \[([ xX])\] ", re.MULTILINE)
HEADING = re.compile(r"^# +(?:[0-9]+ +[-\u2013\u2014] +)?(\S.*)$", re.MULTILINE)
TITLE = 200
SHUT = ("NOT_FOUND", "FORBIDDEN")

Run = Callable[[dict], tuple[dict | None, str]]


class Unanswered(Exception):
    """GitHub gave no answer to a question this look cannot do without."""


class Look(NamedTuple):
    """Args:
        repositories: {private, fork, notices, files} of each repository
            GitHub answered for, by owner/name: notices the open ones of
            Dependabot, None where the login may not read them, files the
            blob of each document by its name.
        read: {title, ticked, boxes} of each document read so far, by blob.
        unread: how many documents wait for the next look.
    """

    repositories: dict[str, dict]
    read: dict[str, dict]
    unread: int


def query(fields: list[str], names: list[str]) -> dict:
    """Args:
        fields: what each repository is asked for.
        names: owner/name of each, in the same order.

    Returns:
        The GraphQL body, the alias r<index> per repository.
    """
    asked = [f"r{at}: repository(owner: $o{at}, name: $n{at}) {{ {field} }}" for at, field in enumerate(fields)]
    variables = {key: value for at, name in enumerate(names) for key, value in zip((f"o{at}", f"n{at}"), name.split("/", 1), strict=True)}
    head = ", ".join(f"${key}: String!" for key in variables)
    return {"query": f"query({head}) {{ {' '.join(asked)} {RATE} }}", "variables": variables}


def answered(run: Run, body: dict) -> dict:
    """Raises:
        Unanswered: the request failed, or a part of the answer is missing
            for another reason than that the login may not see it.
    """
    response, error = run(body)
    if response is None:
        raise Unanswered(error)
    broken = [row for row in response.get("errors") or [] if row.get("type") not in SHUT]
    if broken:
        said = broken[0].get("message")
        raise Unanswered(said if said else "GitHub left out a part of its answer")
    return response["data"]


def files_in(tree: object) -> dict[str, str]:
    """Returns:
        The blob of each numbered document of a folder, by name.
    """
    entries = tree.get("entries") if isinstance(tree, dict) else None
    rows = [row for row in entries or [] if isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("oid"), str)]
    return {row["name"]: row["oid"] for row in rows if NAME.fullmatch(row["name"]) and OID.fullmatch(row["oid"])}


def repository_of(node: dict) -> dict:
    notices = node.get("vulnerabilityAlerts")
    return {
        "private": node.get("isPrivate") is not False, "fork": node.get("isFork") is True,
        "notices": notices["totalCount"] if isinstance(notices, dict) and type(notices.get("totalCount")) is int else None, "files": files_in(node.get("object")),
    }


def counted(text: str) -> dict:
    """Returns:
        {title, ticked, boxes} of a document.
    """
    boxes, heading = BOX.findall(text), HEADING.search(text)
    return {"title": heading.group(1).strip()[:TITLE] if heading else "", "ticked": sum(box != " " for box in boxes), "boxes": len(boxes)}


def repositories(run: Run, names: list[str]) -> dict[str, dict]:
    """Raises:
        Unanswered: as answered().
    """
    field = f'isPrivate isFork vulnerabilityAlerts(first: 1, states: OPEN) {{ totalCount }} object(expression: "HEAD:{FOLDER}") {{ ... on Tree {{ entries {{ name oid }} }} }}'
    found = {}
    for start in range(0, len(names), REPOSITORIES):
        part = names[start : start + REPOSITORIES]
        data = answered(run, query([field] * len(part), part))
        found |= {name: repository_of(data[f"r{at}"]) for at, name in enumerate(part) if isinstance(data.get(f"r{at}"), dict)}
    return found


def wanted(found: dict[str, dict], held: dict[str, dict]) -> list[tuple[str, str]]:
    """Args:
        held: Look.read of the last look.

    Returns:
        (repository, blob) of each document nobody read yet; one of a fork
        belongs to the repository it comes from.
    """
    return list(dict.fromkeys((name, oid) for name, row in found.items() if not row["fork"] for oid in row["files"].values() if oid not in held))


def texts(run: Run, name: str, oids: list[str]) -> dict[str, dict]:
    """Raises:
        Unanswered: as answered().
    """
    field = " ".join(f'b{at}: object(oid: "{oid}") {{ ... on Blob {{ text }} }}' for at, oid in enumerate(oids))
    node = answered(run, query([field], [name])).get("r0") or {}
    blobs = {oid: node.get(f"b{at}") or {} for at, oid in enumerate(oids)}
    return {oid: counted(blob["text"]) if isinstance(blob.get("text"), str) else counted("") for oid, blob in blobs.items()}


def look(run: Run, names: list[str], held: dict[str, dict], keep: Callable[[dict[str, dict]], None]) -> Look:
    """Args:
        run: asks GitHub's GraphQL, (response, "") or (None, error).
        names: owner/name of each repository.
        held: Look.read of the last look: a blob is read once, for the same
            blob never holds another text.
        keep: takes what is read so far, so a look that ends in the middle
            costs the next one nothing.

    Returns:
        The state now, after at most REQUESTS requests for texts.

    Raises:
        Unanswered: as answered().
    """
    found, read = repositories(run, names), dict(held)
    groups: dict[str, list[str]] = {}
    for name, oid in wanted(found, held):
        groups.setdefault(name, []).append(oid)
    parts = [(name, oids[start : start + BLOBS]) for name, oids in groups.items() for start in range(0, len(oids), BLOBS)]
    for name, oids in parts[:REQUESTS]:
        read |= texts(run, name, oids)
        keep(read)
    there = {oid for row in found.values() for oid in row["files"].values()}
    return Look(found, {oid: row for oid, row in read.items() if oid in there}, sum(len(oids) for _, oids in parts[REQUESTS:]))
