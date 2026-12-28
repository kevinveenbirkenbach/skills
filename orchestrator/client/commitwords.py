"""Args:
    command: a shell command as an agent asks for it.
    cwd: the directory the shell would run it in.

Returns:
    commit_of: the directory of a single git commit that records exactly
        the staged index, None for any other command.
    tree_of: (directory, tree, parents) of a single git commit-tree whose
        tree and parents are full object ids, which no later write can
        change; None for any other command.
    commit_tree_of: (directory, tree, parent) of a tree_of command with at
        least one parent, the first one; None without -p.
    merge_of: (directory, target) of a single git merge of one full object
        id.
    commit_parts: (directory, message paragraphs, trailers, signoff,
        whether the message comes from a file) of a commit_of command whose
        only message source is -m or one -F file message_text() reads, a
        file under one of the roots it checks, never the working tree itself.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from pathlib import Path

import accounthome
import hub_limits
import sandbox_paths
import worktrees
from gitobjects import OBJECT_ID, DiffError
from shell_segments import git_words, index_only, long_option

COMMIT_MESSAGE_LIMIT = hub_limits.COMMIT_MESSAGE_LIMIT
QUIET_FLAGS = frozenset({"quiet", "no-verify", "no-edit", "gpg-sign", "no-gpg-sign", "no-amend"})
SHORT_VALUED = {"m": "message", "F": "file", "S": ""}
TREE_ARGS = ("-m", "-F", "-p")
SIGNING = ("--gpg-sign", "--no-gpg-sign")
MERGE_ARGS = ("-m", "-F")
MERGE_VALUED = ("-S", "--gpg-sign=", "--message=", "--file=")
MERGE_FLAGS = frozenset({
    "--ff-only", "--ff", "--no-ff", "--edit", "--no-edit", "--verify", "--no-verify", "--commit", "--no-commit", "--squash", "--no-squash", "-q", "--quiet",
    "-v", "--verbose", "--stat", "--no-stat", "-n", "--log", "--no-log", "--signoff", "--no-signoff", "--progress", "--no-progress", *SIGNING,
})


def commit_parts(command: str, cwd: str) -> tuple[Path, list[str], list[str], bool, bool] | None:
    """Returns:
        For a commit_of() command whose words are only -m/--message, one
        -F/--file never beside -m (git refuses that pair), --trailer,
        -s/--signoff and QUIET_FLAGS (-q, -n, -S): the directory, its
        message paragraphs (the -m ones, or for -F the one text
        message_text() reads, which git cleans up as one -m paragraph
        without an editor), its trailers, whether it signs off and whether
        the message comes from a file; from these committing.message_of()
        builds the message a reviewed commit records. None for any other
        command, one without a message, a second -F and a file
        message_text() refuses.
    """
    found = git_words(command, cwd)
    if not found or found[1][0] != "commit" or not index_only(found[1][1:]):
        return None
    read = message_words(found[1][1:])
    return None if read is None else message_parts(found[0], read)


def message_words(words: list[str]) -> tuple[list[str], list[str], list[str], bool] | None:
    """Args:
        words: the words of a git commit after its verb, as index_only()
            passes them.

    Returns:
        Its -m paragraphs, its -F files, its trailers and whether it signs
        off, every option word read by long_words() or short_words(), which
        take its argument from the words after it; the -S key id lands
        under "" and counts for nothing. None when one of them refuses its
        word.
    """
    read = {"message": [], "file": [], "trailer": [], "signoff": [], "": []}
    rest = iter(words)
    for word in rest:
        pairs = long_words(word, rest) if word.startswith("--") else short_words(word, rest)
        if pairs is None:
            return None
        for name, value in pairs:
            read[name].append(value)
    return read["message"], read["file"], read["trailer"], bool(read["signoff"])


def long_words(word: str, rest: Iterator[str]) -> list[tuple[str, str | bool]] | None:
    """Args:
        word: a long option word of git commit.
        rest: the words after it, the next of which is its argument when
            the word holds no =.

    Returns:
        [(name, argument)] for message, file and trailer, named in full or
        by a prefix long_option() expands, [("signoff", True)] for signoff
        and [] for QUIET_FLAGS; None for any other name and a missing
        argument.
    """
    name, equals, value = word[2:].partition("=")
    name = long_option(name)
    if name in ("message", "file", "trailer"):
        value = value if equals else next(rest, None)
        return None if value is None else [(name, value)]
    if name == "signoff":
        return [(name, True)]
    return [] if name in QUIET_FLAGS else None


def short_words(word: str, rest: Iterator[str]) -> list[tuple[str, str | bool]] | None:
    """Args:
        word: a short option cluster of git commit.
        rest: the words after it, the next of which is the argument of a
            -m or -F that ends the cluster.

    Returns:
        ("signoff", True) for each -s, nothing for -q and -n, and for the
        first of SHORT_VALUED, which takes the rest of the cluster as its
        argument, (its name, that argument); None for any other letter and
        a missing -m or -F argument.
    """
    found = []
    for at, flag in enumerate(word[1:]):
        if flag in SHORT_VALUED:
            value = word[at + 2 :] or (next(rest, None) if SHORT_VALUED[flag] else "")
            return None if value is None else [*found, (SHORT_VALUED[flag], value)]
        if flag == "s":
            found.append(("signoff", True))
        elif flag not in "qn":
            return None
    return found


def message_parts(place: Path, read: tuple[list[str], list[str], list[str], bool]) -> tuple[Path, list[str], list[str], bool, bool] | None:
    """Args:
        place: the directory git commit runs in.
        read: message_words() of its words.

    Returns:
        commit_parts() of them: the -m paragraphs as given, or the text
        message_text() reads of one -F file named without -m; None without
        a message, for -F beside -m, a second -F and a file message_text()
        refuses.
    """
    paragraphs, files, trailers, signoff = read
    if not files:
        return (place, paragraphs, trailers, signoff, False) if paragraphs else None
    text = None if paragraphs or len(files) > 1 else message_text(place, files[0])
    return None if text is None else (place, [text], trailers, signoff, True)


def message_text(place: Path, named: str) -> str | None:
    """Args:
        place: the directory git commit runs in, as git_words() gives it.
        named: the path the command's -F or --file names, which git reads
            against place.

    Returns:
        The file's text when named is neither "" nor "-" (standard input),
        its os.path.realpath() lies inside sandbox_paths.CLAUDE_TEMP or
        AGENTS_SHARED and under no path denied_roots() of toplevel() of
        place names, and the file opened there by opened_plain() is a
        regular file with a single link of at most COMMIT_MESSAGE_LIMIT
        bytes of strict UTF-8; None otherwise, without opening any file
        outside those roots.
    """
    if named in ("", "-") or not place.is_absolute():
        return None
    try:
        real = os.path.realpath(place / named)
        if not message_root(real, place):
            return None
        with os.fdopen(opened_plain(real), "rb") as file:
            found = os.fstat(file.fileno())
            data = file.read(COMMIT_MESSAGE_LIMIT + 1) if stat.S_ISREG(found.st_mode) and found.st_nlink == 1 else None
        return None if data is None or len(data) > COMMIT_MESSAGE_LIMIT else data.decode("utf-8")
    except (OSError, UnicodeDecodeError, DiffError):
        return None


def message_root(real: str, place: Path) -> bool:
    """Args:
        real: the os.path.realpath() of a -F file.
        place: the directory git commit runs in.

    Returns:
        Whether real lies inside sandbox_paths.CLAUDE_TEMP or AGENTS_SHARED
        and under no path denied_roots() of toplevel() of place names, which
        are read only for a file inside one of those roots.
    """
    return any(real.startswith(f"{root}/") for root in (sandbox_paths.CLAUDE_TEMP, accounthome.AGENTS_SHARED)) and not sandbox_paths.denied(real, worktrees.denied_roots(worktrees.toplevel(place)))


def opened_plain(real: str) -> int:
    """Args:
        real: an absolute path os.path.realpath() returned.

    Returns:
        A read-only descriptor of the file at real, every folder on the way
        and the file itself opened without following a link; OSError when
        one of them is a link by then.
    """
    parts = Path(real).parts
    folder = os.open(parts[0], os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[1:-1]:
            inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            os.close(folder)
            folder = inner
        return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=folder)
    finally:
        os.close(folder)


def commit_of(command: str, cwd: str) -> Path | None:
    """Returns:
        The directory git commit runs in, for a command that is one git
        commit of exactly the staged index, optionally behind variable
        assignments, env -C and git -C; None for any other command and for a
        commit that reads the working tree or that the preview would not
        match (-a, --all, --amend, a pathspec, -o, -i, -p, --no-all, an unknown or
        ambiguous long option, git -c, or a GIT_ variable outside
        shell_segments.KEPT_VARS), as shell_segments.git_words() and
        shell_segments.index_only() read it.
    """
    found = git_words(command, cwd)
    return found[0] if found and found[1][0] == "commit" and index_only(found[1][1:]) else None


def tree_of(command: str, cwd: str) -> tuple[Path, str, list[str]] | None:
    found = git_words(command, cwd)
    if not found or found[1][0] != "commit-tree":
        return None
    named = tree_words(found[1][1:])
    return None if named is None else (found[0], *named)


def commit_tree_of(command: str, cwd: str) -> tuple[Path, str, str] | None:
    found = tree_of(command, cwd)
    return None if found is None or not found[2] else (found[0], found[1], found[2][0])


def merge_of(command: str, cwd: str) -> tuple[Path, str] | None:
    """Returns:
        The directory and target of one git merge, behind what commit_of
        passes, of exactly one commit named by its full OBJECT_ID with no
        option outside MERGE_FLAGS, MERGE_ARGS and MERGE_VALUED; None for any
        other command.
    """
    found = git_words(command, cwd)
    targets = merge_targets(found[1][1:]) if found and found[1][0] == "merge" else None
    return (found[0], targets[0]) if targets and len(targets) == 1 and OBJECT_ID.fullmatch(targets[0]) else None


def merge_targets(words: list[str]) -> list[str] | None:
    """Returns:
        The words of git merge that are no option; None for an option
        outside MERGE_FLAGS, MERGE_ARGS and MERGE_VALUED and for a missing
        option argument.
    """
    targets, rest = [], iter(words)
    for word in rest:
        if word[:2] in MERGE_ARGS:
            if not word[2:] and next(rest, None) is None:
                return None
        elif not word.startswith("-"):
            targets.append(word)
        elif word not in MERGE_FLAGS and not word.startswith(MERGE_VALUED):
            return None
    return targets


def tree_words(words: list[str]) -> tuple[str, list[str]] | None:
    """Returns:
        The tree and the parents of git commit-tree with these words; None
        for words tree_arguments() refuses, not exactly one tree, or a tree
        or parent that is no full OBJECT_ID.
    """
    found = tree_arguments(words)
    if found is None:
        return None
    trees, parents = found
    return (trees[0], parents) if len(trees) == 1 and all(OBJECT_ID.fullmatch(oid) for oid in [*trees, *parents]) else None


def tree_arguments(words: list[str]) -> tuple[list[str], list[str]] | None:
    """Returns:
        The words of git commit-tree that are no option and the arguments of
        its -p; None for an option outside TREE_ARGS, -S and SIGNING and for
        a missing option argument.
    """
    trees, parents, rest = [], [], iter(words)
    for word in rest:
        if word[:2] in TREE_ARGS:
            value = word[2:] or next(rest, None)
            if value is None:
                return None
            if word[:2] == "-p":
                parents.append(value)
        elif not word.startswith("-"):
            trees.append(word)
        elif not (word.startswith(("-S", "--gpg-sign=")) or word in SIGNING):
            return None
    return trees, parents
