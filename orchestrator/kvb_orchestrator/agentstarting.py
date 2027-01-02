"""Returns:
    START_ACTIONS: the routes of an agent start from the hub (requirement
        324): preview, sign, start and stop, all from the page.
"""

from __future__ import annotations

import math
import time

from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import decode, expect
from .fields import field as id_field
from .frozen import derived
from .jobs import AGENT_JOB, JOB_OPEN
from .register import REGISTER, read_register
from .signed import agentstart
from .tasks import task_row, worktrees

PREVIEW_ROUTE = "/api/agent-start/preview"
SIGN_ROUTE = "/api/agent-start/sign"
START_ROUTE = "/api/agent-start"
STOP_ROUTE = "/api/agent-start/stop"
START_ACTIONS = {PREVIEW_ROUTE: "preview_start", SIGN_ROUTE: "sign_start", START_ROUTE: "start_agent", STOP_ROUTE: "stop_agent"}
STOP_AUDIT = "agent.stop"
START_FIELDS = ("task", "note")
STOPPED = "stopped by the operator before the runner started it"
FROM_HUB = "from_hub"
TERMINATED = 143
GOES_ON = "Only its call on this computer ends. In its container the run may go on for up to {} min; this ends it there: {}"
STILL_THERE = "the call of {} was cut off, but in its container the run may go on for up to {} min: wait, or end it with {} and close its row in the Inbox"


def key_results(stored: dict) -> list[str]:
    raw = stored.get("key_results")
    return [entry["text"] for entry in raw if isinstance(entry, dict) and isinstance(entry.get("text"), str)] if isinstance(raw, list) else []


def hub_named(jobs: list[dict]) -> list[str]:
    """Args:
        jobs: every stored job.

    Returns:
        The names of the agents whose start the operator signed and the runner
        runs now.
    """
    return sorted({agentstart.agent_name(job["task"]) for job in jobs if job.get("kind") == AGENT_JOB and job["started"] is not None and job["status"] in JOB_OPEN})


def cut_off(job: dict) -> bool:
    """Returns:
        Whether the call of an agent start ended before its run did, by Stop,
        the token budget or the end of its runner: the run is a child of the
        container and may go on there.
    """
    code = job["code"]
    return job["status"] == "failed" and job["started"] is not None and (code is None or code < 0 or code == TERMINATED)


def minutes_left(job: dict, now: float) -> int:
    """Args:
        job: an agent start the runner took.

    Returns:
        The minutes until the container ends its run at the latest, 0 once
        that is over.
    """
    return max(0, math.ceil((job["started"] + job["item"]["limits"]["wall_seconds"] + agentstart.KILL_AFTER - now) / 60))


class AgentStarting:
    def with_origin(self, people: dict[str, dict]) -> dict[str, dict]:
        """Args:
            people: stateparts.people_of() of the state.

        Returns:
            The same, with FROM_HUB true on each agent that goes by the name
            of a start the operator signed, while the runner runs it.
        """
        started = derived(self.jobs.rows(), hub_named)
        return {key: {**entry, FROM_HUB: True} if {entry["now"], *entry["names"]}.intersection(started) else entry for key, entry in people.items()}

    def hub_agents(self) -> list[dict]:
        """Returns:
            The agent starts queued or running now, oldest first.
        """
        return self.jobs.copied(lambda job: job.get("kind") == AGENT_JOB and job["status"] in JOB_OPEN)

    def still_there(self, now: float) -> str:
        """Returns:
            Why no agent may start while the run of a start that was cut off
            may still work in its container, "" when none does.
        """
        for job in self.jobs.copied(lambda job: job.get("kind") == AGENT_JOB and cut_off(job)):
            left = minutes_left(job, now)
            if left:
                return STILL_THERE.format(agentstart.agent_name(job["task"]), left, agentstart.ending(job["directory"]))
        return ""

    def start_plan(self, payload: dict) -> tuple[dict, str, dict, str | None]:
        """Args:
            payload: {"task", "note"} of the page, more keys checked by the
                caller.

        Returns:
            (task row, prompt, item, why it may not start or None): the
            register's row of the task in the hub's tree, the prompt
            agentstart.prompt_of() builds from it and the note, its
            start_item() and agentstart.item_problem() of that item now, else
            still_there(), else laptop_hold() of the task.

        Raises:
            Missing for a task the register does not hold; ToolError for a
            task or note that is no text, or a note prompt_of() refuses.
        """
        task, note = payload["task"], payload["note"]
        if not isinstance(task, str) or not isinstance(note, str):
            raise ToolError("task and note must be text")
        stored = read_register(self.council / REGISTER).get(task)
        if not isinstance(stored, dict):
            raise Missing(task)
        row = task_row(task, stored, worktrees(self.tree.get()))
        problem = agentstart.startable(row)
        if problem:
            return row, "", {}, problem
        try:
            prompt = agentstart.prompt_of(row, key_results(stored), note)
        except ValueError as error:
            raise ToolError(str(error)) from None
        item = agentstart.start_item(row, prompt, agentstart.RUNTIMES[0])
        return row, prompt, item, agentstart.item_problem(item, row, prompt, len(self.hub_agents())) or self.still_there(time.time()) or self.laptop_hold(stored)

    def running_view(self) -> dict | None:
        found = self.hub_agents()
        return {"id": found[0]["id"], "task": found[0]["task"], "status": found[0]["status"], "agent": agentstart.agent_name(found[0]["task"])} if found else None

    def preview_start(self, body: bytes) -> dict:
        """Args:
            body: {"task", "note"}.

        Returns:
            What the start dialog shows before the passkey: task, agent name,
            worktree, the whole prompt, runtime, profile and limits, the item
            the passkey signs, down, the command that ends the run in its
            container, reason (why Start is refused, None when it may start),
            running, the hub-started agent of now or None, and line, the
            signed settings it starts with or why they cannot be read (501).
        """
        payload = decode(body)
        expect(payload, START_FIELDS)
        row, prompt, item, reason = self.start_plan(payload)
        shown = {"worktree": row.get("worktree", ""), "prompt": prompt, "runtime": item.get("runtime"), "profile": item.get("profile"), "limits": item.get("limits"), "item": item or None, "down": agentstart.ending(row["worktree"]) if item else None}
        return {"task": payload["task"], "agent": agentstart.agent_name(payload["task"]), **shown, "reason": reason, "running": self.running_view(), "line": self.starting_line(payload["task"])}

    def startable_plan(self, payload: dict) -> tuple[dict, str, dict]:
        row, prompt, item, reason = self.start_plan(payload)
        if reason:
            raise ToolError(f"not started: {reason}")
        return row, prompt, item

    def sign_start(self, body: bytes) -> dict:
        """Args:
            body: {"task", "note"}.

        Returns:
            challenge_for() over the one start item of the task and note;
            ToolError with the reason when it may not start.
        """
        payload = decode(body)
        expect(payload, START_FIELDS)
        return self.challenge_for([self.startable_plan(payload)[2]])

    def start_agent(self, body: bytes) -> dict:
        """Args:
            body: {"task", "note", "proof"}: the passkey proof over the item
                the dialog showed.

        Returns:
            {"job", "agent"}: one runner job of kind agent-start holding the
            item, the prompt and the proof, once a pinned key signed exactly
            the item the hub builds now; Unsigned (403) for any other proof,
            ToolError with the reason for a task that may not start or a
            second start while one runs, which queue nothing.
        """
        payload = {"proof": None, **decode(body)}
        expect(payload, (*START_FIELDS, "proof"))
        row, prompt, item = self.startable_plan(payload)
        try:
            proof = self.operator_proven(payload["proof"], item)
        except ToolError as error:
            raise Unsigned(str(error)) from None
        name = agentstart.agent_name(row["task"])
        fields = {"kind": AGENT_JOB, "task": row["task"], "item": item, "prompt": prompt, "command": f"agent start {name}", "directory": row["worktree"], "sha256": item["prompt_sha256"], "status": "queued", "proof": proof}
        job = self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": False})
        self.log.add({"kind": "run", "title": f"Agent start signed: {name}", "text": prompt, "ref": {"job": job["id"], "task": row["task"], "status": "queued"}})
        return {"job": job["id"], "agent": name}

    def stop_agent(self, body: bytes) -> dict:
        """Args:
            body: {"id"}: an agent start that is queued or runs.

        Returns:
            {"id", "stop": true, "goes_on"}: a queued start ends at once and
            never reaches the runner, a running one ends at the runner's next
            report, which then stops its process group; goes_on says that its
            run may go on in the container, for how long at most and what
            ends it, "" for a queued one. No passkey, since
            stopping only takes rights away (decision 6). One STOP_AUDIT row
            each. Missing for an unknown job, Conflict for one that is no
            open agent start.
        """
        payload = decode(body)
        expect(payload, ("id",))
        job_id = id_field(payload, "id")
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record.get("kind") != AGENT_JOB or record["status"] not in JOB_OPEN:
            raise Conflict({"id": job_id, "status": record["status"]})
        ended, changed = self.jobs.transition(job_id, "queued", {"status": "failed", "code": None, "output": STOPPED, "finished": time.time()})
        if changed:
            self.ended(ended, False)
        else:
            self.job_cancels.put(job_id)
        self.audit.append(STOP_AUDIT, "Operator", f"job:{job_id}", {"task": record["task"], "status": record["status"], "agent": agentstart.agent_name(record["task"])})
        self.log.add({"kind": "approval", "title": f"Agent stopped: {agentstart.agent_name(record['task'])}", "text": job_id, "ref": {"job": job_id, "verb": "stop"}})
        goes_on = "" if changed else GOES_ON.format(minutes_left(ended, time.time()), agentstart.ending(ended["directory"]))
        return {"id": job_id, "stop": True, "goes_on": goes_on}
