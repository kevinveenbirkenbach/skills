from __future__ import annotations

import hashlib
import json
import re
import shlex
import threading
import time
from http import HTTPStatus
from pathlib import Path

import jinja2

from . import harbour, harbour_release, reviewruns
from .council import agent
from .crons import queue_entries
from .errors import Conflict, Missing, ToolError, Unavailable, Unsigned
from .fields import decode, expect
from .github import GITHUB
from .records import digest, iso_epoch, read_json, write_atomic
from .register import OPERATOR, REGISTER, adder, is_open, read_register
from .skill_scripts import OPERATOR_SCRIPT

PIER_ROUTE = "/api/harbour/pier"
MOVE_ROUTE = "/api/harbour/move"
QUAY_ROUTE = "/api/harbour/quay"
ROUTES = {"pier": PIER_ROUTE, "move": MOVE_ROUTE, "quay": QUAY_ROUTE}
PIERS_FILE = "harbour-piers.json"
ROW_PREFIX = "harbour-pier-"
ROW_KIND = "operator"
ROW_DIR = "/"
ROW_REASON = "New pier from the Harbour page's build menu: pkgmgr creates the repository {repo}; the pier stands as a construction site until this row ends."
ADDER = "Harbour page"
ADDER_FOR = f"{ADDER} for "
CREATE = "env pkgmgr create"
WAITING = 3
SCAN_AGE = 5 * 60
SHIFT = 45
ORDER_LIMIT = 256
NAME_LIMIT = 300
FILE_LIMIT = 256 * 1024
KINDS = ("piers", "halls")
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
REPO = re.compile(rf"(?=.{{1,{NAME_LIMIT}}}\Z)(?=[^/]{{1,253}}/){LABEL}(?:\.{LABEL})+/[A-Za-z0-9](?:[A-Za-z0-9-]{{0,37}}[A-Za-z0-9])?/[a-z0-9][a-z0-9_-]{{0,99}}")
COMMAND = re.compile(rf"{re.escape(CREATE)} (\S+)")
lock = threading.Lock()
adding = threading.Lock()


def row_slug(repo: str) -> str:
    return ROW_PREFIX + hashlib.sha256(repo.casefold().encode()).hexdigest()[:12]


def command_of(repo: str) -> str:
    return f"{CREATE} {shlex.quote(repo)}"


def fits(name: object) -> bool:
    return isinstance(name, str) and 0 < len(name) <= NAME_LIMIT and name.isprintable()


def readable(tree: dict) -> bool:
    """Returns:
        Whether tree lists the checkouts as of a scan: no error, and a scan
        start that is not in the future.
    """
    scanned = tree.get("scanned")
    return not tree.get("error") and scanned is not None and scanned <= time.time()


def creations(council: Path) -> list[tuple[str, str, dict]]:
    """Args:
        council: the council directory holding the register.

    Returns:
        (repo, task, row) of every operator row holding command_of(repo),
        open or ended, whoever added it, by task.
    """
    rows = sorted(read_register(council / REGISTER).items())
    return [(shaped.group(1), task, row) for task, row in rows if task.startswith(OPERATOR) and (shaped := COMMAND.fullmatch(str(row.get("title", "")))) and REPO.fullmatch(shaped.group(1))]


def building(council: Path) -> dict[str, str]:
    """Returns:
        Per repository whose creation runs, the first open row of
        creations().
    """
    found: dict[str, str] = {}
    for repo, task, row in creations(council):
        if is_open(task, row, True):
            found.setdefault(repo, task)
    return found


def harbour_made(row: dict) -> bool:
    name = adder(row)
    return name == ADDER or name.startswith(ADDER_FOR)


def shifted(dx: object) -> bool:
    return not isinstance(dx, bool) and isinstance(dx, int | float) and -SHIFT <= dx <= SHIFT


def nobody() -> dict:
    return {kind: {} for kind in KINDS}


def stored(council: Path) -> dict:
    """Returns:
        {order, moved}: order, the hub's quay slots in order, a repository
        once or None for a freed slot; moved, per operator {piers, halls},
        each name's offset from its slot within SHIFT world units.
    """
    data = read_json(council / PIERS_FILE)
    data = data if isinstance(data, dict) else {}
    order: list[str | None] = []
    for name in data["order"][:ORDER_LIMIT] if isinstance(data.get("order"), list) else []:
        order.append(name if fits(name) and name not in order else None)
    moved = {}
    for who, kept in (data["moved"] if isinstance(data.get("moved"), dict) else {}).items():
        if isinstance(kept, dict):
            moved[who] = {kind: {name: dx for name, dx in kept[kind].items() if shifted(dx)} if isinstance(kept.get(kind), dict) else {} for kind in KINDS}
    return {"order": order, "moved": moved}


def shown(kept: dict, operator: str) -> dict:
    return {"order": kept["order"], "moved": kept["moved"].get(operator, nobody()), "shift": SHIFT}


def save(council: Path, kept: dict) -> None:
    data = json.dumps(kept, sort_keys=True, separators=(",", ":")).encode()
    if len(data) > FILE_LIMIT:
        raise ToolError(f"the stored Harbour positions must not exceed {FILE_LIMIT} bytes")
    council.mkdir(parents=True, exist_ok=True)
    write_atomic(council / PIERS_FILE, data)


def halls(templates: jinja2.Environment) -> set[str]:
    return {one["name"] for one in harbour.table(templates)["sprites"] if one["group"] == "station"}


def view(found: dict, council: Path, operator: str) -> dict:
    """Args:
        found: harbour.view()'s answer.
        council: the council directory, only read.
        operator: the principal asking.

    Returns:
        found with building, the repositories whose creation runs, piers,
        the quay order and the operator's offsets (shown()), and routes, the
        steering routes the page posts to.
    """
    return {**found, "building": sorted(building(council)), "piers": shown(stored(council), operator), "routes": ROUTES}


def read(handler: object) -> dict:
    """Returns:
        The Harbour's answer to the request's Handler: view() of
        harbour.view() for its operator, the release facts
        (harbour_release.releases()), the CPU band
        (harbour_release.cpu_band()) and the review runs the hub's state
        lists too (reviewruns.listed()).
    """
    hub = handler.server.hub
    return {
        **view(harbour.view(hub.tree.get(), hub.council), hub.council, handler.operator()),
        "releases": harbour_release.releases(hub.tree, hub.council, hub.history.rows(), hub.jobs.listed(), hub.kept / GITHUB),
        "cpu": harbour_release.cpu_band(hub.speech_gate.state(), hub.limits_view),
        "review_runs": reviewruns.listed(hub, queue_entries(hub.council, hub.history.rows), time.time()),
    }


def settle(council: Path, trees: object, operator: str, body: bytes) -> dict:
    """Args:
        council: the council directory.
        trees: the hub's Tree; its get() is read under the lock.
        operator: the principal asking.
        body: {}; the hub derives the piers itself.

    Returns:
        shown() once the quay holds every pier the hub knows of: the tree's
        repositories, those whose creation runs and those whose creation
        ended after the tree's scan. A new name takes the first freed slot,
        else a new one up to ORDER_LIMIT, and a name fits() refuses takes
        none. A slot is freed only while the tree is readable() and no
        source holds its name; every principal's offsets of names without a
        slot go, and so does a principal left without any offset.
    """
    expect(decode(body), ())
    with lock:
        tree = trees.get()
        scanned = tree["scanned"] if readable(tree) else None
        made = [repo for repo, task, row in creations(council) if is_open(task, row, True) or (scanned is not None and (iso_epoch(row.get("end")) or 0) > scanned)]
        known = {name for name in [*harbour.view(tree, council)["repos"], *made] if fits(name)}
        kept = stored(council)
        order = [name if name in known or scanned is None else None for name in kept["order"]]
        for name in sorted(known - set(order)):
            if None in order:
                order[order.index(None)] = name
            elif len(order) < ORDER_LIMIT:
                order.append(name)
        while order and order[-1] is None:
            order.pop()
        moved = {}
        for who, mine in kept["moved"].items():
            left = {**mine, "piers": {name: dx for name, dx in mine["piers"].items() if name in order}}
            if left["piers"] or left["halls"]:
                moved[who] = left
        if order != kept["order"] or moved != kept["moved"]:
            kept = {"order": order, "moved": moved}
            save(council, kept)
    return shown(kept, operator)


def move(council: Path, operator: str, known: set[str], body: bytes) -> dict:
    """Args:
        council: the council directory.
        operator: the principal whose position it is.
        known: the hall names a hall move may name (halls()).
        body: {"kind": "piers" or "halls", "name": a repository of the order
            or a hall, "dx": its offset from its slot within SHIFT world
            units, null for its slot again, "expect": the offset the page
            last saw, null for none}.

    Returns:
        shown() after the move. Missing for a name the order or known lacks,
        Conflict {"piers"} when the stored offset is not the expected one.
    """
    payload = decode(body)
    expect(payload, ("kind", "name", "dx", "expect"))
    kind, name, dx = payload["kind"], payload["name"], payload["dx"]
    if kind not in KINDS:
        raise ToolError(f"kind must be one of {', '.join(KINDS)}")
    if dx is not None and not shifted(dx):
        raise ToolError(f"dx must be a number from -{SHIFT} to {SHIFT}, or null")
    with lock:
        kept = stored(council)
        if not isinstance(name, str) or name not in (known if kind == "halls" else kept["order"]):
            raise Missing(str(name))
        mine = kept["moved"].setdefault(operator, nobody())
        if mine[kind].get(name) != payload["expect"]:
            raise Conflict({"piers": shown(kept, operator)})
        if dx is None:
            mine[kind].pop(name, None)
        else:
            mine[kind][name] = dx
        save(council, kept)
    return shown(kept, operator)


def add_pier(scripts: object, council: Path, tree: dict, origin: str, body: bytes) -> dict:
    """Args:
        scripts: the hub's skill script runner.
        council: the council directory.
        tree: the pkgmgr tree as Tree.get() serves it.
        origin: the adder the row names, ADDER or ADDER_FOR and the principal.
        body: {"repo": "host/owner/name"}.

    Returns:
        {task, repo, status, sha256, directory}: the open operator row this
        add itself holds, which runs command_of(repo) in ROW_DIR once the
        operator's passkey grants it, with the digest of that command.
        ToolError for a name REPO refuses or a row operator.py left in
        another shape; Unavailable while the tree is not readable() or the
        start of its scan, which pkgmgr stamps before it scans, lies more
        than SCAN_AGE seconds back; Conflict {repo, status} for a
        repository the tree holds in any letter case, the checkout path
        pkgmgr create writes, with task for one whose creation already runs
        under any adder, with waiting once WAITING rows the Harbour page
        added wait.
    """
    payload = decode(body)
    expect(payload, ("repo",))
    repo = payload["repo"]
    if not isinstance(repo, str) or not REPO.fullmatch(repo):
        raise ToolError(f"repo must be host/owner/name without a port, such as github.com/me/tool, at most {NAME_LIMIT} characters: a lower-case host, an owner of letters, digits and '-', a name of lower-case letters, digits, '_' and '-' as pkgmgr create takes it")
    if not readable(tree) or time.time() - tree["scanned"] > SCAN_AGE:
        raise Unavailable(f"the pkgmgr tree is unreadable, dated ahead or scanned more than {SCAN_AGE} seconds ago, so the hub cannot tell whether the repository is new: {tree.get('error') or 'wait for the next scan'}")
    if repo.casefold() in {name.casefold() for name in harbour.view(tree, council)["repos"]}:
        raise Conflict({"repo": repo, "status": "exists"})
    task = OPERATOR + row_slug(repo)
    with adding:
        rows = [(name, other, row) for name, other, row in creations(council) if is_open(other, row, True)]
        twin = next((other for name, other, _ in rows if name.casefold() == repo.casefold()), None)
        if twin is not None:
            raise Conflict({"repo": repo, "status": "building", "task": twin})
        if sum(harbour_made(row) for _, _, row in rows) >= WAITING:
            raise Conflict({"repo": repo, "status": "full", "waiting": WAITING})
        args = ["add", row_slug(repo), "--dir", ROW_DIR, "--command", command_of(repo), "--reason", ROW_REASON.format(repo=repo), "--check", "manual", "--kind", ROW_KIND, "--session", origin]
        done = scripts.run(OPERATOR_SCRIPT, args)
        if done["code"] != 0:
            raise ToolError(f"operator.py add failed ({done['code']}): {done['stderr'].strip()[-500:]}")
        row = read_register(council / REGISTER).get(task, {})
    if not (is_open(task, row, True) and row.get("title") == command_of(repo) and row.get("workdir") == ROW_DIR and adder(row) == agent(origin)):
        raise ToolError(f"operator.py add left no open row {task} of its own running {command_of(repo)} in {ROW_DIR}: {done['stdout'].strip()[-300:]}")
    return {"task": task, "repo": repo, "status": "queued", "sha256": digest(row["title"]), "directory": ROW_DIR}


def answer(handler: object, path: str, body: bytes) -> None:
    """Args:
        handler: the request's Handler, past every header guard.
        path: one of ROUTES.
        body: the request's body.
    """
    try:
        operator = handler.operator()
    except Unsigned as error:
        handler.send_text(HTTPStatus.UNAUTHORIZED, str(error))
        return
    hub = handler.server.hub
    if path == PIER_ROUTE:
        origin = ADDER_FOR + operator if hub.sso_enforced() else ADDER
        handler.answer(lambda: add_pier(hub.scripts, hub.council, hub.tree.get(), origin, body), HTTPStatus.CREATED)
    elif path == MOVE_ROUTE:
        handler.answer(lambda: move(hub.council, operator, halls(hub.templates), body), HTTPStatus.OK)
    else:
        handler.answer(lambda: settle(hub.council, hub.tree, operator, body), HTTPStatus.OK)
