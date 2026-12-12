#!/usr/bin/env python3
"""
Args:
    run --pin <abs path> <sha256> [--pin ...] -- <argv...>: reads every
        pinned file once, through a descriptor that follows no link, and
        refuses with exit REFUSED, naming the file on stderr, when one is
        missing, no regular file, or holds other bytes than its sha256, or
        when argv names it nowhere. Else it writes the bytes it read, mode
        0700, into a fresh 0700 directory, runs argv with every word equal
        to a pinned path replaced by that copy, removes the directory and
        exits with the command's code; a file changed after the check never
        runs.
"""

from __future__ import annotations

import os
import sys

sys.path.sort(key=lambda entry: os.path.realpath(entry) == os.path.dirname(os.path.realpath(__file__)))

import hashlib
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve()
REFUSED = 126
DIGEST = re.compile(r"[0-9a-f]{64}")
OPERATORS = frozenset("();<>|&")
SCRIPT_SUFFIXES = (".sh", ".bash", ".py", ".js", ".mjs")


class Refused(Exception):
    pass


def spec_of(text: str) -> tuple[str, str]:
    """Args:
        text: <abs path>=<sha256>, as operator.py add --pin takes it.

    Returns:
        The path and the lowercase digest.

    Raises:
        Refused: text is no such pair.
    """
    path, sep, digest = text.rpartition("=")
    digest = digest.lower()
    if not sep or not os.path.isabs(path) or not DIGEST.fullmatch(digest):
        raise Refused(f"--pin {text!r} is no <absolute path>=<sha256>")
    return path, digest


def read_pinned(path: str, digest: str) -> bytes:
    """Returns:
        The bytes of path, read once, when they hash to digest.

    Raises:
        Refused: path is missing, a link, no regular file, or differs.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as error:
        raise Refused(f"pinned file {path} cannot be read: {error.strerror}") from None
    with os.fdopen(handle, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise Refused(f"pinned file {path} is no regular file")
        data = source.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise Refused(f"pinned file {path} differs from its pin {digest[:12]}")
    return data


def simple(command: str) -> bool:
    """Returns:
        Whether command is one simple shell command, with no operator a
        wrapper in front of it would leave outside its argv.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return not any(token and set(token) <= OPERATORS for token in lexer)
    except ValueError:
        return False


def changeable_scripts(command: str, directory: str) -> list[str]:
    """Args:
        command: the row's shell command.
        directory: the row's --dir, against which relative words resolve.

    Returns:
        The absolute path of every word naming an existing script (a script
        suffix or the executable bit) that this process may change, because
        the file or its folder is writable for it.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        return []
    found = []
    for word in words:
        path = os.path.join(directory, os.path.expanduser(word))
        if not os.path.isfile(path) or not (path.endswith(SCRIPT_SUFFIXES) or os.access(path, os.X_OK)):
            continue
        if os.access(path, os.W_OK) or os.access(os.path.dirname(path), os.W_OK):
            found.append(os.path.normpath(path))
    return found


def wrapped(command: str, pins: list[tuple[str, str]], python: str) -> str:
    """Args:
        command: one simple shell command naming every pinned path as a word.
        pins: (path, sha256) pairs.
        python: the interpreter that runs this script.

    Returns:
        The row command that runs command through `pins.py run`.
    """
    words = [word for path, digest in pins for word in ("--pin", path, digest)]
    return f"{shlex.join([python, '-I', str(SCRIPT), 'run', *words, '--'])} {command}"


def pinned_in(command: str) -> list[tuple[str, str]]:
    """Returns:
        The pins of a command wrapped() built, [] for any other command.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        return []
    if words[2:4] != [str(SCRIPT), "run"] or "--" not in words:
        return []
    head = words[4:words.index("--")]
    return [(head[at + 1], head[at + 2]) for at in range(0, len(head) - 2, 3) if head[at] == "--pin"]


def mismatch(pins: list[tuple[str, str]]) -> str | None:
    """Returns:
        Why one of pins no longer holds, None when all do.
    """
    for path, digest in pins:
        try:
            read_pinned(path, digest)
        except Refused as refusal:
            return str(refusal)
    return None


def run(pins: list[tuple[str, str]], argv: list[str]) -> int:
    named = set(argv)
    contents = []
    for path, digest in pins:
        if path not in named:
            raise Refused(f"pinned file {path} is no word of the command")
        contents.append((path, read_pinned(path, digest)))
    private = tempfile.mkdtemp(prefix="kvb-pinned-")
    try:
        copies = {}
        for number, (path, data) in enumerate(contents):
            folder = Path(private) / str(number)
            folder.mkdir(mode=0o700)
            copy = folder / Path(path).name
            handle = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
            with os.fdopen(handle, "wb") as target:
                target.write(data)
            copies[path] = str(copy)
        return subprocess.run([copies.get(word, word) for word in argv], check=False).returncode
    finally:
        shutil.rmtree(private, ignore_errors=True)


def parsed(argv: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    if argv[:1] != ["run"] or "--" not in argv:
        raise Refused("usage: pins.py run --pin <abs path> <sha256> [--pin ...] -- <argv...>")
    head, command = argv[1:argv.index("--")], argv[argv.index("--") + 1:]
    if not command or len(head) % 3 or any(head[at] != "--pin" for at in range(0, len(head), 3)):
        raise Refused("usage: pins.py run --pin <abs path> <sha256> [--pin ...] -- <argv...>")
    pins = [(head[at + 1], head[at + 2].lower()) for at in range(0, len(head), 3)]
    for path, digest in pins:
        spec_of(f"{path}={digest}")
    return pins, command


def main(argv: list[str]) -> int:
    try:
        return run(*parsed(argv))
    except Refused as refusal:
        print(f"pins: {refusal}; nothing ran", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
