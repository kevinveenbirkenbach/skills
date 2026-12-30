from __future__ import annotations

import contextlib
import json
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

MEMORY = "memory"
TRANSCRIPTS = ("*.jsonl", "*/subagents/**/*.jsonl")
UNKNOWN = "unknown"
FILE_KEYS = ("file_path", "notebook_path")
TAIL_BYTES = 8_000_000
TAILS_BYTES = 10 * TAIL_BYTES
WORDS = re.compile(r"[\w.-]+")


def recent(project: Path, since: int) -> Iterator[Path]:
    """Yields:
        The transcripts of a project the runtime itself wrote since then, the
        newest first until TAILS_BYTES are read; none of the memory folder,
        where an agent could write one of another agent.
    """
    stats = {}
    for path in (path for pattern in TRANSCRIPTS for path in project.glob(pattern) if MEMORY not in path.relative_to(project).parts):
        with contextlib.suppress(OSError):
            stats[path] = path.lstat()
    room = TAILS_BYTES
    for path in sorted(stats, key=lambda path: -stats[path].st_mtime):
        room -= min(stats[path].st_size, TAIL_BYTES)
        if room < 0 or stats[path].st_mtime < since:
            return
        yield path


def entries(text: str) -> Iterator[dict]:
    for line in text.split("\n"):
        with contextlib.suppress(ValueError, RecursionError):
            entry = json.loads(line)
            if isinstance(entry, dict):
                yield entry


def transcripts(home: Path, project: Path, since: int, nofollow: ModuleType) -> Iterator[dict]:
    """Args:
        home: the home of the notes.
        project: a folder below its PROJECTS.
        since: the start of the round before, in seconds.
        nofollow: kvb-org-organize's nofollow.py.

    Yields:
        The entries of the last TAIL_BYTES of each recent() transcript.
    """
    for path in recent(project, since):
        with contextlib.suppress(OSError):
            yield from entries(nofollow.read_tail(home, path, TAIL_BYTES))


def calls(entry: dict) -> Iterator[tuple[str, dict]]:
    """Yields:
        (tool, input) per tool call of a transcript's entry.
    """
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for part in content if isinstance(content, list) else ():
        if isinstance(part, dict) and part.get("type") == "tool_use" and isinstance(part.get("input"), dict):
            yield str(part.get("name")), part["input"]


def words(text: str) -> set[str]:
    return {word.strip(".-") for word in WORDS.findall(text)} - {""}


def longest(name: str) -> str:
    return max(sorted(words(name)), key=len, default="")


def newest(name: str, commands: dict[str, list[tuple[str, str, str]]]) -> str:
    """Args:
        name: the file name of a note.
        commands: per longest() word of the changed notes the (time, session,
            command) that hold it.

    Returns:
        The session of the newest command that names the note, "" without one.
    """
    return max(((stamp, session) for stamp, session, command in commands[longest(name)] if name in command), default=("", ""))[1]


def edited(tool: str, given: dict) -> list[str]:
    return [] if tool == "Read" else [given[key] for key in FILE_KEYS if isinstance(given.get(key), str)]


def called(home: Path, notes: list[str], since: int, nofollow: ModuleType) -> tuple[dict[str, tuple[str, str]], dict[str, list[tuple[str, str, str]]]]:
    """Args:
        home: the home of the notes.
        notes: changed notes of one project.
        since: the start of the round before, in seconds.
        nofollow: kvb-org-organize's nofollow.py.

    Returns:
        Per file a tool edited since then the newest (time, session), and per
        longest() word of the notes the (time, session, command) of every
        shell command that holds it.
    """
    project, earliest = home / Path(*Path(notes[0]).parts[:3]), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(since))
    edits: defaultdict[str, tuple[str, str]] = defaultdict(lambda: ("", ""))
    commands: dict[str, list[tuple[str, str, str]]] = {longest(Path(note).name): [] for note in notes}
    for entry in transcripts(home, project, since, nofollow):
        stamp, session = str(entry.get("timestamp")), str(entry.get("sessionId"))
        if entry.get("timestamp") is None or stamp < earliest:
            continue
        for tool, given in calls(entry):
            for file in edited(tool, given):
                edits[file] = max(edits[file], (stamp, session))
            command = str(given.get("command"))
            for word in words(command) & commands.keys():
                commands[word].append((stamp, session, command))
    return edits, commands


def writers(home: Path, notes: list[str], since: int, nofollow: ModuleType, sessions: dict[str, str | None]) -> dict[str, str]:
    """Args:
        home: the home of the notes.
        notes: changed notes of one project.
        since: the start of the round before, in seconds.
        nofollow: kvb-org-organize's nofollow.py.
        sessions: the name of each agent that runs.

    Returns:
        Per note the agent whose transcript in the project holds the newest
        tool call since then that edited it, else that named it in a shell
        command: its name, its session id once it is gone, UNKNOWN without
        one. The transcripts are read once for all notes.
    """
    edits, commands = called(home, notes, since, nofollow)
    found = {note: edits[str(home / note)][1] if str(home / note) in edits else newest(Path(note).name, commands) for note in notes}
    return {note: sessions.get(session) or session or UNKNOWN for note, session in found.items()}
