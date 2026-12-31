#!/usr/bin/env python3
"""Keep the RASCI register of the organisation's tasks in a local JSON file.

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves, shared by every agent on the
        host; the register is <root>/rasci.json, and `show` also lists every
        work/ and cluster/ claim of the council there. The operator's agent
        order (`agents order`) lies beside it in <root>/agent-order.json, apart
        from every task row: listed agents' tasks rank first in that order,
        and a --prio pin orders tasks only within one agent and among the
        unlisted agents.
        `prune` reads the active entries of <root>/queue.json.

Args:
    keep <task>: set an open task's register change time to now and
        nothing else, so a pending stale task prune keeps it.
    prune --since <epoch> <task>...: under the register lock set every
        listed task stopped that is open, has no active queue job and no
        register change after <epoch>; print `stopped <task>` or
        `kept <task>: <why>` per task. A second run stops nothing more.
    audit --since-boot [--worker <name>]: list the running or claimed tasks
        that started before the host's last boot (requirement: reboot check).

Exit codes:
    0 done, 2 usage error.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import importlib.util
import json
import re
import statistics
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

FILE_MODE = 0o600
ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
COUNCIL = ORGANIZE / "council.py"
TASK = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$")
LETTERS = re.compile(r"^(?!.*(.).*\1)[RASCI]+$")
WIDE = ("Prio", "WSJF", "Task", "OKR", "Status", "Worker", "Artifacts", "Start", "End", "R", "A", "S", "C", "I")
COMPACT = ("Prio", "WSJF", "Task", "Status", "Worker", "A")
SHOWN = 30
STATUSES = ("queued", "running", "blocked", "done", "stopped")
ENDED = ("done", "stopped")
FIELDS = (
    "title", "objective", "description", "prio", "status", "worker", "start", "end", "workdir",
    "branch", "base", "kind", "repo",
)
TEXT_FIELDS = ("title", "objective", "description", "worker", "workdir", "branch", "base")
LIST_FIELDS = {"tools": "tool", "after": "after", "refs": "ref"}
ARTIFACT = re.compile(r"^[a-z]+:\S")
FIBONACCI = (1, 2, 3, 5, 8, 13, 21, 34, 55, 89)
OPERATOR = "Operator"
RECORDS = ("hotfix/", "operator/")
UNASSIGNED = "Unassigned"
SESSION = " session"
NOTE = re.compile(r"(\S.*?)(?<!\s)\s+\([^()]*\)")
PARENT = re.compile(r"\bfor\s+(\S.*)$")
SESSION_OF = re.compile(r"session\s+[0-9a-f]{6,}(?:\s*\((.+)\))?", re.IGNORECASE)
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def fail(message: str) -> None:
    print(f"rasci: {message}", file=sys.stderr)
    sys.exit(2)


def check_task(task: str) -> None:
    if not TASK.fullmatch(task):
        fail(f"invalid task {task!r}; use a slug like work/<slug>")


def stamp(value: str = "now") -> str:
    if value == "now":
        return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except ValueError:
        fail(f"invalid time {value!r}; use ISO 8601 or now")
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed.astimezone(datetime.UTC).isoformat(timespec="seconds")


def script(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


nofollow = script("kvb_rasci_nofollow", ORGANIZE / "nofollow.py")
CORE = Path(__file__).resolve().parent / "core"
setoptions, registerfile, staffing = (script(f"kvb_rasci_{part}", CORE / f"{part}.py") for part in ("setoptions", "registerfile", "staffing"))
ROOT = script("kvb_rasci_councilroot", ORGANIZE / "councilroot.py").root()
DB = ROOT / "rasci.json"
ARCHIVE = ROOT / "rasci-archive.json"
ARCHIVE_AFTER = datetime.timedelta(days=7)
LOCK = ROOT / "rasci.lock"
AGENT_ORDER = ROOT / "agent-order.json"
QUEUE = ROOT / "queue.json"
STAT = Path("/proc/stat")
AUDITED = ("running", "claimed", "stale")


def load(path: Path = DB) -> dict[str, dict]:
    try:
        tasks = json.loads(nofollow.read_text(ROOT, path))
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        fail(f"{path} is not valid JSON")
    except OSError as error:
        fail(f"{path} is no regular file below {ROOT}: {error.strerror}")
    if not isinstance(tasks, dict) or not all(isinstance(entry, dict) for entry in tasks.values()):
        fail(f"{path} is not an object of task objects")
    return tasks


def aged(row: dict, now: datetime.datetime) -> bool:
    try:
        ended = datetime.datetime.fromisoformat(row["end"])
    except (KeyError, TypeError, ValueError):
        return False
    return row.get("status") in ENDED and ended.tzinfo is not None and now - ended > ARCHIVE_AFTER


@contextlib.contextmanager
def database(revive: str | None = None) -> Iterator[dict[str, dict]]:
    """Args:
        revive: the task a command names; an archived one moves back into the
            register first, and leaves the archive too when the command
            removes it.

    Yields:
        The register; on exit, tasks done or stopped for more than
        ARCHIVE_AFTER move to ARCHIVE, which is written before the register,
        so a crash in between leaves a copy in both and loses none.
    """
    with contextlib.ExitStack() as held:
        try:
            ROOT.mkdir(parents=True, exist_ok=True)
            held.enter_context(nofollow.locked(ROOT, LOCK, FILE_MODE, None))
        except OSError as error:
            fail(f"cannot lock {LOCK}: {error.strerror}")
        tasks, archive = load(), load(ARCHIVE)
        stored = set(tasks) if DB.exists() else None
        if revive in archive and revive not in tasks:
            tasks[revive] = archive[revive]
        before = {task: json.dumps(row, sort_keys=True) for task, row in tasks.items()}
        yield tasks
        now = stamp()
        changed = registerfile.stamped(tasks, before, now) or set(tasks) != stored
        store(tasks, archive, revive if revive in archive and revive not in tasks else None, now, changed)


def store(tasks: dict[str, dict], archive: dict[str, dict], removed: str | None, now: str, changed: bool) -> None:
    """Args:
        tasks: the register after the command.
        archive: the archive as loaded.
        removed: an archived task the command removed, None when none.
        now: the stamp of the write.
        changed: False keeps the register file unless a row aged out.
    """
    moment = datetime.datetime.fromisoformat(now)
    old = {task: row for task, row in tasks.items() if aged(row, moment)}
    if old or removed:
        nofollow.replace(ROOT, ARCHIVE, json.dumps({**registerfile.without(archive, (removed,)), **old}, indent=1, sort_keys=True), FILE_MODE)
    if old or changed:
        nofollow.replace(ROOT, DB, json.dumps(registerfile.without(tasks, old), indent=1, sort_keys=True), FILE_MODE)


def open_results(entry: dict) -> int:
    return sum(not kr["met"] for kr in entry.get("key_results", []))


def fresh_row() -> dict:
    """Returns:
        The row of a task new to the register: no roles, and created, the
        entering time of its flow record (requirement 333).
    """
    return {"roles": {}, "created": stamp()}


def apply_status(entry: dict, status: str) -> None:
    if status not in ENDED:
        entry.pop("end", None)
    entry["status"] = status
    if status == "running":
        entry.setdefault("start", stamp())
    if status in ENDED:
        entry.setdefault("end", stamp())


def track(task: str, holder: str, status: str, *, description: str | None = None,
          previous: str | None = None, workdir: str | None = None,
          branch: str | None = None) -> None:
    """Write a council claim (status running) or release (status done) through.

    Args:
      task: the claimed office, e.g. work/<slug>.
      holder: the session holding the claim.
      status: running on claim and takeover, done on release; a release with
        open key results ends as stopped.
      description: the claim's --work line, kept unless one is recorded.
      previous: the stale holder a takeover replaces; loses its R and A.
      workdir: the claiming process's directory, kept unless one is recorded.
      branch: the checked-out branch there, kept unless one is recorded.
    """
    with database(task) as tasks:
        entry = tasks.setdefault(task, fresh_row())
        roles = entry.setdefault("roles", {})
        if previous and previous != holder:
            left = roles.pop(previous, "").replace("R", "").replace("A", "")
            if left:
                roles[previous] = left
            if entry.get("worker") == previous:
                entry["worker"] = holder
        entry.setdefault("worker", holder)
        for field, value in (("description", description), ("workdir", workdir), ("branch", branch)):
            if value:
                entry.setdefault(field, value)
        if status == "done" and open_results(entry):
            status = "stopped"
        if status in ENDED or entry.get("status") in (None, "queued", *ENDED):
            apply_status(entry, status)
        if status not in ENDED:
            unpin(entry, holder)
            accountable = any("A" in v for p, v in roles.items() if p != holder)
            roles[holder] = staffing.letters_of(roles.get(holder, ""), "R" if accountable else "RA")


def council_module() -> ModuleType | None:
    return script("council", COUNCIL) if COUNCIL.is_file() else None


def office_holders() -> list[str]:
    council = council_module()
    if council is None:
        return []
    return [claim["name"] or claim["session"] for _, claim in council.claims()]


def claimed() -> dict[str, dict]:
    council = council_module()
    if council is None:
        return {}
    live = council.live_sessions()
    rows = {}
    for office, claim in council.claims():
        if not office.startswith(("work/", "cluster/")):
            continue
        holder = claim["name"] or claim["session"]
        rows[office] = {
            "description": claim["work"],
            "status": "claimed",
            "worker": holder,
            "start": claim["since"],
            "roles": {holder: "RA"},
            "stale": council.is_stale(claim, live),
        }
    return rows


def merged(include_done: bool) -> dict[str, dict]:
    """Args:
        include_done: True also lists done and stopped tasks, the archived
            ones included.
    """
    rows = claimed()
    stored = {**load(ARCHIVE), **load()} if include_done else load()
    for task, entry in stored.items():
        base = rows.get(task, {"status": "queued", "roles": {}})
        fields = {k: v for k, v in entry.items() if k != "roles"}
        rows[task] = {**base, **fields, "roles": {**base["roles"], **entry.get("roles", {})}}
    for row in rows.values():
        if row.get("stale"):
            row["status"] = "stale"
    return {
        task: row for task, row in rows.items() if include_done or row["status"] not in ENDED
    }


def cell(text: object, width: int) -> str:
    text = " ".join(str(text).split()).replace("|", "\\|")
    return text if len(text) <= width else text[: width - 1] + "…"


def when(value: str | None) -> str:
    if not value:
        return "-"
    return datetime.datetime.fromisoformat(value).astimezone().strftime("%m-%d %H:%M")


def wsjf(row: dict) -> tuple[float, float, float] | None:
    """Returns:
        Business value, complexity and their quotient: the Operator's
        business value where it recorded one, else the median of all, over
        the median complexity; None while no estimate carries a complexity.
    """
    estimates = row.get("estimates", {})
    sized = [e["complexity"] for e in estimates.values() if "complexity" in e]
    if not sized:
        return None
    own = estimates.get(OPERATOR)
    value = own["value"] if own else statistics.median(e["value"] for e in estimates.values())
    complexity = statistics.median(sized)
    return value, complexity, round(value / complexity, 2)


def follows(tasks: dict[str, dict], start: str, target: str) -> bool:
    seen: set[str] = set()
    todo = list(tasks.get(start, {}).get("after", []))
    while todo:
        current = todo.pop()
        if current == target:
            return True
        if current not in seen:
            seen.add(current)
            todo.extend(tasks.get(current, {}).get("after", []))
    return False


def check_after(tasks: dict[str, dict], task: str, after: list[str]) -> None:
    for other in after:
        check_task(other)
        if other == task:
            fail(f"{task} cannot follow itself")
        if other not in tasks:
            fail(f"{task}: --after {other} is no task of the register")


def order_file() -> dict:
    try:
        data = json.loads(nofollow.read_text(ROOT, AGENT_ORDER))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def agent_order() -> list[str]:
    names = order_file().get("agents")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return []
    return names


def order_sessions() -> dict[str, str]:
    """Returns:
        The session id agent-order.json keeps beside each name (379).
    """
    sessions = order_file().get("sessions")
    return {name: sid for name, sid in sessions.items() if isinstance(name, str) and isinstance(sid, str) and SESSION_ID.fullmatch(sid)} if isinstance(sessions, dict) else {}


def subagent(name: str) -> bool:
    return name.lower().startswith("subagent")


def plain_agent(text: str) -> str:
    noted = NOTE.fullmatch(text)
    if noted and not subagent(text):
        text = noted.group(1)
    return text[: -len(SESSION)].strip() if text.lower().endswith(SESSION) else text


def canonical_agent(worker: object, known: set[str]) -> str:
    """Exception: a copy of the orchestrator's council.canonical_agent();
    tests/test_rasci.py keeps both in step.

    Args:
        worker: a register worker, free text such as "Main (session af1817ec)".
        known: the agent names known for sure: office holders, the stored
            agent order.

    Returns:
        The one agent the text stands for; UNASSIGNED when it names none.
    """
    text = worker.split(";", 1)[0].strip() if isinstance(worker, str) else ""
    parts = [part.strip() for part in text.split(" + ")]
    text = next((part for part in parts if not subagent(part)), parts[0])
    session = SESSION_OF.fullmatch(text)
    if subagent(text) or session:
        parent = session.group(1) if session else next(iter(PARENT.findall(text)), None)
        named = canonical_agent(parent, known) if parent else UNASSIGNED
        return named if named in known else UNASSIGNED
    noted = NOTE.fullmatch(text)
    candidates = [text, noted.group(1) if noted else text, plain_agent(text)]
    found = next((name for name in candidates if name in known), candidates[-1])
    return found if found and found != "-" else UNASSIGNED


def canonical_agents(workers: list[str], known: list[str]) -> dict[str, str]:
    """Returns:
        canonical_agent() of each worker, its subagents and sessions resolved
        against known and the agents the other workers name directly.
    """
    listed = list(dict.fromkeys(workers))
    sure = set(known)
    first = {worker: canonical_agent(worker, sure) for worker in listed}
    names = {*sure, *(name for name in first.values() if name != UNASSIGNED)}
    return {worker: canonical_agent(worker, names) for worker in listed}


def worker_agents(rows: dict[str, dict], known: list[str]) -> dict[str, str]:
    return canonical_agents([row["worker"] for row in rows.values() if isinstance(row.get("worker"), str)], known)


def ranked(rows: dict[str, dict]) -> list[str]:
    stored = agent_order()
    order = {name: index for index, name in enumerate(name for name in stored if name != UNASSIGNED)}
    agents = worker_agents(rows, stored)

    def key(task: str) -> tuple:
        row = rows[task]
        score = wsjf(row)
        pinned = row.get("prio")
        worker = row.get("worker")
        agent = order.get(agents[worker], len(order)) if isinstance(worker, str) else len(order)
        return (agent, pinned is None, pinned or 0, score is None, -(score[2] if score else 0), task)

    placed: list[str] = []

    def place(task: str, trail: frozenset) -> None:
        if task in placed or task in trail:
            return
        for before in rows[task].get("after", []):
            if before in rows:
                place(before, trail | {task})
        placed.append(task)

    for task in sorted(rows, key=key):
        place(task, frozenset())
    return placed


def by_agent(rows: dict[str, dict], known: list[str]) -> dict[str, list[str]]:
    canonical = worker_agents(rows, known)
    agents: dict[str, list[str]] = {}
    for task in ranked(rows):
        worker = rows[task].get("worker")
        agents.setdefault(canonical[worker] if isinstance(worker, str) else UNASSIGNED, []).append(task)
    return agents


def agents_ranked(rows: dict[str, dict]) -> dict[str, list[str]]:
    """Returns:
        The tasks of each agent, one entry per canonical_agent(): the stored
        agent order first, then by register rank, then the office holders
        without a task, UNASSIGNED last whatever the stored order says.
    """
    stored, holders = agent_order(), office_holders()
    tasks = by_agent(rows, [*stored, *holders])
    for holder in holders:
        tasks.setdefault(holder, [])
    listed = [name for name in stored if name in tasks and name != UNASSIGNED]
    rest = [name for name in tasks if name not in listed and name != UNASSIGNED]
    return {name: tasks[name] for name in [*listed, *rest, *([UNASSIGNED] if UNASSIGNED in tasks else [])]}


def kept_order(names: list[str], stored: list[str]) -> list[str]:
    """Returns:
        names with every stored agent they leave out kept: each right behind
        the nearest agent it followed in stored, or first when none, so an
        agent without a task or an office today gets its place back when it
        returns.
    """
    order = list(names)
    for index, name in enumerate(stored):
        if name not in order:
            before = next((other for other in reversed(stored[:index]) if other in order), None)
            order.insert(0 if before is None else order.index(before) + 1, name)
    return order


def store_order(text: str, pins_text: str | None = None) -> int:
    """Args:
        text: the agents in their new order, comma separated.
        pins_text: the hub's JSON object of the given names to the session
            each now stands for (379); a pinned name counts as known, and
            its pin replaces the one stored, so a stored name another
            session took gives its place to that session.
    """
    names = [name.strip() for name in text.split(",") if name.strip()]
    given_pins = parsed_pins(pins_text, "agents order --pins") if pins_text is not None else {}
    stored = agent_order()
    known = agents_ranked(merged(include_done=False))
    unknown = [name for name in names if name not in known and name not in stored and name not in given_pins]
    if not names or unknown or len(set(names)) != len(names):
        fail(f"agents order needs distinct agents from `agents`; unknown: {', '.join(unknown) or '-'}")
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        with nofollow.locked(ROOT, LOCK, FILE_MODE, None):
            sessions = {**order_sessions(), **{name: sid for name, sid in given_pins.items() if name in names}}
            given = {sessions[name] for name in names if name in sessions}
            kept = kept_order(names, [name for name in agent_order() if name in names or sessions.get(name) not in given])
            pins = {name: sessions[name] for name in kept if name in sessions}
            nofollow.replace(ROOT, AGENT_ORDER, json.dumps({"agents": kept, "set": stamp(), **({"sessions": pins} if pins else {})}, indent=1), FILE_MODE)
    except OSError as error:
        fail(f"agents order cannot write {AGENT_ORDER}: {error.strerror or error}")
    print(f"agent order: {', '.join(names)}; the others follow by register rank; task --prio pins unchanged")
    return 0


def pinnable(name: str) -> bool:
    return bool(name) and name not in (OPERATOR, UNASSIGNED, "-") and not subagent(name)


def parsed_pins(text: str, usage: str) -> dict[str, str]:
    """Returns:
        text as a JSON object of agent names to session ids; fails on any
        other value, the operator, UNASSIGNED, "-" and subagents included.
    """
    try:
        pins = json.loads(text)
    except (ValueError, RecursionError):
        pins = None
    if not isinstance(pins, dict) or not all(isinstance(name, str) and pinnable(name) and isinstance(sid, str) and SESSION_ID.fullmatch(sid) for name, sid in pins.items()):
        fail(f"{usage} needs a JSON object of agent names to session ids")
    return pins


def unpin(entry: dict, name: str) -> None:
    """Drops the session id kept beside name in a row (379): an assignment
    that sets name means its holder now, whom the hub pins anew.
    """
    sessions = entry.get("sessions")
    if isinstance(sessions, dict):
        sessions.pop(name, None)
        if not sessions:
            entry.pop("sessions")


def store_pins(text: str) -> int:
    """Args:
        text: a JSON object of names to the session ids the hub resolved
            them to (379).

    Writes each session id beside its name once: into the sessions of
    agent-order.json and of every open register row whose worker or party
    is that name; an ended row keeps the name of its holder then, a name
    that has one keeps it, and no row's change time moves.
    """
    pins = parsed_pins(text, "agents pin")
    pinned = 0
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        with nofollow.locked(ROOT, LOCK, FILE_MODE, None):
            tasks = load()
            for row in tasks.values():
                if row.get("status") in ENDED:
                    continue
                own = row.get("sessions") if isinstance(row.get("sessions"), dict) else {}
                names = [row.get("worker"), *(row.get("roles") if isinstance(row.get("roles"), dict) else {})]
                fresh = {name: pins[name] for name in names if isinstance(name, str) and name in pins and name not in own}
                if fresh:
                    row["sessions"] = {**own, **fresh}
                    pinned += len(fresh)
            if pinned:
                nofollow.replace(ROOT, DB, json.dumps(tasks, indent=1, sort_keys=True), FILE_MODE)
            data, sessions = order_file(), order_sessions()
            fresh = {name: pins[name] for name in agent_order() if name in pins and name not in sessions}
            if fresh:
                nofollow.replace(ROOT, AGENT_ORDER, json.dumps({**data, "sessions": {**sessions, **fresh}}, indent=1), FILE_MODE)
                pinned += len(fresh)
    except OSError as error:
        fail(f"agents pin cannot write: {error.strerror or error}")
    print(f"pinned {pinned}")
    return 0


def cmd_agents(args: argparse.Namespace) -> int:
    if args.action == "order":
        return store_order(args.agents, args.pins)
    if args.action == "pin":
        return store_pins(args.pins)
    for rank, (agent, tasks) in enumerate(agents_ranked(merged(include_done=False)).items(), 1):
        print(f"{rank}\t{agent}\t{len(tasks)}\t{', '.join(tasks) or '-'}")
    return 0


def cmd_order(args: argparse.Namespace) -> int:
    print(
        "rasci: `order` is now `agents order`: it stores the agent order beside the register "
        "and no longer writes --prio pins",
        file=sys.stderr,
    )
    return store_order(args.agents)


def okr(row: dict) -> str:
    results = row.get("key_results", [])
    text = cell(row.get("objective") or "-", 40)
    if results:
        text += f" ({sum(kr['met'] for kr in results)}/{len(results)} KR)"
    return text


def gaps(task: str, row: dict) -> list[str]:
    if task.startswith(RECORDS):
        return []
    found = []
    roles = row["roles"]
    accountable = sum("A" in letters for letters in roles.values())
    if accountable != 1:
        found.append(f"{task} has {accountable} A")
    if not any("R" in letters for letters in roles.values()):
        found.append(f"{task} has no R")
    if not row.get("key_results") and row["status"] not in ENDED:
        found.append(f"{task} has no key result")
    return found


def staff(entry: dict) -> None:
    """Args:
        entry: a row being set; R and A go to the agent its worker stands
            for where nobody holds the letter, so the register fills itself.
    """
    roles = entry.setdefault("roles", {})
    if entry.get("worker") and staffing.vacant(roles):
        agent = canonical_agent(entry["worker"], {*agent_order(), *office_holders()})
        if agent != UNASSIGNED:
            entry["roles"] = staffing.filled(roles, agent)


def cmd_set(args: argparse.Namespace) -> int:
    check_task(args.task)
    if args.prio is not None and args.prio < 1:
        fail("--prio must be 1 or higher")
    if args.unpin and args.prio is not None:
        fail("--unpin removes the pin; it cannot go with --prio")
    for ref in (*args.artifact, *args.drop_artifact):
        if not ARTIFACT.match(ref):
            fail(f"invalid artifact {ref!r}; use <kind>:<ref>, e.g. image:<name>:<tag>")
    with database(args.task) as tasks:
        check_after(tasks, args.task, args.after)
        entry = tasks.setdefault(args.task, fresh_row())
        if args.status == "done" and open_results(entry):
            fail(f"{args.task}: {open_results(entry)} key result(s) open; mark them met or set stopped")
        if args.status == "stopped" and registerfile.running(entry):
            fail(f"{args.task} {registerfile.running(entry)}; a status does not end it, stop it where it runs")
        for field in (*TEXT_FIELDS, "prio", "kind", "repo"):
            value = getattr(args, field)
            if value is not None:
                entry[field] = value
        if args.worker is not None:
            unpin(entry, args.worker)
        if args.unpin:
            entry.pop("prio", None)
        if args.status:
            apply_status(entry, args.status)
        entry.update({f: stamp(getattr(args, f)) for f in ("start", "end") if getattr(args, f)})
        for field, flag in LIST_FIELDS.items():
            drop = getattr(args, f"drop_{flag}")
            items = [i for i in entry.get(field, []) if i not in drop]
            items += [i for i in dict.fromkeys(getattr(args, flag)) if i not in items]
            if items:
                entry[field] = items
            else:
                entry.pop(field, None)
        if args.after and follows(tasks, args.task, args.task):
            fail(f"{args.task}: --after {', '.join(args.after)} closes a cycle; drop one with --drop-after")
        recorded = registerfile.refs(entry)
        absent = [ref for ref in dict.fromkeys(args.drop_artifact) if ref not in recorded]
        if absent:
            print(f"{args.task}: {', '.join(absent)} not recorded, nothing to drop; recorded: {', '.join(recorded) or 'none'}", file=sys.stderr)
        registerfile.record(entry, args.artifact, args.drop_artifact, stamp())
        staff(entry)
    print(f"set {args.task}")
    sys.stderr.writelines(f"gap: {gap}\n" for gap in gaps(args.task, {"status": "queued", **entry}))
    return 0


def cmd_role(args: argparse.Namespace) -> int:
    check_task(args.task)
    letters = args.letters.upper()
    if letters != "-" and not LETTERS.match(letters):
        fail("letters must be distinct ones of R, A, S, C, I, or - to clear")
    with database(args.task) as tasks:
        entry = tasks.setdefault(args.task, fresh_row())
        unpin(entry, args.party)
        entry["roles"] = staffing.moved(entry.setdefault("roles", {}), args.party, letters.strip("-"))
    print(f"{args.task}: {args.party} {letters}")
    return 0


def cmd_kr(args: argparse.Namespace) -> int:
    check_task(args.task)
    with database(args.task) as tasks:
        entry = tasks.setdefault(args.task, fresh_row())
        results = entry.setdefault("key_results", [])
        if args.action == "add":
            if all(kr["text"] != args.value for kr in results):
                results.append({"text": args.value, "met": False})
        else:
            if not args.value.isdigit() or not 1 <= int(args.value) <= len(results):
                fail(f"{args.task}: no key result {args.value!r}; `get` lists them by number")
            index = int(args.value) - 1
            if args.action == "rm":
                results.pop(index)
            elif args.action == "met":
                if results[index].get("met") is not True:
                    results[index]["met_at"] = stamp()
                results[index]["met"] = True
            else:
                results[index]["met"] = False
                results[index].pop("met_at", None)
        if not results:
            entry.pop("key_results")
    print(f"{args.task}: key result {args.action} {args.value}")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    row = merged(True).get(args.task)
    if row is None:
        fail(f"{args.task}: not in the register")
    print(f"task: {args.task}")
    for field in FIELDS:
        if row.get(field) not in (None, ""):
            print(f"{field}: " + str(row[field]).replace("\n", "\n  "))
    for number, kr in enumerate(row.get("key_results", []), 1):
        print(f"key result {number} [{'x' if kr['met'] else ' '}]: {kr['text']}")
    for artifact in row.get("artifacts", []):
        print(f"artifact: {artifact['ref']} (since {when(artifact['added'])})")
    for field, flag in LIST_FIELDS.items():
        for item in row.get(field, []):
            print(f"{flag}: {item}")
    roles = ", ".join(f"{p}={v}" for p, v in sorted(row["roles"].items()))
    print(f"roles: {roles or '-'}")
    for party, estimate in sorted(row.get("estimates", {}).items()):
        print(f"estimate {party}: business value {estimate['value']}, complexity {estimate.get('complexity', '-')}")
    score = wsjf(row)
    if score:
        print(f"wsjf: {score[2]:g}")
    return 0


def cmd_estimate(args: argparse.Namespace) -> int:
    check_task(args.task)
    alone = args.complexity is None and args.party == OPERATOR
    if not args.drop:
        for name in ("value",) if alone else ("value", "complexity"):
            if getattr(args, name) not in FIBONACCI:
                fail(f"--{name} must be one of {', '.join(map(str, FIBONACCI))}")
    with database(args.task) as tasks:
        entry = tasks.setdefault(args.task, fresh_row())
        estimates = entry.setdefault("estimates", {})
        if args.drop:
            estimates.pop(args.party, None)
        else:
            complexity = estimates.get(args.party, {}).get("complexity") if alone else args.complexity
            sized = {} if complexity is None else {"complexity": complexity}
            estimates[args.party] = {"value": args.value, **sized, "at": stamp()}
        if not estimates:
            entry.pop("estimates")
    print(f"{args.task}: estimate {'dropped' if args.drop else 'recorded'} for {args.party}")
    return 0


def cmd_wsjf(args: argparse.Namespace) -> int:
    rows = {task: row for task, row in merged(args.all).items() if not task.startswith(RECORDS)}
    if not rows:
        print("no tasks")
        return 0
    header = ["Rank", "Task", "OKR", "Business value", "Complexity", "WSJF", "Estimators", "Status"]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    unestimated = []
    for rank, task in enumerate(ranked(rows), 1):
        row = rows[task]
        score = wsjf(row)
        if score is None:
            unestimated.append(task)
        figures = [f"{n:g}" for n in score] if score else ["-", "-", "-"]
        estimators = ", ".join(sorted(row.get("estimates", {}), key=str.lower)) or "-"
        values = [rank, task, okr(row), *figures, cell(estimators, 40), row["status"]]
        print("| " + " | ".join(str(v) for v in values) + " |")
    if unestimated:
        print("unestimated: " + ", ".join(unestimated))
    return 0


def cmd_artifacts(args: argparse.Namespace) -> int:
    rows = merged(True)
    for task in sorted(rows):
        row = rows[task]
        if task.startswith(RECORDS) or (args.task and task != args.task) or (args.worker and args.worker not in (row.get("worker") or "")):
            continue
        if args.ended and row["status"] not in (*ENDED, "stale"):
            continue
        places = [(f"{f}:{row[f]}", None) for f in ("workdir", "branch") if row.get(f)]
        recorded = [(a["ref"], a["added"]) for a in row.get("artifacts", [])]
        for ref, added in (*places, *recorded):
            print(f"{row['status']}\t{task}\t{row.get('worker') or '-'}\t{ref}\t{when(added)}")
    return 0


def boot_time(stat: str) -> float | None:
    found = re.search(r"^btime (\d+)$", stat, re.MULTILINE)
    return float(found.group(1)) if found else None


def started_before(row: dict, boot: float) -> bool:
    try:
        start = datetime.datetime.fromisoformat(row["start"])
    except (KeyError, TypeError, ValueError):
        return True
    return start.tzinfo is None or start.timestamp() < boot


def cmd_audit(args: argparse.Namespace) -> int:
    """Returns:
        0 once it printed `<status><TAB><task><TAB><worker><TAB>started <when>`
        for every AUDITED register task or claim (worker containing
        --worker) that started before the host's boot (/proc/stat btime), a
        missing start counting as before, or `audit: nothing started before
        the boot` for none.
    """
    try:
        boot = boot_time(STAT.read_text(encoding="utf-8"))
    except OSError as error:
        fail(f"{STAT}: {error.strerror}")
    if boot is None:
        fail(f"{STAT} names no btime")
    found = [
        (task, row) for task, row in sorted(merged(False).items())
        if not task.startswith(RECORDS) and row["status"] in AUDITED and started_before(row, boot)
        and (not args.worker or args.worker in (row.get("worker") or ""))
    ]
    for task, row in found:
        print(f"{row['status']}\t{task}\t{row.get('worker') or '-'}\tstarted {when(row.get('start'))}")
    if not found:
        print("audit: nothing started before the boot")
    return 0


def cmd_tools(_: argparse.Namespace) -> int:
    used: dict[str, list[str]] = {}
    for task, row in merged(True).items():
        for tool in row.get("tools", []):
            used.setdefault(tool, []).append(task)
    for tool, tasks in sorted(used.items(), key=lambda item: (-len(item[1]), item[0])):
        print(f"{len(tasks)}\t{tool}\t{' '.join(sorted(tasks))}")
    return 0


def cmd_rm(args: argparse.Namespace) -> int:
    check_task(args.task)
    with database(args.task) as tasks:
        removed = tasks.pop(args.task, None)
    print(f"removed {args.task}" if removed is not None else f"{args.task}: not in the register")
    return 0


def change_time(row: dict) -> float | None:
    try:
        moment = datetime.datetime.fromisoformat(row["updated"])
    except (KeyError, TypeError, ValueError):
        return None
    return moment.timestamp() if moment.tzinfo is not None else None


def queue_running() -> set[str]:
    """Returns:
        The tasks of the active entries of <root>/queue.json; none without
        the file. An unreadable or malformed file fails, so a prune never
        stops a task whose queue job it cannot see.
    """
    try:
        data = json.loads(nofollow.read_text(ROOT, QUEUE))
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, RecursionError):
        fail(f"{QUEUE} cannot be read; prune changes nothing while the running queue jobs are unknown")
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        fail(f"{QUEUE} holds no entries list; prune changes nothing while the running queue jobs are unknown")
    return {entry.get("task") for entry in entries if isinstance(entry, dict) and entry.get("status") == "active"}


def kept_why(task: str, entry: dict | None, running: set[str], since: int) -> str | None:
    """Returns:
        Why prune keeps the task: not in the register, already ended, an
        active queue job, no change time, or a change after since; None
        when it sets the task stopped.
    """
    if entry is None:
        return "not in the register"
    if entry.get("status") in ENDED:
        return f"already {entry['status']}"
    if task in running:
        return "a queue job runs for it"
    changed = change_time(entry)
    if changed is None:
        return "no register change time"
    return f"changed at {entry['updated']}, after the prune list" if changed > since else None


def cmd_keep(args: argparse.Namespace) -> int:
    check_task(args.task)
    with database() as tasks:
        entry = tasks.get(args.task)
        if entry is None or entry.get("status") in ENDED:
            fail(f"{args.task}: no open task in the register; only an open one can be kept")
        entry["updated"] = stamp()
    print(f"kept {args.task}: its register change time is now, so a pending prune keeps it")
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    for task in args.tasks:
        check_task(task)
    lines = []
    with database() as tasks:
        running = queue_running()
        for task in dict.fromkeys(args.tasks):
            why = kept_why(task, tasks.get(task), running, args.since)
            if why is None:
                apply_status(tasks[task], "stopped")
            lines.append(f"stopped {task}" if why is None else f"kept {task}: {why}")
    print("\n".join(lines))
    return 0


def holders(row: dict, letter: str, width: int) -> str:
    parties = sorted(row["roles"], key=lambda p: (p != OPERATOR, p.lower()))
    return cell(", ".join(p for p in parties if letter in row["roles"][p]), width)


def wide(task: str, row: dict) -> list[object]:
    title = f"{task}: {row['title']}" if row.get("title") else task
    return [
        cell(title, 50),
        okr(row),
        registerfile.shown(row),
        cell(row.get("worker") or "-", 30),
        len(row.get("artifacts", [])) or "-",
        when(row.get("start")),
        when(row.get("end")),
        *(holders(row, letter, 30) for letter in staffing.ORDER),
    ]


def compact(task: str, row: dict) -> list[object]:
    title = cell(f"{task}: {row['title']}", max(40, len(task) + 1)) if row.get("title") else task
    return [title, registerfile.shown(row), cell(row.get("worker") or "-", 24), holders(row, "A", 24)]


def cmd_show(args: argparse.Namespace) -> int:
    rows = merged(args.all)
    if not rows:
        print("no tasks")
        return 0
    header, columns = (WIDE, wide) if args.wide else (COMPACT, compact)
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    problems = []
    order = ranked(rows)
    shown = order if args.all else order[:SHOWN]
    for rank, task in enumerate(shown, 1):
        row = rows[task]
        score = wsjf(row)
        values = [rank, f"{score[2]:g}" if score else "-", *columns(task, row)]
        print("| " + " | ".join(str(v) for v in values) + " |")
        problems += gaps(task, row)
    if len(order) > len(shown):
        print(f"{len(order) - len(shown)} more (show --all)")
    if problems and args.gaps:
        print("\n".join(f"gap: {problem}" for problem in problems))
    elif problems:
        print(f"gaps: {len(problems)} (show --gaps)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    setoptions.set_parser(sub.add_parser("set"), TEXT_FIELDS, (*LIST_FIELDS.values(), "artifact"), STATUSES).set_defaults(func=cmd_set)
    p = sub.add_parser("estimate")
    p.add_argument("task")
    p.add_argument("party")
    p.add_argument("--value", type=int)
    p.add_argument("--complexity", type=int)
    p.add_argument("--drop", action="store_true")
    p.set_defaults(func=cmd_estimate)
    p = sub.add_parser("wsjf")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=cmd_wsjf)
    p = sub.add_parser("kr")
    p.add_argument("task")
    p.add_argument("action", choices=("add", "met", "open", "rm"))
    p.add_argument("value")
    p.set_defaults(func=cmd_kr)
    p = sub.add_parser("role")
    p.add_argument("task")
    p.add_argument("party")
    p.add_argument("letters")
    p.set_defaults(func=cmd_role)
    for name, func in (("get", cmd_get), ("rm", cmd_rm), ("keep", cmd_keep)):
        p = sub.add_parser(name)
        p.add_argument("task")
        p.set_defaults(func=func)
    p = sub.add_parser("prune")
    p.add_argument("--since", type=int, required=True)
    p.add_argument("tasks", nargs="+")
    p.set_defaults(func=cmd_prune)
    p = sub.add_parser("show")
    p.add_argument("--all", action="store_true")
    p.add_argument("--wide", action="store_true")
    p.add_argument("--gaps", action="store_true")
    p.set_defaults(func=cmd_show)
    p = sub.add_parser("artifacts")
    p.add_argument("--ended", action="store_true")
    p.add_argument("--task")
    p.add_argument("--worker")
    p.set_defaults(func=cmd_artifacts)
    p = sub.add_parser("audit")
    p.add_argument("--since-boot", action="store_true", required=True)
    p.add_argument("--worker")
    p.set_defaults(func=cmd_audit)
    sub.add_parser("tools").set_defaults(func=cmd_tools)
    p = sub.add_parser("agents")
    p.set_defaults(func=cmd_agents)
    actions = p.add_subparsers(dest="action")
    ordering = actions.add_parser("order")
    ordering.add_argument("agents")
    ordering.add_argument("--pins")
    actions.add_parser("pin").add_argument("pins")
    p = sub.add_parser("order")
    p.add_argument("agents")
    p.set_defaults(func=cmd_order)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
