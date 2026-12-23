"""The move of an earlier council root: migrate of councilroot.py, and what its preflight asks first."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
from collections import Counter
from pathlib import Path
from types import ModuleType

QUEUE = "queue.json"
LOCK_SUFFIX = ".lock"
LOCK_WAIT = 30
JOURNAL_SUFFIX = ".jsonl"
FILE_BITS = 0o755
MARKER = "migrate.started"
STAGED = re.compile(r"\.[0-9a-f]{16}\.migrating\Z")


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_councilmove_{name}", Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


councilroot = sibling("councilroot")


def row_ids(text: str) -> list[tuple[str, str]] | None:
    """Returns:
        (id key, line) per non-empty line, the id serialised as JSON; None
        when a line is no JSON object with an id.
    """
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            return None
        if not isinstance(row, dict) or "id" not in row:
            return None
        rows.append((json.dumps(row["id"], sort_keys=True), line))
    return rows


def copied(helper: ModuleType, legacy: Path, source: Path, target_root: Path, target: Path) -> bool:
    """Returns:
        True once source is copied, with its mode and times, to a temp file
        that is then linked to the name target; False when target exists,
        which stays untouched.
    """
    *dirs, name = helper.parts_below(target_root, target)
    with open(helper.open_below(legacy, source, os.O_RDONLY, 0), "rb") as handle:
        info = os.fstat(handle.fileno())
        folder = helper.directory(target_root, tuple(dirs), True)
        temp = f".{name}.{os.urandom(8).hex()}"
        try:
            with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=folder), "wb") as out:
                shutil.copyfileobj(handle, out)
                out.flush()
                os.fchmod(out.fileno(), info.st_mode & FILE_BITS)
                os.utime(out.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
                os.fsync(out.fileno())
            try:
                os.link(temp, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            except FileExistsError:
                return False
            return True
        finally:
            with contextlib.suppress(OSError):
                os.unlink(temp, dir_fd=folder)
            os.close(folder)


def content(helper: ModuleType, base: Path, path: Path) -> bytes:
    with open(helper.open_below(base, path, os.O_RDONLY, 0), "rb") as handle:
        return handle.read()


def novel(text: str, legacy_text: str) -> tuple[list[str], bool]:
    """Returns:
        The legacy lines text lacks and True when both are id journals: each
        id once; else each exact line as often as legacy_text holds it more
        often than text, and False.
    """
    ours, theirs = row_ids(text), row_ids(legacy_text)
    if ours is not None and theirs is not None:
        known, fresh = {key for key, _ in ours}, []
        for key, line in theirs:
            if key not in known:
                known.add(key)
                fresh.append(line)
        return fresh, True
    have, fresh = Counter(text.splitlines()), []
    for line in legacy_text.splitlines():
        if not line.strip():
            continue
        if have[line]:
            have[line] -= 1
        else:
            fresh.append(line)
    return fresh, False


def in_ts_order(lines: list[str]) -> list[str] | None:
    """Returns:
        lines stably sorted by their numeric ts; None when a line is no JSON
        object with one.
    """
    stamps = []
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            return None
        stamp = row.get("ts") if isinstance(row, dict) else None
        if isinstance(stamp, bool) or not isinstance(stamp, int | float):
            return None
        stamps.append(stamp)
    return [line for _, line in sorted(zip(stamps, lines, strict=True), key=lambda pair: pair[0])]


def reordered(text: str, fresh: list[str]) -> list[str] | None:
    """Returns:
        The rows of text and fresh in_ts_order(); None when appending fresh
        already gives that order or a row carries no ts.
    """
    lines = [line for line in text.splitlines() if line.strip()] + fresh
    order = in_ts_order(lines)
    return None if order == lines else order


def ended(lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def merged(helper: ModuleType, legacy: Path, source: Path, target_root: Path, target: Path) -> int:
    """Returns:
        The number of novel() legacy rows target gained, under the flock of
        target and of its <stem>.lock when one exists (the radio's lock):
        appended, or for a journal compared by line whose rows all carry a
        ts and would fall out of order, the whole file replaced in ts order.
    """
    legacy_text = helper.read_text(legacy, source)
    lock = target.with_suffix(LOCK_SUFFIX)
    with contextlib.ExitStack() as stack:
        if lock.is_file() and not lock.is_symlink():
            stack.enter_context(helper.locked(target_root, lock, 0o600, LOCK_WAIT))
        handle = stack.enter_context(open(helper.open_below(target_root, target, os.O_RDWR | os.O_APPEND, 0), "a+", encoding="utf-8", errors="replace"))
        handle.seek(0)
        fcntl.flock(handle, fcntl.LOCK_EX)
        text = handle.read()
        fresh, by_id = novel(text, legacy_text)
        order = None if by_id or not fresh else reordered(text, fresh)
        if order is None:
            handle.write(("" if not fresh or not text or text.endswith("\n") else "\n") + ended(fresh))
        else:
            helper.replace(target_root, target, ended(order), os.fstat(handle.fileno()).st_mode & FILE_BITS)
    return len(fresh)


def beside(helper: ModuleType, legacy: Path, source: Path, target_root: Path, target: Path) -> Path:
    """Returns:
        target.legacy-<first 12 hex digits of the sha256 of source>, a copy
        of source beside target unless that name already holds it.
    """
    kept = target.with_name(f"{target.name}.legacy-{hashlib.sha256(content(helper, legacy, source)).hexdigest()[:12]}")
    copied(helper, legacy, source, target_root, kept)
    return kept


def destination(legacy: Path, source: Path, target_root: Path) -> Path:
    """Returns:
        The place of source below target_root, a staged() suffix dropped.
    """
    relative = source.relative_to(legacy)
    return target_root / relative.with_name(STAGED.sub("", relative.name))


def staged(helper: ModuleType, legacy: Path, source: Path) -> Path:
    """Returns:
        source renamed in its directory to <name>.<16 hex digits>.migrating,
        so a writer that opens the old name afterwards creates a new file the
        catch-up moves; source itself when it already carries such a name.
    """
    if STAGED.search(source.name):
        return source
    *dirs, name = helper.parts_below(legacy, source)
    stage = f"{name}.{os.urandom(8).hex()}.migrating"
    fd = helper.directory(legacy, tuple(dirs), False)
    try:
        os.rename(name, stage, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        os.close(fd)
    return source.with_name(stage)


def settle(helper: ModuleType, legacy: Path, source: Path, target_root: Path, catch_up: bool) -> tuple[str, str | None]:
    """Args:
        helper: nofollow.py.
        legacy: the earlier council root.
        source: a regular file below it.
        target_root: the council root.
        catch_up: keep a differing whole file beside its namesake instead of
            leaving it in legacy.

    Returns:
        (moved, merged, kept, conflict or unmoved, report line), the line
        None for a plain move or an identical copy; every copy is made from
        the staged() file, which a line naming a file left in legacy names.
    """
    target, stage = destination(legacy, source, target_root), source
    try:
        stage = staged(helper, legacy, source)
        if copied(helper, legacy, stage, target_root, target) or content(helper, legacy, stage) == content(helper, target_root, target):
            helper.unlink(legacy, stage)
            return "moved", None
        if target.suffix == JOURNAL_SUFFIX:
            count = merged(helper, legacy, stage, target_root, target)
            helper.unlink(legacy, stage)
            return "merged", f"merged {count} rows of {source} into {target}"
        if catch_up:
            kept = beside(helper, legacy, stage, target_root, target)
            helper.unlink(legacy, stage)
            return "kept", f"kept {source} beside {target} as {kept}"
        return "conflict", f"conflict {target} differs from {stage}; both kept"
    except OSError as error:
        return "unmoved", f"unmoved {stage}: {error.strerror or error}"


def queued(helper: ModuleType, legacy: Path) -> list[str]:
    """Returns:
        The reason a queue.json with jobs, or one that cannot be read, gives
        the move to wait.
    """
    queue = legacy / QUEUE
    if not (queue.exists() or queue.is_symlink()):
        return []
    try:
        entries = json.loads(helper.read_text(legacy, queue)).get("entries")
    except (OSError, ValueError, AttributeError):
        entries = None
    if not isinstance(entries, list):
        return [f"{queue} is unreadable"]
    return [f"{queue} holds {len(entries)} queue jobs"] if entries else []


def held(helper: ModuleType, legacy: Path, stack: contextlib.ExitStack) -> list[str]:
    """Args:
        helper: nofollow.py.
        legacy: the earlier council root.
        stack: keeps every lock this takes until the move ends.

    Returns:
        Why the move must wait: each *.lock below legacy another process
        holds, and what queued() names.
    """
    problems = []
    for folder, _, files in os.walk(legacy):
        for name in files:
            path = Path(folder) / name
            if not name.endswith(LOCK_SUFFIX) or not stat.S_ISREG(path.lstat().st_mode):
                continue
            try:
                lock = helper.open_below(legacy, path, os.O_RDONLY, 0)
                stack.callback(os.close, lock)
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                problems.append(f"{path} is held")
            except OSError as error:
                problems.append(f"{path} cannot be locked: {error.strerror or error}")
    return problems + queued(helper, legacy)


def prune(helper: ModuleType, legacy: Path) -> None:
    for folder, _, _ in os.walk(legacy, topdown=False):
        here = Path(folder)
        if here == legacy:
            continue
        *dirs, name = helper.parts_below(legacy, here)
        with contextlib.suppress(OSError):
            fd = helper.directory(legacy, tuple(dirs), False)
            try:
                os.rmdir(name, dir_fd=fd)
            finally:
                os.close(fd)
    with contextlib.suppress(OSError):
        os.rmdir(legacy)


class Blocked(Exception):
    """Args:
        lines: the conflicts() lines that kept migrate from moving anything.
    """

    def __init__(self, lines: list[str]) -> None:
        super().__init__("; ".join(lines))
        self.lines = lines


def migrate(legacy: Path, target: Path, catch_up: bool = False) -> list[str]:
    """Args:
        legacy: the earlier council root.
        target: the council root.
        catch_up: move what conflicts() names too, keeping a differing whole
            file beside its namesake, instead of refusing.

    Returns:
        The report lines, the moved count first, the rest sorted; ValueError
        naming the refused root when either is a link, not a directory of the
        current user, writable by group or others, or lies inside the other,
        and naming every reason held() finds, moving nothing; without
        catch_up, Blocked naming every conflicts() line found under the
        held locks, moving nothing.
    """
    helper = sibling("nofollow")
    if not legacy.exists() and not legacy.is_symlink():
        unmark(helper)
        return []
    problem = councilroot.refusal(legacy)
    if problem is not None:
        raise ValueError(problem)
    if legacy.resolve() == target.resolve():
        return []
    with contextlib.ExitStack() as stack:
        problems = held(helper, legacy, stack)
        if problems:
            raise ValueError("; ".join(problems) + "; nothing moved")
        blocked = [] if catch_up else conflicts(helper, legacy, target)
        if blocked:
            raise Blocked(blocked)
        return move(legacy, target, catch_up)


def begin(helper: ModuleType, legacy: Path, target: Path) -> None:
    """Creates target and the MARKER of a started move; ValueError when
    target is refused or one root lies inside the other.
    """
    target.mkdir(mode=councilroot.DIRECTORY_MODE, parents=True, exist_ok=True)
    problem = councilroot.refusal(target)
    if problem is not None:
        raise ValueError(problem)
    old, new = legacy.resolve(), target.resolve()
    if old.is_relative_to(new) or new.is_relative_to(old):
        raise ValueError(f"{legacy} and {target} must not lie inside each other")
    host = councilroot.directory(councilroot.durable())
    helper.replace(host, host / MARKER, f"{legacy} -> {target}\n", 0o600)


def move(legacy: Path, target: Path, catch_up: bool) -> list[str]:
    helper = sibling("nofollow")
    begin(helper, legacy, target)
    moved, lines = 0, []
    for folder, folders, files in os.walk(legacy):
        here = Path(folder)
        lines += [f"skipped {here / name}: a link" for name in folders if (here / name).is_symlink()]
        for name in sorted(files):
            source = here / name
            try:
                regular = stat.S_ISREG(source.lstat().st_mode)
            except OSError:
                continue
            if not regular:
                lines.append(f"skipped {source}: not a regular file")
                continue
            outcome, line = settle(helper, legacy, source, target, catch_up)
            moved += outcome == "moved"
            if line is not None:
                lines.append(line)
    prune(helper, legacy)
    unmark(helper)
    head = [f"moved {moved} files from {legacy} to {target}"] if moved else []
    return head + sorted(lines)


def unmark(helper: ModuleType) -> None:
    with contextlib.suppress(FileNotFoundError):
        helper.unlink(councilroot.durable(), councilroot.durable() / MARKER)


def unmovable(helper: ModuleType, legacy: Path, source: Path, target: Path, twin: Path) -> str | None:
    """Returns:
        The `unmoved` line migrate would print because source cannot be
        opened as it opens it, or a directory on the way to twin is a link
        or no directory; None when nothing stops the copy.
    """
    try:
        os.close(helper.open_below(legacy, source, os.O_RDONLY, 0))
        *dirs, _ = helper.parts_below(target, twin)
        with contextlib.suppress(FileNotFoundError):
            os.close(helper.directory(target, tuple(dirs), False))
    except OSError as error:
        return f"unmoved {source}: {error.strerror or error}"
    return None


def clash(helper: ModuleType, legacy: Path, source: Path, target: Path, twin: Path) -> str | None:
    """Args:
        twin: destination() of source below target.

    Returns:
        The unmovable() line of source, or the conflict line when it is no
        .jsonl journal and its twin differs; else None.
    """
    stuck = unmovable(helper, legacy, source, target, twin)
    if stuck is not None or not (twin.exists() or twin.is_symlink()):
        return stuck
    try:
        ours, theirs = content(helper, legacy, source), content(helper, target, twin)
    except OSError as error:
        return f"unmoved {source}: {error.strerror or error}"
    return f"conflict {twin} differs from {source}" if ours != theirs and source.suffix != JOURNAL_SUFFIX else None


def conflicts(helper: ModuleType, legacy: Path, target: Path) -> list[str]:
    """Returns:
        The clash() line of every regular file below legacy that has one.
    """
    lines = []
    for folder, _, files in os.walk(legacy):
        for name in files:
            source = Path(folder) / name
            twin = destination(legacy, source, target)
            line = clash(helper, legacy, source, target, twin) if stat.S_ISREG(source.lstat().st_mode) else None
            if line is not None:
                lines.append(line)
    return lines
