from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from . import clientfacts
from .council import (
    HUMAN,
    PSEUDO,
    SESSION_ID,
    UNASSIGNED,
    agent,
    canonical_agents,
    ordered,
    subagent,
)
from .fields import DESCRIPTION_LIMIT, OPTION_LIMIT, ORDER_NAME
from .frozen import frozen
from .records import read_json, shown
from .signed import opscripts, rowneed

if TYPE_CHECKING:
    from .names import Directory

REGISTER = clientfacts.REGISTER
LABEL_LIMIT = 80

AGENT_ORDER = "agent-order.json"
OPERATOR = "operator/"
ENDED = ("done", "stopped")
PARSED_KEPT = 8
parsed: dict[Path, tuple[tuple[int, int, int], dict[str, dict]]] = {}
parsed_lock = threading.Lock()
installed_cache: dict = {}


def read_register(path: Path) -> dict[str, dict]:
    """Returns:
        The task rows of the register, parsed again only when its inode, size
        or mtime changed; a fresh top-level dict per call whose rows are
        shared between callers and frozen().
    """
    try:
        info = os.lstat(path)
    except OSError:
        return {}
    stamp = (info.st_ino, info.st_size, info.st_mtime_ns)
    with parsed_lock:
        found = parsed.get(path)
        if found is not None and found[0] == stamp:
            return dict(found[1])
    data = read_json(path)
    rows = {task: frozen(row) for task, row in data.items() if isinstance(row, dict)} if isinstance(data, dict) else {}
    with parsed_lock:
        parsed.pop(path, None)
        parsed[path] = (stamp, rows)
        while len(parsed) > PARSED_KEPT:
            parsed.pop(next(iter(parsed)))
    return dict(rows)


def status_of(row: dict) -> str:
    if "status" not in row:
        return "queued"
    return str(row["status"])


def holders(row: dict, letter: str) -> str:
    roles = row.get("roles")
    if not isinstance(roles, dict):
        return "-"
    names = sorted((str(p) for p, v in roles.items() if isinstance(v, str) and letter in v), key=str.lower)
    return shown(", ".join(names))


def parties(row: dict) -> dict[str, str]:
    roles = row.get("roles")
    if not isinstance(roles, dict):
        return {}
    found: dict[str, str] = {}
    for party, letters in roles.items():
        name = agent(party)
        if name and isinstance(letters, str):
            found[name] = found.get(name, "") + letters
    return found


def adder(row: dict) -> str:
    return next((name for name, letters in parties(row).items() if "A" in letters and name != HUMAN), "")


def is_open(task: str, row: dict, operator: bool) -> bool:
    return task.startswith(OPERATOR) == operator and status_of(row) not in ENDED


def failed_row(task: str, row: dict) -> bool:
    """Returns:
        Whether an operator row stopped on a failed run and stays listed as
        failed until it is added again, done or dismissed (172).
    """
    return task.startswith(OPERATOR) and status_of(row) == "stopped" and isinstance(row.get("failed"), dict)


def failure_words(row: dict) -> str:
    failed = row["failed"]
    why, where = shown(failed.get("why")), shown(failed.get("where"))
    return f"{why}; output: {where}" if where else why


def row_option(raw: object) -> dict | None:
    """Returns:
        One option as {"label", "description"}, None unless it is an object
        whose label is one non-empty line of at most LABEL_LIMIT characters.
    """
    if not isinstance(raw, dict):
        return None
    label, description = raw.get("label"), raw.get("description", "")
    if not (isinstance(label, str) and isinstance(description, str) and label.strip() and label.isprintable() and len(label) <= LABEL_LIMIT):
        return None
    return {"label": label.strip(), "description": " ".join(description.split())[:DESCRIPTION_LIMIT]}


def row_options(row: dict) -> list[dict]:
    """Args:
        row: an operator row of the register, which agents write.

    Returns:
        A decision row's options as {"label", "description"}, at most
        OPTION_LIMIT, each label unique; [] for any other row or malformed
        options.
    """
    raw = row.get("options")
    if row.get("check") != "decision" or not isinstance(raw, list):
        return []
    options = [option for option in map(row_option, raw[:OPTION_LIMIT]) if option is not None]
    return options if len({option["label"] for option in options}) == len(options) else []


def operator_row(task: str, row: dict) -> dict:
    """Returns:
        The operator row as the page, the Match cards and the hub's runner
        read it, every text shown() and "" for none.
    """
    options = row_options(row)
    recommended = row.get("recommended")
    return {
        "task": task,
        "command": shown(row.get("title")),
        "directory": shown(row.get("workdir")),
        "why": shown(row.get("description")),
        "check": shown(row.get("check")),
        "status": status_of(row),
        "options": options,
        "recommended": recommended if recommended in [option["label"] for option in options] else "",
        "terminal": row.get("terminal") is True,
        "cli_why": shown(row.get("cli_why")) if row.get("terminal") is True and row.get("cli_why") else "",
        "waits": worded(row, "waits"),
        "refused": worded(row, "refused"),
        "missed": row.get("missed") is True,
        rowneed.NEED: rowneed.stated(row),
        "failed": failure_words(row) if failed_row(task, row) else "",
        "not_before": gate.get("not_before") if isinstance(gate := row.get("gate"), dict) and isinstance(gate.get("not_before"), int) else None,
        **script_fields(row),
    }


def worded(row: dict, name: str) -> str:
    return shown(row[name]) if row.get(name) else ""


def operator_rows(tasks: dict[str, dict]) -> list[dict]:
    return [operator_row(task, row) for task, row in sorted(tasks.items()) if is_open(task, row, True) or failed_row(task, row)]


def installed_scripts() -> dict:
    """Returns:
        The installed operator scripts manifest (opscripts.installed_copy()),
        parsed again only when its inode, size or mtime changed; {} while
        none is installed or it does not load.
    """
    path = opscripts.installed_copy() / opscripts.MANIFEST
    try:
        info = os.stat(path)
    except OSError:
        return {}
    stamp = (str(path), info.st_ino, info.st_size, info.st_mtime_ns)
    with parsed_lock:
        if installed_cache.get("stamp") == stamp:
            return installed_cache["scripts"]
    try:
        scripts = opscripts.load(opscripts.read_regular(path))
    except opscripts.Refused:
        scripts = {}
    with parsed_lock:
        installed_cache.update(stamp=stamp, scripts=scripts)
    return scripts


def script_fields(row: dict) -> dict:
    """Returns:
        For a row operator.py add --script wrote (requirement 307): script,
        its name; params, its text values by key; script_installed, whether
        the installed manifest holds the script now with the sha256 and
        schema of the row's command (opscripts.is_installed()), judged at
        every read, so an install releases the row without adding it again.
        Empty texts and False for any other row.
    """
    params = row.get("params")
    named = isinstance(row.get("script"), str) and bool(row["script"])
    return {
        "script": shown(row["script"]) if named else "",
        "params": {str(key): shown(value) for key, value in params.items() if isinstance(value, str)} if named and isinstance(params, dict) else {},
        "script_installed": named and isinstance(row.get("title"), str) and opscripts.is_installed(row["title"], row["script"], installed_scripts()),
    }


def not_installed(row: dict) -> bool:
    return bool(row.get("script")) and not row.get("script_installed")


def runnable(row: dict) -> bool:
    """Returns:
        Whether the hub runner may run the operator row: a command in an
        absolute directory, no decision, no terminal row, whose password
        prompt only `operator.py run` in the operator's shell can answer,
        no row whose gate still waits or whose window was missed (170), no
        row that failed and waits to be added again or dismissed (172), and
        no operator script row whose script is not installed yet (307); an
        installed script row runs although its command holds sudo.
    """
    return row["command"] != "-" and row["directory"].startswith("/") and row["check"] != "decision" and not row.get("terminal") and not row.get("waits") and not row.get("failed") and not not_installed(row)


def pinned(item: tuple[str, dict]) -> tuple[bool, int, str]:
    task, row = item
    prio = row.get("prio")
    if isinstance(prio, int) and not isinstance(prio, bool):
        return False, prio, task
    return True, 0, task


def register_row(task: str, row: dict) -> dict:
    results = row.get("key_results")
    if not isinstance(results, list):
        results = []
    return {
        "task": task,
        "title": shown(row.get("title")),
        "status": status_of(row),
        "worker": shown(row.get("worker")),
        "responsible": holders(row, "R"),
        "accountable": holders(row, "A"),
        "objective": shown(row.get("objective")),
        "why": shown(row.get("description")),
        "branch": shown(row.get("branch")),
        "workdir": shown(row.get("workdir")),
        "met": sum(1 for kr in results if isinstance(kr, dict) and kr.get("met") is True),
        "total": len(results),
    }


def stored_order(path: Path) -> list[str]:
    data = read_json(path)
    names = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return []
    return names


def pins_of(value: object) -> dict[str, str]:
    """Returns:
        The session id a store keeps beside each name (379), from its
        sessions object; {} for any other value.
    """
    return {name: sid for name, sid in value.items() if isinstance(name, str) and isinstance(sid, str) and SESSION_ID.fullmatch(sid)} if isinstance(value, dict) else {}


def stored_pins(path: Path) -> dict[str, str]:
    data = read_json(path)
    return pins_of(data.get("sessions") if isinstance(data, dict) else None)


def shown_name(name: str, directory: Directory, ts: float, pinned: str = "") -> str:
    """Args:
        name: a stored name, free text such as "Skills session".
        directory: the session names with their aliases.
        ts: the moment the name is read at.
        pinned: the session id stored beside it.

    Returns:
        The current name of the session the name resolves to once that
        session was renamed; else the name as stored, so "Skills session"
        stays itself while its session still goes by "Skills".
    """
    plain = agent(name)
    if not plain or subagent(plain):
        return name
    current = directory.current(plain, ts, pinned)
    return current if current and current != plain else name


def renamed(tasks: dict[str, dict], directory: Directory, ts: float) -> dict[str, dict]:
    """Returns:
        tasks with every worker and party that resolves to a renamed
        session, through the row's own sessions first, then the aliases,
        under that session's current name (shown_name()). The rows are
        copies; the register's stay untouched.
    """
    found = {}
    names: dict[tuple[str, str], str] = {}
    for task, row in tasks.items():
        pins = pins_of(row.get("sessions"))

        def now(name: str, pins: dict[str, str] = pins) -> str:
            held = (name, pins.get(name, ""))
            if held not in names:
                names[held] = shown_name(name, directory, ts, held[1])
            return names[held]

        roles: dict[str, str] = {}
        if isinstance(row.get("roles"), dict):
            for party, letters in row["roles"].items():
                if isinstance(letters, str):
                    key = now(party)
                    roles[key] = "".join(dict.fromkeys(roles.get(key, "") + letters))
        worker = row.get("worker")
        found[task] = {**row, **({"roles": roles} if "roles" in row else {}), **({"worker": now(worker)} if isinstance(worker, str) else {})}
    return found


def unpinned(tasks: dict[str, dict], council: Path) -> list[str]:
    """Returns:
        The stored agents, then the workers and parties of the open rows,
        beside whom no session id is kept yet, each once as stored.
    """
    kept = stored_pins(council / AGENT_ORDER)
    texts = [name for name in stored_order(council / AGENT_ORDER) if name not in kept]
    for row in tasks.values():
        if status_of(row) in ENDED:
            continue
        own = pins_of(row.get("sessions"))
        roles = row.get("roles") if isinstance(row.get("roles"), dict) else {}
        texts += [text for text in (row.get("worker"), *roles) if isinstance(text, str) and text not in own]
    return list(dict.fromkeys(texts))


def migration(tasks: dict[str, dict], council: Path, directory: Directory, ts: float) -> tuple[dict[str, str], list[str]]:
    """Args:
        tasks: the register as stored.
        council: the directory of agent-order.json.
        directory: the session names with their aliases.
        ts: the moment the names are resolved at.

    Returns:
        (pins, unresolved): the session id of each stored agent and of each
        worker and party of an open row that keeps none beside it yet and
        resolves through the aliases, by its stored text, for `rasci.py
        agents pin`; and the names that resolve to no session, which stay
        unchanged.
    """
    pins, unresolved = {}, []
    for text in unpinned(tasks, council):
        plain = agent(text)
        if not plain or plain in (HUMAN, UNASSIGNED, "-") or subagent(plain):
            continue
        session = directory.find(plain, ts)
        if session and not session.startswith(PSEUDO):
            pins[text] = session
        else:
            unresolved.append(text)
    return pins, sorted(unresolved)


def current_order(tasks: dict[str, dict], claims: list[dict], council: Path, directory: Directory, ts: float) -> list[str]:
    """Args:
        tasks: renamed() of the register.
        claims: every office claim.
        council: the directory of agent-order.json.
        directory: the session names.
        ts: the moment the names are read at.

    Returns:
        agent_order() with every stored name and office holder under the
        current name of its session, its pinned one first: a renamed agent
        keeps the place of its old name and stays one entry.
    """
    held = [{**claim, "address": shown_name(claim["address"], directory, ts, "" if claim["session"] == "-" else claim["session"])} for claim in claims]
    return agent_order(tasks, held, current_stored(council, directory, ts))


def order_pins(names: list[str], tasks: dict[str, dict], claims: list[dict], council: Path, find: Callable[[str], str]) -> list[str]:
    """Args:
        names: the agents of a new order, as the page shows them.
        tasks: the register as stored.
        claims: every office claim.
        council: the directory of agent-order.json.
        find: Directory.find() at the moment of the order: the session a
            name stands for, "" for none.

    Returns:
        `--pins <json>` for `rasci.py agents order`: the session each name
        now stands for where the stores do not know the name (a renamed
        agent's new name) or keep another session beside it (an old name
        another session took), so the order lands on the agent shown; []
        when every name means what the stores keep.
    """
    raw = agent_order(tasks, claims, stored_order(council / AGENT_ORDER))
    stored = stored_pins(council / AGENT_ORDER)
    pins = {}
    for name in names:
        session = find(agent(name))
        if name != UNASSIGNED and session and not session.startswith(PSEUDO) and (name not in raw or stored.get(name, session) != session):
            pins[name] = session
    return ["--pins", json.dumps(pins, sort_keys=True)] if pins else []


def current_stored(council: Path, directory: Directory, ts: float) -> list[str]:
    """Returns:
        The stored agent order, each name under the current name of its
        session, its pinned one first, each agent once at its first place.
    """
    pins = stored_pins(council / AGENT_ORDER)
    return list(dict.fromkeys(shown_name(name, directory, ts, pins.get(name, "")) for name in stored_order(council / AGENT_ORDER)))


def working_agents(tasks: dict[str, dict], claims: list[dict], stored: list[str]) -> list[str]:
    """Returns:
        Each agent (canonical_agents() against the stored order and the
        office holders) once: the workers of open tasks by pin, UNASSIGNED
        among them, then the remaining office holders by name.
    """
    office = ordered({claim["address"] or claim["session"] for claim in claims})
    workers = [row["worker"] for _, row in sorted(tasks.items(), key=pinned) if status_of(row) not in ENDED and isinstance(row.get("worker"), str)]
    canonical = canonical_agents(workers, [*stored, *office])
    return list(dict.fromkeys([*(canonical[worker] for worker in workers), *office]))


def agent_order(tasks: dict[str, dict], claims: list[dict], stored: list[str]) -> list[str]:
    """Args:
        tasks: the register.
        claims: every office claim; its holder is an agent too.
        stored: the operator's agent order, as `rasci.py agents order` wrote it.

    Returns:
        The agents `rasci.py agents order` accepts, one per agent
        (canonical_agents() of the workers): the stored ones it still knows
        first, in their order, then the workers of open tasks by pin, then
        the remaining office holders by name, UNASSIGNED last whatever the
        stored order says.
    """
    names = working_agents(tasks, claims, stored)
    known = [name for name in names if ORDER_NAME.fullmatch(name) and name != UNASSIGNED]
    listed = [name for name in dict.fromkeys(stored) if name in known]
    return [*listed, *(name for name in known if name not in listed), *([UNASSIGNED] if UNASSIGNED in names else [])]
