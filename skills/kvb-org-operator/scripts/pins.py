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
        runs. An argv that starts with NAME=value goes through env, since no
        shell reads it here. A file `git add`, `git commit` or `git rm` names as a file of
        its work tree keeps its own path, see staged(): it is
        read once more after git ended, and exit REFUSED names one that
        changed meanwhile, since git may have taken other bytes. One run of a set of pinned paths at a time: while one runs, a
        second start refuses with exit RUNNING, naming the holder's pid and
        start on stderr, and runs nothing; the lock is a flock on
        ~/.local/state/kvb-pins/<sha256 of the paths>.lock, which the
        kernel drops when the holder ends, killed or not.
"""

from __future__ import annotations

import os
import sys

sys.path.sort(key=lambda entry: os.path.realpath(entry) == os.path.dirname(os.path.realpath(__file__)))

import fcntl
import hashlib
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve()
REFUSED = 126
RUNNING = 75
LOCKS = Path(".local") / "state" / "kvb-pins"
DIGEST = re.compile(r"[0-9a-f]{64}")
OPERATORS = frozenset("();<>|&")
SHELL_SUFFIXES = (".sh", ".bash", ".dash", ".ksh", ".zsh")
SHELL_SHEBANG = re.compile(r"#!.*\b[a-z]*sh\b")
SCRIPT_SUFFIXES = (*SHELL_SUFFIXES, ".py", ".js", ".mjs")
ASSIGNED = re.compile(r"[A-Za-z_]\w*=.*", re.DOTALL)
TREE = {"add": "read `git diff --cached` and stage the file again", "commit": "read `git show` before the commit goes anywhere", "rm": "look at the file before you commit"}
ALONE = re.compile(
    r"-(?:[aqsvnioepz]+|[aqsvnioepz]*(?:[mFCct].+|[Su].*))|--[\w-]+=.*|--no-[a-z-]+"
    r"|--(?:all|quiet|signoff|verbose|include|only|amend|allow-empty|allow-empty-message|edit|patch|reset-author|gpg-sign|untracked-files|status|verify|dry-run|branch|null)", re.DOTALL)
KEPT = ("~/.claude/skills", "~/.agents/skills", "~/.local/share/kvb-orchestrator", "~/.local/bin", "~/.nix-profile", "/nix/store")


class Refused(Exception):
    pass


class Running(Exception):
    pass


def locked(pins: list[tuple[str, str]]) -> int:
    """Returns:
        An open descriptor holding the exclusive flock of the pinned paths,
        with this pid and the start written into its file.

    Raises:
        Running: another process holds that lock; the message names its pid
            and start.
    """
    folder = Path.home() / LOCKS
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = hashlib.sha256("\n".join(sorted(path for path, _ in pins)).encode()).hexdigest()
    handle = os.open(folder / f"{key}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = os.pread(handle, 200, 0).decode(errors="replace").strip()
        os.close(handle)
        names = ", ".join(Path(path).name for path, _ in pins)
        raise Running(f"{names} already runs ({holder}); not started a second time") from None
    os.ftruncate(handle, 0)
    os.pwrite(handle, f"pid {os.getpid()} since {time.strftime('%Y-%m-%d %H:%M:%S %Z')}".encode(), 0)
    return handle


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


def shell_script(path: str, text: str) -> bool:
    """Returns:
        Whether a shell runs the file: its suffix or its #! line names one,
        or it is text with neither, which only a shell takes (bash /x/run).
    """
    bare = not Path(path).suffix and not text.startswith("#!") and "\0" not in text
    return bare or path.endswith(SHELL_SUFFIXES) or SHELL_SHEBANG.match(text) is not None


def shell_texts(pins: list[tuple[str, str]]) -> list[str]:
    """Args:
        pins: (path, sha256) pairs, as operator.py add checked them.

    Returns:
        The text of each pinned shell_script(), read_pinned() once more,
        undecodable bytes replaced, for needs_terminal().
    """
    texts = [(path, read_pinned(path, digest).decode(errors="replace")) for path, digest in pins]
    return [text for path, text in texts if shell_script(path, text)]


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


def changeable(path: str) -> bool:
    """Returns:
        Whether this process may change path: it is writable, or belongs to
        this user, who took the write permission off and can give it back,
        and lies on no read-only mount.
    """
    if os.access(path, os.W_OK):
        return True
    seen = os.stat(path)
    return seen.st_uid == os.geteuid() and not seen.st_mode & stat.S_IWUSR and not os.statvfs(path).f_flag & os.ST_RDONLY


def changeable_scripts(command: str, directory: str) -> list[str]:
    """Args:
        command: the row's shell command.
        directory: the row's --dir, against which relative words resolve.

    Returns:
        The absolute path of every word naming an existing script (a script
        suffix or the executable bit) that is changeable(), or whose folder is.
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
        if changeable(path) or changeable(os.path.dirname(path)):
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


def unpinned(command: str, directory: str) -> str | None:
    """Args:
        command: a row's command as stored.
        directory: the row's --dir.

    Returns:
        Why the row must not start here: it names a script without its hash,
        outside the KEPT folders, which no sandbox can write, and neither this
        script nor its python; None otherwise.
    """
    known = {str(SCRIPT), str(Path(sys.executable).resolve()), *(path for path, _ in pinned_in(command))}
    kept = [Path(folder).expanduser() for folder in KEPT]
    for path in changeable_scripts(command, directory):
        if path not in known and not any(Path(path).is_relative_to(folder) for folder in kept):
            return f"{path} may have changed since this row was added, and the row does not name its hash: add the row again with --pin"
    return None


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


def tree_step(argv: list[str]) -> tuple[str, list[str]]:
    """Returns:
        The TREE command of `git <step>` or `git -C <dir> <step>` and its
        words; an empty one for any other command.
    """
    at = 1
    while argv[at:at + 1] == ["-C"]:
        at += 2
    step = "".join(argv[at:at + 1])
    return (step, argv[at + 1:]) if argv[0] == "git" and step in TREE else ("", [])


def committed(words: list[str]) -> set[str]:
    """Returns:
        The words behind `git commit` that only name files: every one behind
        --, and before it none an option may take, such as the file of -F,
        which git reads; an option of ALONE takes no word or holds its own.
    """
    end = words.index("--") if "--" in words else len(words)
    pairs = list(zip(["", *words[:end]], words[:end], strict=False))
    taken = {word for before, word in pairs if before.startswith("-") and not ALONE.fullmatch(before)}
    return ({word for _, word in pairs} | set(words[end + 1:])) - taken


def staged(argv: list[str]) -> set[str]:
    """Returns:
        The words of argv that only name files of a work tree: those behind
        a TREE command of git, of a commit only committed(). None of any
        other command, which may run or read them, and not the value of
        --pathspec-from-file, which git reads.
    """
    step, words = tree_step(argv)
    if step == "commit":
        return committed(words)
    return {word for before, word in zip([step, *words], words, strict=False) if not before.startswith("--pathspec")}


def other_staged(path: str, data: bytes) -> str | None:
    """Args:
        path: a file `git add` staged or `git commit` took.
        data: its pinned bytes.

    Returns:
        Why the index does not hold these bytes, None when it does, or when
        git ignored the file.
    """
    def said(*words: str, given: bytes) -> list[str]:
        return subprocess.run(["git", "-C", os.path.dirname(path), *words], input=given, capture_output=True, check=True).stdout.decode().split()

    listed = said("ls-files", "-s", "--", path, given=b"")
    if not listed or said("hash-object", "--stdin", "--path", os.path.basename(path), given=data) == listed[1:2]:
        return None
    return f"{path} was staged with other bytes than its pin"


def changed_while(pins: list[tuple[str, str]], contents: list[tuple[str, bytes]], names: set[str], step: str) -> str | None:
    """Args:
        pins: (path, digest) of the row.
        contents: (path, the bytes read before the command ran).
        names: staged() of the command.
        step: its TREE command.

    Returns:
        Why a file the command took is not the pinned one, in its folder
        or in the index, None when each is; of `git rm` only a file that
        still lies there.
    """
    left = mismatch([(path, digest) for path, digest in pins if path in names and (step != "rm" or os.path.lexists(path))])
    if step == "rm":
        return left
    return left or next(filter(None, (other_staged(path, data) for path, data in contents if path in names)), None)


def run(pins: list[tuple[str, str]], argv: list[str]) -> int:
    named = set(argv)
    contents = []
    for path, digest in pins:
        if path not in named:
            raise Refused(f"pinned file {path} is no word of the command")
        contents.append((path, read_pinned(path, digest)))
    names, (step, _) = staged(argv), tree_step(argv)
    lock = locked(pins)
    private = tempfile.mkdtemp(prefix="kvb-pinned-", dir=Path.home() / LOCKS)
    try:
        copies = {}
        for number, (path, data) in enumerate(contents):
            if path in names:
                continue
            folder = Path(private) / str(number)
            folder.mkdir(mode=0o700)
            copy = folder / Path(path).name
            handle = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
            with os.fdopen(handle, "wb") as target:
                target.write(data)
            copies[path] = str(copy)
        front = ["env"] if ASSIGNED.fullmatch(argv[0]) else []
        code = subprocess.run([*front, *(copies.get(word, word) for word in argv)], check=False).returncode
        changed = changed_while(pins, contents, names, step) if code == 0 else None
        if changed:
            print(f"pins: {changed} since git started; run `git status` and {TREE[step]}", file=sys.stderr)
            return REFUSED
        return code
    finally:
        shutil.rmtree(private, ignore_errors=True)
        os.close(lock)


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
    except Running as running:
        print(f"pins: {running}", file=sys.stderr)
        return RUNNING


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
