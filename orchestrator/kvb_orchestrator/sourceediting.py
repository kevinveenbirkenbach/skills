from __future__ import annotations

import re
import threading
import time

from .errors import Conflict, Missing, ToolError
from .fields import decode, expect
from .github import GITHUB
from .github import served as github_served
from .instances import instances, served_on
from .jobs import JOB_OPEN
from .openproject import OPENPROJECT
from .signed import client_module, signing

items = client_module("source_items", {"signing": signing, "openproject_instances": instances})

SOURCE_JOB = items.KIND
SOURCE_TASK = "source"
KEY = re.compile(rf"github:{items.REPO.pattern}#[1-9][0-9]{{0,9}}|openproject:[1-9][0-9]{{0,9}}")
KEYS_LIMIT = 10
WANT_SECONDS = 120
FRESH_SECONDS = 30
DETAILS_LIMIT = 200
COMMENT_LIMIT = 4000
ACTIONS_KEPT = 5
OUTPUT_LINE = 4000


def source_request(raw: object) -> bool:
    return isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], dict) and raw[0].get("kind") == SOURCE_JOB


def item_key(item: dict) -> str:
    return items.key_of(item["source"], item["target"]) if item["action"] != "create" else f"{item['source']}:new"


def shown_command(item: dict) -> str:
    held = " after the undo window" if item["not_before"] is not None else ""
    return f"{item['source']} {item['action']} {item_key(item)}{held}"


def sampled_github(view: dict, target: dict, creating: bool) -> bool:
    rows = [*view.get("prs", []), *view.get("issues", [])]
    if creating:
        return any(str(row.get("repo")).lower() == target["repo"].lower() for row in rows)
    return any(row.get("repo") == target["repo"] and row.get("number") == target["number"] for row in rows)


def sampled_wp(view: dict, target: dict, creating: bool) -> bool:
    if creating:
        projects = {(row.get("project") or {}).get("id") for row in view.get("work_packages", [])} | set(view.get("host", {}).get("projects", []))
        return target["project"] in projects
    return any(row.get("id") == target["id"] for row in view.get("work_packages", []))


def detail(raw: object) -> dict | None:
    """Returns:
        One posted detail cut to its limits: {key, error} or {key, version,
        values, comments}; None for anything else.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("key"), str) or not KEY.fullmatch(raw["key"]):
        return None
    if isinstance(raw.get("error"), str):
        return {"key": raw["key"], "error": raw["error"][:300]}
    comments = [{name: str(row.get(name, ""))[:COMMENT_LIMIT] for name in ("author", "body", "created")} for row in raw.get("comments") or [] if isinstance(row, dict)][-50:]
    values = raw.get("values") if isinstance(raw.get("values"), dict) else {}
    return {"key": raw["key"], "version": str(raw.get("version", ""))[:64], "values": values, "comments": comments}


class SourceDetails:
    """Args:
        The popup's wanted keys and the details the runner read for them,
        in memory only: a restart forgets them and the page asks again.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.wanted: dict[str, float] = {}
        self.found: dict[str, dict] = {}

    def want(self, keys: list[str], now: float) -> None:
        with self.lock:
            for key in keys:
                self.wanted[key] = now
            self.wanted = {key: at for key, at in self.wanted.items() if now - at < WANT_SECONDS}

    def due(self, now: float) -> list[str]:
        with self.lock:
            return [key for key, at in self.wanted.items() if now - at < WANT_SECONDS and now - self.found.get(key, {}).get("t", 0) >= FRESH_SECONDS]

    def record(self, rows: list[dict], now: float) -> int:
        with self.lock:
            for row in rows:
                self.found[row["key"]] = {**row, "t": now}
            if len(self.found) > DETAILS_LIMIT:
                self.found = dict(sorted(self.found.items(), key=lambda pair: pair[1]["t"])[-DETAILS_LIMIT:])
            return len(rows)

    def shown(self) -> dict[str, dict]:
        with self.lock:
            return dict(self.found)


class SourceEditing:
    def source_changes(self, raw: object) -> list[dict]:
        """Args:
            raw: the page's one source write (source_items.source_item()).

        Returns:
            [item] once source_items.problem() accepts it and its target
            and, for a link, its partner lie in the served samples.
        """
        if not source_request(raw):
            raise ToolError("items must hold exactly one source write")
        item = raw[0]
        problem = items.problem(item)
        if problem:
            raise ToolError(f"source write: {problem}")
        github = github_served(self.kept / GITHUB, "")
        op = served_on(self.kept / OPENPROJECT, items.instance_of(item["target"]))
        sides = [(item["source"], item["target"], item["action"] == "create")]
        if item["action"] in ("link", "unlink"):
            other = item["changes"]["other"]
            sides.append(("openproject" if "id" in other else "github", other, False))
        for source, target, creating in sides:
            known = sampled_github(github, target, creating) if source == "github" else sampled_wp(op, target, creating)
            if not known:
                raise ToolError(f"{items.key_of(source, target) if not creating else source + ' ' + str(target)} is not in the sample; wait for the next sample")
        return [item]

    def act_source(self, body: bytes) -> dict:
        """Args:
            body: {"items", "proof"}: one source write and the passkey
                assertion over it.

        Returns:
            {"jobs": [id], "status": "queued", "due"}: one runner job of the
            signed item, held back until its not_before (the undo window of
            a drop), and one log line.

        Raises:
            Conflict while a job of the same action on the same target is
            still open: a second click waits for the first one's result.
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        found = self.source_changes(payload["items"])
        item = found[0]
        key = item_key(item)
        busy = (job for job in self.jobs.listed() if job.get("kind") == SOURCE_JOB and job["status"] in JOB_OPEN)
        if item["action"] != "create" and any((item_key(other), other["action"]) == (key, item["action"]) for job in busy for other in job.get("items") or []):
            raise Conflict({"status": "running", "items": [key]})
        proof = self.proven(payload["proof"], found)
        held = {"not_before": item["not_before"]} if item["not_before"] is not None else {}
        fields = {"kind": SOURCE_JOB, "task": SOURCE_TASK, "argv": [], "items": found, "command": shown_command(item), "directory": "", "sha256": "", "status": "queued", "proof": proof, **held}
        job = self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})
        self.log.add({"kind": "run", "title": f"Source {item['action']} signed: {key}", "text": fields["command"], "ref": {"job": job["id"], "source": key, "action": item["action"], "status": "queued"}})
        return {"jobs": [job["id"]], "status": "queued", "due": item["not_before"]}

    def undo_source(self, job_id: str) -> dict:
        """Returns:
            {"id", "status": "undone"} once a queued source job whose undo
            window still runs is refused before the runner claims it.

        Raises:
            Missing for no such job; Conflict once the window ended or the
            runner claimed it.
        """
        job = self.jobs.get(job_id)
        if job is None or job.get("kind") != SOURCE_JOB:
            raise Missing(job_id)
        if not (isinstance(job.get("not_before"), int) and job["not_before"] > time.time()):
            raise Conflict({"id": job_id, "status": job["status"]})
        record, changed = self.jobs.transition(job_id, "queued", {"status": "refused", "output": "undone in the undo window; nothing was sent", "finished": time.time()})
        if not changed:
            raise Conflict({"id": job_id, "status": record["status"]})
        self.log.add({"kind": "run", "title": f"Undone: {record['command'][:200]}", "text": "", "ref": {"job": job_id, "status": "undone"}})
        return {"id": job_id, "status": "undone"}

    def source_view(self) -> dict:
        """Returns:
            {jobs, details}: per target key the last ACTIONS_KEPT source jobs,
            oldest first ({id, action, status, code, output, created_ts,
            finished, not_before}), and the details the runner read for the
            popup.
        """
        rows: dict[str, list[dict]] = {}
        for job in sorted((job for job in self.jobs.listed() if job.get("kind") == SOURCE_JOB and job.get("items")), key=lambda job: job["created_ts"]):
            item = job["items"][0]
            shown = {"id": job["id"], "action": item.get("action"), "status": job["status"], "code": job["code"], "output": job["output"][-OUTPUT_LINE:], "created_ts": job["created_ts"], "finished": job["finished"], "not_before": job.get("not_before")}
            rows.setdefault(item_key(item), []).append(shown)
        return {"jobs": {key: kept[-ACTIONS_KEPT:] for key, kept in rows.items()}, "details": self.source_details.shown()}

    def want_details(self, body: bytes) -> dict:
        """Args:
            body: {"keys"}: the PRs, issues and work packages a popup shows.
        """
        payload = decode(body)
        expect(payload, ("keys",))
        keys = payload["keys"]
        if not isinstance(keys, list) or len(keys) > KEYS_LIMIT or not all(isinstance(key, str) and KEY.fullmatch(key) for key in keys):
            raise ToolError(f"keys must list at most {KEYS_LIMIT} github:owner/name#n or openproject:<id> keys")
        self.source_details.want(keys, time.time())
        return {"wanted": len(keys)}

    def details_wanted(self) -> dict:
        return {"keys": self.source_details.due(time.time())}

    def record_details(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("details",))
        rows = [found for raw in payload["details"] if (found := detail(raw)) is not None] if isinstance(payload["details"], list) else []
        return {"recorded": self.source_details.record(rows[:KEYS_LIMIT], time.time())}
