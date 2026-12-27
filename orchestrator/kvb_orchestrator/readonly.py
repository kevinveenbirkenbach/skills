from __future__ import annotations

import fnmatch
import json
import re
import shlex
from pathlib import Path

from .errors import ToolError
from .signed import matcher, scopes, signing

KEYS = ("id", "tool", "title", "sentence", "pattern", "allows", "refusals")
REFUSAL_KEYS = ("why", "example")
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TEXT_LIMIT = 200
COMMAND_LIMIT = 500
ENTRY_LIMIT = 40
EXAMPLE_LIMIT = 12
PREFIX = "readonly:"
FROM_FILE = re.compile(r"-\w*F.*|--body-file(?:=.*)?", re.DOTALL)
COMMENT = re.compile(r"(?![^@]*@)gh (?:pr|issue) comment(?: (?:'[^']*'|\"[^\"$`\\]*\"|[^\s'\"$`\\;&|<>(){}*?\[\]])+)+")
EVERY_DIRECTORY = scopes.typed(scopes.EVERYWHERE, "")
DEFAULTS = json.loads(Path(__file__).with_name("readonly.json").read_text(encoding="utf-8"))


def text_of(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ToolError(f"{name} must be text of 1 to {limit} characters")
    return value


def examples_of(value: object, name: str) -> list:
    if not isinstance(value, list) or not 1 <= len(value) <= EXAMPLE_LIMIT:
        raise ToolError(f"{name} must list 1 to {EXAMPLE_LIMIT} examples")
    return value


def fits(pattern: str, command: str) -> bool:
    """Returns:
        Whether a rule of the regex and every directory allows the command:
        matcher.command_problem(), so also gh_calls.problem() of a gh call.
    """
    return matcher.command_problem([{"pattern": pattern, signing.SYNTAX: signing.REGEX, "scope": EVERY_DIRECTORY}], command) is None


def entry_setting(raw: object, index: int) -> dict:
    """Args:
        raw: one catalogue entry, KEYS: id, tool (a glob of the tool), title
            and sentence in plain words, pattern (a regex in the safe subset
            of signing.regex_problem()), allows (commands it must allow) and
            refusals ({why, example}: forms it must refuse).

    Returns:
        The entry; refused when the pattern lies outside the safe subset,
        or as fits() decides misses one of its allows or allows one of its
        refusals.
    """
    name = f"readonly[{index}]"
    if not isinstance(raw, dict) or set(raw) != set(KEYS):
        raise ToolError(f"{name} must hold exactly {', '.join(KEYS)}")
    if not isinstance(raw["id"], str) or not ID.fullmatch(raw["id"]):
        raise ToolError(f"{name}.id must be 1 to 40 lower-case letters, digits or dashes")
    entry = {key: text_of(raw[key], f"{name}.{key}", TEXT_LIMIT) for key in ("tool", "title", "sentence")}
    problem = signing.regex_problem(raw["pattern"])
    if problem:
        raise ToolError(f"{name}.pattern: {problem}")
    allows = [text_of(command, f"{name}.allows", COMMAND_LIMIT) for command in examples_of(raw["allows"], f"{name}.allows")]
    missed = [command for command in allows if not fits(raw["pattern"], command)]
    if missed:
        raise ToolError(f"{name}.pattern does not allow {missed[0][:80]}")
    refusals = []
    for refusal in examples_of(raw["refusals"], f"{name}.refusals"):
        if not isinstance(refusal, dict) or set(refusal) != set(REFUSAL_KEYS):
            raise ToolError(f"{name}.refusals must hold exactly why and example")
        refusals.append({"why": text_of(refusal["why"], f"{name}.refusals.why", TEXT_LIMIT), "example": text_of(refusal["example"], f"{name}.refusals.example", COMMAND_LIMIT)})
    passed = [refusal["example"] for refusal in refusals if fits(raw["pattern"], refusal["example"])]
    if passed:
        raise ToolError(f"{name}.pattern allows its refusal {passed[0][:80]}")
    return {"id": raw["id"], **entry, "pattern": raw["pattern"], "allows": allows, "refusals": refusals}


def readonly_setting(raw: object) -> list[dict]:
    """Args:
        raw: the read-only catalogue (237), at most ENTRY_LIMIT entries as
            entry_setting() takes them, the ids distinct.

    Returns:
        The catalogue in its order.
    """
    if not isinstance(raw, list) or len(raw) > ENTRY_LIMIT:
        raise ToolError(f"readonly must list at most {ENTRY_LIMIT} entries")
    entries = [entry_setting(entry, index) for index, entry in enumerate(raw)]
    if len({entry["id"] for entry in entries}) != len(entries):
        raise ToolError("readonly ids must be distinct")
    return entries


def matching(entries: list[dict], tool: str, command: str) -> list[dict]:
    """Args:
        entries: the catalogue.
        tool: the ask's tool.
        command: the ask's command.

    Returns:
        The entries whose tool glob names the tool and whose pattern fits()
        the command, in catalogue order. A call outside the sandbox fits
        none: the hook sends its whole input as the command
        (permission_hook.summary()), which no pattern reads.
    """
    return [entry for entry in entries if fnmatch.fnmatchcase(tool, entry["tool"]) and fits(entry["pattern"], command)]


def harmless(entries: list[dict], tool: str, command: str) -> bool:
    """Returns:
        Whether the command is matching() a form that only reads, or is one
        COMMENT that calls nobody and nothing else and shows its text, so it
        changes no code of a pull request.
    """
    shown = COMMENT.fullmatch(command) is not None and not any(map(FROM_FILE.fullmatch, shlex.split(command)))
    return shown or bool(matching(entries, tool, command))


def chosen(picks: object, offered: list[dict]) -> dict | None:
    """Args:
        picks: a pick list, or PREFIX plus the id of a read-only entry.
        offered: the entries matching() the command.

    Returns:
        The offered entry the picks name, None for a pick list.

    Raises:
        ToolError when picks name a read-only entry that is not offered for
        the command.
    """
    if not isinstance(picks, str):
        return None
    found = next((entry for entry in offered if picks == f"{PREFIX}{entry['id']}"), None)
    if found is None:
        raise ToolError(f"{picks[:60]} is no read-only form this command fits")
    return found


def shown(entry: dict) -> dict:
    """Returns:
        What the page shows of an entry: id, title, sentence and the reasons
        of its refusals, without the pattern.
    """
    return {"id": entry["id"], "title": entry["title"], "sentence": entry["sentence"], "refuses": list(dict.fromkeys(refusal["why"] for refusal in entry["refusals"]))}
