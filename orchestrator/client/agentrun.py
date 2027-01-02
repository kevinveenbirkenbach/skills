"""Args:
    The host runner's side of an agent start from the hub (requirement 324):
    the job the hub queued after the operator's passkey signed its item.

Returns:
    refusal() before anything starts and launch() of the one headless run,
    at most one at a time on this runner (LIVE).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import agentbounds
import agentlines
import agentstart
import councilfolder
import signing
import verifier

KIND = agentstart.KIND
MARGIN = 60
WORKER_LIMIT = 30.0
SAFE_PATH = "/usr/local/bin:/usr/bin:/bin"
REFUSED = "refused: no valid operator signature for this agent start"
SETTINGS_FLAG = "--settings"
NO_HUB = "refused: this runner knows no hub url; reinstall its unit with make orchestrator-runner"
BUSY = "refused: one hub-started agent runs already on this runner: stop it first"


class Live:
    """Args:
        jobs: the ids of the agent starts this runner runs now, at most one.
    """

    def __init__(self) -> None:
        self.jobs: set[str] = set()
        self.lock = threading.Lock()

    def count(self) -> int:
        with self.lock:
            return len(self.jobs)

    def take(self, job_id: str) -> bool:
        with self.lock:
            if self.jobs:
                return False
            self.jobs.add(job_id)
            return True

    def drop(self, job_id: str) -> None:
        with self.lock:
            self.jobs.discard(job_id)


LIVE = Live()


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed agent start with item, prompt and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why no process may start: an item that is not exactly
        agentstart.start_item() of its task, worktree and the prompt the job
        carries (one changed byte, limit, profile or runtime), a barred task,
        a second start while one runs here, a signed rule in place of an
        approval, or no pinned key's approval listing the item; None once it
        may start.
    """
    item, prompt = job.get("item"), job.get("prompt")
    if not isinstance(item, dict) or set(item) != set(agentstart.FIELDS) or not isinstance(prompt, str):
        return f"refused: the start item is {{{', '.join(agentstart.FIELDS)}}} with its prompt"
    row = {"task": item["task"], "worktree": item["worktree"], "ended": False}
    problem = agentstart.item_problem(item, row, prompt, LIVE.count())
    if problem:
        return f"refused: {problem}"
    if verifier.rule_proof(job.get("proof")):
        return f"{REFUSED}: a signed rule never starts an agent"
    try:
        verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def launch_problem(argv: list[str]) -> str | None:
    """Returns:
        Why the argv must not start: a bypass permission mode in it, or the
        settings it hands the agent not guarded (agentstart.settings_problem()).
    """
    problem = agentstart.argv_problem(argv)
    if problem:
        return problem
    at = argv.index(SETTINGS_FLAG) if SETTINGS_FLAG in argv else -1
    try:
        settings = json.loads(argv[at + 1]) if 0 <= at < len(argv) - 1 else None
    except ValueError:
        settings = None
    return agentstart.settings_problem(settings)


def environment() -> dict[str, str]:
    """Returns:
        The whole environment of the run: PATH and HOME only, so no agent
        socket, keyring session or token of the runner reaches it.
    """
    return {"PATH": SAFE_PATH, "HOME": str(Path.home())}


def line_of(task: str, kept: Path | None) -> dict:
    """Returns:
        The signed line the hub-started agent of task starts with
        (agentlines.chosen()), {} without one or while nothing stands where
        the folder of the lines belongs.

    Raises:
        LookupError: the lines cannot be read, or the folder is not the
            runner's own (councilfolder.council_refusal()).
    """
    if kept is None or not os.path.lexists(kept):
        return {}
    problem = councilfolder.council_refusal(kept)
    if problem:
        raise LookupError(f"{problem.removeprefix('refused: ')}; the signed lines of the agent settings stand there: make it a folder of the runner's user")
    return agentlines.chosen(agentlines.read(kept), agentstart.agent_name(task), agentlines.HUB)


def name_worker(task: str, rasci: Path, council: Path, spawn: Callable[..., int]) -> None:
    """Returns:
        Nothing once `rasci.py set <task> --worker <agent name>` ran; a name
        signing.task_argv() refuses changes nothing.
    """
    try:
        argv = signing.task_argv(task, ["set", task, "--worker", agentstart.agent_name(task)])
    except signing.Refused:
        return
    spawn([sys.executable, "-I", "-B", str(rasci), *argv], "/", {**environment(), "AGENTS_COUNCIL_ROOT": str(council)}, lambda _result: {}, WORKER_LIMIT)


def launch(job: dict, register: tuple[Path, Path, Path | None] | None, hub: str, report: Callable[[dict], object], spawn: Callable[..., int]) -> int | None:
    """Args:
        job: a claimed agent start refusal() let pass.
        register: (rasci.py, council, the folder of the agent settings or
            None) of the runner, None without them; with them the task's
            worker becomes the agent's name first.
        hub: the hub's base url on loopback, http://127.0.0.1:<port>.
        report: called with {"output", "code", "refused"}.
        spawn: runner.spawn().

    Returns:
        The exit code of the run, None when it was refused: the argv and its
        settings fail launch_problem(), the runner knows no hub url, the
        lines of the agent settings cannot be read (line_of()), or another
        agent start runs here. The run gets the prompt on its input,
        environment() and a backstop kill KILL_AFTER plus MARGIN seconds
        after the box's own end at wall_seconds; agentbounds.Bounds ends its
        call on this computer, not the run in the box, once it spent the
        signed tokens.
    """
    item = job["item"]
    if not hub:
        report({"output": NO_HUB, "code": None, "refused": True})
        return None
    try:
        line = line_of(item["task"], register[2] if register is not None else None)
        argv = agentstart.launch_argv(item, f"{hub}/mcp", tuple(agentlines.options(line)), tuple(f"{name}={value}" for name, value in agentlines.variables(line).items()))
    except (ValueError, LookupError) as error:
        report({"output": f"refused: {error}", "code": None, "refused": True})
        return None
    problem = launch_problem(argv)
    if problem:
        report({"output": f"refused: {problem}", "code": None, "refused": True})
        return None
    if not LIVE.take(job["id"]):
        report({"output": BUSY, "code": None, "refused": True})
        return None
    try:
        if register is not None:
            name_worker(item["task"], register[0], register[1], spawn)
        limit = item["limits"]["wall_seconds"] + agentstart.KILL_AFTER + MARGIN
        bounds = agentbounds.Bounds(item["limits"], report)
        return spawn(argv, item["worktree"], environment(), bounds, limit, None, agentbounds.Given(job["prompt"].encode("utf-8"), bounds.heard))
    finally:
        LIVE.drop(job["id"])
