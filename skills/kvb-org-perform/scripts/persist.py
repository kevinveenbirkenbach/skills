from __future__ import annotations

import json
import re
import shlex

PENDING = "pending: "
SCRIPT = "kvb-org-perform/scripts/log.py"
ROUTED = "kvb-org-route/scripts/route.py"
CONTROL = re.compile(r"^[();<>|&]+$")
KEYS = {
    "feedback": {"kind", "time", "session", "description", "completed", "tests", "redo"},
    "followup": {"kind", "time", "session", "description", "text"},
    "run": {"kind", "time", "session", "description", "task", "task_class", "tier", "model", "effort", "mode", "minutes", "tokens", "outcome", "planner"},
    "package": {"kind", "time", "session", "package", "mode", "minutes", "tokens", "conflicts", "reruns"},
    "spawn": {"kind", "time", "session", "description", "subagent_type", "task_class", "harness", "tier", "model", "effort", "mode", "where"},
}
CALLS = {**{(SCRIPT, kind): kind for kind in ("feedback", "followup", "run", "package")}, (ROUTED, "resolve"): "spawn"}
PLACES = ("local", "cloud")
UNKNOWN = "unknown"
OUTCOMES = ("ok", "rework", "failed", "escalated")
MODES = ("serial", "parallel")


def tokens_of(command: str) -> list[str] | None:
    """Returns:
        The words of a bare call command without a leading python; None for
        a command with a substitution or a control operator, one that does
        not lex, or one of fewer than two words.
    """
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
    return tokens if len(tokens) >= 2 else None


def invoked_kind(command: str) -> str | None:
    """Returns:
        The kind of line CALLS maps the bare call command makes: log.py
        feedback, followup, run or package, or route.py resolve's spawn;
        None for any other command.
    """
    tokens = tokens_of(command)
    if tokens is None:
        return None
    return next((kind for (script, sub), kind in CALLS.items() if tokens[0].endswith(script) and tokens[1] == sub), None)


def count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def measured(line: dict) -> bool:
    minutes, tokens = line["minutes"], line["tokens"]
    return isinstance(minutes, int | float) and not isinstance(minutes, bool) and minutes >= 0 and (tokens == UNKNOWN or count(tokens))


def strings(line: dict, keys: tuple[str, ...]) -> bool:
    return all(isinstance(line[key], str) for key in keys)


def package_ok(line: dict) -> bool:
    return isinstance(line["package"], str) and line["mode"] in MODES and measured(line) and count(line["conflicts"]) and count(line["reruns"])


def spawn_ok(line: dict) -> bool:
    return strings(line, ("subagent_type", "task_class", "harness", "tier", "model", "effort", "mode")) and line["where"] in PLACES


def feedback_ok(line: dict) -> bool:
    return isinstance(line["completed"], bool) and isinstance(line["redo"], bool) and line["tests"] in ("pass", "fail", "none")


def run_ok(line: dict) -> bool:
    return strings(line, ("task", "task_class", "tier", "model", "effort", "mode", "planner")) and line["outcome"] in OUTCOMES and measured(line)


KIND_OK = {"spawn": spawn_ok, "feedback": feedback_ok, "run": run_ok, "followup": lambda line: isinstance(line["text"], str)}


def well_formed(line: object, kind: str, session: str) -> bool:
    """Returns:
        Whether line holds exactly the keys of KEYS[kind], this session and
        values of the right type for its kind.
    """
    if not isinstance(line, dict) or set(line) != KEYS[kind] or line["kind"] != kind or line["session"] != session or not isinstance(line["time"], str):
        return False
    if kind == "package":
        return package_ok(line)
    return isinstance(line["description"], str) and KIND_OK[kind](line)


def pending_line(payload: dict) -> tuple[dict, str] | None:
    """Args:
        payload: the PostToolUse payload of a Bash call.

    Returns:
        The one well-formed line the bare call printed as pending: and its
        kind; None for any other call or output.
    """
    kind = invoked_kind((payload.get("tool_input") or {}).get("command", ""))
    if not kind:
        return None
    response = payload.get("tool_response")
    stdout = response.get("stdout", "") if isinstance(response, dict) else str(response or "")
    pending = [text[len(PENDING):] for text in stdout.splitlines() if text.startswith(PENDING)]
    if len(pending) != 1:
        return None
    try:
        line = json.loads(pending[0])
    except json.JSONDecodeError:
        return None
    return (line, kind) if well_formed(line, kind, payload.get("session_id", "")) else None
