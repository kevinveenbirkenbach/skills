from __future__ import annotations

import sys
import time
from collections.abc import Callable

from .assisting import KIND as ASSIST_KIND
from .assisting import shown_output
from .errors import Conflict, Missing, ToolError
from .fields import bounded, decode, expect, field
from .frozen import derived
from .needsyou import NEEDS_YOU, cli_of, needs_of, prompts
from .payloads import claimable
from .records import epoch, iso_epoch, newest_of
from .register import (
    OPERATOR,
    REGISTER,
    is_open,
    not_installed,
    operator_rows,
    read_register,
    runnable,
)
from .rowends import word_args
from .signed import agentlines, agentstart, notes, operator_signed, rowneed, signing
from .skill_scripts import OPERATOR_SCRIPT

JOB_OPEN = ("queued", "running")
ARCHIVED_AFTER = 7 * 86400
RUN_OUTPUT = 64 << 10
CONSOLE = ("id", "status", "code", "output", "created_ts", "started", "finished")
TASK_JOB = "task"
GATE_JOB = "gate"
QUEUE_JOB = "queue"
SCHEDULE_JOB = "schedule"
PRUNE_JOB = signing.PRUNE_KIND
NOTES_JOB = notes.KIND
LINES_JOB = agentlines.KIND
GITHUB_JOB = signing.GITHUB_KIND
SOURCE_JOB = "source"
CHANGES = (TASK_JOB, GATE_JOB, QUEUE_JOB, SCHEDULE_JOB, PRUNE_JOB, NOTES_JOB, LINES_JOB, GITHUB_JOB, SOURCE_JOB)
AGENT_JOB = agentstart.KIND
CLOUD_JOB = "cloud-answer"
CLOUD_ORDER = "cloud-order"
CLOUD_MESSAGE = "cloud-message"
CLOUD_REPLY = "cloud-reply"
ROWLESS = (*CHANGES, AGENT_JOB, CLOUD_JOB, CLOUD_ORDER, CLOUD_MESSAGE, CLOUD_REPLY)
ARGV_LIMIT = 100
ARGV_KEYS = ("kind", "argv")
UNRUNNABLE = "The hub runner needs a command and an absolute directory, and this row lacks one; run it with operator.py run in a terminal."
TERMINAL = "terminal"
WAITING = "waiting"
MISSED = "missed"
FAILED = "failed"
TERMINAL_ONLY = "Blocked in CLI: the command asks for a password the hub cannot show; run it with operator.py run in your terminal."
HANDED_TO_CLI = "Blocked in CLI: the hub runner cancelled it, as {why}; copy its command and run it with operator.py run in your terminal."
NOT_INSTALLED = "not installed yet"
NOT_INSTALLED_WORDS = "Operator script {name} is not installed yet: approve its commit, then run the install card; add this row again afterwards."
RESTARTED = "the runner restarted while this job ran; run the row again"
LAPSED = "the approval ran out while the row waited for a place; approve it again"
UNSHOWN = "refused: it was approved before the hub was updated, when no job said what its card showed; approve its card again"
REFUSED_LIMIT = 300
OWNER_TOLD = "owner_told"
UNTOLD = {"status": "refused", OWNER_TOLD: False}
TOLD_SINCE = "told_since"
RESTART_DOCKER = signing.DOCKER_SCOPE
CLI_FIELD = "cli"
CLI = "cli"
HUB_SOURCE = "gui"
ROW_QUEUE = ("queue_kind", "session")
ROW_QUEUE_LIMIT = 128
REPORT_KEYS = ("output", "code", "refused")
REPORT_EXTRAS = ("checked", NEEDS_YOU, "cli")
PROMPT_WORDS = {prompts.DEVICE: "a browser or device login", prompts.CONFIRM: "a yes or no answer", prompts.ENTER: "Enter", prompts.SECRET: "a password"}


def runner_job(job: dict) -> dict:
    """Returns:
        What the runner claims: an operator command, with shown, the files
        or the merge its card showed (signed_evidence()) or null, or a task or gate change with kind
        and argv, and not_before when the signed item holds it back until
        then, a GitHub job its card's signed items, an agent start (324) its
        signed item and prompt, an order or answer to cloud agents (423, 435)
        its signed item; an older runner refuses each kind it does not know.
    """
    change = {"kind": job["kind"], "argv": job["argv"]} if job.get("kind") in CHANGES else {}
    change = {**change, "items": job.get("items")} if job.get("kind") in (GITHUB_JOB, SOURCE_JOB) else change
    change = {"kind": ASSIST_KIND, **{key: job[key] for key in ("harness", "model", "prompt")}} if job.get("kind") == ASSIST_KIND else change
    change = {"kind": AGENT_JOB, "item": job["item"], "prompt": job["prompt"]} if job.get("kind") == AGENT_JOB else change
    change = {"kind": job["kind"], "item": job["item"]} if job.get("kind") in (CLOUD_JOB, CLOUD_ORDER, CLOUD_REPLY) else change
    change = {"kind": CLOUD_MESSAGE, "message": job["message"]} if job.get("kind") == CLOUD_MESSAGE else change
    shown = {"shown": job["shown"]} if "shown" in job and not job.get("kind") else {}
    held = {"not_before": job["not_before"]} if job.get("not_before") is not None else {}
    queued = {key: job[key] for key in (*ROW_QUEUE, rowneed.NEED) if job.get(key) not in (None, "")}
    return {**{key: job[key] for key in ("id", "task", "command", "directory", "sha256")}, **change, **shown, **held, **queued, "proof": job.get("proof")}


def row_queue(entry: dict) -> dict:
    """Args:
        entry: the register row of an operator command.

    Returns:
        What the runner holds the row in the queue under (requirement 279):
        queue_kind, the kind operator.py add stored, and session, the first
        session id its adders left; and adding, the id of this adding of the
        row, which close_row() names; each only when it is a text of at most
        ROW_QUEUE_LIMIT characters; and need_gb, its rowneed.stated(), only
        when it states one.
    """
    sessions = entry.get("sessions")
    session = next((sid for sid in sessions.values() if isinstance(sid, str)), None) if isinstance(sessions, dict) else None
    found = {"queue_kind": entry.get("queue_kind"), "session": session, "adding": entry.get("adding")}
    need = rowneed.stated(entry)
    named = {key: value for key, value in found.items() if isinstance(value, str) and value and len(value) <= ROW_QUEUE_LIMIT}
    return named if need is None else {**named, rowneed.NEED: need}


def queue_waits(listed: list[dict] | None) -> dict[str, dict]:
    """Args:
        listed: queue_order.queue_jobs() of `queue.py list --json`, None
            without them.

    Returns:
        Per task its first waiting queue job, {position, waited_s, reason}.
    """
    waits: dict[str, dict] = {}
    for job in listed or []:
        if job.get("status") == "waiting" and job.get("task") and job["task"] not in waits:
            waits[job["task"]] = {key: job.get(key) for key in ("position", "waited_s", "reason")}
    return waits


def queue_words(wait: dict, started: float | None, now: float) -> str:
    place = f" at position {wait['position']}" if wait.get("position") is not None else ""
    why = f" ({wait['reason']})" if wait.get("reason") else ""
    return f"Waits in the queue{place} for {minutes_since(started, now)} min{why}; it starts when the queue grants it, and its result comes in Waits on Operator."


def argv_items(raw: object, item_of: Callable[[object], dict], noun: str) -> list[dict]:
    """Args:
        raw: the page's items, each {"kind", "argv"}; the staged changes go
            under one passkey assertion.
        item_of: the signed item of an argv, raising signing.Refused for an
            argv of another shape.
        noun: what one change is, for the errors.

    Returns:
        The distinct signed items, one per change, in page order.
    """
    if not isinstance(raw, list) or not 1 <= len(raw) <= ARGV_LIMIT:
        raise ToolError(f"items must be a list of 1 to {ARGV_LIMIT} {noun}s")
    signed: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ToolError("every item must be an object with kind and argv")
        expect(entry, ARGV_KEYS)
        try:
            item = item_of(entry["argv"])
        except signing.Refused as error:
            raise ToolError(f"{noun}: {error}") from None
        if item in signed:
            raise ToolError("items must be distinct")
        signed.append(item)
    return signed


def console_of(job: dict | None) -> dict | None:
    return None if job is None else {**{key: job[key] for key in CONSOLE}, "output": shown_output(job["output"]), NEEDS_YOU: job.get(NEEDS_YOU) if job["status"] == "running" else None}


def needs_words(needs: dict, now: float) -> str:
    """Returns:
        Why a parked row waits (requirement 277): what its command asks of
        the operator, its prompt line and when it goes to the CLI.
    """
    left = f" It goes to the CLI in {max(0, round((needs['until'] - now) / 60))} min without your input." if needs.get("until") else ""
    return f"Needs you: the command waits for {PROMPT_WORDS[needs['kind']]} ({needs['prompt']}); the ✋ stamp opens what it needs.{left}"


def minutes_since(ts: float | None, now: float) -> int:
    return max(0, round((now - (ts or now)) / 60))


def blocked_reasons(jobs: list[dict], now: float, waits: dict[str, dict] | None = None) -> dict[str, str]:
    """Args:
        jobs: the hub job records, at least every open one.
        waits: queue_waits() of the queue, none when omitted.

    Returns:
        Per task with a queued or running job why its row cannot be run or
        denied now: while its command waits for the operator, needs_words();
        while the runner holds it in the queue and the queue lets it wait,
        its queue position, how long and why (queue_words()); how long the
        runner runs it; or how long it waits for the runner, which claims it
        at its next poll once one of its row threads is free.
    """
    open_jobs = [job for job in jobs if job["status"] in JOB_OPEN]
    reasons = {}
    for job in sorted(open_jobs, key=lambda job: job["created_ts"]):
        wait = (waits or {}).get(job["task"])
        if job["status"] == "running" and isinstance(job.get(NEEDS_YOU), dict):
            reasons[job["task"]] = needs_words(job[NEEDS_YOU], now)
        elif job["status"] == "running" and wait is not None:
            reasons[job["task"]] = queue_words(wait, job["started"], now)
        elif job["status"] == "running":
            reasons[job["task"]] = f"The hub runner runs it for {minutes_since(job['started'], now)} min; its result comes in Waits on Operator."
        else:
            reasons[job["task"]] = f"Queued in the hub runner for {minutes_since(job['created_ts'], now)} min; the runner claims it at its next poll once a row thread is free."
    return reasons


def cli_marks(tasks: dict[str, dict]) -> dict[str, dict]:
    """Args:
        tasks: the register, which agents and the operator's shell write.

    Returns:
        Per open operator row that operator.py run or the shell hook marked
        (field CLI_FIELD, written by the kvb-org-operator climark.py) its
        mark as {"state", "started"}: state queued or running, started in
        epoch seconds, None when unreadable. A mark of source HUB_SOURCE,
        which the hub runner sets on the rows it runs (requirement 263), is
        the hub's own job and no CLI mark.
    """
    marks = {}
    for task, row in tasks.items():
        mark = row.get(CLI_FIELD)
        if is_open(task, row, True) and isinstance(mark, dict) and mark.get("state") in JOB_OPEN and mark.get("source") != HUB_SOURCE:
            marks[task] = {"state": mark["state"], "started": iso_epoch(mark.get("started"))}
    return marks


def cli_fields(task: str, marks: dict[str, dict], hub: set[str]) -> dict:
    """Args:
        task: an open operator row's task.
        marks: cli_marks() of the register.
        hub: the tasks with a queued or running hub job.

    Returns:
        {"blocked_by": CLI, "cli_state", "cli_since"} while only a CLI mark
        holds the task: its state and its start in epoch seconds, which
        every view stamps RUNNING or QUEUED "in CLI" with its age
        (requirement 263); {} otherwise.
    """
    if task not in marks or task in hub:
        return {}
    return {"blocked_by": CLI, "cli_state": marks[task]["state"], "cli_since": marks[task]["started"]}


def cli_reasons(marks: dict[str, dict], now: float) -> dict[str, str]:
    """Args:
        marks: cli_marks() of the register.

    Returns:
        Per marked task why its row cannot be run or denied now: how long it
        runs in CLI or waits there for a queue slot.
    """
    return {
        task: f"Running in CLI for {minutes_since(mark['started'], now)} min, from operator.py run or a pasted command; its result closes the row."
        if mark["state"] == "running" else
        f"Queued in CLI for {minutes_since(mark['started'], now)} min: operator.py run waits for a queue slot and asks again on the grant."
        for task, mark in marks.items()
    }


def blocked_kinds(jobs: list[dict], marks: dict[str, dict]) -> dict[str, str]:
    """Args:
        jobs: the hub job records, at least every open one.
        marks: cli_marks() of the register.

    Returns:
        Per task with a queued or running hub job or CLI mark its kind:
        NEEDS_YOU while a running job's command waits for the operator
        (requirement 277), else running when any of them runs, else queued:
        the stamp of blocked_reasons() and cli_reasons().
    """
    kinds = {task: mark["state"] for task, mark in marks.items()}
    for job in jobs:
        if job["status"] in JOB_OPEN and kinds.get(job["task"]) not in ("running", NEEDS_YOU):
            kinds[job["task"]] = job["status"]
        if job["status"] == "running" and isinstance(job.get(NEEDS_YOU), dict):
            kinds[job["task"]] = NEEDS_YOU
    return kinds


def row_blocked_kind(row: dict, kinds: dict[str, str]) -> str:
    """Args:
        row: an open operator row.
        kinds: blocked_kinds() of the hub jobs and CLI marks.

    Returns:
        The kind of row_blocked(): running, queued, FAILED (172), MISSED,
        WAITING (170), TERMINAL, unrunnable, or "" when the row is not
        blocked.
    """
    if kinds.get(row["task"]):
        return kinds[row["task"]]
    if row.get("failed"):
        return FAILED
    if row.get("missed"):
        return MISSED
    if row.get("waits"):
        return WAITING
    if row.get("terminal"):
        return TERMINAL
    if not_installed(row):
        return NOT_INSTALLED
    return "" if row["check"] == "decision" or runnable(row) else "unrunnable"


def row_blocked_by(row: dict, marks: dict[str, dict], hub: set[str]) -> str:
    """Args:
        row: an open operator row.
        marks: cli_marks() of the register.
        hub: the tasks with a queued or running hub job.

    Returns:
        CLI when only a CLI mark blocks the row, which the card notes as
        "in CLI"; "" otherwise.
    """
    return cli_fields(row["task"], marks, hub).get("blocked_by", "")


def row_blocked(row: dict, reasons: dict[str, str]) -> str:
    """Args:
        row: an open operator row.
        reasons: blocked_reasons() of the hub jobs.

    Returns:
        Why no area can run or deny the row now, "" when one can: its open
        hub job, else the failure of a failed row (172), else the `waits`
        words of a gated row (170), else for a terminal row HANDED_TO_CLI
        with why the runner handed it there (requirement 277) or
        TERMINAL_ONLY, else for an operator script row whose script is not
        installed yet NOT_INSTALLED_WORDS (307), else for a command row
        without a command or an absolute directory UNRUNNABLE; a decision
        row is answered, never run.
    """
    if reasons.get(row["task"]):
        return reasons[row["task"]]
    if row.get("failed"):
        return f"Failed: {row['failed']}. Fix the cause, then add the row again or dismiss it."
    if row.get("waits"):
        return row["waits"]
    if row.get("terminal"):
        return HANDED_TO_CLI.format(why=row["cli_why"]) if row.get("cli_why") else TERMINAL_ONLY
    if not_installed(row):
        return NOT_INSTALLED_WORDS.format(name=row["script"])
    return "" if row["check"] == "decision" or runnable(row) else UNRUNNABLE


def refused_why(output: str) -> str:
    """Args:
        output: what the runner reported with a refused job.

    Returns:
        LAPSED for an approval that ran out, else the first line of output
        without its leading "refused: ", cut at REFUSED_LIMIT.
    """
    line = next((line.strip() for line in output.splitlines() if line.strip()), "the runner gave no reason")
    return LAPSED if line.endswith(signing.EXPIRED) else line.removeprefix("refused: ")[:REFUSED_LIMIT]


def goes_on(job: dict) -> bool:
    """Returns:
        Whether a restart of the runner puts the job back into the queue: a
        stop of cloud agents, whose rest must hear of it without a new
        signature.
    """
    return job.get("kind") == CLOUD_ORDER and job["item"]["action"] == signing.CLOUD_SWITCHES[0]


def long_ended(job: dict, now: float) -> bool:
    """Args:
        job: a hub job record.
        now: the current time in epoch seconds.

    Returns:
        Whether the job ended longer than ARCHIVED_AFTER ago.
    """
    ended = epoch(job.get("finished"))
    return job["status"] not in JOB_OPEN and ended is not None and ended < now - ARCHIVED_AFTER


def still_open(jobs: list[dict]) -> list[dict]:
    return [job for job in jobs if job["status"] in JOB_OPEN]


def open_of(jobs: list[dict]) -> list[dict]:
    """Returns:
        The queued and running ones of jobs, kept with them (derived()).
    """
    return derived(jobs, still_open)


def open_tasks(jobs: list[dict]) -> set[str]:
    return {job["task"] for job in open_of(jobs)}


def newest_consoles(jobs: list[dict]) -> dict[str, dict]:
    """Returns:
        Per task its newest job, where the operator has not dismissed it. A
        job queued before the inbox console carries no dismissed key and
        stays out, so an upgrade does not flood the inbox.
    """
    return {task: job for task, job in newest_of(jobs).items() if job.get("dismissed") is False}


def consoles_of(jobs: list[dict]) -> dict[str, dict]:
    """Returns:
        Per task its newest job, where the operator has not dismissed it,
        kept with jobs (derived()).
    """
    return derived(jobs, newest_consoles)


class Jobs:
    def hub_jobs(self) -> set[str]:
        return open_tasks(self.jobs.rows())

    def cli_rows(self) -> dict[str, dict]:
        return cli_marks(read_register(self.council / REGISTER))

    def open_jobs(self) -> set[str]:
        """Returns:
            The tasks no release or denial may touch now: those with a
            queued or running hub job and those marked in CLI.
        """
        return self.hub_jobs() | set(self.cli_rows())

    def blocked_rows(self, jobs: list[dict], marks: dict[str, dict], now: float) -> dict[str, str]:
        """Args:
            jobs: one read of the hub jobs.
            marks: cli_marks() of the register.
        """
        return {**cli_reasons(marks, now), **blocked_reasons(open_of(jobs), now, self.row_waits(jobs, now))}

    def consoles(self) -> dict[str, dict]:
        return consoles_of(self.jobs.rows())

    def dismiss(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("id",))
        job_id = field(payload, "id")
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record["status"] in JOB_OPEN:
            raise Conflict({"id": job_id, "status": record["status"]})
        if record.get("kind") in CHANGES:
            self.jobs.change(job_id, {"dismissed": True})
        else:
            self.jobs.keep(lambda job: job.get("kind") in CHANGES or job["status"] in JOB_OPEN or (job["task"] != record["task"] and job.get("dismissed") is not True))
        return {"id": job_id, "dismissed": True}

    def queue_job(self, item: dict, proof: dict | None) -> str:
        tasks = read_register(self.council / REGISTER)
        row = next((row for row in operator_rows(tasks) if row["task"] == item["id"]), None)
        if row is None or not runnable(row) or operator_signed(row) != item["signed"]:
            return "refused: the row changed since the grant"
        if item["id"] in self.open_jobs():
            return "already running"
        job = {"task": row["task"], "command": row["command"], "directory": row["directory"], "sha256": item["sha256"], "status": "queued", "proof": proof, "shown": item.get("shown"), "head": (item.get("shown") or {}).get("head"), **row_queue(tasks[row["task"]]), **({"source": item["handover"]} if item.get("handover") else {})}
        self.jobs.add({**job, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": False})
        return "handed to the runner"

    def signed_jobs(self, body: bytes, items_of: Callable[[object], list[dict]], kind: str, task: str,
                    shown: Callable[[list[str]], str]) -> dict:
        """Args:
            body: {"items", "proof"} from the page.
            items_of: the signed items of the page's items (argv_items()).
            kind: the job kind the runner dispatches on, one of CHANGES.
            task: the task the jobs carry.
            shown: the command line a job shows for its argv.

        Returns:
            {"jobs": ids, "status": "queued"}: one runner job per item once a
            pinned key signed them all, logged as one run.
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = items_of(payload["items"])
        return self.queued_changes(items, self.proven(payload["proof"], items), kind, task, shown)

    def proven(self, proof: object, items: list[dict]) -> dict:
        """Returns:
            The proof, once a pinned key signed an unexpired approval
            listing every item, each used here for the first time;
            ToolError otherwise.
        """
        checked = self.covered(proof, items, time.time())
        for item in items:
            self.operator_proven(checked, item)
        return checked

    def queued_changes(self, items: list[dict], proof: dict, kind: str, task: str, shown: Callable[[list[str]], str]) -> dict:
        """Args:
            items: the signed items, each with an argv and, for a job the
                runner holds back, not_before.
            proof: their checked proof (proven()).
            kind: the job kind the runner dispatches on, one of CHANGES.
            task: the task the jobs carry.
            shown: the command line a job shows for its argv.

        Returns:
            {"jobs": ids, "status": "queued"}: one runner job per item,
            logged as one run.
        """
        ids = []
        for item in items:
            held = {"not_before": item["not_before"]} if "not_before" in item else {}
            fields = {"kind": kind, "task": task, "argv": item["argv"], **held, "command": shown(item["argv"]), "directory": "", "sha256": "", "status": "queued", "proof": proof}
            ids.append(self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})["id"])
        commands = [shown(item["argv"]) for item in items]
        self.log.add({"kind": "run", "title": f"{kind.capitalize()} change signed: {len(items)}", "text": "\n".join(commands), "ref": {"jobs": ids, "status": "queued"}})
        return {"jobs": ids, "status": "queued"}

    def runner_jobs(self) -> dict:
        """Returns:
            The queued jobs in the order they were queued, created_ts first:
            the ledger's created holds whole seconds and its id is random, so a
            signed batch such as an issue's comment and close would otherwise
            reach the runner in any order.
        """
        self.runner_seen.at = time.time()
        queued = self.jobs.copied(lambda job: job["status"] == "queued")
        return {"jobs": [runner_job(job) for job in sorted(queued, key=lambda job: job.get("created_ts") or 0)]}

    def claim(self, job_id: str, body: bytes) -> dict:
        claimable(self.jobs.get(job_id), body)
        job, changed = self.jobs.transition(job_id, "queued", {"status": "running", "started": time.time()})
        if job is None:
            raise Missing(job_id)
        if not changed or self.unannounced(job):
            raise Conflict({"id": job_id, "status": "refused" if changed else job["status"]})
        return runner_job(self.lane_before(job))

    def report(self, job_id: str, body: bytes) -> dict:
        """Args:
            body: {"output", "code", "refused"}, and "checked" on an operator
                command's final report after exit 0: whether its row's check
                passed on the host, null when the runner could not tell;
                NEEDS_YOU (needsyou.needs_of()) on a report of a command row
                the runner watches, the prompt it waits on or null; "cli" on
                the final report of a job the runner cancelled for the CLI,
                why (requirement 277).

        Returns:
            {"id", "status", "code"} of a running job, with "answer" when the
            operator answered its prompt since the last report, which the
            runner writes to its input, and "cancel": true once the operator
            signed its ⏹ Cancel row (requirement 280), on which the runner
            stops its process group, with "why" for a Docker job whose queue
            grant is gone (admission_stop(), requirement 284); ended() of a
            job that ended, whose
            status is failed whenever it went to the CLI, and which keeps
            whether its check passed, the proof a leak's rotation needs
            (requirement 276); a refused one drops its old card first
            (shown_anew()).
        """
        self.runner_seen.at = time.time()
        payload = decode(body)
        expect(payload, REPORT_KEYS + tuple(key for key in REPORT_EXTRAS if key in payload))
        output, code, refused = bounded(payload, "output", RUN_OUTPUT), payload["code"], payload["refused"]
        checked, needs, cli = payload.get("checked"), needs_of(payload.get(NEEDS_YOU)), cli_of(payload.get("cli"))
        if not isinstance(refused, bool) or (code is not None and (isinstance(code, bool) or not isinstance(code, int))):
            raise ToolError("code must be a whole number or null and refused true or false")
        if checked is not None and not isinstance(checked, bool):
            raise ToolError("checked must be true, false or null")
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record["status"] != "running":
            raise Conflict({"id": job_id, "status": record["status"]})
        if code is None and not refused:
            self.jobs.note(job_id, {"output": output, NEEDS_YOU: needs})
            answer = self.prompt_answers.take(job_id)
            stop = self.admission_stop(record)
            cancel = {"cancel": True, "why": stop} if stop else {"cancel": True} if self.job_cancels.take(job_id) else {}
            return {"id": job_id, "status": "running", "code": None, **({} if answer is None else {"answer": answer}), **cancel}
        status = UNTOLD if refused else {"status": "failed" if cli or code != 0 else "done"}
        handed = {"cli": cli, NEEDS_YOU: needs} if cli else {NEEDS_YOU: None}
        if refused:
            self.shown_anew(record["task"])
        job, changed = self.jobs.transition(job_id, "running", {**status, "code": code, "output": output, "finished": time.time(), "checked": checked is True, **handed})
        if not changed:
            raise Conflict({"id": job_id, "status": job["status"]})
        return self.ended(job, checked is True)

    def refuse_unshown(self) -> None:
        for job in self.jobs.copied(lambda job: job["status"] == "queued" and not job.get("kind") and "shown" not in job):
            self.shown_anew(job["task"])
            refused, changed = self.jobs.transition(job["id"], "queued", {**UNTOLD, "output": UNSHOWN, "finished": time.time()})
            if changed:
                self.ended(refused, False)

    def untold(self) -> list[dict]:
        """Returns:
            The refused jobs whose owner the hub did not note as told; one
            whose row was approved again since is noted and left out, as its
            owner needs no word of the older refusal. TOLD_SINCE of each is
            when it was refused, as its owner may have been told since.
        """
        waiting = self.jobs.copied(lambda job: job["status"] == "refused" and job.get(OWNER_TOLD) is False and job.get("kind") != ASSIST_KIND)
        if not waiting:
            return []
        latest = {}
        for job in sorted(self.jobs.copied(lambda job: not job.get("kind")), key=lambda job: job["created_ts"]):
            latest[job["task"]] = job["id"]
        older = {job["id"] for job in waiting if not job.get("kind") and latest[job["task"]] != job["id"]}
        for job_id in older:
            self.jobs.change(job_id, {OWNER_TOLD: True})
        return [{**job, TOLD_SINCE: epoch(job.get("finished"))} for job in waiting if job["id"] not in older]

    def restart_runner(self, body: bytes = b"{}") -> dict:
        """Args:
            body: {} from the operator's runner, {"scope": "docker"} from the
                rootless Docker runner (requirement 282): each restart fails
                only the jobs that runner claims, Docker jobs
                (signing.docker_row()) or every other job.

        Returns:
            {"failed": ids}: every running job of that scope, which the
            restart of its runner killed, turned failed with RESTARTED as its
            output, code None and finished now, its row closed like a failed
            run; one that goes_on() is queued again instead.
        """
        payload = decode(body or b"{}")
        expect(payload, tuple(key for key in ("scope",) if key in payload))
        if payload.get("scope", RESTART_DOCKER) != RESTART_DOCKER:
            raise ToolError(f"scope must be {RESTART_DOCKER} or absent")
        docker = "scope" in payload
        if not docker:
            self.runner_seen.left(frozenset())
        failed = []
        for job in self.jobs.listed():
            if (not job.get("kind") and signing.docker_row(job.get("command"))) != docker:
                continue
            if goes_on(job):
                self.jobs.transition(job["id"], "running", {"status": "queued"})
                continue
            record, changed = self.jobs.transition(job["id"], "running", {"status": "failed", "code": None, "output": RESTARTED, "finished": time.time()})
            if changed:
                self.ended(record, False)
                failed.append(job["id"])
        return {"failed": failed}

    def ended(self, job: dict, checked: bool) -> dict:
        """Args:
            job: a job that just left running, with its status, code and
                output.
            checked: as in close_row().

        Returns:
            {"id", "status", "code", "runs", "told"} after its row closed
            (close_row()), the run went to the log and, for a task change,
            its batch was told (tell_applied()); an answer to its prompt or
            a cancel the runner never took is dropped, so is a Docker job's
            admission, which ends its queue hold, and a queue change
            drops the cached queue rows, so the next state shows it
            (requirement 249). A refused job is marked OWNER_TOLD last, and
            only once its owner was told, so a hub that stopped before it, or
            whose operator script failed, tells the owner after its restart
            (tell_refused()).
        """
        self.prompt_answers.take(job["id"])
        self.job_cancels.take(job["id"])
        self.docker_admissions.drop(job["id"])
        status, code = job["status"], job["code"]
        if job.get("kind") == ASSIST_KIND:
            if job.get("decision"):
                self.merge_fill(job)
            return {"id": job["id"], "status": status, "code": code, "runs": [], "told": []}
        if job.get("kind") == QUEUE_JOB:
            self.queue_order.stale()
        if job.get("kind") in (CLOUD_JOB, CLOUD_REPLY):
            self.lane_answered(job)
        if job.get("kind") == CLOUD_MESSAGE:
            self.message_told(job)
        runs = self.close_row(job, status, code, checked)
        tail = "\n".join(job["output"].splitlines()[-20:])
        self.log.add({"kind": "run", "title": f"{status}: {job['command'][:200]}", "text": tail, "ref": {"job": job["id"], "task": job["task"], "code": code, "status": status}})
        told = self.tell_applied(job) if job.get("kind") == TASK_JOB else []
        if job.get(OWNER_TOLD) is False:
            self.note_told(job["id"], next((run["code"] for run in runs if run["code"] != 0), 0))
        return {"id": job["id"], "status": status, "code": code, "runs": runs, "told": told}

    def note_told(self, job_id: str, code: int) -> None:
        """Args:
            job_id: a refused job whose owner close_row() told.
            code: how operator.py ended; any other one than 0 told nobody, so
                the job keeps its mark for the next start of the hub.
        """
        if code == 0:
            self.jobs.change(job_id, {OWNER_TOLD: True})
        else:
            print(f"refused job {job_id}: its owner is not told: operator.py ended with code {code}; run `make install` when the installed skills are older than the hub, then restart the hub, which tries it again", file=sys.stderr, flush=True)

    def close_row(self, job: dict, status: str, code: int | None, checked: bool) -> list[dict]:
        """Args:
            checked: whether the runner saw the row's check pass on the host
                after exit 0; the hub cannot read the host's repos, PATH and
                installed dirs itself.

        Returns:
            The operator.py runs that report the end of an operator command
            job on its row: `ran` on exit 0, with --check-failed unless
            checked, so the row stays open; `failed` with where the output
            stays, the job's console, never the output itself, on any other
            exit and, why RESTARTED, on a failed job without code, which a
            runner restart killed; `cli` with the why of a job the runner
            cancelled for the CLI (requirement 277), which keeps the row open
            as a CLI row; `refused` with refused_why() of a job that never
            started, which keeps the row open for a new approval, and for
            one of untold() with TOLD_SINCE, so a hub that stopped before it
            noted the telling does not send the same words twice; none for a
            task or gate change or an agent start. Each names the adding the
            job was queued for, so a row added again since stays as it is.
        """
        if job.get("kind") in ROWLESS or status not in ("done", "failed", "refused"):
            return []
        slug = job["task"].removeprefix(OPERATOR)
        shown = [slug, f"--command={job['command']}", f"--dir={job['directory']}", *([f"--adding={job['adding']}"] if job.get("adding") else [])]
        if status == "refused":
            since = job.get(TOLD_SINCE)
            return [self.scripts.run(OPERATOR_SCRIPT, ["refused", *shown, f"--why={refused_why(job['output'])}", *([] if since is None else [f"--once-since={since!r}"])])]
        if job.get("cli"):
            return [self.scripts.run(OPERATOR_SCRIPT, ["cli", *shown, f"--why={job['cli']}"])]
        if status == "failed":
            why = RESTARTED if code is None else f"killed by signal {-code}" if code < 0 else f"exit {code}"
            where = f"the console of hub job {job['id']} under the row in Waits on Operator"
            return [self.scripts.run(OPERATOR_SCRIPT, ["failed", *shown, "--why", why, f"--where={where}", *word_args(self.scripts.skills, why, job["output"])])]
        return [self.scripts.run(OPERATOR_SCRIPT, ["ran", *shown] if checked else ["ran", *shown, "--check-failed"])]
