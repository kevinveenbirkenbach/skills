"""How the permission hook words an ask that only Claude Code's own dialog can answer."""

from __future__ import annotations

import re

import git_lines
import signing

REASON_LIMIT = 2000
EXCERPT_LIMIT = 300
NAMED = r"(?:authorization|cookie|token|secret|passw|passphrase|credential|key)[\w.-]*"
LOGIN = re.compile(
    rf"""(://)[^/\s]+(?=@)
    |({NAMED}["']?\s*:\s*["']?)[^"'\n]+
    |({NAMED}=|(?<![\w-])-[\w-]*{NAMED}\ +)(?:\\?"[^"]*"?|'[^']*'?|[^\s"']+)
    |(\s(?:-u|--user)[\ =]?(?:\\?["'])?[^\s:"'\\]+:)(?:\\?["'])?[^\s"'\\]+""",
    re.IGNORECASE | re.VERBOSE,
)
FILES = ("file_path", "notebook_path")


def clean(text: str) -> str:
    """Returns:
        text on one line for the terminal and the agent: every character
        signing.unseen() names, a C0 or C1 control, a bidi or zero-width
        character among them, shown as ?, but a selector signing.presented()
        accepts; cut at REASON_LIMIT.
    """
    stripped = text.strip()
    return "".join("?" if signing.unseen(char) and not signing.presented(stripped, index) else char for index, char in enumerate(stripped))[:REASON_LIMIT]


def raw_card(hook: dict) -> bool:
    """Returns:
        Whether the Bash call of a permission_hook.unapprovable() ask may
        reach the hub raw: git_lines.raw_card() of the command it runs, never
        of its summary(), whose JSON hides a tab or a newline as an escape.
    """
    command = hook["tool_input"].get("command") if isinstance(hook.get("tool_input"), dict) else None
    return isinstance(command, str) and git_lines.raw_card(command)


def excerpt(text: str, left: int) -> str:
    """Args:
        text: what names the dialog, of any length.
        left: how many characters of the ask are not in text.

    Returns:
        The first EXCERPT_LIMIT characters of it, enough to know the dialog
        by, each line through clean(), so the hub never refuses them, what
        LOGIN names as a login or a secret left out, and how many more
        characters there are.
    """
    masked = LOGIN.sub(lambda found: f"{found[found.lastindex]}…", text[:REASON_LIMIT])
    lines = masked[:EXCERPT_LIMIT].replace("\t", " ").split("\n")
    rest = left + max(len(text) - REASON_LIMIT, 0) + max(len(masked) - EXCERPT_LIMIT, 0)
    return "\n".join([*map(clean, lines), *([f"… and {rest} more characters, all in its window"] if rest > 0 else [])])


def named(hook: dict, command: str) -> str:
    """Args:
        command: the permission_hook.summary() of the call.

    Returns:
        What names the dialog to the operator: the file of a call that writes
        one, never its text, the questions of one that asks, else command.
    """
    given = hook["tool_input"] if isinstance(hook.get("tool_input"), dict) else {}
    file = next((given[name] for name in FILES if isinstance(given.get(name), str)), "")
    listed = given["questions"] if isinstance(given.get("questions"), list) else []
    asked = "\n".join(str(one["question"]) for one in listed if isinstance(one, dict) and one.get("question"))
    return next(filter(str.strip, (file, asked)), command)


def told_words(hook: dict, ask: dict) -> dict[str, str]:
    """Args:
        ask: the permission_hook.facts() of the hook.

    Returns:
        What a card that grants nothing says in place of the ask's own words,
        in characters the hub takes.
    """
    words = named(hook, ask["command"])
    return {"command": excerpt(words, max(len(ask["command"]) - len(words), 0)), "cwd": clean(ask["cwd"])}
