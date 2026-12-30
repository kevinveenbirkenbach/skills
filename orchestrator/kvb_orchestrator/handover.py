from __future__ import annotations

import re

from .assisting import shown_output
from .errors import ToolError
from .fields import visible
from .records import digest, shown
from .signed import signing

ROW_KEYS = ("slug", "command", "dir", "reason")
CHECK = "manual"
ROW_KIND = "operator"
MARK = "{review}"
PLACEHOLDER = "0" * 16
HANDED = "handed"
DONE = "done"
APPROVAL_EXPIRED = "approval_expired"
LAPSE_SHOWN = ("", "queued", HANDED)
SOURCES = ("review", "decision")
COMMITTED = re.compile(r"^committed ([0-9a-f]{7,64})\b", re.MULTILINE)
TAIL_LINES = 6
DONE_KEPT = 120
RETRY_ROUTE = "/api/match/retry"
RETRY_SIGN_ROUTE = "/api/match/retry/sign"
RETRY_ACTIONS = {RETRY_ROUTE: "retry_run", RETRY_SIGN_ROUTE: "sign_retry"}


def row_spec(raw: object) -> dict:
    """Args:
        raw: the row argument of review_request.

    Returns:
        slug, command, dir and reason as given, and check (CHECK unless
        given).

    Raises:
        ToolError for anything but an object of those texts.
    """
    allowed = {*ROW_KEYS, "check"}
    texts = isinstance(raw, dict) and set(raw) <= allowed and all(isinstance(raw.get(key), str) and raw[key].strip() for key in ROW_KEYS)
    if not texts or not isinstance(raw.get("check", CHECK), str):
        raise ToolError("row must be an object of slug, command, dir and reason as text, and optionally check")
    return {**{key: raw[key] for key in ROW_KEYS}, "check": raw.get("check", CHECK)}


def option_keys(option: dict, bindable: bool) -> tuple[str, ...]:
    """Returns:
        The keys option may carry: label and description, and of preview and
        (where bindable) row those it holds.
    """
    return ("label", "description", *(name for name in ("preview", *(("row",) if bindable else ())) if name in option))


def row_of(option: dict) -> dict:
    """Returns:
        {"row": row_spec()} of the row option binds, checked visible;
        empty for an option without one.
    """
    if "row" not in option:
        return {}
    row = row_spec(option["row"])
    visible({name: row[name] for name in ROW_KEYS})
    return {"row": row}


def add_args(spec: dict, source: str, session: str, sid: str, dry: bool) -> list[str]:
    """Args:
        spec: a row_spec().
        source: the card id (SOURCES) that hands the row over; its id
            replaces MARK in the command, and operator.py takes it as the
            --handover marker a commit row needs (383).
        session: the requesting agent, the row's adder; empty for none.
        sid: that agent's session id, stored as the row's session so its
            outcome reaches the session; empty when the request named none.
        dry: whether operator.py only checks the row.

    Returns:
        The operator.py arguments that add the row, under the queue kind
        ROW_KIND (requirement 279).
    """
    args = ["add", spec["slug"], "--dir", spec["dir"], "--command", spec["command"].replace(MARK, source.partition(":")[2]), "--reason", spec["reason"], "--check", spec["check"], "--kind", ROW_KIND, "--handover", source]
    return [*args, *(["--session", session] if session else []), *(["--sid", sid] if session and sid else []), *(["--dry-run"] if dry else [])]


def handed_row(spec: dict, source_id: str) -> dict:
    """Args:
        spec: a row_spec() of a review or of a decision option.
        source_id: the id of that review or decision, which replaces MARK.

    Returns:
        task, command and directory of the row the approval hands over.
    """
    return {"task": f"operator/{spec['slug']}", "command": spec["command"].replace(MARK, source_id), "directory": spec["dir"]}


def handover_item(source: str, spec: dict) -> dict:
    """Args:
        source: the card id (SOURCES) of the approved review or the picked
            decision.
        spec: the row_spec() it binds.

    Returns:
        The batch item that approves the handed_row() together with its
        source under the same passkey signature; settling it adds the row
        first.
    """
    row = handed_row(spec, source.partition(":")[2])
    signed = signing.operator_item(row["task"], row["command"], row["directory"])
    return {"kind": "operator", "id": row["task"], "verb": "approve", "label": "", "sha256": digest(row["command"]), "title": shown(row["command"])[:200], "gate": "",
            "signed": signed, "note": None, "handover": source}


def signed_parts(item: dict) -> list[dict]:
    """Returns:
        What the approval of the batch item must list: its own signed item
        and, for the command of an operator row, the payload its card
        showed, "" for none, so the runner tells a command without a
        payload from one whose payload was taken away.
    """
    signed = item["signed"]
    if signed is None:
        return item.get("bound", [])
    runs = signed["kind"] == "operator" and item["verb"] == "approve"
    return [signed, *(item.get("bound") or ([signing.match_item(f"operator:{item['id']}", "")] if runs else []))]


def signed_of(items: list[dict]) -> list[dict]:
    """Returns:
        Every item the approval of items must list: signed_parts() of each.
    """
    return [entry for item in items for entry in signed_parts(item)]


def shown_options(decision_id: str, options: list[dict]) -> list[dict]:
    """Returns:
        The options of a decision as the page shows and signs them: a bound
        option carries handover, the handed_row() its pick adds, in place of
        its row_spec().
    """
    return [{**{key: value for key, value in option.items() if key != "row"}, **({"handover": handed_row(option["row"], decision_id)} if option.get("row") else {})} for option in options]


def progress_of(job: dict) -> dict:
    """Args:
        job: the latest hub job of a handed-over row (its source set).

    Returns:
        What the approved card's stamp shows of the run: its source card,
        job id, start and end, exit code, the result words (the commit an
        approval.py commit printed, else the exit) and, of a failed run
        only, the last TAIL_LINES lines of its output masked by
        shown_output() (280), since /api/match serves every local agent.
    """
    output = job.get("output") or ""
    committed = COMMITTED.search(output)
    result = f"committed {committed.group(1)[:12]}" if committed else f"exit {job['code']}" if job.get("code") is not None else ""
    tail = "\n".join(shown_output(output).splitlines()[-TAIL_LINES:]) if job.get("status") == "failed" else ""
    return {"source": job["source"], "job": job["id"], "started": job.get("started"), "finished": job.get("finished"), "code": job.get("code"), "result": result, "tail": tail}


def latest_handed(jobs: list[dict]) -> dict[str, dict]:
    """Returns:
        Per task its newest job, where a handover queued it (its source
        set); a task whose newest job is no handover's is left out, so a
        later run of the slug never shows under an older approved card.
    """
    latest: dict[str, dict] = {}
    for job in sorted(jobs, key=lambda job: job["created_ts"]):
        latest[job["task"]] = job
    return {task: job for task, job in latest.items() if job.get("source")}


def done_recently(job: dict, now: float) -> bool:
    return job["status"] == "done" and isinstance(job.get("finished"), int | float) and now - job["finished"] <= DONE_KEPT


def handed_kind(row: dict, kind: str, approved: set[str]) -> str:
    """Args:
        row: an open operator row.
        kind: its row_blocked_kind().
        approved: the ids of the approved reviews.

    Returns:
        HANDED for a queued row whose verify steps name only approved
        reviews: the approved commit card waiting for its row; else kind.
    """
    reviews = signing.verified_reviews(row["command"])
    return HANDED if kind == "queued" and reviews and set(reviews) <= approved else kind


def lapsed_kind(kind: str, lapsed: list[str]) -> str:
    """Args:
        kind: a row's handed_kind().
        lapsed: the approved reviews its verify steps check whose proof has
            expired (records.linked_status() expired).

    Returns:
        APPROVAL_EXPIRED (172) for a row free to run, queued or handed over
        while one of them has lapsed, since its run would skip it; else
        kind, a running, failed, waiting or CLI only row keeping its own.
    """
    return APPROVAL_EXPIRED if lapsed and kind in LAPSE_SHOWN else kind


def lapsed_words(lapsed: list[str]) -> str:
    """Returns:
        Why a lapsed_kind() row is greyed: the reviews to approve again in
        the hub before it runs.
    """
    return f"Approval expired: re-approve review {', '.join(lapsed)} in the hub, then run the row; a run now skips it."
