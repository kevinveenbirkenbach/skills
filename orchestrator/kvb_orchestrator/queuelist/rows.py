from __future__ import annotations

import json
import math
import re

from ..tasks import QUEUE_SHOWN, TEXT_SHOWN, job_title, prio_of, row_title

TRACE_SHOWN = 20
POSITION_SHOWN = 32
CLASSES = ("hotfix", "fix", "feature", "main")
STATUSES = ("waiting", "active")
RESOURCES = ("cpu_percent", "ram_bytes", "disk_bytes")
PROFILE_MODE = re.compile(r"(?![- ])[A-Za-z0-9 _-]{1,32}(?<! )")
RING_KEYS = {"colour": str, "style": str, "width": int}
LADDER_STEP = re.compile(r"[a-z_]{1,16}")
STAYS = ("docker", "sandbox", "session")
VALUE_FIELDS = ("cpu", "ram", "disk", "slots", "cores_min", "cores_max")
CORE_COUNTS = ("granted", "online")
OVERRIDE_KEYS = ("id", "scope", "repository", "job", "field", "by")
LAYER_NAMES = ("branch", "repository", "subkind", "kind")
ETA_SOURCES = ("own", "own-few", "kind", "all")
TIMING_AMOUNTS = ("enqueued", "granted", "start_eta_s", "run_s")
PRIORITY_MODES = ("absolute", "flexible", "normal")
RULE_SCOPES = ("agent", "kind", "subkind")


def amount(value: object) -> float | None:
    """Returns:
        The value as a float, None for anything but a finite number from 0
        on, an integer no float can hold included.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def text(value: object) -> str:
    return value[:TEXT_SHOWN] if isinstance(value, str) else ""


def position_of(value: object) -> int | str | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return value[:POSITION_SHOWN] if isinstance(value, str) and value else None


def steps_of(value: object) -> list[str]:
    return [step[:TEXT_SHOWN] for step in value[:TRACE_SHOWN] if isinstance(step, str)] if isinstance(value, list) else []


def bounded(value: object) -> str | None:
    return value if isinstance(value, str) and len(value) <= TEXT_SHOWN else None


def score_of(value: object) -> float | None:
    return amount(value.get("score") if isinstance(value, dict) else value)


def resources_of(value: dict) -> dict:
    """Returns:
        {cpu_percent, ram_bytes, disk_bytes} of value, each amount() or
        None.
    """
    return {key: amount(value.get(key)) for key in RESOURCES}


def override_of(raw: object) -> dict | None:
    """Returns:
        An override record of queue.py (requirement 270) as the board shows
        it: OVERRIDE_KEYS as bounded texts or None, value an amount(),
        expires an amount() or None for a permanent one; None for anything
        else.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or amount(raw.get("value")) is None:
        return None
    return {**{key: bounded(raw.get(key)) for key in OVERRIDE_KEYS}, "value": amount(raw["value"]), "expires": amount(raw.get("expires"))}


def learning_of(raw: object) -> dict | None:
    """Returns:
        The learning of a `queue.py list --json` row (requirement 270):
        source one of LAYER_NAMES or None, subkind a bounded text or None,
        cores {granted, online: amount() or None}, values {cpu, ram, disk,
        slots, cores_min, cores_max: {learned, effective: amount() or None,
        override: override_of()}}; None for a row without one.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("values"), dict):
        return None
    values = {field: raw["values"].get(field) if isinstance(raw["values"].get(field), dict) else {} for field in VALUE_FIELDS}
    counts = raw.get("cores") if isinstance(raw.get("cores"), dict) else {}
    return {
        "source": raw.get("source") if raw.get("source") in LAYER_NAMES else None,
        "subkind": bounded(raw.get("subkind")),
        "cores": {key: amount(counts.get(key)) for key in CORE_COUNTS},
        "values": {field: {"learned": amount(value.get("learned")), "effective": amount(value.get("effective")), "override": override_of(value.get("override"))}
                   for field, value in values.items()},
    }


def timing_of(raw: dict) -> dict:
    """Returns:
        The times of a `queue.py list --json` row (requirement 248): each
        of TIMING_AMOUNTS an amount() or None, eta_source one of
        ETA_SOURCES or None.
    """
    source = raw.get("eta_source")
    return {**{key: amount(raw.get(key)) for key in TIMING_AMOUNTS}, "eta_source": source if source in ETA_SOURCES else None}


def mode_name(raw: object) -> bool:
    return isinstance(raw, str) and (raw in PRIORITY_MODES or bool(PROFILE_MODE.fullmatch(raw)))


def ring_of(raw: object) -> dict | None:
    """Returns:
        A profile's ring {colour, style, width} with each field of its type
        in RING_KEYS, None for anything else (requirement 285 decision 11).
    """
    if not isinstance(raw, dict) or not all(isinstance(raw.get(key), kind) and not isinstance(raw.get(key), bool) for key, kind in RING_KEYS.items()):
        return None
    return {key: raw[key] if kind is int else raw[key][:TEXT_SHOWN] for key, kind in RING_KEYS.items()}


def priority_of(raw: object) -> dict | None:
    """Returns:
        The priority of a `queue.py list --json` row (requirement 285):
        {mode, rule, ring?}, mode a profile name (mode_name()), rule the
        deciding rule as a bounded text ("job" for the job's own mode) or
        None, ring the profile's ring_of() when it names one; None for
        anything else.
    """
    if not isinstance(raw, dict) or not mode_name(raw.get("mode")):
        return None
    ring = ring_of(raw.get("ring"))
    return {"mode": raw["mode"], "rule": bounded(raw.get("rule")), **({"ring": ring} if ring else {})}


def rule_of(raw: object) -> dict | None:
    """Returns:
        One rule of `queue.py priority list --json` (requirement 285):
        {agent, kind, subkind, mode}, each scope a bounded text or None, at
        least one of them a text, mode a profile name (mode_name()); None
        for anything else.
    """
    if not isinstance(raw, dict) or not mode_name(raw.get("mode")):
        return None
    scopes = {scope: bounded(raw.get(scope)) or None for scope in RULE_SCOPES}
    return {**scopes, "mode": raw["mode"]} if any(scopes.values()) else None


def rules_of(stdout: str | None) -> list[dict] | None:
    """Returns:
        rule_of() of every rule `queue.py priority list --json` printed, a
        list or an object holding it under rules, malformed ones dropped;
        None while it printed no such list.
    """
    data = None if stdout is None else parsed(stdout)
    rows = data.get("rules") if isinstance(data, dict) else data
    return [rule for rule in map(rule_of, rows) if rule is not None] if isinstance(rows, list) else None


def words(value: object) -> str | None:
    return value[:TEXT_SHOWN] if isinstance(value, str) else None


def resources_named(value: object) -> dict | None:
    return resources_of(value) if isinstance(value, dict) else None


def step_of(value: object) -> str | None:
    return value if isinstance(value, str) and LADDER_STEP.fullmatch(value) else None


def pinned(value: object) -> bool | None:
    return True if value is True else None


def place_of(value: object) -> dict | None:
    """Returns:
        {"layer", "text"}: which layer of the register's order placed the
        task of the job, and what each says of it (requirement 380); None for
        anything else.
    """
    if not isinstance(value, dict) or step_of(value.get("layer")) is None or words(value.get("text")) is None:
        return None
    return {"layer": value["layer"], "text": words(value["text"])}


OPTIONAL_FIELDS = {
    "cmd": words,
    "workdir": words,
    "need_gb": amount,
    "log": lambda value: words(value) or None,
    "needs": resources_named,
    "free": resources_named,
    "jump": pinned,
    "barrier": pinned,
    "lane": pinned,
    "need_stated": pinned,
    "learning": learning_of,
    "outside_cpu": amount,
    "priority": priority_of,
    "ladder_step": step_of,
    "place": place_of,
    "waits_past_minutes": amount,
    "p85_s": amount,
    "p95_s": amount,
}


def optional_of(raw: dict) -> dict:
    """Returns:
        The fields queue_job() shows only for a row that names them.
    """
    found = {key: value for key, read in OPTIONAL_FIELDS.items() if (value := read(raw.get(key))) is not None}
    if isinstance(raw.get("moved"), str):
        found["moved"] = bounded(raw["moved"])
    if isinstance(raw.get("pause"), dict):
        found["paused"] = True
    if "enqueued" in raw:
        found.update(timing_of(raw))
    if "stays" in raw and raw["stays"] in (None, *STAYS):
        found.update({"stays": raw["stays"], "alone": raw.get("alone") is True})
    return found


def queue_job(raw: object) -> dict | None:
    """Args:
        raw: one row of `queue.py list --json`.

    Returns:
        The row as the board shows it, each field of one type and bounded:
        position an int or a word such as run, class one of CLASSES, prio an
        int, wsjf (a number or {"score"}), waited_s and eta_s non-negative
        numbers, status one of STATUSES, each else None; trace at most
        TRACE_SHOWN strings; agent falls back to name; title, job_title(),
        else tasks.row_title() of a hub row or Docker slot (279, 284), only
        when that leaves text, cmd only for a row naming its held
        command (queue.py before 130 names neither); override true only
        for a row queue.py marked overridden; workdir, need_gb and log
        (215) only for a row naming them; moved, the id a `queue.py move`
        placed it before, and needs and free (240), resources_of() each,
        only for a row naming them; jump and barrier, true, only for a row
        queue.py pinned so (265), lane, true, for one that runs in the lane
        for short jobs (454); need_stated, true, for a hub row that states
        its disk need (476); learning (270) only for a row naming it
        (learning_of()); outside_cpu (259), the host CPU outside the
        queue, only for a row naming it as an amount(); timing_of() (248)
        only for a row naming enqueued; priority (285) only for a row
        naming one (priority_of()); p85_s and p95_s (316) only as amount();
        place (380) only for a row naming one (place_of());
        waits_past_minutes, the limit a job waited past, only as amount();
        stays, one of STAYS or None for a job that goes on without its
        session, and alone, whether that session is gone (475), only for a
        row naming stays.
        None for a row without a string id.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    klass = bounded(raw.get("class"))
    title = job_title(raw.get("title")) or row_title(text(raw.get("cmd")), text(raw.get("task")))
    return {
        "position": position_of(raw.get("position")),
        "id": raw["id"][:TEXT_SHOWN],
        "kind": text(raw.get("kind")),
        "task": bounded(raw.get("task")),
        "session": text(raw.get("session")),
        "agent": text(raw.get("agent", raw.get("name"))),
        **({"title": title} if title else {}),
        "class": klass if klass in CLASSES else None,
        "prio": prio_of(raw),
        "wsjf": score_of(raw.get("wsjf")),
        "waited_s": amount(raw.get("waited_s")),
        "eta_s": amount(raw.get("eta_s")),
        "reason": text(raw.get("reason")),
        "trace": steps_of(raw.get("trace")),
        "status": raw["status"] if raw.get("status") in STATUSES else None,
        "override": raw.get("override") is True,
        **optional_of(raw),
    }


def lines_of(stdout: str) -> list | None:
    try:
        return [json.loads(line) for line in stdout.splitlines() if line.strip()] or None
    except (ValueError, RecursionError):
        return None


def parsed(stdout: str) -> object:
    try:
        return json.loads(stdout)
    except (ValueError, RecursionError):
        return lines_of(stdout)


def rows_of(stdout: str) -> list | None:
    data = parsed(stdout)
    if isinstance(data, dict):
        data = data.get("entries") if "entries" in data else [data] if "id" in data else None
    return data if isinstance(data, list) else None


def queue_jobs(stdout: str) -> list[dict] | None:
    """Args:
        stdout: what `queue.py list --json` printed: a JSON list of rows,
            an object holding them under entries, or one row object per
            line.

    Returns:
        queue_job() of each row in grant order, each id once, at most
        QUEUE_SHOWN; None when the output holds no such rows.
    """
    rows = rows_of(stdout)
    if rows is None:
        return None
    found: dict[str, dict] = {}
    for job in map(queue_job, rows):
        if job is not None and job["id"] not in found:
            found[job["id"]] = job
    return list(found.values())[:QUEUE_SHOWN]
