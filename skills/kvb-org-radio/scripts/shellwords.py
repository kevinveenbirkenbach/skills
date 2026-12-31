"""What a Bash command of an agent runs, as far as its words tell."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

SHELL = re.compile(r"[;&|`$()<>\n\r\\\"]")
SINGLE_QUOTED = re.compile(r"'[^']*'")
INTERPRETER = re.compile(r"(?:(?:/usr(?:/local)?)?/bin/)?python3?(?:\.\d+)?")
BARE_FLAGS = re.compile(r"-[bBdEIOPqsSuv]+")
SCRIPT = re.compile(r"~?/[\w./-]+")
ESCAPED = re.compile(r"\\.?", re.DOTALL)
STARTED = re.compile(r"`|\$\(")
WORD = re.compile(r"\\.?|\"(?:\\.|[^\"\\])*(?:\"|\\?$)|'[^']*(?:'|$)|[^'\"\\]+", re.DOTALL)


def simple(command: str) -> bool:
    """Returns:
        Whether the command holds no shell operator, double quote or
        backslash outside single quotes.
    """
    return not SHELL.search(SINGLE_QUOTED.sub("", command))


def calls(command: str, script: Path) -> bool:
    """Returns:
        Whether a simple() command is a plain call of script by an absolute
        or ~/ path, with python before it or without.
    """
    if not simple(command):
        return False
    try:
        argv = shlex.split(command)
        if argv and INTERPRETER.fullmatch(argv[0]):
            argv = argv[1:]
            while argv and BARE_FLAGS.fullmatch(argv[0]):
                argv = argv[1:]
        return bool(argv) and bool(SCRIPT.fullmatch(argv[0])) and Path(argv[0]).expanduser().resolve() == script
    except (ValueError, RuntimeError, OSError):
        return False


def substitutes(command: str) -> bool:
    """Returns:
        Whether the shell runs a command substitution (a backtick or $( outside
        single quotes) while it reads command.
    """
    words = (word.group() for word in WORD.finditer(command))
    return any(STARTED.search(ESCAPED.sub(" ", word)) for word in words if not word.startswith("'"))
