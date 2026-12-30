#!/usr/bin/env python3
"""Args:
    run: one round: commit what changed, one commit per agent that wrote.
    log FILE: its versions, newest first: commit, time and agent.
    show COMMIT FILE: its text at that version.
    back COMMIT [FILE]: bring FILE, or every note, back to that version; what
        was there before stays in the history, a text the history does not
        hold stays in its place; 2 with a line for each note that could not
        be written.
    FILE is a note's path, whole or below the home. The notes are the memory
        folder of every project below ~/.claude/projects, the handovers in
        them included.

Returns:
    Their history is a bare git repository in the durable council root,
    outside the folders and outside what a sandbox may write. A round leaves
    memory-history.json beside it: {"at", "commit", "notes", "held":
    [{"note", "line", "name"}], "unread": [{"note", "reason"}]}; held names
    each note with a finding of the leak check, never its text.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import functools
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
ORGANIZE = SKILLS / "kvb-org-organize" / "scripts"
FILES = Path(__file__).resolve().parent / "notefiles.py"
WRITERS = Path(__file__).resolve().parent / "writers.py"
LEAKS = SKILLS / "kvb-check-leaks" / "scripts" / "leaks.py"
PROJECTS = Path(".claude") / "projects"
MEMORY = "memory"
NOTE = re.compile(r"\.claude/projects/[^/]+/memory/.+", re.DOTALL)
COMMIT = re.compile(r"[0-9a-f]{40}")
STORE = "memory-history.git"
STATUS = "memory-history.json"
LOCK = "memory-history.lock"
BRANCH = "refs/heads/notes"
FOUND = "as found"
NAMELESS = " .,:;\"\\'"
RESTORED = "brought back"
UNSCANNED = "not scanned"
LINKED = "a link to another folder"
UNNAMED = "git keeps no file of this name"
UNKEPT = "the history does not hold what stands there; move it away and run back again"
NOTE_MODE = 0o600
KEY_FINDING = "private-key"
KEY_BODY = re.compile(r"(?<![A-Za-z0-9+/=_.-])(?!AAAA)[A-Za-z0-9+/]{60,80}={0,2}(?![A-Za-z0-9+/=_.-])")


@functools.cache
def loaded(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_history_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def blob_of(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def changed(known: dict[str, str], found: dict[str, str], unread: dict[str, str]) -> dict[str, bytes]:
    """Args:
        known: tree() of the newest commit.
        found: the notes read now.
        unread: the notes and folders that are there and could not be read.

    Returns:
        Per note that is new, differs or is gone its line for update-index; a
        note in a folder nobody could read is not gone.
    """
    written = {note: f"100644 {blob}\t" for note, blob in found.items() if known.get(note) != blob}
    gone = {note: f"0 {'0' * 40}\t" for note in known if note not in found and unread.keys().isdisjoint({note, *map(str, Path(note).parents)})}
    return {note: head.encode() + os.fsencode(note) for note, head in (written | gone).items()}


class History:
    """Args:
        home: the home whose notes count.
        folder: the durable council root.
    """

    def __init__(self, home: Path, folder: Path) -> None:
        self.home, self.folder = home, folder
        self.store = folder / STORE

    def git(self, *args: str, index: Path | None = None, data: bytes | None = None, author: str | None = None) -> bytes:
        """Args:
            index: the index file git uses, its own without one.
            data: what git reads on stdin, nothing without it.
            author: the name a commit carries; only a commit needs one.

        Returns:
            What git prints. No configuration, hook or attribute of the user
            or of a note reaches it.
        """
        env = {"PATH": os.environ["PATH"], "HOME": str(self.folder), "LC_ALL": "C.UTF-8", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_LITERAL_PATHSPECS": "1"}
        if author is not None:
            env |= {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (("NAME", author), ("EMAIL", "agent@localhost"))}
        if index is not None:
            env["GIT_INDEX_FILE"] = str(index)
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", f"safe.directory={self.store}", "-c", "core.fsync=all"]
        place = [] if args[0] == "init" else [f"--git-dir={self.store}"]
        done = subprocess.run(["git", *options, *place, *args], cwd=self.folder, env=env, input=b"" if data is None else data, capture_output=True, check=False)
        if done.returncode:
            raise ChildProcessError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()}")
        return done.stdout

    def head(self) -> str:
        """Returns:
            The newest commit, "" before the first round.
        """
        return self.git("for-each-ref", "--format=%(objectname)", BRANCH).decode().strip() if self.store.is_dir() else ""

    def tree(self, commit: str) -> dict[str, str]:
        """Returns:
            Per note of a commit its blob, none for "".
        """
        rows = self.git("ls-tree", "-r", "-z", commit).split(b"\0")[:-1] if commit else []
        return {os.fsdecode(path): meta.split(b" ")[2].decode() for meta, path in (row.split(b"\t", 1) for row in rows)}

    def notes(self, memory: str, known: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
        """Args:
            memory: a memory folder below the home.
            known: its notes in the newest commit; the content of a note that
                differs from it goes into the store, one note at a time.

        Returns:
            Per note of the folder its blob, and per note or folder that
            could not be read the reason. A folder brings at most
            notefiles.FOLDER_FILES notes and FOLDER_BYTES, so that no project keeps the
            notes of the others out of the history. No link is followed: an
            agent writes these folders, so one could name any file of the
            operator.
        """
        if (self.home / memory).is_symlink():
            return {}, {memory: LINKED}
        files, nofollow = loaded(FILES), loaded(ORGANIZE / "nofollow.py")
        found, unread, room = {}, {}, files.FOLDER_BYTES
        for count, (note, reason) in enumerate(files.files_of(self.home, self.home / memory)):
            if count >= files.FOLDER_FILES:
                unread[memory] = files.CROWDED
                break
            data, reason = (None, reason) if reason else files.content(nofollow, self.home, note, room)
            if reason:
                unread[note] = reason
            if data is None:
                continue
            found[note], room = blob_of(data), room - len(data)
            if known.get(note) != found[note]:
                self.git("hash-object", "-w", "--stdin", data=data)
        return found, unread

    def commit(self, lines: list[bytes], agent: str) -> None:
        """Args:
            lines: per note agent wrote its line for update-index; without
                one git takes into its tree there is no commit.
            agent: the author of the commit.
        """
        head = self.head()
        name = " ".join(re.sub(r"[\x00-\x1f<>]", " ", agent).split()).strip(NAMELESS) or loaded(WRITERS).UNKNOWN
        with tempfile.TemporaryDirectory(dir=self.folder) as scratch:
            index = Path(scratch) / "index"
            self.git("read-tree", *([head] if head else ["--empty"]), index=index)
            self.git("update-index", "-z", "--index-info", index=index, data=b"".join(line + b"\0" for line in lines))
            tree = self.git("write-tree", index=index).decode().strip()
        if head and tree == self.git("rev-parse", f"{head}^{{tree}}").decode().strip():
            return
        new = self.git("commit-tree", tree, *(["-p", head] if head else []), data=f"{len(lines)} note(s)\n".encode(), author=name).decode().strip()
        self.git("update-ref", BRANCH, new, head or "0" * 40)

    def authors(self, notes: list[str], since: int | None) -> dict[str, str]:
        """Returns:
            Per changed note of one project who wrote it since then, FOUND
            for each in the first round.
        """
        if since is None or not notes:
            return dict.fromkeys(notes, FOUND)
        return loaded(WRITERS).writers(self.home, notes, since, loaded(ORGANIZE / "nofollow.py"), loaded(ORGANIZE / "council.py").live_sessions())

    def taken(self, memory: str, known: dict[str, str], restored: dict[str, str | None], since: int | None) -> dict[str, str]:
        """Args:
            memory: a memory folder below the home, whose changes go into the
                history with one commit per agent that wrote.
            known: its notes in the newest commit.
            restored: per note back() wrote its blob, None for one it
                removed; what stands there now is brought back only when it
                is still that.
            since: the start of the round before, None in the first one, which
                keeps what it finds under the name FOUND, since nobody wrote
                it now.

        Returns:
            Per note or folder that could not be kept the reason.
        """
        found, unread = self.notes(memory, known)
        lines = changed(known, found, unread)
        ours = [note for note in lines if note in restored and restored[note] == found.get(note)]
        names = dict.fromkeys(ours, RESTORED) | self.authors(sorted(lines.keys() - set(ours)), since)
        agents: dict[str, list[bytes]] = {}
        for note, line in lines.items():
            agents.setdefault(names[note], []).append(line)
        for agent, rows in sorted(agents.items()):
            self.commit(rows, agent)
        return unread | dict.fromkeys(found.keys() - self.tree(self.head()).keys(), UNNAMED)

    def unchanged(self, last: dict, kept: dict[str, str], rules: str) -> set[str]:
        """Returns:
            The notes that stand as in the round before, none when other
            rules judged them then or its commit is no longer there.
        """
        if last.get("rules") != rules:
            return set()
        try:
            seen = self.tree(last["commit"])
        except ChildProcessError:
            return set()
        return {note for note, blob in kept.items() if seen.get(note) == blob}

    def findings(self, last: dict, kept: dict[str, str], rules: str) -> list[dict]:
        """Args:
            last: the status of the round before.
            kept: the notes of the newest commit.
            rules: which rules judge the notes now.

        Returns:
            held() of every note; one that stands as in the round before keeps
            its rows as long as the same rules judge it.
        """
        same = self.unchanged(last, kept, rules)
        rows = [row for row in last["held"] if row["note"] in same] if same else []
        rows += [row for note, data in self.contents({note: blob for note, blob in kept.items() if note not in same}) for row in self.held(note, data)]
        return sorted(rows, key=lambda row: (row["note"], row["line"], row["name"]))

    def round(self, restored: dict[str, str | None]) -> dict:
        """Args:
            restored: per note back() wrote since the round before its blob,
                None for one it removed.

        Returns:
            The status run writes. Each memory folder is taken into the
            history by itself, so a round that is cut short keeps the folders
            before.
        """
        if not self.store.is_dir():
            self.git("init", "--quiet", "--bare", str(self.store))
        started, before, last = int(time.time()), self.head(), {"at": 0}
        with contextlib.suppress(LookupError):
            last |= self.read(STATUS)
        folders: dict[str, dict[str, str]] = {str(memory.relative_to(self.home)): {} for memory in (self.home / PROJECTS).glob(f"*/{MEMORY}")}
        for note, blob in self.tree(before).items():
            folders.setdefault(str(Path(*Path(note).parts[:4])), {})[note] = blob
        unread = {}
        for memory, known in sorted(folders.items()):
            unread |= self.taken(memory, known, restored, last["at"] if before else None)
        after, rules = self.head(), blob_of(LEAKS.read_bytes() + Path(__file__).read_bytes())
        kept = self.tree(after)
        return {"at": started, "commit": after, "notes": len(kept), "rules": rules, "held": self.findings(last, kept, rules),
                "unread": [{"note": note, "reason": reason} for note, reason in sorted(unread.items())]}

    def contents(self, tree: dict[str, str]) -> Iterator[tuple[str, bytes]]:
        """Args:
            tree: tree() of a commit.

        Yields:
            Each note with its content, one at a time.
        """
        for note, blob in sorted(tree.items()):
            yield note, self.git("cat-file", "blob", blob)

    @staticmethod
    def held(note: str, data: bytes) -> list[dict]:
        """Returns:
            One {"note", "line", "name"} per finding of the leak check in the
            content of a note, never its text, and per line of a private key
            whose first and last line are gone; for a note the check cannot
            read a single row, line 0.
        """
        leaks = loaded(LEAKS)
        if b"\0" in data or len(data) > leaks.SCAN_BYTES:
            return [{"note": note, "line": 0, "name": UNSCANNED}]
        rows = []
        for number, text in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
            names = leaks.line_findings(text)
            if KEY_FINDING not in names and any(leaks.random_word(body) for body in KEY_BODY.findall(text)):
                names.append(KEY_FINDING)
            rows += [{"note": note, "line": number, "name": name} for name in names]
        return rows

    def names(self) -> list[str]:
        """Returns:
            Every note the history holds a version of, a deleted one as well.
        """
        rows = self.git("log", "-z", "--no-renames", "--name-only", "--format=", BRANCH).split(b"\0")
        return sorted({os.fsdecode(row.lstrip(b"\n")) for row in rows} - {""})

    def versions(self, note: str) -> list[dict]:
        """Returns:
            Per version of a note, newest first, {"commit", "at", "agent",
            "gone"}; gone says that this version deleted it. A folder that
            once had the name of the note is none of them.
        """
        if not self.head():
            return []
        versions, header = [], ""
        rows = iter(self.git("log", "-z", "--raw", "--no-abbrev", "--no-renames", "--format=%H %ct %an", BRANCH, "--", note).split(b"\0"))
        for row in (row.lstrip(b"\n") for row in rows):
            if not row.startswith(b":"):
                header = row.decode("utf-8", "replace")
            elif next(rows) == os.fsencode(note):
                commit, at, agent = header.split(" ", 2)
                versions.append({"commit": commit, "at": int(at), "agent": agent, "gone": row.endswith(b" D")})
        return versions

    def texts(self, blobs: list[str]) -> dict[str, bytes]:
        """Returns:
            Per blob of the store its content, read by one git.
        """
        found, data = {}, self.git("cat-file", "--batch", data="".join(f"{blob}\n" for blob in blobs).encode()) if blobs else b""
        at = 0
        while at < len(data):
            end = data.index(b"\n", at)
            blob, _, size = data[at:end].split(b" ")
            found[blob.decode()] = data[end + 1:end + 1 + int(size)]
            at = end + 2 + int(size)
        return found

    def text(self, commit: str, note: str) -> bytes:
        """Returns:
            The content of a note at a commit of the history.

        Raises:
            LookupError: the history holds no such commit, or that commit no
                such note.
        """
        self.known(commit)
        blob = self.tree(commit).get(note)
        if blob is None:
            raise LookupError(f"{note} does not exist at {commit}")
        return self.git("cat-file", "blob", blob)

    def known(self, commit: str) -> None:
        """Raises:
            LookupError: commit is none of the history.
        """
        if not COMMIT.fullmatch(commit) or commit not in self.git("rev-list", BRANCH).decode().split():
            raise LookupError(f"{commit} is no commit of the history")

    def back(self, commit: str, note: str | None) -> tuple[list[str], dict[str, str]]:
        """Args:
            commit: a commit of the history.
            note: the note to bring back, every note without one.

        Returns:
            The notes written or removed, and per note that could not be the
            reason; a round before it keeps what was there, a text it did not
            keep stays, and a round after it makes the old content the newest
            version.
        """
        self.known(commit)
        before = self.round({})
        self.keep(STATUS, before)
        wanted, now = self.tree(commit), self.tree(self.head())
        if note is not None and note not in wanted:
            raise LookupError(f"{note} does not exist at {commit}")
        names = sorted({*wanted, *now}) if note is None else [note]
        unread = {row["note"] for row in before["unread"]}
        written, failed = [], {}
        for name in filter(lambda name: self.strays(name, wanted.get(name), now.get(name), unread), names):
            try:
                self.put(name, wanted.get(name), now.get(name))
                written.append(name)
            except OSError as error:
                failed[name] = error.strerror or str(error)
        self.keep(STATUS, self.round({name: wanted.get(name) for name in written}))
        return written, failed

    def strays(self, note: str, blob: str | None, kept: str | None, unread: set[str]) -> bool:
        """Returns:
            Whether the blob is not the kept one, or the last round could not
            read the note or a folder above it and something else lies there.
        """
        return blob != kept or not unread.isdisjoint({note, *map(str, Path(note).parents)}) and self.here(note)[0] != blob

    def here(self, note: str) -> tuple[str | None, str]:
        data, reason = loaded(FILES).standing(loaded(ORGANIZE / "nofollow.py"), self.home, note)
        return None if data is None else blob_of(data), reason

    def put(self, note: str, blob: str | None, kept: str | None) -> None:
        """Args:
            note: the note to write; an empty folder in its place goes, a
                filled one stays and raises OSError.
            blob: its content in the store, None to remove the note.
            kept: its newest content in the store, None without one; any
                other text in its place stays and raises OSError.
        """
        nofollow, path = loaded(ORGANIZE / "nofollow.py"), self.home / note
        data = None if blob is None else self.git("cat-file", "blob", blob)
        here, reason = self.here(note)
        if reason or here not in (None, blob, kept):
            raise FileExistsError(errno.EEXIST, "; ".join(filter(None, (reason, UNKEPT))))
        if data is None:
            nofollow.unlink(self.home, path)
            return
        try:
            nofollow.replace(self.home, path, data, NOTE_MODE)
        except IsADirectoryError:
            nofollow.rmdir(self.home, path)
            nofollow.replace(self.home, path, data, NOTE_MODE)

    def read(self, name: str) -> dict:
        return loaded(FILES).read_state(self.folder / name)

    def keep(self, name: str, content: dict) -> None:
        loaded(FILES).write_state(self.folder / name, content)

    def note(self, file: Path) -> str:
        """Returns:
            The path of a note below the home.

        Raises:
            LookupError: file lies in no memory folder.
        """
        path = os.path.relpath(os.path.abspath(self.home / file), self.home)
        if not NOTE.fullmatch(path):
            raise LookupError(f"{file} lies in no memory folder below {self.home / PROJECTS}")
        return path

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """Yields:
            While no other round, copy or restore of these notes runs.
        """
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.folder / LOCK).open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Keep every change of the agents' notes and take one back.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("log")
    for name in ("show", "back"):
        commands.add_parser(name).add_argument("commit")
    for name, command in commands.choices.items():
        if name != "run":
            command.add_argument("file", type=Path, nargs="?" if name == "back" else None)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parsed(argv)
    history = History(Path.home(), loaded(ORGANIZE / "councilroot.py").durable())
    try:
        note = history.note(args.file) if getattr(args, "file", None) else None
        with history.locked():
            if args.command == "run":
                history.keep(STATUS, history.round({}))
            elif args.command == "log":
                for row in history.versions(note):
                    print(row["commit"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(row["at"])), row["agent"], sep="  ")
            elif args.command == "show":
                sys.stdout.buffer.write(history.text(args.commit, note))
            else:
                written, failed = history.back(args.commit, note)
                print(f"{len(written)} note(s) brought back")
                if failed:
                    print("\n".join(f"history: {name!r} stays as it is: {reason}" for name, reason in failed.items()), file=sys.stderr)
                    return 2
    except (LookupError, ChildProcessError, OSError) as error:
        print(f"history: {error}; put that right and run history.py again", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
