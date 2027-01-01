"""Args:
    What sync() looks at, twice an hour and without a model: the issues of
    github.json, the requirement documents on GitHub, the briefs below the
    council root and the packages of the store.

Returns:
    OUTPUT beside github.json, which the hub mounts read-only (requirement
    497): {version, t, checked, error, unread, homeless, scanners, failed,
    points}. t is the epoch of the last look that knew everything, checked of
    the last one, error why that one did not; it leaves the points as they
    were. unread counts the documents that follow with the next look, homeless
    the packages that wait for a reader and name no repository, scanners the open
    notices of Dependabot and the code scanners, failed the red default
    branches and pull requests. points stand in the order of the queue, by
    GROUPS; a brief or a package that names one takes it out.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import backlog_documents
import backlog_names
import backlog_scanners

OUTPUT = "backlog.json"
HELD = "backlog-held.json"
SAMPLE, LANES, STORE = "github.json", "cloud-agents.json", "cloud-store.json"
VERSION = 1
EVERY = 1800
MARGIN = 60
OLD = 3600
NEARLY = 80
NOTHING = {"t": None, "checked": 0, "unread": 0, "homeless": 0, "scanners": None, "failed": None, "points": []}
BROKEN = (OSError, ValueError, LookupError, TypeError, AttributeError)
GROUPS = ("reader", "issue", "nearly", "begun", "fresh")
SMALL = ("🟢 patch", "good first issue")
RED = ("FAILURE", "ERROR")
AREA = re.compile(r"area[:/] ?([\w.-]{1,40})", re.IGNORECASE)
SCOPE = re.compile(r"[a-z]{2,12}\(([\w.-]{1,40})\)!?: ")

Read = Callable[[Path], object]
Write = Callable[[Path, str], None]


class Places(NamedTuple):
    """Args:
        out: the host-only directory of every file of the timer.
        council: the council root.
    """

    out: Path
    council: Path


class Asks(NamedTuple):
    """Args:
        graph: asks GitHub's GraphQL, (response, "") or (None, error), and
            counts what it costs.
        page: backlog_scanners.gh_page() or a stand-in.
    """

    graph: backlog_documents.Run
    page: backlog_scanners.Ask


def group_of(ticked: int, boxes: int) -> str:
    """Returns:
        The group of a document, "" for one whose boxes are all ticked.
    """
    if boxes and ticked == boxes:
        return ""
    if ticked == 0:
        return "fresh"
    return "nearly" if ticked * 100 >= NEARLY * boxes else "begun"


def area_of(repository: str, title: str, labels: list[str]) -> str:
    """Returns:
        The area a label or the scope of a title names, else the short name
        of the repository.
    """
    named = [found.group(1) for label in labels if (found := AREA.fullmatch(label))]
    scope = SCOPE.match(title)
    return named[0] if named else scope.group(1) if scope else repository.rpartition("/")[2]


def point(kind: str, group: str, repository: str, name: str, **fields: object) -> dict:
    """Args:
        name: what the point is called within its repository and kind.
        fields: title, url and what else tells it from the default.
    """
    return {"id": f"{kind}:{repository}:{name}", "kind": kind, "group": group, "repo": repository, "number": None, "area": area_of(repository, "", []), "ticked": 0, "boxes": 0, "small": False, "since": None, **fields}


def issue_points(issues: list[dict]) -> list[dict]:
    """Args:
        issues: the open issues of the sample; one with an open pull request
            is work already.

    Returns:
        A point per issue, the oldest first.
    """
    free = sorted((row for row in issues if not row["prs"]), key=lambda row: row["created"])
    return [
        point("issue", "issue", row["repo"], str(row["number"]), number=row["number"], title=row["title"], url=row["url"], area=area_of(row["repo"], row["title"], row["labels"]),
              small=any(label in SMALL for label in row["labels"]), since=datetime.fromisoformat(row["created"]).timestamp())
        for row in free
    ]


def document_points(look: backlog_documents.Look) -> list[dict]:
    """Returns:
        A point per document that is read and not all ticked: those with the
        largest share first, then by number.
    """
    found = []
    for name, row in look.repositories.items():
        for file, oid in ({} if row["fork"] else row["files"]).items():
            read = look.read.get(oid)
            group = group_of(read["ticked"], read["boxes"]) if read else ""
            if group:
                number = int(backlog_documents.NAME.fullmatch(file).group(1))
                url = f"https://github.com/{name}/blob/HEAD/{backlog_documents.FOLDER}/{file}"
                found.append(point("document", group, name, file.removesuffix(".md"), number=number, title=read["title"] or file, url=url, ticked=read["ticked"], boxes=read["boxes"]))
    return sorted(found, key=lambda one: (-one["ticked"] / max(1, one["boxes"]), one["repo"], one["number"]))


def points_of(work: backlog_names.Work, waiting: list[dict], issues: list[dict], look: backlog_documents.Look) -> list[dict]:
    """Args:
        waiting: the packages of backlog_names.unread() that name a
            repository.

    Returns:
        Every point no brief and no package names, in the order of the
        queue; one whose repository GitHub did not show counts as private.
    """
    taken = backlog_names.taken(work)
    packages = [point("package", "reader", row["repository"], row["topic"], title=row["title"], url=row["url"], since=row["at"]) for row in waiting]
    free = [one for one in [*packages, *issue_points(issues), *document_points(look)] if (one["kind"], one["repo"].lower(), one["number"]) not in taken]
    shown = {name for name, row in look.repositories.items() if not row["private"]}
    return sorted(({**one, "private": one["repo"] not in shown} for one in free), key=lambda one: GROUPS.index(one["group"]))


def work_in(places: Places, read: Read) -> backlog_names.Work:
    listed, store = read(places.out / LANES), read(places.out / STORE)
    known = listed if isinstance(listed, dict) else {"lanes": []}
    agents = backlog_names.Agents({lane["topic"]: lane for lane in known["lanes"]}, known.get("over") or {})
    return backlog_names.Work(agents.lanes, (store.get("packages") or {}) if isinstance(store, dict) else {}, backlog_names.briefs_in(places.council, agents, read))


def failed_in(sample: dict) -> int:
    return sum(row["state"] == "red" for row in sample["ci"].values()) + sum(row["checks"] in RED for row in sample["prs"])


def sampled(sample: object, now: float) -> dict:
    """Args:
        sample: what github.json holds.

    Raises:
        backlog_documents.Unanswered: it is missing or older than OLD.
    """
    if not isinstance(sample, dict):
        raise backlog_documents.Unanswered("nobody asked GitHub for issues yet")
    if not sample.get("t") or now - sample["t"] > OLD:
        reason = sample.get("error")
        raise backlog_documents.Unanswered(f"the list of issues is too old: {reason if reason else 'GitHub did not answer'}")
    return sample


def notices_in(look: backlog_documents.Look, scans: dict[str, dict]) -> int | None:
    """Returns:
        The open notices of every scanner that gave a number, None without
        any.
    """
    known = [count for count in (*(row["notices"] for row in look.repositories.values()), *(row["count"] for row in scans.values())) if count is not None]
    return sum(known) if known else None


def looked(places: Places, asks: Asks, now: float, read: Read, write: Write) -> dict:
    """Returns:
        What OUTPUT says after a look that knew everything.

    Raises:
        backlog_documents.Unanswered: GitHub did not answer, or the sample
            of the issues is older than OLD.
    """
    sample = sampled(read(places.out / SAMPLE), now)
    raw = read(places.out / HELD)
    held = raw if isinstance(raw, dict) and raw.get("version") == VERSION else {"version": VERSION, "documents": {}, "scans": {}}

    def keep(documents: dict[str, dict]) -> None:
        held["documents"] = documents
        write(places.out / HELD, json.dumps(held, sort_keys=True, separators=(",", ":")))

    names = sorted({*sample["repos"], *(row["repo"] for row in sample["issues"])})
    look = backlog_documents.look(asks.graph, names, held["documents"], keep)
    held["scans"] = backlog_scanners.counted(asks.page, [name for name, row in look.repositories.items() if not row["fork"]], held["scans"], now)
    keep(look.read)
    work = work_in(places, read)
    waiting = backlog_names.unread(work)
    housed = [row for row in waiting if row["repository"]]
    return {
        "t": int(now), "error": "", "unread": look.unread, "homeless": len(waiting) - len(housed), "scanners": notices_in(look, held["scans"]), "failed": failed_in(sample),
        "points": points_of(work, housed, sample["issues"], look), "public": sorted(name for name, row in look.repositories.items() if not row["private"]),
    }


def sync(places: Places, asks: Asks, now: float, read: Read, write: Write) -> None:
    """Args:
        places: where to read and write.
        asks: how to ask GitHub.
        now: epoch seconds of the run.
        read: reads a JSON file, None for a missing or broken one.
        write: replaces a file with a text atomically.

    Returns:
        Nothing; without effect until EVERY seconds passed since the last
        look. A look that fails, by GitHub or by a file of another form than
        it reads, changes nothing but checked and error.
    """
    raw = read(places.out / OUTPUT)
    before = {**NOTHING, **raw} if isinstance(raw, dict) and raw.get("version") == VERSION else NOTHING
    if now - before["checked"] < EVERY - MARGIN:
        return
    try:
        found = looked(places, asks, now, read, write)
    except backlog_documents.Unanswered as error:
        found = {"error": str(error)}
    except BROKEN as error:
        found = {"error": f"the look broke off: {type(error).__name__} {error}"}
    write(places.out / OUTPUT, json.dumps({**before, **found, "version": VERSION, "checked": int(now)}, sort_keys=True, separators=(",", ":")))
