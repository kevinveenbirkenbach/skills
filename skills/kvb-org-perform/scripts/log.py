#!/usr/bin/env python3
"""Log subagent spawns with their quality feedback, and evaluate the table.

Usage:
    log.py spawn      hook (PreToolUse on Agent): fill a missing model and
                      effort of a general-purpose spawn whose brief names its
                      task-class from kvb-org-route, never one the call sets,
                      and append the spawn line with class, tier, model,
                      effort and mode; or block the spawn with exit 2 while
                      watch.py spawn_reason() finds the memory short
    log.py done       hook (PostToolUse on Agent): the run line of a spawn
                      that ended in the foreground, with its wall time and
                      tokens, outcome ok or failed; a later `log.py run` of
                      the same description replaces it in the evidence
    log.py feedback --description D --completed yes|no --tests pass|fail|none --redo yes|no
                      rate the latest spawn with this Agent description
    log.py followup --description D --text T
                      record an operator follow-up question or correction on it
    log.py run --description D --minutes M --tokens N|unknown --outcome ok|rework|failed|escalated [--task T] [--planner T]
                      the run line of the latest spawn with this description:
                      its class, tier, model, effort and mode, with wall time,
                      tokens and outcome; --task groups rework and escalation
                      of one task, --planner links an executor to its planner
    log.py package --package ID --mode serial|parallel --minutes M --tokens N|unknown --conflicts N --reruns N
                      one finished work package, which the mode score reads
    log.py persist    hook (PostToolUse on Bash through hooks.py post-bash):
                      append the one line a sandboxed
                      feedback or followup printed as `pending: <json>`, only
                      when the command was that bare call and the line is
                      well-formed and from the hook's own session
    log.py report     runs, rated runs and same-result rate per task class,
                      model and effort; a row qualifies at >= 90 % over >= 20

Environment:
    SUBAGENT_MODEL_LOG: the log shared by every session;
        subagent-model.jsonl in the host-only root (councilroot.py durable of
        kvb-org-organize) unless set. Writes go through its nofollow.py, so
        a link at the log or its directory fails them.
    CLAUDE_CODE_SESSION_ID: the session that rates its spawns.
    SUBAGENT_MODEL_PROC: the proc root whose meminfo and pressure/memory the
        spawn guard reads; /proc unless set.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import importlib.util
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path
from types import ModuleType

ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
ROUTE = Path(__file__).resolve().parents[2] / "kvb-org-route" / "scripts" / "route.py"


def organize(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_perform_{name}", ORGANIZE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nofollow = organize("nofollow")
LOG = Path(os.environ.get("SUBAGENT_MODEL_LOG") or organize("councilroot").durable() / "subagent-model.jsonl")
PROC = Path(os.environ.get("SUBAGENT_MODEL_PROC") or "/proc")
BLOCK = 2
TASK_CLASS = re.compile(r"^task-class:\s*(\S+)", re.MULTILINE)
PENDING = "pending: "
SCRIPT = "kvb-org-perform/scripts/log.py"
CONTROL = re.compile(r"^[();<>|&]+$")
KEYS = {
    "feedback": {"kind", "time", "session", "description", "completed", "tests", "redo"},
    "followup": {"kind", "time", "session", "description", "text"},
    "run": {"kind", "time", "session", "description", "task", "task_class", "tier", "model", "effort", "mode", "minutes", "tokens", "outcome", "planner"},
    "package": {"kind", "time", "session", "package", "mode", "minutes", "tokens", "conflicts", "reruns"},
}
QUALIFY_RUNS = 20
QUALIFY_RATE = 0.9
UNKNOWN = "unknown"
OUTCOMES = ("ok", "rework", "failed", "escalated")
MODES = ("serial", "parallel")
HARNESS = "claude-code"
FILLED_TYPES = ("general-purpose",)
INHERIT = "inherit"
HOOKED = "hook"
LAUNCHED = "async_launched"


def now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def append(line: dict) -> None:
    LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    nofollow.append(LOG.parent, LOG, json.dumps(line, sort_keys=True) + "\n", 0o600)


def record(line: dict) -> int:
    try:
        append(line)
    except OSError:
        print(PENDING + json.dumps(line, sort_keys=True))
    return 0


def pressure_text() -> str | None:
    try:
        return (PROC / "pressure" / "memory").read_text(encoding="utf-8")
    except OSError:
        return None


def route_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_perform_route", ROUTE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def routed(task_class: str) -> dict:
    """Returns:
        route.py resolve()'s spawn {harness, tier, model, effort, mode} of
        task_class on claude-code; {} for a class the matrix lacks or a
        router that cannot answer.
    """
    try:
        route = route_module()
        matrix = route.load_matrix(route.MATRIX)
        if task_class not in matrix["classes"]:
            return {}
        return route.resolve(matrix, task_class, HARNESS, route.Ask())[1]
    except (LookupError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def filled(tool: dict, spawn: dict) -> dict:
    """Args:
        tool: the Agent call's input.
        spawn: routed() of its task class.

    Returns:
        The model and effort the router adds to a general-purpose spawn on
        claude-code that sets neither itself; never one the call sets, none
        the router maps to inherit.
    """
    if spawn.get("harness") != HARNESS or (tool.get("subagent_type") or "general-purpose") not in FILLED_TYPES:
        return {}
    return {key: spawn[key] for key in ("model", "effort") if not tool.get(key) and spawn.get(key) and spawn[key] != INHERIT}


def guarded(payload: dict) -> str | None:
    """Args:
        payload: the PreToolUse event, its tool input carrying the model the
            spawn runs on.

    Returns:
        spawnguard.gate()'s refusal over this host's signals (326, 327,
        329), None when the spawn or resume may go.
    """
    guard = organize("spawnguard")
    root = organize("councilroot").root()
    held = guard.lines()
    return guard.gate(payload, root, held, guard.signals(root, held, time.time()), time.time())


def cmd_spawn() -> int:
    payload = json.load(sys.stdin)
    if payload.get("tool_name") == "SendMessage":
        refused = guarded(payload)
        if refused is not None:
            print(f"kvb-org-route: {refused}.", file=sys.stderr)
            return BLOCK
        return 0
    waits = organize("watch").spawn_reason((PROC / "meminfo").read_text(encoding="utf-8"), pressure_text())
    if waits is not None:
        print(f"kvb-org-perform: {waits}; spawn one subagent at a time.", file=sys.stderr)
        return BLOCK
    tool = payload.get("tool_input") or {}
    match = TASK_CLASS.search(tool.get("prompt", ""))
    task_class = match.group(1) if match else "unclassified"
    spawn = routed(task_class) if match else {}
    added = filled(tool, spawn)
    refused = guarded({**payload, "tool_input": {**tool, **added}})
    if refused is not None:
        print(f"kvb-org-route: {refused}.", file=sys.stderr)
        return BLOCK
    append({
        "kind": "spawn",
        "time": now(),
        "session": payload.get("session_id", ""),
        "description": tool.get("description", ""),
        "subagent_type": tool.get("subagent_type") or "general-purpose",
        "task_class": task_class,
        "model": tool.get("model") or added.get("model") or "default",
        "effort": tool.get("effort") or added.get("effort") or "default",
        "tier": spawn.get("tier", UNKNOWN),
        "mode": spawn.get("mode", UNKNOWN),
        "filled": sorted(added),
    })
    if added:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {**tool, **added}}}))
    return 0


def hooked_run(payload: dict) -> dict | None:
    """Args:
        payload: the PostToolUse event of an Agent call.

    Returns:
        The run line of a spawn that ended in the foreground: class, tier,
        model, effort and mode of its latest spawn line, minutes and tokens
        from the tool response, outcome ok when it completed, else failed,
        marked by HOOKED; None for a background launch, a response without a
        duration, or a spawn the log does not hold.
    """
    response = payload.get("tool_response")
    if not isinstance(response, dict) or response.get("status") == LAUNCHED:
        return None
    duration, tokens = response.get("totalDurationMs"), response.get("totalTokens")
    if not isinstance(duration, int | float) or isinstance(duration, bool) or duration < 0:
        return None
    tool = payload.get("tool_input") or {}
    session, description = payload.get("session_id", ""), tool.get("description", "")
    found = [line for line in lines() if line["kind"] == "spawn" and (line["session"], line["description"]) == (session, description)]
    if not found:
        return None
    return {
        "kind": "run", "time": now(), "session": session, "description": description, "task": description, "planner": "", "by": HOOKED,
        "minutes": round(duration / 60000, 2), "tokens": tokens if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0 else UNKNOWN,
        "outcome": "ok" if response.get("status") == "completed" else "failed",
        **{key: str(found[-1].get(key) or UNKNOWN) for key in ("task_class", "tier", "model", "effort", "mode")},
    }


def cmd_done() -> int:
    line = hooked_run(json.load(sys.stdin))
    if line is not None:
        with contextlib.suppress(OSError):
            append(line)
    return 0


def rated(kind: str, args: argparse.Namespace, **fields: object) -> dict:
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        sys.exit("log.py: CLAUDE_CODE_SESSION_ID is not set")
    return {"kind": kind, "time": now(), "session": session, "description": args.description, **fields}


def invoked_kind(command: str) -> str | None:
    if "$(" in command or "`" in command:
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    if any(CONTROL.match(token) for token in tokens):
        return None
    if tokens[:1] in (["python3"], ["python"]):
        tokens = tokens[1:]
    if len(tokens) < 2 or not tokens[0].endswith(SCRIPT) or tokens[1] not in KEYS:
        return None
    return tokens[1]


def measured(line: dict) -> bool:
    minutes, tokens = line["minutes"], line["tokens"]
    return isinstance(minutes, int | float) and not isinstance(minutes, bool) and minutes >= 0 and (tokens == UNKNOWN or (isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0))


def well_formed(line: object, kind: str, session: str) -> bool:
    if not isinstance(line, dict) or set(line) != KEYS[kind] or line["kind"] != kind or line["session"] != session or not isinstance(line["time"], str):
        return False
    if kind == "package":
        counts = all(isinstance(line[key], int) and not isinstance(line[key], bool) and line[key] >= 0 for key in ("conflicts", "reruns"))
        return isinstance(line["package"], str) and line["mode"] in MODES and measured(line) and counts
    if not isinstance(line["description"], str):
        return False
    if kind == "feedback":
        return isinstance(line["completed"], bool) and isinstance(line["redo"], bool) and line["tests"] in ("pass", "fail", "none")
    if kind == "run":
        texts = all(isinstance(line[key], str) for key in ("task", "task_class", "tier", "model", "effort", "mode", "planner"))
        return texts and line["outcome"] in OUTCOMES and measured(line)
    return isinstance(line["text"], str)


def cmd_persist() -> int:
    payload = json.load(sys.stdin)
    kind = invoked_kind((payload.get("tool_input") or {}).get("command", ""))
    if not kind:
        return 0
    response = payload.get("tool_response")
    stdout = response.get("stdout", "") if isinstance(response, dict) else str(response or "")
    pending = [text[len(PENDING):] for text in stdout.splitlines() if text.startswith(PENDING)]
    if len(pending) != 1:
        return 0
    try:
        line = json.loads(pending[0])
    except json.JSONDecodeError:
        return 0
    if well_formed(line, kind, payload.get("session_id", "")):
        append(line)
    return 0


def lines() -> list[dict]:
    """Returns:
    The log's lines that are JSON objects, in order; a broken line is skipped.
    """
    found = []
    for text in LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []:
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict) and "kind" in line:
            found.append(line)
    return found


def run_lines(task_class: str | None = None) -> list[dict]:
    """Args:
        task_class: only the lines of this class; every class when None.

    Returns:
        The lines of kind "run" in log order, the one reader of minutes per
        run that tasks() and the hub's flow records share; a hook's line gives
        way to a `log.py run` line of the same session and description.
    """
    every = [
        line
        for line in lines()
        if line["kind"] == "run"
        and (task_class is None or line.get("task_class") == task_class)
    ]
    by_hand = {
        (line.get("session"), line.get("description"))
        for line in every
        if line.get("by") != HOOKED
    }
    return [
        line
        for line in every
        if line.get("by") != HOOKED
        or (line.get("session"), line.get("description")) not in by_hand
    ]


def runs() -> list[dict]:
    current: dict[tuple[str, str], dict] = {}
    found: list[dict] = []
    for line in lines():
        if line["kind"] not in ("spawn", "feedback", "followup"):
            continue
        key = (line["session"], line["description"])
        if line["kind"] == "spawn":
            current[key] = {**line, "feedback": None, "followups": 0}
            found.append(current[key])
        elif key in current and line["kind"] == "feedback":
            current[key]["feedback"] = line
        elif key in current and line["kind"] == "followup":
            current[key]["followups"] += 1
    return found


def tasks(task_class: str) -> list[dict]:
    """Args:
        task_class: the class whose lines of kind "run" count; such a line
            holds task_class, task, tier, minutes, tokens (a count or
            UNKNOWN) and outcome (ok, rework, failed, escalated).

    Returns:
        Per task, in log order: the tier of its first line, minutes summed
        over all its lines, tokens summed or None once a line logs UNKNOWN,
        and ok when every line of it has outcome ok; a hook's run line gives
        way to a `log.py run` line of the same session and description.
    """
    found: dict[str, dict] = {}
    for line in run_lines(task_class):
        task = found.setdefault(
            line["task"],
            {"tier": line["tier"], "minutes": 0.0, "tokens": 0, "ok": True},
        )
        task["minutes"] += line["minutes"]
        task["tokens"] = None if task["tokens"] is None or line["tokens"] == UNKNOWN else task["tokens"] + line["tokens"]
        task["ok"] = task["ok"] and line["outcome"] == "ok"
    return list(found.values())


def packages() -> list[dict]:
    """Returns:
        Per work package of the "package" lines, in log order: the mode of
        its first line, minutes summed, tokens summed or None once a line
        logs UNKNOWN, and ok when no line of it counts a merge conflict or a
        rerun.
    """
    found: dict[str, dict] = {}
    for line in lines():
        if line["kind"] != "package":
            continue
        package = found.setdefault(line["package"], {"mode": line["mode"], "minutes": 0.0, "tokens": 0, "ok": True})
        package["minutes"] += line["minutes"]
        package["tokens"] = None if package["tokens"] is None or line["tokens"] == UNKNOWN else package["tokens"] + line["tokens"]
        package["ok"] = package["ok"] and not line["conflicts"] and not line["reruns"]
    return list(found.values())


def spawned(session: str, description: str) -> dict:
    """Returns:
        The latest spawn line of session with description.

    Raises:
        SystemExit: no spawn of that session carries description.
    """
    found = [line for line in lines() if line["kind"] == "spawn" and (line["session"], line["description"]) == (session, description)]
    if not found:
        sys.exit(f"log.py: no spawn of this session is logged with description {description!r}")
    return found[-1]


def tokens_of(text: str) -> int | str:
    if text == UNKNOWN:
        return UNKNOWN
    if not text.isdigit():
        sys.exit(f"log.py: --tokens takes a count or {UNKNOWN}, got {text!r}")
    return int(text)


def run_line(args: argparse.Namespace) -> dict:
    line = rated("run", args, task=args.task or args.description, planner=args.planner or "", minutes=args.minutes, tokens=tokens_of(args.tokens), outcome=args.outcome)
    spawn = spawned(line["session"], args.description)
    return {**line, **{key: str(spawn.get(key) or UNKNOWN) for key in ("task_class", "tier", "model", "effort", "mode")}}


def package_line(args: argparse.Namespace) -> dict:
    line = rated("package", argparse.Namespace(description=""), package=args.package, mode=args.mode, minutes=args.minutes, tokens=tokens_of(args.tokens), conflicts=args.conflicts, reruns=args.reruns)
    del line["description"]
    return line


def same_result(run: dict) -> bool:
    feedback = run["feedback"]
    return feedback["completed"] and not feedback["redo"] and feedback["tests"] != "fail" and not run["followups"]


def cmd_report() -> int:
    rows: dict[tuple[str, str, str], list[dict]] = {}
    for run in runs():
        rows.setdefault((run["task_class"], run["model"], run["effort"]), []).append(run)
    print("task_class\tmodel\teffort\truns\trated\tsame\trate\tqualifies")
    for (task_class, model, effort), group in sorted(rows.items()):
        rated_runs = [r for r in group if r["feedback"]]
        same = sum(map(same_result, rated_runs))
        rate = same / len(rated_runs) if rated_runs else 0.0
        qualifies = len(rated_runs) >= QUALIFY_RUNS and rate >= QUALIFY_RATE
        print(f"{task_class}\t{model}\t{effort}\t{len(group)}\t{len(rated_runs)}\t{same}\t{rate:.0%}\t{'yes' if qualifies else 'no'}")
    return 0


def main() -> int:
    if sys.argv[1:] == ["persist"]:
        return cmd_persist()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("spawn")
    sub.add_parser("done")
    feedback = sub.add_parser("feedback")
    feedback.add_argument("--description", required=True)
    feedback.add_argument("--completed", required=True, choices=("yes", "no"))
    feedback.add_argument("--tests", required=True, choices=("pass", "fail", "none"))
    feedback.add_argument("--redo", required=True, choices=("yes", "no"))
    followup = sub.add_parser("followup")
    followup.add_argument("--description", required=True)
    followup.add_argument("--text", required=True)
    run = sub.add_parser("run")
    run.add_argument("--description", required=True)
    run.add_argument("--minutes", required=True, type=float)
    run.add_argument("--tokens", required=True)
    run.add_argument("--outcome", required=True, choices=OUTCOMES)
    run.add_argument("--task")
    run.add_argument("--planner")
    package = sub.add_parser("package")
    package.add_argument("--package", required=True)
    package.add_argument("--mode", required=True, choices=MODES)
    package.add_argument("--minutes", required=True, type=float)
    package.add_argument("--tokens", required=True)
    package.add_argument("--conflicts", required=True, type=int)
    package.add_argument("--reruns", required=True, type=int)
    sub.add_parser("persist")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "spawn":
        return cmd_spawn()
    if args.command == "done":
        return cmd_done()
    if args.command in ("run", "package") and (args.minutes < 0 or min(getattr(args, "conflicts", 0), getattr(args, "reruns", 0)) < 0):
        parser.error("--minutes, --conflicts and --reruns take values of at least 0")
    if args.command == "run":
        return record(run_line(args))
    if args.command == "package":
        return record(package_line(args))
    if args.command == "feedback":
        return record(rated(
            "feedback", args, completed=args.completed == "yes", tests=args.tests, redo=args.redo == "yes"
        ))
    if args.command == "followup":
        return record(rated("followup", args, text=args.text))
    if args.command == "persist":
        return cmd_persist()
    return cmd_report()


if __name__ == "__main__":
    sys.exit(main())
