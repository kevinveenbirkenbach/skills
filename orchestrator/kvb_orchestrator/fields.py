from __future__ import annotations

import json
import math
import re

from .errors import ToolError
from .signed import limits, signing

WAIT_CAP = 300
# Claude Code's MCP client abandons a tool call before 240 s ("The operation timed out."); 50 s proved safe 2026-11-27.
MCP_WAIT_CAP = 50
TEXT_LIMIT = 20_000
COMMAND_LIMIT = 4000
PATH_LIMIT = limits.PATH_LIMIT
NAME_LIMIT = 120
REASON_LIMIT = 300
DESCRIPTION_LIMIT = 1000
OPTION_LIMIT = 12
COUNT = re.compile(r"[0-9]{1,12}")
PATH = re.compile(rf"/[^\x00-\x1f\x7f]{{0,{PATH_LIMIT - 1}}}")
LINE = r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{{1,{0}}}"
ORDER_NAME = re.compile(r"(?![\s-])[^,\x00-\x1f\x7f]{1,200}")
FIELDS = {
    "repo": (PATH, "an absolute path"),
    "worktree": (PATH, "an absolute path"),
    "page": (PATH, "an absolute path"),
    "branch": (re.compile(r"[\w./@+-]{1,255}"), "a branch name"),
    "tree": (re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}"), "the hash git write-tree prints"),
    "title": (re.compile(LINE.format(200)), "one line of 1 to 200 characters"),
    "agent": (re.compile(LINE.format(200)), "one line of 1 to 200 characters"),
    "agent_session": (re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}"), "a session id of 1 to 200 letters, digits, dots, pluses, underscores or dashes"),
    "to": (re.compile(LINE.format(200)), "an agent name, one line of 1 to 200 characters"),
    "reason": (re.compile(LINE.format(REASON_LIMIT)), f"one line of 1 to {REASON_LIMIT} characters"),
    "label": (re.compile(LINE.format(NAME_LIMIT)), f"one line of 1 to {NAME_LIMIT} characters"),
    "tool": (re.compile(LINE.format(200)), "one line of 1 to 200 characters"),
    "id": (re.compile(r"[0-9a-f]{16}"), "an id the Orchestrator returned"),
    "call_key": (re.compile(r"[0-9a-f]{64}"), "the sha256 hex digest signing.call_key() gives the tool call"),
    "sent": (re.compile(r"[0-9a-f]{32}"), "the 32 hex digits the hook gives one question"),
    "closer": (re.compile(r"[A-Za-z0-9_-]{32,128}"), "the hook's closer token of the session, 32 to 128 URL-safe characters"),
}


def expect(arguments: dict, names: tuple[str, ...]) -> None:
    problems = [f"missing argument {name}" for name in names if name not in arguments]
    problems += [f"unknown argument {key}" for key in sorted(map(str, arguments)) if key not in names]
    if problems:
        raise ToolError("; ".join(problems))


def field(arguments: dict, name: str) -> str:
    pattern, hint = FIELDS[name]
    value = arguments[name]
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ToolError(f"{name} must be {hint}")
    visible({name: value})
    return value


def visible(value: object) -> None:
    """Args:
        value: an object of named texts, or a list of them, that reaches a
            signed payload or the approval prompt.

    Raises:
        ToolError with the reason signing.hidden_problem() gives for the
        first text holding an invisible, format, control or look-alike
        character.
    """
    hidden = signing.hidden_problem(value, "value")
    if hidden:
        raise ToolError(hidden)


def bounded(arguments: dict, name: str, limit: int) -> str:
    value = arguments[name]
    if not isinstance(value, str) or len(value) > limit:
        raise ToolError(f"{name} must be text of at most {limit} characters")
    return value


def message_text(arguments: dict, name: str) -> str:
    value = bounded(arguments, name, TEXT_LIMIT)
    if not value.strip():
        raise ToolError(f"{name} must not be empty")
    return value.strip()


def seconds(arguments: dict, name: str, cap: float) -> float:
    value = arguments[name]
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < math.inf:
        raise ToolError(f"{name} must be a finite number of seconds, 0 or more")
    return float(min(value, cap))


def flag_of(payload: dict, name: str) -> bool:
    """Args:
        name: an optional flag of payload, such as bound, which the hook
            sends when its registration also closes the session's cards, or
            raw, which it sends for a Bash line it cannot verify
            (permission_hook.unapprovable()).

    Returns:
        That flag, popped from payload; False when absent.
    """
    found = payload.pop(name, False)
    if not isinstance(found, bool):
        raise ToolError(f"{name} must be true or false")
    return found


def decode(body: bytes) -> dict:
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise ToolError("body must be a JSON object") from None
    if not isinstance(data, dict):
        raise ToolError("body must be a JSON object")
    return data


def single(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    if values is None:
        return None
    if len(values) != 1:
        raise ToolError(f"{name} must be given once")
    return values[0]


def instant(query: dict[str, list[str]], name: str) -> float | None:
    text = single(query, name)
    if text is None or text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise ToolError(f"{name} must be seconds since the epoch") from None
    if not 0 <= value < 1e11:
        raise ToolError(f"{name} must be seconds since the epoch")
    return value


def whole(query: dict[str, list[str]], name: str) -> int | None:
    text = single(query, name)
    if text is None or text == "":
        return None
    if not COUNT.fullmatch(text):
        raise ToolError(f"{name} must be a whole number")
    return int(text)


def new_order(payload: dict) -> list[str]:
    """Args:
        payload: a new order of the agents; its "agents" are taken out of it.

    Returns:
        The names, the first in rank first.
    """
    names = payload.pop("agents", None)
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and ORDER_NAME.fullmatch(n) for n in names):
        raise ToolError("agents must be a non-empty list of agent names without commas")
    if len(set(names)) != len(names):
        raise ToolError("agents must be distinct")
    return names
