"""Args:
    The start of an agent from the hub (requirement 324): the item the
    operator's passkey signs, the prompt it covers by digest, the launch the
    host runner builds from it and the checks the start route and the runner
    share before any process starts. Standard library only, so the hub loads
    it through clientload and the runner imports it as it is.

Returns:
    startable(), agent_name(), prompt_of(), start_item(), item_problem(),
    settings_of(), mcp_config(), launch_argv(), ending(), argv_problem()
    and settings_problem(); each problem is a reason in words, None when
    nothing is wrong.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import unicodedata

KIND = "agent-start"
BARRED = ("operator/", "hotfix/")
RUNTIMES = ("claude",)
PROFILE = "agentbox-guarded"
LIMITS = {"wall_seconds": 7200, "memory_bytes": 4 << 30, "tokens": 500_000}
FIELDS = ("kind", "task", "worktree", "prompt_sha256", "runtime", "profile", "limits")
NOTE_LIMIT = 200
NAME_PREFIX = "Hub "
NAME_LIMIT = 64
BIND_TOOL = "caller_bind"
BYPASS_FLAGS = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions")
BYPASS_MODE = "bypassPermissions"
MODE_FLAG = "--permission-mode"
MODE = "manual"
TOOLS = "Bash,Read,Edit,Write,Glob,Grep"
BOX = "agentbox"
KILL_AFTER = 30
SERVER = "kvb-orchestrator"
BOX_PYTHON = "python3"
BOX_PROXY = "/usr/local/lib/kvb-orchestrator/mcp_proxy.py"
HUB_MCP = re.compile(r"http://127\.0\.0\.1:[0-9]{1,5}/mcp")


def agent_name(task: str) -> str:
    """Returns:
        The agent name a hub-started agent of task asks the hub to bind
        (325 caller_bind) and the register takes as the task's worker.
    """
    return f"{NAME_PREFIX}{task}"


def startable(row: dict) -> str | None:
    """Args:
        row: a task row of the hub state (tasks.task_row()).

    Returns:
        Why the task cannot be started from the hub: a task under BARRED, an
        ended task, one without a worktree, or one whose agent_name() is no
        worker name of at most NAME_LIMIT characters; None for a startable
        task.
    """
    task = row.get("task")
    if not isinstance(task, str) or not task:
        return "no task"
    if task.startswith(BARRED):
        return f"a task under {' or '.join(BARRED)} is never started from the hub"
    if row.get("ended") is not False:
        return f"{task} has ended"
    if len(agent_name(task)) > NAME_LIMIT or not one_line(task):
        return f"{task} is too long or not one line for the agent name {NAME_PREFIX}<task>"
    worktree = row.get("worktree")
    return None if isinstance(worktree, str) and worktree.startswith("/") else f"{task} has no worktree"


def one_line(text: str) -> bool:
    return all(unicodedata.category(char)[0] != "C" for char in text)


def prompt_of(row: dict, key_results: list[str], note: str) -> str:
    """Args:
        row: a startable() task row.
        key_results: the texts of the task's key results, in register order.
        note: the operator's optional one-line note, "" for none.

    Returns:
        The whole prompt the page shows and the passkey covers by digest:
        the agent's name and its binding step, the task, its title, its
        objective, one line per key result and the note last.

    Raises:
        ValueError for a note longer than NOTE_LIMIT characters or holding a
        line break or another control character.
    """
    if len(note) > NOTE_LIMIT or not one_line(note):
        raise ValueError(f"the note is one line of at most {NOTE_LIMIT} characters")
    name = agent_name(row["task"])
    lines = [
        f"You are {name}, an agent the operator started from the hub.",
        f"Before any other hub tool, call {BIND_TOOL} with agent {json.dumps(name)} and wait until the operator signs the binding in the hub.",
        f"Task {row['task']}: {row.get('title', '')}",
        f"Objective: {row.get('objective', '')}",
        *(f"Key result: {text}" for text in key_results),
    ]
    return "\n".join([*lines, *([f"Operator note: {note}"] if note else [])])


def start_item(row: dict, prompt: str, runtime: str) -> dict:
    """Returns:
        The item the passkey signs: {kind, task, worktree, prompt_sha256,
        runtime, profile, limits}, the prompt by its sha256 and the fixed
        PROFILE and LIMITS.
    """
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return {"kind": KIND, "task": row["task"], "worktree": row["worktree"], "prompt_sha256": digest, "runtime": runtime, "profile": PROFILE, "limits": dict(LIMITS)}


def item_problem(item: object, row: dict, prompt: str, running: int) -> str | None:
    """Args:
        item: the signed item as the request carried it.
        row: the task row the hub holds now for the item's task.
        prompt: the prompt the hub builds now for that task and note.
        running: how many hub-started agents run now.

    Returns:
        Why no process may start: an unstartable task, a second start while
        one runs, an unknown runtime, or an item that differs in any field
        or byte from start_item() of the task, the prompt and its runtime;
        None only for the exact item.
    """
    if not isinstance(item, dict) or set(item) != set(FIELDS):
        return f"the start item is {{{', '.join(FIELDS)}}}"
    problem = startable(row)
    if problem:
        return problem
    if running:
        return "one hub-started agent runs already: stop it first"
    if item["runtime"] not in RUNTIMES:
        return f"runtime is one of {', '.join(RUNTIMES)}"
    expected = start_item(row, prompt, item["runtime"])
    changed = [name for name in FIELDS if item[name] != expected[name]]
    return f"the start item differs in {', '.join(changed)}" if changed else None


def settings_of() -> dict:
    """Returns:
        The only settings a hub-started agent runs with (decision 10):
        bypass modes disabled, the sandbox on, no unsandboxed command, no
        sandboxed command allowed without an ask, no network host allowed.
    """
    return {
        "permissions": {"disableBypassPermissionsMode": "disable"},
        "sandbox": {"enabled": True, "allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": False, "network": {"allowedDomains": []}},
    }


def mcp_config(hub_mcp: str) -> dict:
    """Args:
        hub_mcp: the hub's MCP url on loopback.

    Returns:
        The one MCP server a hub-started agent gets: the stdio signing proxy
        of 325 inside the box, so every hub call is signed by a session key
        the operator binds with the passkey and no unsigned path exists.

    Raises:
        ValueError for a url other than http://127.0.0.1:<port>/mcp.
    """
    if not HUB_MCP.fullmatch(hub_mcp):
        raise ValueError("the hub's MCP url is http://127.0.0.1:<port>/mcp")
    return {"mcpServers": {SERVER: {"type": "stdio", "command": BOX_PYTHON, "args": [BOX_PROXY, hub_mcp]}}}


def launch_argv(item: dict, hub_mcp: str, options: tuple[str, ...] = (), variables: tuple[str, ...] = ()) -> list[str]:
    """Args:
        item: a signed start item item_problem() passed.
        hub_mcp: the hub's MCP url on loopback.
        options: the runtime's options for the model and effort of the
            agent's signed line (requirement 501).
        variables: the NAME=value pairs the run gets inside the box for
            that line.

    Returns:
        The argv the runner starts without a shell: one headless run in the
        task's agentbox container (decision 9), ended inside the box after
        the item's wall_seconds (KILL_AFTER later by SIGKILL), restricted to
        TOOLS, in MODE, with settings_of() and only the mcp_config() server;
        the prompt goes to its input.
    """
    name = agent_name(item["task"])
    return [
        BOX, "--workspace", item["worktree"], "run",
        "timeout", f"--kill-after={KILL_AFTER}", str(item["limits"]["wall_seconds"]),
        *(["env", *variables] if variables else []), item["runtime"], *options, "-p", "--restricted", "--tools", TOOLS, MODE_FLAG, MODE,
        "--settings", json.dumps(settings_of(), sort_keys=True), "--strict-mcp-config", "--mcp-config", json.dumps(mcp_config(hub_mcp), sort_keys=True),
        "--name", name, "--output-format", "stream-json", "--verbose",
    ]


def ending(worktree: str) -> str:
    """Returns:
        The command that ends the run in the task's container, where it may
        go on after its call on the host ended.
    """
    return shlex.join([BOX, "--workspace", worktree, "down"])


def argv_problem(argv: list[str]) -> str | None:
    """Returns:
        Why the start argv would run with a bypass permission mode: a bypass
        flag, or --permission-mode bypassPermissions in either form; None
        otherwise.
    """
    for at, arg in enumerate(argv):
        if arg in BYPASS_FLAGS:
            return f"{arg} is a bypass permission mode"
        mode = argv[at + 1] if arg == MODE_FLAG and at + 1 < len(argv) else arg.partition("=")[2] if arg.startswith(f"{MODE_FLAG}=") else ""
        if mode == BYPASS_MODE:
            return f"{MODE_FLAG} {BYPASS_MODE} is a bypass permission mode"
    return None


def settings_problem(settings: object) -> str | None:
    """Args:
        settings: the agent's effective settings object.

    Returns:
        Why the settings would let the agent out of guarded (283): a bypass
        default mode or bypass not disabled, the sandbox not enabled,
        unsandboxed commands allowed, sandboxed commands allowed without an
        ask, or an allow rule; None for guarded settings.
    """
    found = settings if isinstance(settings, dict) else {}
    permissions = found.get("permissions") if isinstance(found.get("permissions"), dict) else {}
    sandbox = found.get("sandbox") if isinstance(found.get("sandbox"), dict) else {}
    if permissions.get("defaultMode") == BYPASS_MODE:
        return f"defaultMode {BYPASS_MODE} is a bypass permission mode"
    if permissions.get("disableBypassPermissionsMode") != "disable":
        return "bypass permission mode is not disabled"
    if permissions.get("allow"):
        return "the settings allow commands without an ask"
    if sandbox.get("enabled") is not True:
        return "the sandbox is not enabled"
    if sandbox.get("allowUnsandboxedCommands") is not False:
        return "unsandboxed commands are not refused"
    if sandbox.get("autoAllowBashIfSandboxed") is not False:
        return "sandboxed commands would run without an ask"
    return None
