"""Args:
    What operator.py run does with a row's output (pick b541b3de);
    operator.py loads this file beside itself: execute() runs the command
    and keeps the last KEEP_BYTES of its stdout and stderr, kept() writes
    the masked last TAIL_LINES of a failed row to LOGS/<slug>.log (0600,
    folder 0700) and names where they stay. Masking takes the patterns of
    kvb-check-leaks (leaks.py SHAPES, ASSIGNED, WORD with random_word()),
    then NAMED for the value of a secret-named key.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import select
import subprocess
import sys
import termios
import urllib.parse
from pathlib import Path
from types import ModuleType

LEAKS = Path(__file__).resolve().parents[2] / "kvb-check-leaks" / "scripts" / "leaks.py"
LOGS = Path.home() / ".local" / "state" / "agents-shared" / "operator-logs"
TERMINAL = "the terminal the operator ran operator.py run in"
PREFIX = "operator/"
MASK = "[masked]"
TAIL_LINES = 60
KEEP_BYTES = 1 << 20
DRAIN_SECONDS = 0.2
NAMED = re.compile(r"(?i)((?<![\w.-])[\w.-]*(?:password|secret|token|key|credential)[\w.-]*[\"']?[ \t]*[:=][ \t]*)\S.*")
ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]")


def leaks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_operator_leaks", LEAKS)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def chunk_of(source: int) -> bytes | None:
    """Returns:
        What the non-blocking source holds now, b"" at its end, None while
        it is open and empty.
    """
    try:
        return os.read(source, 4096)
    except BlockingIOError:
        return None
    except OSError:
        return b""


def pump(streams: dict[int, int], kept: bytearray) -> bool:
    """Args:
        streams: each open source with the terminal descriptor it goes to; a
            source at its end leaves it.
        kept: the output so far, cut to its last KEEP_BYTES.

    Returns:
        Whether any source gave output.
    """
    moved = False
    for source, target in list(streams.items()):
        chunk = chunk_of(source)
        if chunk:
            moved = True
            kept += chunk
            del kept[:-KEEP_BYTES]
            with contextlib.suppress(OSError):
                os.write(target, chunk)
        elif chunk == b"":
            del streams[source]
    return moved


def outlet() -> tuple[int, int]:
    """Returns:
        Reading and writing end for the command's stdout: a pseudo-terminal
        sized like this script's stdout when that is a terminal, so tools
        keep progress, colors and line buffering, else a pipe.
    """
    if not sys.stdout.isatty():
        return os.pipe()
    reader, writer = os.openpty()
    with contextlib.suppress(OSError):
        termios.tcsetwinsize(writer, termios.tcgetwinsize(sys.stdout.fileno()))
    return reader, writer


def execute(argv: list[str], directory: str, env: dict[str, str] | None) -> tuple[int, bytes]:
    """Args:
        env: the command's environment, None for this script's own.

    Returns:
        The exit code and the last KEEP_BYTES of stdout and stderr in the
        order they came. Stdin stays the terminal's; stdout reaches it
        through outlet(), stderr through a pipe, both as they come, so tools
        that look for a terminal on stderr print no progress or colors.
        Reading ends once the command exited and both are empty, even while
        a process it left behind keeps them open; an interrupt of this
        script kills it.

    Raises:
        OSError: the command did not start.
    """
    sys.stdout.flush()
    reader, writer = outlet()
    try:
        child = subprocess.Popen(argv, cwd=directory, env=env, stdout=writer, stderr=subprocess.PIPE)
    except OSError:
        os.close(reader)
        raise
    finally:
        os.close(writer)
    kept = bytearray()
    with child:
        streams = {reader: sys.stdout.fileno(), child.stderr.fileno(): sys.stderr.fileno()}
        for source in streams:
            os.set_blocking(source, False)
        try:
            while streams:
                exited = child.poll() is not None
                select.select(list(streams), [], [], 0 if exited else DRAIN_SECONDS)
                if not pump(streams, kept) and exited:
                    break
        except BaseException:
            child.kill()
            raise
        finally:
            os.close(reader)
    return child.wait(), bytes(kept)


def masked(line: str, patterns: ModuleType) -> str:
    """Args:
        patterns: the loaded leaks.py.

    Returns:
        line with every SHAPES match, ASSIGNED value and random_word() run
        replaced by MASK, then the rest of the line after a key whose name
        holds password, secret, token, key or credential and `=` or `:`.
    """
    for shape in patterns.SHAPES.values():
        line = shape.sub(MASK, line)
    line = patterns.ASSIGNED.sub(lambda found: found[0].replace(found[1], MASK), line)
    line = patterns.WORD.sub(lambda word: MASK if patterns.random_word(word[0]) else word[0], line)
    return NAMED.sub(lambda found: found[1] + MASK, line)


def tail(output: bytes) -> list[str]:
    """Returns:
        The last TAIL_LINES lines of output, escape sequences removed and of
        a line redrawn with carriage returns its last state, masked.
    """
    text = ESCAPE.sub("", output.decode("utf-8", errors="replace").replace("\r\n", "\n"))
    lines = [line.rstrip("\r").rsplit("\r", 1)[-1] for line in text.split("\n")]
    if lines and not lines[-1]:
        lines.pop()
    patterns = leaks()
    return [masked(line, patterns) for line in lines[-TAIL_LINES:]]


def kept(task: str, output: bytes) -> str:
    """Args:
        task: the row's task, PREFIX and its slug.
        output: what execute() kept of the failed command.

    Returns:
        The path of LOGS/<slug>.log, overwritten with tail() of output, or
        TERMINAL when it cannot be written.
    """
    path = LOGS / f"{urllib.parse.quote(task.removeprefix(PREFIX), safe='')}.log"
    try:
        LOGS.mkdir(mode=0o700, parents=True, exist_ok=True)
        LOGS.chmod(0o700)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.writelines(f"{line}\n" for line in tail(output))
    except OSError:
        return TERMINAL
    return str(path)
