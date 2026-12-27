from __future__ import annotations

import re
from pathlib import Path

ENV = "env"
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
ENV_LIMIT = 16
ENV_VALUE_LIMIT = 1000
INERT_NAMES = frozenset({"LANG", "LANGUAGE", "TZ", "TERM", "COLUMNS", "LINES", "NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CI"})
INERT_PREFIXES = ("LC_",)
FIXED_VALUES = {"GH_CONFIG_DIR": frozenset({str(Path.home() / ".config" / "gh-agents")})}
UNCOVERED = "no rule may cover it: only variables that load no code, read no other config and pass no options are covered"
NOT_FIXED = "a rule covers it only set to exactly one of"
FILE_NAMES = frozenset({"LANG", "LANGUAGE", "TZ"})
FILE_PREFIXES = ("LC_",)
FILE_VALUE = "glibc reads a file from this value: a :-separated part starts with / or . or holds .., or TZ starts with :"


def env_rule(rule: dict, env: dict[str, str]) -> dict:
    """Args:
        rule: a rule_payload() of kind ask.
        env: {name: value glob} of each variable a command the rule allows
            may set behind env, env_problem() None.

    Returns:
        The rule payload with ENV when env names a variable; a rule without
        ENV allows only commands that set none, so every rule signed before
        ENV existed verifies and matches unchanged.
    """
    return {**rule, ENV: env} if env else rule


def inert(name: str) -> bool:
    """Returns:
        Whether a rule may cover a command that sets the variable: one of
        INERT_NAMES or a name starting with one of INERT_PREFIXES, the
        allow-list of variables that load no code, change no config, home or
        path lookup and pass no options to a program. Every other variable
        keeps every command that sets it uncovered.
    """
    return name in INERT_NAMES or name.startswith(INERT_PREFIXES)


def file_value(name: str, value: str) -> bool:
    """Returns:
        Whether name is one of FILE_NAMES or starts with one of
        FILE_PREFIXES and value is shaped like a path to a locale, gettext
        or zone file of the caller's choice: a :-separated part starts with
        / or . or holds .., or a TZ value starts with :. A zone name such as
        Europe/Berlin is no such path.
    """
    if name not in FILE_NAMES and not name.startswith(FILE_PREFIXES):
        return False
    return (name == "TZ" and value.startswith(":")) or any(part.startswith(("/", ".")) or ".." in part for part in value.split(":"))


def env_value_problem(name: str, value: str) -> str:
    """Args:
        name: a variable a command sets, or a rule lets it set.
        value: the value the command sets, or the rule's value glob.

    Returns:
        "" when a rule may cover the setting: name is inert() and value no
        file_value(), or one of FIXED_VALUES and value equals one of its
        fixed values character for character; else why no rule may
        (FILE_VALUE, UNCOVERED or NOT_FIXED).
    """
    if inert(name):
        return FILE_VALUE if file_value(name, value) else ""
    if name in FIXED_VALUES:
        return "" if value in FIXED_VALUES[name] else f"{NOT_FIXED} {', '.join(sorted(FIXED_VALUES[name]))}"
    return UNCOVERED
