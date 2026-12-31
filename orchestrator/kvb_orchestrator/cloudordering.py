from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path

from .callers import SIGNED
from .cloudagents import line, served
from .errors import Conflict, ToolError
from .fields import decode, expect
from .github import GITHUB
from .jobs import CLOUD_MESSAGE, CLOUD_ORDER, JOB_OPEN
from .packagedesk import PACKAGE_ACTIONS
from .records import read_json, write_atomic
from .signed import signing

ORDERS_ROUTE = "/api/cloud/orders"
ORDER_ACTIONS = {ORDERS_ROUTE: "order_cloud", **PACKAGE_ACTIONS}
MESSAGE_TOOL = "cloud_message"
MESSAGE_FIELDS = ("repo", "number", "text", "kind", "answers")
ANSWERS_FOLDER = "cloud-answers"
SENT = "sent"
RULES_FILE = "cloud-rules.json"
TASK = "cloud"
STOP = signing.CLOUD_SWITCHES[0]
OVER = ("closed", "merged")
ROW = re.compile(r"(sent|failed|waiting) ([\w.-]+/[\w.-]+#[0-9]+)(?:: (.*))?")
STOP_STATES = ("on", "off", "partly")
RULE_STATES = ("on", "off", "missing")
UNKNOWN = "unknown"
NOTE_LIMIT = 300
REPOSITORIES_LIMIT = 100
ORDERS_KEPT = 10
OPEN_MESSAGES = 5
MESSAGE_SECONDS = 40.0
SHOWN_TOPICS = 5
UNBOUND = "only a session the operator bound to an agent name speaks to cloud agents"
SLOW = "GitHub is slow; it is sent by itself as soon as GitHub answers, so do not send it again"


def cloud_request(raw: object) -> bool:
    return isinstance(raw, list) and bool(raw) and all(isinstance(entry, dict) and entry.get("kind") == signing.CLOUD_KIND for entry in raw)


def shown_order(item: dict) -> str:
    topics = [target["topic"] for target in item["targets"]]
    more = f" and {len(topics) - SHOWN_TOPICS} more" if len(topics) > SHOWN_TOPICS else ""
    return f"cloud {item['action']} to {len(topics)} agents: {', '.join(topics[:SHOWN_TOPICS])}{more}"


def rows_of(output: str) -> list[dict]:
    """Returns:
        {key, state, reason} per cloud agent the runner reported on.
    """
    found = [ROW.fullmatch(text) for text in output.splitlines()]
    return [{"key": row.group(2), "state": row.group(1), "reason": row.group(3) or ""} for row in found if row]


def order_view(job: dict) -> dict:
    """Returns:
        What the page draws of a signed order: rows per agent, and words,
        the lines of the runner that name no agent, such as a refusal or the
        repositories that did not answer.
    """
    item, lines = job["item"], job["output"].splitlines()
    return {
        "job": job["id"], "id": item["id"], "action": item["action"], "keys": [f"{target['repo']}#{target['number']}" for target in item["targets"]], "status": job["status"],
        "created": job["created_ts"], "finished": job["finished"], "rows": rows_of(job["output"]), "words": [text for text in lines if not ROW.fullmatch(text)],
    }


def stop_view(folder: Path) -> dict:
    """Args:
        folder: the kept directory the host writes RULES_FILE into.

    Returns:
        {state, at, repositories: [{name, stop, note}]} of the emergency stop
        on GitHub, state UNKNOWN for a missing or broken file.
    """
    data = read_json(folder / RULES_FILE)
    listed = data.get("repositories") if isinstance(data, dict) else None
    if not isinstance(listed, list) or data.get("stop") not in STOP_STATES:
        return {"state": UNKNOWN, "at": None, "repositories": []}
    rows = [row for row in listed[:REPOSITORIES_LIMIT] if isinstance(row, dict) and line(row.get("name"), NOTE_LIMIT)]
    return {
        "state": data["stop"], "at": line(data.get("at"), NOTE_LIMIT) or None,
        "repositories": [{"name": row["name"], "stop": row["stop"] if row.get("stop") in RULE_STATES else UNKNOWN, "note": line(row.get("note"), NOTE_LIMIT)} for row in rows],
    }


class CloudOrdering:
    def cloud_targets(self) -> dict[tuple[str, int], dict]:
        """Returns:
            The {repo, number, topic} of every cloud agent of the host's list
            whose pull request is open, by lower-case repository and number.
        """
        lanes = served(self.kept / GITHUB)["lanes"] or []
        reached = [lane for lane in lanes if lane["pull"] and lane["repository"] and lane["state"] not in OVER]
        return {(lane["repository"].lower(), lane["pull"]["number"]): {"repo": lane["repository"], "number": lane["pull"]["number"], "topic": lane["topic"]} for lane in reached}

    def cloud_changes(self, raw: object) -> list[dict]:
        """Args:
            raw: the page's items: exactly one signing.cloud_item().

        Raises:
            ToolError for a malformed order, Conflict naming each target that
            is no open cloud agent of the host's list under that topic.
        """
        if not isinstance(raw, list) or len(raw) != 1:
            raise ToolError("one signature covers one order to cloud agents")
        problem = signing.cloud_problem(raw[0])
        if problem:
            raise ToolError(problem)
        known = self.cloud_targets()
        gone = [f"{target['repo']}#{target['number']}" for target in raw[0]["targets"] if known.get((target["repo"].lower(), target["number"])) != target]
        if gone:
            raise Conflict({"status": "changed", "gone": gone})
        return raw

    def order_cloud(self, body: bytes) -> dict:
        """Args:
            body: {"item", "proof"}: a signing.cloud_item() and the passkey
                assertion over it.

        Returns:
            {"job", "status": "queued"}: one runner job, which verifies the
            signature again before it sends or switches anything.

        Raises:
            Conflict while an order of the same action is queued or runs,
            except for a stop, and for an order handed over already.
        """
        payload = decode(body)
        expect(payload, ("item", "proof"))
        items = self.cloud_changes([payload["item"]])
        item = items[0]

        def free(jobs: list[dict]) -> None:
            orders = [job for job in jobs if job.get("kind") == CLOUD_ORDER]
            if any(job["item"]["id"] == item["id"] for job in orders):
                raise Conflict({"status": "sent"})
            if item["action"] != STOP and any(job["status"] in JOB_OPEN and job["item"]["action"] == item["action"] for job in orders):
                raise Conflict({"status": "running"})

        free(self.jobs.listed())
        proof = self.proven(payload["proof"], items)
        return self.cloud_job({"kind": CLOUD_ORDER, "item": item, "command": shown_order(item), "proof": proof}, free)

    def cloud_job(self, fields: dict, free: Callable[[list[dict]], None]) -> dict:
        job = self.jobs.add_checked({**fields, "task": TASK, "directory": "", "sha256": "", "status": "queued", "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None}, free)
        self.log.add({"kind": "run", "title": fields["command"], "text": "", "ref": {"job": job["id"], "status": "queued"}})
        return {"job": job["id"], "status": "queued"}

    def cloud_orders(self) -> dict:
        """Returns:
            {orders, standing, stop}: order_view() of the newest ORDERS_KEPT
            signed orders, newest first, and of the newest stop or go the
            runner took, None without one, and stop_view().
        """
        orders = sorted(self.jobs.copied(lambda job: job.get("kind") == CLOUD_ORDER), key=lambda job: job["created_ts"], reverse=True)
        switches = (job for job in orders if job["item"]["action"] in signing.CLOUD_SWITCHES and job["started"] is not None and job["status"] != "refused")
        standing = next(switches, None)
        return {"orders": [order_view(job) for job in orders[:ORDERS_KEPT]], "standing": standing and order_view(standing), "stop": stop_view(self.kept / GITHUB)}

    def cloud_message(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: {repo, number, text, kind} and, for an answer or a
                take-over, answers.
            caller: mcp_caller() of the call; its bound name is the sender.

        Returns:
            {id, status, reason}: sent, refused or failed with why, or
            waiting after MESSAGE_SECONDS.
        """
        expect({"answers": None, **arguments}, MESSAGE_FIELDS)
        sender = caller["agent"] if caller is not None and caller["state"] == SIGNED else ""
        if not sender:
            raise ToolError(UNBOUND)
        repo, number = arguments["repo"], arguments["number"]
        target = self.cloud_targets().get((repo.lower(), number)) if isinstance(repo, str) and type(number) is int else None
        if target is None:
            raise ToolError("repo and number must name the open pull request of a cloud agent in the hub's list")
        message = {"sender": sender, **target, "kind": arguments["kind"], "text": arguments["text"], "answers": arguments.get("answers")}
        problem = signing.cloud_message_problem(message)
        if problem:
            raise ToolError(problem)

        def free(jobs: list[dict]) -> None:
            if len([job for job in jobs if job.get("kind") == CLOUD_MESSAGE and job["status"] in JOB_OPEN and job["message"]["sender"] == sender]) >= OPEN_MESSAGES:
                raise ToolError(f"{OPEN_MESSAGES} of your messages still wait for GitHub; send the next one once they are out")

        return self.message_result(self.cloud_job({"kind": CLOUD_MESSAGE, "message": message, "command": f"cloud {message['kind']} from {sender} to {target['topic']}", "proof": None}, free)["job"])

    def message_result(self, job_id: str) -> dict:
        with self.jobs.changed:
            self.jobs.changed.wait_for(lambda: self.jobs.items[job_id]["status"] not in JOB_OPEN, MESSAGE_SECONDS)
            job = dict(self.jobs.items[job_id])
        if job["status"] in JOB_OPEN:
            return {"id": job_id, "status": "waiting", "reason": SLOW}
        rows = rows_of(job["output"])
        return {"id": job_id, "status": rows[0]["state"], "reason": rows[0]["reason"]} if rows else {"id": job_id, "status": job["status"], "reason": job["output"]}

    def message_told(self, job: dict) -> None:
        """Args:
            job: a message that left the runner; its text goes from the
                ledger, since a refused one can hold a secret. One that was
                sent passed the check for secrets and stays as a file; a disk
                that takes no file is told in the log and stops nothing.
        """
        if any(row["state"] == SENT for row in rows_of(job["output"])):
            try:
                self.message_kept(job["id"], job["message"])
            except OSError as error:
                self.unkept(f"Message of {job['message']['sender']} was sent, its copy was not kept", job, error)
        self.jobs.change(job["id"], {"message": {**job["message"], "text": ""}})

    def message_kept(self, job_id: str, message: dict) -> None:
        """Writes a sent message to ANSWERS_FOLDER/<topic>/<job>.md of the hub's own state."""
        folder = self.own_state / ANSWERS_FOLDER / message["topic"]
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        head = f"{message['kind']} of {message['sender']} to {message['repo']}#{message['number']}" + (f", question {message['answers']}" if message["answers"] else "")
        write_atomic(folder / f"{job_id}.md", f"# {head}\n\n{message['text']}\n".encode())
