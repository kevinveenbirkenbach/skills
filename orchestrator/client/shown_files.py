"""
Returns:
    named_paths: the paths an operator command names.
    places: those and, for a plain command, every other word that may be a file.
    told: whether a command is so plain that its words name its files.
    listed: what lies at each of them on this host, as its Match card shows
        and binds it.
    payload_hash: the hash that card is signed for.
    preview_hash: the hash a card that shows a merge is signed for.
    refusal: why a signed command must not start, since one of them differs.
"""

from __future__ import annotations

import functools
import hashlib
import itertools
import json
import os
import re
import shlex
from pathlib import Path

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
EXTENSION = re.compile(r"[^/]+\.[A-Za-z0-9]{1,8}")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
JOINTS = re.compile(r"[=@,:#]|^-[A-Za-z]")
OPERATORS = "();<>|&`"
CUTS = re.compile(r"[\s'\"();<>|&`]+")
EXPANDED = re.compile(r"[$`*?\[\]{}();<>|&!\n\\]|(?<=\S)~|~(?!/|\s|$)")
INTERPRETER = re.compile(r"(?:ba)?sh|python3(?:\.\d+)?")
FLAGS = re.compile(r"-[IBEuex]+")
SCRIPT = re.compile(r"(?!.*://)[^-+~=][^=]*")
PROGRAM = re.compile(r"[^=]*/[^/=]+\.[A-Za-z][A-Za-z0-9]{0,7}")
GH = "gh"
GLUED = re.compile(r"-[^-].")
VALUE = re.compile(r"[=@]")
VARIABLE = re.compile(r"(\$(?:\w+|\{[^}]*\}))", re.ASCII)
MIXED = 4
NAME_LIMIT = 255
LIVE = re.compile(r"/+(?:dev/(?:stdin|stdout|stderr|fd)|proc/(?:self|thread-self))(?:/|$)")
WORDS_LIMIT = 32 << 10
STEP_LIMIT = 4096
PATH_LIMIT = 128
MARKS_LIMIT = 100_000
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
TOO_MANY = "refused: the command names more files than a row can compare"
VEILED = "a variable stands before git, so no card can preview this merge or commit-tree and the row will not start; use --no-edit or -m instead of an editor and remove the variable"
UNPREVIEWED = "refused: the card of this merge showed no preview of it; add the row again and approve it once its card shows the merge"
PREVIEWED = ("merge", "commit-tree")
UNTOLD = "refused: the signature does not say that the card listed no files; reload the hub page and approve the row again"
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def split(command: str) -> list[str]:
    """Raises:
        ValueError for a quote or escape left open.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=OPERATORS)
    lexer.whitespace_split = True
    lexer.whitespace = " \t\n"
    lexer.commenters = ""
    return list(lexer)


def words_of(command: str) -> list[str]:
    """Returns:
        split() of the command; its pieces between quotes, operators and
        blanks when a quote is left open or it is over WORDS_LIMIT long.
    """
    pieces = [word for word in CUTS.split(command) if word]
    try:
        return split(command) if len(command) <= WORDS_LIMIT else pieces
    except ValueError:
        return pieces


def parts_of(command: str) -> list[str]:
    """Returns:
        Every shell word of the command, cut at each unquoted operator, and
        the words inside a quoted one, so the file in `bash -c "x.sh;y"` is
        x.sh.
    """
    return [part for word in words_of(command) for part in (word, *(parts_of(word) if words_of(word) != [word] else ()))]


def interpreted(program: str, words: list[str]) -> str | None:
    """Returns:
        The script a shell or python runs with these words, None when they
        name none.
    """
    script = next((word for word in words if not FLAGS.fullmatch(word)), "")
    named = "/" in script or EXTENSION.fullmatch(script) is not None
    return script if named and "=" not in program and SCRIPT.fullmatch(script) else None


def script_of(command: str) -> str | None:
    """Returns:
        The script a plain command runs, as in `bash row.sh`, `python3 -I
        row.py` or `./row.sh`, "" for one of gh; None for every other
        command, whose words need not tell which files it opens, or when.
    """
    if len(command) > STEP_LIMIT or EXPANDED.search(command):
        return None
    try:
        first, *rest = split(command)
    except ValueError:
        return None
    if first == GH:
        return None if any(GLUED.match(word) for word in rest) else ""
    if INTERPRETER.fullmatch(os.path.basename(first)):
        return interpreted(first, rest)
    return first if PROGRAM.fullmatch(first) and SCRIPT.fullmatch(first) else None


def readings(word: str) -> dict[str, None]:
    """Returns:
        The word with each ~ and set $variable replaced and, as a quote may
        have kept it, as it is; over MIXED variables only all or none.
    """
    parts = VARIABLE.split(word) if len(VARIABLE.findall(word)) <= MIXED else [word]
    texts = map("".join, itertools.product(*((os.path.expandvars(part), part) for part in parts)))
    return dict.fromkeys(form for text in texts for form in (os.path.expanduser(text), text))


def joined(piece: str, directory: str) -> list[str]:
    """Returns:
        The absolute paths the readings() of a word name; one with .. stays
        unshortened, since a link before it leads elsewhere; none for a
        name no file can have, as one over NAME_LIMIT letters.
    """
    try:
        found = [path for path in readings(piece) if max(map(len, os.fsdecode(os.fsencode(path)).split("/"))) <= NAME_LIMIT]
    except ValueError:
        return []
    paths = [os.path.join(directory, path) for path in found]
    return [path if ".." in path.split("/") else os.path.normpath(path) for path in paths]


def pieces_of(word: str) -> list[str]:
    """Returns:
        The word, every piece of it around = @ , : # or after a one-letter
        option, and for an option or a $ the rest from its first / on.
    """
    word = word.removeprefix("file://")
    tail = word[word.index("/"):] if word.startswith(("-", "$")) and "/" in word else ""
    return [piece for piece in dict.fromkeys((word, *JOINTS.split(word), tail)) if piece and not piece.startswith("-") and not URL.match(piece)]


def names_path(piece: str) -> bool:
    return "/" in piece or EXTENSION.fullmatch(piece) is not None


def paths_of(command: str, directory: str) -> list[str]:
    """Returns:
        joined() of every pieces_of() the command's words that names a path:
        one holding a / or ending in a file extension, no URL; each once, in
        order; none for a directory that is not absolute.
    """
    if not directory.startswith("/"):
        return []
    words = [word for word in parts_of(command) if word.startswith("file://") or not URL.match(word)]
    named = [piece for word in words for piece in filter(names_path, pieces_of(word))]
    return list(dict.fromkeys(path for piece in named for path in joined(piece, directory)))


def live(path: str) -> bool:
    return LIVE.match(os.path.normpath(path)) is not None


def named_paths(command: str, directory: str) -> list[str]:
    """Returns:
        The paths_of() the command but the LIVE ones, which are another file
        for each program that looks.
    """
    return [path for path in paths_of(command, directory) if not live(path)]


def values_of(word: str) -> list[str]:
    """Returns:
        The word as it is, all that follows each = or @ in it, each of
        them also without its # label, and its pieces_of().
    """
    whole = [word, *(word[found.end():] for found in VALUE.finditer(word))]
    return [value for value in dict.fromkeys((*whole, *(value.partition("#")[0] for value in whole), *pieces_of(word))) if value]


def words_as_paths(command: str, directory: str) -> list[str]:
    """Args:
        command: one script_of() knows.

    Returns:
        joined() of all values_of() each of its words.
    """
    return [path for word in split(command) for value in values_of(word) for path in joined(value, directory)]


def told(command: str, directory: str) -> bool:
    return script_of(command) is not None and not any(live(path) for path in (*paths_of(command, directory), *words_as_paths(command, directory)))


def places(command: str, directory: str) -> list[str]:
    """Returns:
        named_paths() and, for a command that is told(), values_of() each
        word as files of the directory, as `notes` in
        `gh pr create -F notes`.
    """
    named = named_paths(command, directory)
    if not directory.startswith("/") or not told(command, directory):
        return named
    return list(dict.fromkeys((*named, *words_as_paths(command, directory))))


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
    with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        if os.readlink(f"/proc/self/fd/{handle.fileno()}") != path:
            raise OSError(f"{path} leads elsewhere by now")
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


def unisolated(command: str) -> bool:
    """Returns:
        Whether a command that is told() runs python without -I, which loads
        modules from the script's folder that no card lists.
    """
    first, *rest = split(command)
    flags = itertools.takewhile(FLAGS.fullmatch, rest)
    return first.endswith(".py") or (os.path.basename(first).startswith("python") and not any("I" in flag for flag in flags))


def veiled(command: str, directory: str) -> bool:
    """Returns:
        Whether a variable before git is all that keeps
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
    found = shell_segments.git_words(shlex.join(words), directory)
    return found is not None and found[1][0] in PREVIEWED and any(map(OBJECT_ID.fullmatch, found[1]))


def note_of(command: str, directory: str, entries: list[dict]) -> str:
    """Args:
        entries: entry_of() the files the card lists.

    Returns:
        VEILED for a veiled() command, CROWDED when refusal() will find
        too many names, NOTE when the command is not told(), is
        unisolated() or no file lies where its script should, ""
        otherwise.
    """
    if veiled(command, directory):
        return VEILED
    here = [{"path": directory, "state": REFUSED, "reason": "", "mark": filemarks.FOLDER}]
    if crowded({"command": command, "directory": directory, "shown": {"files": bound([*here, *entries])}}):
        return CROWDED
    script = script_of(command)
    lies = not script or any(filemarks.is_file(filemarks.mark_of(path, False)) for path in joined(script, directory))
    return "" if lies and told(command, directory) and not unisolated(command) else NOTE


def listed(command: str, directory: str, roots: list[str] | None) -> list[dict]:
    """Returns:
        entry_of() each of the first PATH_LIMIT named_paths() and each other
        of the places() that holds a file, the first PAYLOAD_FILES readable
        ones with their content; before them the directory with note_of()
        the command, when it has one.
    """
    named = named_paths(command, directory)
    entries: list[dict] = []
    for path in dict.fromkeys((*named[:PATH_LIMIT], *(path for path in places(command, directory)[len(named):] if filemarks.mark_of(path, False) not in filemarks.NOTHING))):
        entries.append(entry_of(path, roots, sum(entry["state"] == READ for entry in entries) < PAYLOAD_FILES))
    note = note_of(command, directory, entries) if directory.startswith("/") else ""
    if not note:
        return entries
    here = os.path.normpath(directory)
    top = {"path": here, "state": REFUSED, "reason": note, "why": STEPS, "mark": filemarks.mark_of(here, False), "size": 0, "content": ""}
    return [top, *(entry for entry in entries if entry["path"] != here)]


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
        merge.
    """
    if not job.get("shown") or "files" not in job["shown"]:
        return []
    marks = [[path, mark] for path, _, _, mark in job["shown"]["files"]]
    known = {path for path, _ in marks}
    others = [(path, filemarks.mark_of(path, False)) for path in places(job["command"], job["directory"]) if path not in known]
    return [*marks, *([path, mark if mark in filemarks.NOTHING else filemarks.ABSENT] for path, mark in others)]


def crowded(job: dict) -> bool:
    """Returns:
        Whether the command of marks_of() names over PATH_LIMIT files or its
        marks are longer than runner-row can be handed.
    """
    return len(named_paths(job["command"], job["directory"])) > PATH_LIMIT or len(json.dumps(marks_of(job))) > MARKS_LIMIT


def unlisted(job: dict) -> str | None:
    """Returns:
        The first of the places() of a job with shown files that holds a file
        its card did not list, None when there is none.
    """
    known = {path for path, *_ in job["shown"]["files"]}
    found = places(job["command"], job["directory"])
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


def refusal(job: dict) -> str | None:
    """Args:
        job: as unsigned() takes it.

    Returns:
        Why it must not start: it is unsigned() or veiled(), the command
        names a file the list lacks or too many of them, or one of them
        changed; None otherwise.
    """
    reason = unsigned(job) or (f"refused: {VEILED}" if veiled(job["command"], job["directory"]) else None)
    if reason is not None or job["shown"] is None:
        return reason
    extra = unlisted(job)
    if extra is not None:
        return UNLISTED.format(repr(extra))
    if crowded(job):
        return TOO_MANY
    changed = filemarks.changed(marks_of(job))
    return None if changed is None else filemarks.CHANGED.format(repr(changed))
