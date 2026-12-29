from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable
from pathlib import Path

from .records import epoch, read_json, shown

NEWS = "news.jsonl"
HUMAN = "Operator"
UNASSIGNED = "Unassigned"
PSEUDO = "name:"
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
SESSION = " session"
NOTE = re.compile(r"(\S.*?)(?<!\s)\s+\([^()]*\)")
PARENT = re.compile(r"\bfor\s+(\S.*)$")
SESSION_OF = re.compile(r"session\s+[0-9a-f]{6,}(?:\s*\((.+)\))?", re.IGNORECASE)
PREFIXES = (("MAYDAY", "mayday"), ("PAN-PAN", "pan-pan"))
CLASSES = ("post", "call", "newsletter", "broadcast", "mayday", "pan-pan", "security")
RECEIPT = "receipt"
ALARMS = ("mayday", "pan-pan", "security")
VERSION = 2
MODES = ("drain", "suspend")
RENAMED_MODES = {"evening": "drain", "sunset": "suspend"}
RADIO_LIMIT = 5000
GRANT_LIMIT = 50
MAYDAY_ACTIVE = 7200
CHAIR_OFFICE = "chair"
GROUPS = ("work", "cluster")
CLAIM_FILES = ("*/claim.json", "*/*/claim.json")
OFFICE = re.compile(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)?")
CLAIMS_TTL = 2.0
CLAIMS = {"lock": threading.Lock(), "held": {}, "busy": set()}


def agent(name: object) -> str:
    if not isinstance(name, str):
        return ""
    text = name.strip()
    noted = NOTE.fullmatch(text)
    if noted and not subagent(text):
        text = noted.group(1)
    if text.lower().endswith(SESSION):
        return text[: -len(SESSION)].strip()
    return text


def subagent(name: str) -> bool:
    return name.lower().startswith("subagent")


def canonical_agent(worker: object, known: Iterable[str]) -> str:
    """Args:
        worker: a register worker, free text such as "Main (session af1817ec)",
            "Skills session (robot)" or "subagent general-purpose (opus) for
            Main 2.0".
        known: the agent names known for sure: office holders, the stored
            agent order.

    Returns:
        The one agent the text stands for, read from its part before ";" and
        its first part of " + " that is no subagent: a subagent or a bare
        session id counts for the known agent it names ("for X",
        "session <id> (X)"); any other text for the first known of itself,
        itself without its note in parentheses, and agent() of it, else for
        agent() of it. UNASSIGNED when the text names no agent.
    """
    names = set(known)
    text = worker.split(";", 1)[0].strip() if isinstance(worker, str) else ""
    parts = [part.strip() for part in text.split(" + ")]
    text = next((part for part in parts if not subagent(part)), parts[0])
    session = SESSION_OF.fullmatch(text)
    if subagent(text) or session:
        parent = session.group(1) if session else next(iter(PARENT.findall(text)), None)
        named = canonical_agent(parent, names) if parent else UNASSIGNED
        return named if named in names else UNASSIGNED
    noted = NOTE.fullmatch(text)
    candidates = [text, noted.group(1) if noted else text, agent(text)]
    found = next((name for name in candidates if name in names), candidates[-1])
    return found if found and found != "-" else UNASSIGNED


def canonical_agents(workers: Iterable[str], known: Iterable[str]) -> dict[str, str]:
    """Args:
        workers: register workers.
        known: the agent names known for sure, as canonical_agent() takes them.

    Returns:
        canonical_agent() of each worker, its subagents and sessions resolved
        against known and the agents the other workers name directly.
    """
    listed = list(dict.fromkeys(workers))
    sure = set(known)
    first = {worker: canonical_agent(worker, sure) for worker in listed}
    names = {*sure, *(name for name in first.values() if name != UNASSIGNED)}
    return {worker: canonical_agent(worker, names) for worker in listed}


def ordered(names: set[str]) -> list[str]:
    return sorted(names, key=lambda name: (name.lower(), name))


def kind(row: dict, names: list[str]) -> str:
    """Args:
        row: a news.jsonl row; rows without the version mark predate the
            split of radio and post and keep their old meaning.
        names: the addressees of the row.

    Returns:
        One of CLASSES or RECEIPT, the same reading as radio.py's kind().
    """
    cls = row.get("class")
    if row.get("v") == VERSION and cls in (*CLASSES, RECEIPT):
        return cls
    if cls in ALARMS:
        return cls
    text = row.get("text")
    for prefix, alarm in PREFIXES:
        if cls is None and isinstance(text, str) and text.lstrip().startswith(prefix):
            return alarm
    if cls == "direct" or (cls != "broadcast" and names):
        return "call" if row.get("wake") else "post"
    return "newsletter"


def radio_row(row: dict, ts: float) -> dict:
    """Returns:
        {ts, from, to, class, text} of a news.jsonl row, and principal: true
        for one an external principal sent (requirement 318).
    """
    to = row.get("to")
    names = [name for name in map(agent, to) if name] if isinstance(to, list) else []
    return {"ts": ts, "from": agent(row.get("from")), "to": names, "class": kind(row, names), "text": shown(row.get("text")), **({"principal": True} if row.get("principal") else {})}


def radio_rows(rows: list[dict], begin: float, end: float) -> list[dict]:
    found = [radio_row(row, ts) for row in rows if (ts := epoch(row.get("ts"))) is not None and begin <= ts <= end]
    return sorted(found, key=lambda row: row["ts"])[-RADIO_LIMIT:]


def message_rows(rows: list[dict], begin: float, end: float) -> list[dict]:
    """Returns:
        radio_rows() without the receipts, which only feed the acks of their
        call.
    """
    return [row for row in radio_rows(rows, begin, end) if row["class"] != RECEIPT]


def office_kind(office: str) -> tuple[str, str, str]:
    """Args:
        office: an office of one or two segments.

    Returns:
        (kind, dimension, line): kind is chair, line for <dimension>/<line>,
        work or cluster for their groups, other for any other single
        segment; dimension and line are empty unless the kind is line.
    """
    head, _, rest = office.partition("/")
    if office == CHAIR_OFFICE:
        return "chair", "", ""
    if not rest:
        return "other", "", ""
    if head in GROUPS:
        return head, "", ""
    return "line", head, rest


def claim_row(office: str, data: dict) -> dict:
    name = data.get("name")
    kind, dimension, line = office_kind(office)
    return {
        "office": office,
        "kind": kind,
        "dimension": dimension,
        "line": line,
        "agent": agent(name),
        "address": name.strip() if isinstance(name, str) else "",
        "session": shown(data.get("session")),
        "runtime": shown(data.get("runtime")),
        "since": shown(data.get("since")),
        "beat": epoch(data.get("beat")),
        "work": shown(data.get("work")),
    }


def read_claims(council: Path) -> list[dict]:
    """Args:
        council: the council directory.

    Returns:
        Its claims as scan_claims() lists them, at most CLAIMS_TTL seconds
        old; while one caller rescans, the others get the previous list
        instead of scanning too, since a scan walks every second-level
        directory and stalls behind busy request threads.
    """
    key, now = str(council), time.monotonic()
    with CLAIMS["lock"]:
        held = CLAIMS["held"].get(key)
        if held is not None and CLAIMS_TTL > 0 and (now - held[0] < CLAIMS_TTL or key in CLAIMS["busy"]):
            return [dict(row) for row in held[1]]
        CLAIMS["busy"].add(key)
    try:
        found = scan_claims(council)
        with CLAIMS["lock"]:
            CLAIMS["held"][key] = (time.monotonic(), found)
    finally:
        with CLAIMS["lock"]:
            CLAIMS["busy"].discard(key)
    return [dict(row) for row in found]


def scan_claims(council: Path) -> list[dict]:
    found = []
    for pattern in CLAIM_FILES:
        for path in council.glob(pattern):
            office = path.parent.relative_to(council).as_posix()
            data = read_json(path)
            if OFFICE.fullmatch(office) and isinstance(data, dict):
                found.append(claim_row(office, data))
    return sorted(found, key=lambda row: row["office"])


def sessions(claims: list[dict]) -> dict[str, str]:
    return {claim["session"]: claim["agent"] for claim in claims if claim["agent"] and claim["session"] != "-"}


def home(workdir: object, homes: dict[str, str]) -> str:
    if not isinstance(workdir, str):
        return ""
    matches = [path for path in homes if workdir == path or workdir.startswith(f"{path}/")]
    return homes[max(matches, key=len)] if matches else ""


def grants(rows: list[dict], window: tuple[float, float], claims: list[dict], tasks: dict[str, dict]) -> list[dict]:
    begin, end = window
    homes = {}
    for claim in claims:
        workdir = tasks.get(claim["office"], {}).get("workdir")
        if claim["agent"] and isinstance(workdir, str) and workdir.rstrip("/"):
            homes[workdir.rstrip("/")] = claim["agent"]
    found = []
    for row in rows:
        start = epoch(row.get("start"))
        holder = home(row.get("workdir"), homes)
        if start is not None and begin <= start <= end and holder:
            found.append({"ts": start, "to": holder, "kind": shown(row.get("kind")), "id": shown(row.get("id"))})
    return found[-GRANT_LIMIT:]


def night_mode(council: Path) -> str:
    """Args:
        council: the council directory; night.json in it may still hold a
            mode from before the rename, read as its successor.

    Returns:
        One of MODES, or day.
    """
    data = read_json(council / "night.json")
    mode = data.get("mode") if isinstance(data, dict) else None
    if isinstance(mode, str):
        mode = RENAMED_MODES.get(mode, mode)
    return mode if mode in MODES else "day"


def night_parts(council: Path) -> dict[str, str]:
    """Args:
        council: the council directory with night.json.

    Returns:
        Per session the part that differs from night_mode: drain or suspend
        for one set alone, day for the active and the resumed sessions while
        a mode holds.
    """
    data = read_json(council / "night.json")
    if not isinstance(data, dict):
        return {}
    resumed = data.get("resumed", data.get("awake"))
    working = [data.get("active"), *(resumed if isinstance(resumed, list) else [])]
    parts = {sid: "day" for sid in working if isinstance(sid, str)} if night_mode(council) != "day" else {}
    alone = data.get("parts")
    return {**parts, **({sid: mode for sid, mode in alone.items() if mode in MODES} if isinstance(alone, dict) else {})}


def silence_of(council: Path, now: float) -> dict | None:
    data = read_json(council / "radio-silence.json")
    if not isinstance(data, dict):
        return None
    until = epoch(data.get("until"))
    if until is None or until <= now:
        return None
    return {"by": shown(data.get("by")), "text": shown(data.get("text")), "until": until}
