"""
Returns:
    script_of: the script a plain command runs.
    named_paths: the paths an operator command names.
    places: those and, for a plain command, every other word that may be a file.
    told: whether a command is so plain that its words name its files.
    everywhere: every word of any command as a file of each folder it names.
    built: a file name in it that only the shell completes.
"""

from __future__ import annotations

import itertools
import os
import re
import shlex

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
STREAM = re.compile(r"/+(?:dev/(?:stdin|stdout|stderr|fd(?:/\d+)?)|proc/(?:self|thread-self)(?:/fd(?:/\d+)?|/(?!(?:cwd|root|exe|fd|map_files|task)$)[\w-]+)?)")
BUILT = re.compile(r"[$`]|(?:^|=)~[+\-\d]")
CODED = re.compile(r"(?:^|[\s=(;&|])\$['\"][^'\"]*")
FOLDERS_LIMIT = 32
GLUED_ON = re.compile(r"[)`][\w.~-]*[./]\w+|\\\n\s*\S*")
WORDS_LIMIT = 32 << 10
STEP_LIMIT = 4096
MAKE = "make"
MAKEFILES = ("GNUmakefile", "makefile", "Makefile")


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
        The paths_of() the command but each STREAM, which is another file for
        each program that looks.
    """
    return list(itertools.filterfalse(STREAM.fullmatch, paths_of(command, directory)))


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


def values_in(command: str) -> list[str]:
    """Returns:
        values_of() each word of any command, and the MAKEFILES when one of
        them runs make.
    """
    words = parts_of(command)
    unnamed = MAKEFILES if MAKE in map(os.path.basename, words) else ()
    return list(dict.fromkeys((*(value for word in words for value in values_of(word)), *unnamed)))


def folders_of(command: str, directory: str) -> list[str]:
    """Returns:
        The directory, each folder the command names and each its words name
        below one of these, as sub in `cd sub && bash x.sh`; at most one
        over FOLDERS_LIMIT.
    """
    values = values_in(command)
    found = {os.path.realpath(path): path for path in (directory, *filter(os.path.isdir, named_paths(command, directory)))}
    left = list(found.values())
    while left and len(found) <= FOLDERS_LIMIT:
        folder = left.pop()
        inner = {os.path.realpath(path): path for value in values for path in joined(value, folder) if os.path.isdir(path)}
        fresh = {real: path for real, path in inner.items() if real not in found}
        left += fresh.values()
        found |= fresh
    return list(found.values())[: FOLDERS_LIMIT + 1]


def everywhere(command: str, directory: str) -> list[str]:
    """Returns:
        places() and all values_in() the command as files of each of the
        folders_of() it, as x.sh in `cd /there && bash x.sh`; no STREAM.
    """
    named = places(command, directory)
    if not directory.startswith("/"):
        return named
    folders, values = folders_of(command, directory), values_in(command)
    found = [path for value in values for folder in folders for path in joined(value, folder)]
    return list(dict.fromkeys((*named, *itertools.filterfalse(STREAM.fullmatch, found))))


def built(command: str) -> str | None:
    """Returns:
        The first file name of the command that only the shell completes, as
        $PWD/x.sh, ~+/x.sh or $(echo x).sh, a word it decodes, as $'x', one
        it joins over two lines, or the whole command when it leaves a quote
        open; None when it holds none of them.
    """
    try:
        split(command)
    except ValueError:
        return command
    single = (word for word in parts_of(command) if words_of(word) == [word])
    named = next((word for word in single if BUILT.search(word) and names_path(word)), None)
    glued = CODED.search(command) or GLUED_ON.search(command)
    return named or (glued[0] if glued else None)
