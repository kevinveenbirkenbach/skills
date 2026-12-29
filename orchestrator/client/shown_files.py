"""
Returns:
    listed: what lies at each of them on this host, as its Match card shows
        and binds it.
    payload_hash: the hash that card is signed for.
    preview_hash: the hash a card that shows a merge is signed for.
    refusal: why a signed command must not start, since one of them differs.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import itertools
import json
import os
import re
import shlex
from pathlib import Path

import commandpaths
import filemarks
import sandbox_paths
import shell_segments
import signing
import verifier

READ = "read"
REFUSED = "refused"
QUIET = "quiet"
STATES = (READ, REFUSED, QUIET)
CHECKOUT = "checkout"
RULE = "rule"
SIZE = "size"
BINARY = "binary"
STEPS = "steps"
PAYLOAD_LIMIT = 64 << 10
PAYLOAD_FILES = 8
SHOWN_ROOTS = ("/tmp", "~/.local/state/agents-shared/rows")  # nocheck: security.temp-path -- the two folders agents write a row's scripts and texts into; gettempdir() differs inside and outside the sandbox
BOUND = 4
PATH_LIMIT = 128
MARKS_LIMIT = 100_000
SHEBANG = b"#!"
LINE_LIMIT = 256
PLAIN_LINE = re.compile(rb"#![ \t]*([\w./+-][\w./+ \t-]*)")
SYSTEM = re.compile(r"/(?:usr/(?:local/)?)?bin/[^/]+")
ENV = "env"
NOTE = "the command does not tell all its files: it may open some this card does not list, or a listed one only after the check at its start"
CROWDED = "the command names more files than a row can compare, so the row will not start"
KEPT_OUT = {
    filemarks.UNREADABLE: "it cannot be read",
    filemarks.PIPE: "a pipe, whose content no check can hold, so the row will not start",
    filemarks.CLOSED: "it cannot be read and others than root can lead its path to another file, so the row will not start",
}
UNSIGNED = "refused: the signature does not cover the files the card showed"
UNSAID = "refused: the hub does not say whether a card listed files for this row; install hub and runner from one version"
MISSHAPEN = "refused: the job lists the card's files in no readable shape"
UNLISTED = "refused: the command names {}, which its card did not list"
UNBUILT = "refused: only the shell can read {}, so no check knows its files; write whole paths and close every quote"
TOO_MANY = "refused: the command names more files than a row can compare"
VEILED = "a variable or a path stands before git, so no card can preview this merge or commit-tree and the row will not start; write git alone, and use --no-edit or -m instead of an editor"
UNPREVIEWED = "refused: the card of this merge showed no preview of it; add the row again and approve it once its card shows the merge"
PREVIEWED = ("merge", "commit-tree")
UNTOLD = "refused: the signature does not say that the card listed no files; reload the hub page and approve the row again"
UNSEEN = "refused: the command names {}, but its card listed no files; put the sha256 of that file into the command, or add it as a row of its own and approve that on its Match card"
DIGEST = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
INSTALLED = ("~/.claude/skills", "~/.agents/skills", "~/.local/share/kvb-orchestrator", "~/.config/kvb-orchestrator", "~/.local/state/kvb-orchestrator-approvals")
ROOT_USER = 0
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def lying(command: str, directory: str) -> list[str]:
    """Returns:
        What a card lists: named_paths() and each other of the places() that
        holds a file.
    """
    named = commandpaths.named_paths(command, directory)
    return [*named, *(path for path in commandpaths.places(command, directory)[len(named):] if filemarks.mark_of(path, False) not in filemarks.NOTHING)]


@functools.lru_cache(maxsize=1024)
def kept_mark(path: str, _stamp: str) -> str:
    """Returns:
        filemarks.mark_of() with the content, read again only once _stamp
        differs, since the runner lists every open row in each cycle;
        refusal() never takes this one.
    """
    return filemarks.mark_of(path, True)


@functools.lru_cache(maxsize=128)
def content_of(path: str, _stamp: str) -> dict:
    """Returns:
        The state, reason, why, mark and content of a file closed() lets a
        card read: refused when it is too large or no UTF-8 text; OSError
        when a folder on the way became a link since closed() looked.
    """
    with open(filemarks.opened(path), "rb") as handle:
        data = handle.read(PAYLOAD_LIMIT + 1)
    if len(data) > PAYLOAD_LIMIT:
        return {"state": REFUSED, "reason": f"over the {PAYLOAD_LIMIT} bytes a card shows", "why": SIZE}
    mark = {"mark": filemarks.CONTENT + hashlib.sha256(data).hexdigest()}
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        return {"state": REFUSED, "reason": "a binary file", "why": BINARY, **mark}
    return {"state": READ, "content": text, **mark}


def closed(path: str, denied: bool, room: bool) -> tuple[str, str]:
    """Args:
        denied: whether the sandbox rules keep the path or its target closed.
        room: whether the card still has room for another content.

    Returns:
        Why the content of a file stays off the card, as text and as one of
        foldreasons.PAYLOAD_REASONS; ("", "") when it may be read.
    """
    real = os.path.realpath(path)
    if denied:
        return "the sandbox denies reading it", RULE
    if real != path:
        return f"a symlink to {real}", CHECKOUT
    if not any(path.startswith(f"{os.path.expanduser(root)}/") for root in SHOWN_ROOTS):
        return f"outside {' and '.join(SHOWN_ROOTS)}", CHECKOUT
    return ("", "") if room else (f"past the {PAYLOAD_FILES} files a card shows", SIZE)


def entry_of(path: str, roots: list[str] | None, room: bool) -> dict:
    """Args:
        roots: sandbox_paths.denied_roots(), None when they are unknown,
            which closes every file.

    Returns:
        The path with its state, reason, why, mark, size and content: READ
        with its content, REFUSED with why it stays closed, or QUIET where
        no file lies.
    """
    stamp = filemarks.mark_of(path, False)
    entry = {"path": path, "state": QUIET, "reason": "", "why": "", "mark": stamp, "size": 0, "content": ""}
    if stamp in KEPT_OUT:
        return {**entry, "state": REFUSED, "reason": KEPT_OUT[stamp], "why": CHECKOUT}
    if stamp in filemarks.NOTHING:
        return entry
    unreadable = {**entry, "state": REFUSED, "reason": KEPT_OUT[filemarks.UNREADABLE], "why": CHECKOUT}
    denied = roots is None or any(sandbox_paths.denied(place, roots) for place in (path, os.path.realpath(path)))
    mark = stamp if denied else kept_mark(path, stamp)
    if not filemarks.is_file(mark):
        return unreadable
    reason, why = closed(path, denied, room)
    try:
        return {**entry, "mark": mark, "size": os.stat(path).st_size, **({"state": REFUSED, "reason": reason, "why": why} if reason else content_of(path, stamp))}
    except OSError:
        return unreadable


@functools.lru_cache(maxsize=1024)
def head_of(path: str, mark: str) -> bytes:
    """Args:
        mark: the filemarks.mark_of() with the content that the card binds.

    Returns:
        The first LINE_LIMIT bytes of the file that has this mark; OSError
        for one that cannot be read or has another mark by now.
    """
    with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as handle:
        head = handle.read(LINE_LIMIT)
        handle.seek(0)
        if filemarks.content_mark(handle) != mark:
            raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), path)
    return head


def without_env(words: list[str]) -> list[str] | None:
    """Args:
        words: the program a first line names, by its path, with its options.

    Returns:
        They without env and its -S; None for a program outside the SYSTEM
        folders and an env that names none.
    """
    if os.path.basename(words[0]) != ENV or not SYSTEM.fullmatch(words[0]):
        return words if SYSTEM.fullmatch(words[0]) else None
    named = words[2:] if words[1:2] == ["-S"] else words[1:]
    return named if named and ("/" not in named[0] or SYSTEM.fullmatch(named[0])) else None


def starter_of(head: bytes) -> list[str] | None:
    """Args:
        head: head_of() a file that is started directly.

    Returns:
        without_env() of its first line; [] for a text without one, which a
        shell runs; None for a binary, a line the system may cut and one
        with more than plain words.
    """
    line, end, _ = head.partition(b"\n")
    if not line.startswith(SHEBANG):
        return None if b"\0" in head else []
    plain = PLAIN_LINE.fullmatch(line)
    if plain is None or not (end or len(head) < LINE_LIMIT):
        return None
    return without_env(plain[1].decode("ascii").split())


def begun(command: str, script: str, entries: list[dict]) -> str | None:
    """Args:
        command: one that is told().
        script: the file it runs.
        entries: entry_of() the files the card lists.

    Returns:
        The command as its script runs: one that starts it directly, led by
        its starter_of(); None when that one is unknown, the card does not
        bind the script or the sandbox rules keep it closed, and for an
        interpreter outside the SYSTEM folders.
    """
    first = commandpaths.split(command)[0]
    if commandpaths.script_of(command) != first:
        return command if "/" not in first or SYSTEM.fullmatch(first) else None
    entry = next((entry for entry in entries if entry["path"] == script), None)
    if entry is None or entry["why"] == RULE:
        return None
    try:
        starter = starter_of(head_of(script, entry["mark"]))
    except OSError:
        return None
    return None if starter is None else " ".join((*starter, command))


def unisolated(command: str) -> bool:
    """Returns:
        Whether a command that is told() runs python without -I, which loads
        modules from the script's folder that no card lists.
    """
    first, *rest = commandpaths.split(command)
    flags = itertools.takewhile(commandpaths.FLAGS.fullmatch, rest)
    return first.endswith(".py") or (os.path.basename(first).startswith("python") and not any("I" in flag for flag in flags))


def veiled(command: str, directory: str) -> bool:
    """Returns:
        Whether a variable or a path before git is all that keeps
        shell_segments.git_words() from a merge or commit-tree of a full
        object id, so its card lists files and binds no HEAD.
    """
    if shell_segments.git_words(command, directory) is not None:
        return False
    try:
        every = shlex.split(command)
    except ValueError:
        return False
    _, words = shell_segments.launched(Path(directory), [re.sub("^GIT_", "X", word) for word in every])
    if Path(*words[:1]).name != "git":
        return False
    found = shell_segments.git_words(shlex.join(["git", *words[1:]]), directory)
    return found is not None and found[1][0] in PREVIEWED and any(map(OBJECT_ID.fullmatch, found[1]))


def tells_all(command: str, directory: str, entries: list[dict]) -> bool:
    """Args:
        command: one that is told().
        entries: entry_of() the files the card lists.

    Returns:
        Whether it runs no script, or one that lies there and, as it is
        begun(), is run by a program script_of() knows and not unisolated().
    """
    script = commandpaths.script_of(command)
    if not script:
        return True
    found = next((path for path in commandpaths.joined(script, directory) if filemarks.is_file(filemarks.mark_of(path, False))), None)
    run = None if found is None else begun(command, found, entries)
    return run is not None and commandpaths.script_of(run) == script and not unisolated(run)


def note_of(command: str, directory: str, entries: list[dict]) -> str:
    """Args:
        entries: entry_of() the files the card lists.

    Returns:
        CROWDED when refusal() will find too many names, VEILED for a
        veiled() command, NOTE when the command is not told() or not
        tells_all(), "" otherwise.
    """
    here = [{"path": directory, "state": REFUSED, "reason": "", "mark": filemarks.FOLDER}]
    if crowded({"command": command, "directory": directory, "shown": {"files": bound([*here, *entries])}}):
        return CROWDED
    if veiled(command, directory):
        return VEILED
    return "" if commandpaths.told(command, directory) and tells_all(command, directory, entries) else NOTE


def listed(command: str, directory: str, roots: list[str] | None) -> list[dict]:
    """Returns:
        entry_of() each of the first PATH_LIMIT files lying() there, the
        first PAYLOAD_FILES readable ones with their content; before them
        the directory with note_of() the command, when it has one, and alone
        when that is CROWDED, so the list always fits what the hub takes.
    """
    entries: list[dict] = []
    for path in lying(command, directory)[:PATH_LIMIT]:
        entries.append(entry_of(path, roots, sum(entry["state"] == READ for entry in entries) < PAYLOAD_FILES))
    note = note_of(command, directory, entries) if directory.startswith("/") else ""
    if not note:
        return entries
    here = os.path.normpath(directory)
    top = {"path": here, "state": REFUSED, "reason": note, "why": STEPS, "mark": filemarks.mark_of(here, False), "size": 0, "content": ""}
    return [top] if note == CROWDED else [top, *(entry for entry in entries if entry["path"] != here)]


def bound(entries: list[dict]) -> list[list[str]]:
    return [[entry["path"], entry["state"], entry["reason"], entry["mark"]] for entry in entries]


def payload_hash(command: str, directory: str, files: list[list[str]]) -> str:
    """Args:
        files: bound() of the entries.

    Returns:
        The sha256 a command card is bound to.
    """
    return signing.item_hash({"kind": "payload", "command": command, "directory": directory, "files": files})


def preview_hash(row: dict, preview: dict) -> str:
    """Args:
        preview: the kind, HEAD, merge base, target (the parent twice and
            the tree for a commit-tree) and diff the runner built, or the
            error that kept it.

    Returns:
        The sha256 a merge or commit-tree card is bound to, over those and
        the row's command and directory.
    """
    parts = {key: preview.get(key, "") for key in ("head", "base", "target", "error")}
    diff = hashlib.sha256(json.dumps(preview.get("diff", []), sort_keys=True).encode()).hexdigest()
    return signing.item_hash({"kind": preview["kind"], "command": row["command"], "directory": row["directory"], **parts, "diff": diff})


def well_formed(shown: object) -> bool:
    files = shown.get("files") if isinstance(shown, dict) and isinstance(shown.get("command"), str) else None
    return isinstance(files, list) and all(isinstance(entry, list) and len(entry) == BOUND and all(isinstance(part, str) for part in entry) for entry in files)


def marks_of(job: dict) -> list[list[str]]:
    """Returns:
        [path, mark] of each file the card of a claimed command listed, and
        ABSENT, FOLDER or DEVICE for each other of its places(), where no
        file may appear before it starts; none for a card that showed a
        merge. When the card listed none, the settled() mark of whatever lies
        everywhere() but the kept() files, which may change in between,
        and CLOSED, which no start passes, for what is not settled any more.
    """
    if job.get("shown") is None:
        found = commandpaths.everywhere(job["command"], job["directory"])
        return [[path, settled(path, job["command"]) or filemarks.CLOSED] for path in found if not kept(path)]
    if "files" not in job["shown"]:
        return []
    places = commandpaths.places(job["command"], job["directory"])
    marks = [[path, mark] for path, _, _, mark in job["shown"]["files"]]
    known = {path for path, _ in marks}
    return [*marks, *([path, empty(path)] for path in places if path not in known)]


def empty(path: str) -> str:
    """Returns:
        The mark of a path where no file may lie: that of the folder or
        device there, else ABSENT.
    """
    mark = filemarks.mark_of(path, False)
    return mark if mark in filemarks.NOTHING else filemarks.ABSENT


def crowded(job: dict) -> bool:
    """Returns:
        Whether the command of marks_of() has over PATH_LIMIT files lying()
        there, names over FOLDERS_LIMIT folders, or its marks are longer
        than runner-row can be handed.
    """
    if job["shown"] is None and len(commandpaths.folders_of(job["command"], job["directory"])) > commandpaths.FOLDERS_LIMIT:
        return True
    return len(lying(job["command"], job["directory"])) > PATH_LIMIT or len(json.dumps(marks_of(job))) > MARKS_LIMIT


def unlisted(job: dict) -> str | None:
    """Returns:
        The first of the places() of a job with shown files that holds a file
        its card did not list, None when there is none.
    """
    known = {path for path, *_ in job["shown"]["files"]}
    found = commandpaths.places(job["command"], job["directory"])
    return next((path for path in found if path not in known and filemarks.mark_of(path, False) not in filemarks.NOTHING), None)


def unsigned(job: dict) -> str | None:
    """Args:
        job: a claimed operator command whose proof verifier.check() took;
            shown holds the command its Match card showed, which differs
            once a param was picked there (307), and bound() of the files
            it listed, or is null when no card listed any.

    Returns:
        Why its list counts for nothing: the hub, older than the runner,
        does not say what the card showed, or the signature names another
        list; None for a signed list and for a signed null.
    """
    if "shown" not in job:
        return UNSAID
    shown = job["shown"]
    if shown is None:
        return None if verifier.listed(job.get("proof"), signing.match_item(f"operator:{job['task']}", "")) else UNTOLD
    if not well_formed(shown):
        return MISSHAPEN
    item = signing.match_item(f"operator:{job['task']}", payload_hash(shown["command"], job["directory"], shown["files"]))
    return None if verifier.listed(job.get("proof"), item) else UNSIGNED


def kept(path: str) -> bool:
    """Returns:
        Whether a file lies there that only root or an install can replace,
        reached through no link: below an INSTALLED folder, or of root in
        folders of root.
    """
    if os.path.realpath(path) != path or not os.path.isfile(path):
        return False
    installed = any(Path(path).is_relative_to(Path(folder).expanduser()) for folder in INSTALLED)
    return installed or (os.stat(path).st_uid == ROOT_USER and all(filemarks.kept(str(folder), False) for folder in Path(path).parents))


def settled(path: str, command: str) -> str | None:
    """Returns:
        The mark of what lies at path when no agent can change it unseen:
        nothing or a folder does, UNFIT for a pattern no file fits, a file
        that is kept() where its links lead, or one whose sha256 the signed
        command holds; None for any other, for one of filemarks.NEVER and
        for a pattern() a file fits.
    """
    mark = filemarks.mark_of(path, False)
    if mark in filemarks.NEVER or filemarks.pattern(path):
        return None
    if mark in filemarks.NOTHING:
        return filemarks.UNFIT if filemarks.PATTERN.search(path) else mark
    content = filemarks.mark_of(path, True)
    return content if kept(os.path.realpath(path)) or content.removeprefix(filemarks.CONTENT) in DIGEST.findall(command) else None


def unseen(job: dict) -> str | None:
    """Args:
        job: one whose card listed no files.

    Returns:
        UNBUILT with a file name commandpaths.built() finds, or UNSEEN with
        the first path everywhere() in its command that is not settled();
        None when there is neither.
    """
    built = commandpaths.built(job["command"])
    if built is not None:
        return UNBUILT.format(repr(built))
    path = next((path for path in commandpaths.everywhere(job["command"], job["directory"]) if settled(path, job["command"]) is None), None)
    return None if path is None else UNSEEN.format(repr(path))


def refusal(job: dict) -> str | None:
    """Args:
        job: as unsigned() takes it.

    Returns:
        Why it must not start: it is unsigned() or veiled(), the command
        names too many files, now or when its card said so, or one the list
        lacks, or one of them changed, or its card listed none and it is
        unseen(); None otherwise.
    """
    reason = unsigned(job) or (f"refused: {VEILED}" if veiled(job["command"], job["directory"]) else None)
    if reason is not None:
        return reason
    if crowded(job):
        return TOO_MANY
    return unseen(job) if job["shown"] is None else unlike(job)


def unlike(job: dict) -> str | None:
    """Args:
        job: one whose card listed its files.

    Returns:
        How its files differ from that list; None when they do not.
    """
    if any(reason == CROWDED for _, _, reason, _ in job["shown"]["files"]):
        return TOO_MANY
    extra = unlisted(job)
    if extra is not None:
        return UNLISTED.format(repr(extra))
    changed = filemarks.changed(marks_of(job))
    return None if changed is None else filemarks.CHANGED.format(repr(changed))
