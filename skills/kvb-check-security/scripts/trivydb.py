from __future__ import annotations

import contextlib
import ctypes
import fcntl
import functools
import importlib.util
import json
import os
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import IO

SHARED = Path(".cache") / "kvb-security" / "trivy"
COUNCIL = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "councilroot.py"
IN_COUNCIL = "trivy"
SOURCE = "source.json"
RECENT_SECONDS = 3600
LIFE_SECONDS = 24 * 3600
AHEAD_SECONDS = 6 * 3600
DOWNLOAD_SECONDS = 1200
FILL_SECONDS = DOWNLOAD_SECONDS + 600
LOCK_SECONDS = 60
LOOK_SECONDS = 600
VERSION_SECONDS = 60
RETRY_SECONDS = 0.1
PR_SET_PDEATHSIG = 1
VERSION = re.compile(r"^Version: ([0-9A-Za-z.+-]+)$", re.MULTILINE)
DATABASE = "db-"
PARTIAL = "partial-"
FAILED = "failed"
FALLBACK = "trivy's shared database is not usable; each scan's trivy fetches its own"


def imported(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_security_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


trivyfetch = imported(Path(__file__).resolve().with_name("trivyfetch.py"))
BLIND = f"trivy finds nothing in a planted fault: start kvb-trivy-database.service or let the scan reach {trivyfetch.HOSTS}; while no scan runs, remove ~/{SHARED} and the folder {IN_COUNCIL} of the council root when a database there is damaged"


def deathsig() -> functools.partial | None:
    """Returns:
        the preexec_fn that kills a child when this process dies, None for a libc without prctl.
    """
    prctl = getattr(ctypes.CDLL(None), "prctl", None)
    return functools.partial(prctl, PR_SET_PDEATHSIG, int(signal.SIGKILL)) if prctl else None


def opened(path: Path) -> IO[bytes]:
    """Returns:
        path open to append, made when missing; OSError when it is a link.
    """
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600), "ab")


def locked(handle: IO[bytes], kind: int, seconds: float) -> None:
    """Args:
        kind: LOCK_EX for this process alone, LOCK_SH beside other readers.
        seconds: how long to try for it; BlockingIOError after that.
    """
    until = time.monotonic() + seconds
    while True:
        try:
            fcntl.flock(handle, kind | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= until:
                raise
            time.sleep(RETRY_SECONDS)


@contextlib.contextmanager
def held(path: Path, seconds: float) -> Iterator[None]:
    """Args:
        path: a lock file, held for this process alone while the block runs.
        seconds: how long to try for it; BlockingIOError after that.
    """
    with opened(path) as handle:
        locked(handle, fcntl.LOCK_EX, seconds)
        yield


def folders(root: Path, prefixes: str | tuple[str, ...]) -> list[Path]:
    """Returns:
        The folders in root itself, no links, whose names start with one of
        prefixes.
    """
    return [path for path in root.iterdir() if path.name.startswith(prefixes) and path.is_dir() and not path.is_symlink()]


def moment(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def fresh(folder: Path, ahead: float) -> bool:
    """Args:
        folder: a cache folder of trivy.
        ahead: how many seconds from now it has to stay valid.

    Returns:
        Whether it holds a database trivy would not download again now: one
        before its NextUpdate or found to be the newest within RECENT_SECONDS,
        but never one downloaded after now or more than LIFE_SECONDS ago.
    """
    try:
        said = json.loads((folder / "db" / "metadata.json").read_text(encoding="utf-8"))
        since = moment(said["DownloadedAt"])
        until = max(min(moment(said["NextUpdate"]), since + LIFE_SECONDS), since + RECENT_SECONDS)
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return (folder / "db" / "trivy.db").is_file() and since <= time.time() < until - ahead


def stamped(folder: Path) -> None:
    """Args:
        folder: a cache folder of trivy whose database is the newest one now;
            its metadata say so, replaced in one step for scans that read it.
    """
    metadata = folder / "db" / "metadata.json"
    said = json.loads(metadata.read_text(encoding="utf-8"))
    new = folder / "metadata.new"
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as handle:
        json.dump({**said, "DownloadedAt": datetime.now(UTC).isoformat()}, handle)
    new.replace(metadata)


def kept(root: Path, prefix: str, layer: str) -> Path | None:
    """Returns:
        The folder of root that still holds the database of layer, byte for
        byte as it was unpacked, None without one.
    """
    for folder in folders(root, prefix):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            source = json.loads((folder / SOURCE).read_text(encoding="utf-8"))
            if source["layer"] == layer and trivyfetch.summed(folder / "db" / "trivy.db") == source["database"]:
                stamped(folder)
                return folder
    return None


def downloaded(root: Path, prefix: str, env: dict[str, str], marker: Path | None) -> Path | None:
    """Args:
        root: the folder of all shared databases.
        prefix: the start of the new folder's name.
        marker: made or renewed when a download began and broke off, but not
            when nothing came, as in a sandbox that may not reach the
            servers: that holds up no other scan. None makes none.

    Returns:
        A folder of root with the newest database: the one that lies there
        when its servers still offer that one, so each is downloaded once,
        else a new one with its lock file; None when none came. A new folder
        gets its name only when it is whole, so a download that broke off is
        never read. The caller holds the lock of root, so a PARTIAL folder
        there is what a stopped process left, and goes.
    """
    for left in folders(root, PARTIAL):
        shutil.rmtree(left, ignore_errors=True)
    client = trivyfetch.Client(env, deathsig())
    offer = client.offered()
    found = kept(root, prefix, offer.layer) if offer else None
    if offer is None or found:
        return found
    staging = Path(tempfile.mkdtemp(prefix=PARTIAL, dir=root))
    try:
        if trivyfetch.loaded(client, offer, staging, DOWNLOAD_SECONDS):
            stamped(staging)
            source = {"layer": offer.layer, "database": trivyfetch.summed(staging / "db" / "trivy.db")}
            (staging / SOURCE).write_text(json.dumps(source), encoding="utf-8")
            opened(staging / "lock").close()
            return staging.rename(root / f"{prefix}{staging.name.removeprefix(PARTIAL)}")
    except (OSError, subprocess.SubprocessError, ValueError, tarfile.TarError, EOFError) as fault:
        print(f"trivy's database was not loaded: {fault}. Check that this computer and its sandbox reach {trivyfetch.HOSTS}; a scan tries again after an hour", file=sys.stderr)
        if marker:
            with opened(marker) as handle:
                os.utime(handle.fileno())
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return None


def pruned(root: Path, kept: Path, prefix: str) -> None:
    """Args:
        kept: the database folder in use now. Every other database folder
            goes that is of its version of trivy, a broken off download or not
            fresh, unless a scan still holds its lock. Anything else stays.
        prefix: the start of the names of the folders of that version.
    """
    for folder in folders(root, (DATABASE, PARTIAL)):
        if folder != kept and (folder.name.startswith((prefix, PARTIAL)) or not fresh(folder, 0)):
            with contextlib.suppress(OSError), held(folder / "lock", 0):
                shutil.rmtree(folder)


def failed_lately(marker: Path) -> bool:
    """Returns:
        Whether marker says a download failed within the last RECENT_SECONDS;
        a time after now says nothing.
    """
    try:
        return 0 <= time.time() - marker.stat().st_mtime < RECENT_SECONDS
    except OSError:
        return False


def versioned(trivy: str, root: Path, env: dict[str, str]) -> str | None:
    """Returns:
        The version trivy names, None when it names none.
    """
    said = subprocess.run(
        [trivy, "--version"], cwd=root, env=env, stdin=subprocess.DEVNULL, preexec_fn=deathsig(),
        capture_output=True, text=True, check=False, timeout=VERSION_SECONDS,
    )
    version = VERSION.search(said.stdout)
    return version[1] if said.returncode == 0 and version else None


def current(trivy: str, root: Path, env: dict[str, str], ahead: float) -> Path | None:
    """Args:
        ahead: how many seconds from now the database has to stay valid.

    Returns:
        The newest fresh database folder of this version of trivy, downloaded
        when root holds none, else None. After a scan, which looks 0 seconds
        ahead, began a download that failed, no scan starts another one within
        RECENT_SECONDS, so the parts of a review do not each wait for it.
    """
    version = versioned(trivy, root, env)
    if version is None:
        return None
    prefix, marker = f"{DATABASE}{version}@", root / f"{FAILED}-{version}"
    valid = [folder for folder in folders(root, prefix) if fresh(folder, ahead)]
    found = max(valid, key=lambda folder: (folder / "db" / "metadata.json").stat().st_mtime, default=None)
    if found is None and (ahead or not failed_lately(marker)):
        found = downloaded(root, prefix, env, None if ahead else marker)
    if found:
        pruned(root, found, prefix)
    return found


def claimed(root: Path) -> bool:
    """Returns:
        Whether root, made when missing, is this user's own folder and neither
        it nor the folder of kvb-security above it is a link.
    """
    if root.is_symlink() or root.parent.is_symlink():
        return False
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root.stat().st_uid == os.getuid()


def filled(trivy: str, root: Path, env: dict[str, str], ahead: float) -> tuple[Path, IO[bytes]] | None:
    """Returns:
        What reserved() returns, from a root this process may write. Only one
        process at a time looks for the folder, so scans that start together
        download it once; one waits FILL_SECONDS at most.
    """
    with held(root / "lock", FILL_SECONDS):
        folder = current(trivy, root, env, ahead)
        if folder is None:
            return None
        lock = opened(folder / "lock")
        try:
            locked(lock, fcntl.LOCK_SH, LOCK_SECONDS)
        except BlockingIOError:
            lock.close()
            raise
        return folder, lock


def lent(trivy: str, root: Path, env: dict[str, str]) -> tuple[Path, IO[bytes]] | None:
    """Returns:
        What reserved() returns, from a database that lies there: nothing is
        written, downloaded or removed, so a root this process may only read,
        as in a sandbox, does. The folder counts once its lock is held and it
        is still fresh, so one that goes at that moment is not read.
    """
    version = versioned(trivy, root, env)
    for folder in folders(root, f"{DATABASE}{version}@") if version else []:
        with contextlib.suppress(OSError):
            lock = os.fdopen(os.open(folder / "lock", os.O_RDONLY | os.O_NOFOLLOW), "rb")
            with contextlib.suppress(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                if fresh(folder, 0):
                    return folder, lock
            lock.close()
    return None


def council() -> Path | None:
    """Returns:
        The folder for shared databases in the council root, made when
        missing, which every sandbox may write; None without a council, or
        when councilroot.py refuses a folder, which is said on stderr.
    """
    try:
        councilroot = imported(COUNCIL)
        return councilroot.directory(councilroot.root(), IN_COUNCIL)
    except ValueError as refusal:
        print(f"trivy's shared folder of the council is left alone, remove or repair it: {refusal}", file=sys.stderr)
    except (OSError, ImportError, SyntaxError, AttributeError):
        pass
    return None


def swept() -> None:
    """Removes what ended or broke off in the council's folder."""
    with contextlib.suppress(OSError, ImportError, SyntaxError, AttributeError):
        root = imported(COUNCIL).root() / IN_COUNCIL
        if root.is_dir() and claimed(root):
            with held(root / "lock", 0):
                pruned(root, root, PARTIAL)


def usable(root: Path) -> bool:
    """Returns:
        Whether root is there or can be made; one claimed() refuses is named
        on stderr.
    """
    with contextlib.suppress(OSError):
        if claimed(root):
            return True
        print(f"trivy's shared folder {root} is a link or another user's, so it is left alone; remove it", file=sys.stderr)
    return False


def writable(root: Path) -> bool:
    """Returns:
        Whether this process can write root, tried out on its lock file:
        some sandboxes refuse a write that os.access() allows.
    """
    try:
        opened(root / "lock").close()
    except OSError:
        return False
    return True


def borrowed(trivy: str, root: Path, env: dict[str, str], fill: bool) -> tuple[Path, IO[bytes]] | None:
    """Args:
        fill: whether a database may be downloaded to root when none is valid.

    Returns:
        What reserved() returns, from root; None, with the reason on stderr,
        when root cannot be used.
    """
    try:
        return lent(trivy, root, env) or (filled(trivy, root, env, 0) if fill else None)
    except (OSError, subprocess.TimeoutExpired) as fault:
        print(f"trivy's shared folder {root} did not serve: {fault}. Check that curl is installed and that no other scan is loading, then run the scan again", file=sys.stderr)
        return None


def reserved(trivy: str, env: dict[str, str]) -> tuple[Path, IO[bytes]] | None:
    """Returns:
        The database folder to read and the open lock that keeps it, None
        without one, which is said on stderr. The folder of this user comes
        first, as a sandboxed agent cannot change it. Only a scan that may not
        write it, as in a sandbox, turns to the one of council(), to read and
        to clean it: what sandboxed agents put there never reaches a scan that
        may do more than they.
    """
    first = Path.home() / SHARED
    there = usable(first)
    writes = there and writable(first)
    found = borrowed(trivy, first, env, writes) if there else None
    if found and not writes:
        swept()
    elif found is None and not writes:
        second = council()
        found = borrowed(trivy, second, env, True) if second else None
    if found is None:
        print(FALLBACK, file=sys.stderr)
    return found


def blind(scratch: Path, env: dict[str, str]) -> bool:
    """Args:
        scratch: a folder for the planted fault, not there yet.
        env: what the scan runs with.

    Returns:
        Whether the trivy on the PATH of env misses a known fault. medusa
        reports success when its trivy fails, so such a scan would end
        without findings whatever it reads. False without a trivy.
    """
    trivy = shutil.which("trivy", path=env["PATH"])
    if trivy is None:
        return False
    scratch.mkdir()
    (scratch / "requirements.txt").write_text("django==1.2\n", encoding="utf-8")
    try:
        done = subprocess.run(
            [trivy, "fs", "--format", "json", "--quiet", "--scanners", "vuln", str(scratch)], cwd=scratch, env=env,
            stdin=subprocess.DEVNULL, preexec_fn=deathsig(), capture_output=True, text=True, check=False, timeout=LOOK_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return '"VulnerabilityID"' not in done.stdout


@contextlib.contextmanager
def shared(private: Path, env: dict[str, str]) -> Iterator[dict[str, str]]:
    """Args:
        private: a folder of this scan alone, not there yet, which trivy gets
            as its cache folder.
        env: what the scan runs with.

    Returns:
        env that makes the trivy on its PATH read the shared database and
        keep everything else in private; env as it is without a trivy or a
        database, so trivy then fetches its own as without this. The database
        stays unchanged while the block runs.
    """
    trivy = shutil.which("trivy", path=env["PATH"])
    found = reserved(trivy, env) if trivy else None
    if found is None:
        yield env
        return
    folder, lock = found
    with lock:
        private.mkdir()
        (private / "db").symlink_to(folder / "db", target_is_directory=True)
        yield {**env, "TRIVY_CACHE_DIR": str(private), "TRIVY_SKIP_DB_UPDATE": "true"}


def main() -> str | None:
    """Returns:
        None once the shared folder holds a database of the trivy on PATH that
        stays valid for AHEAD_SECONDS or was just downloaded, else why it does
        not, as when PATH holds no trivy. trivy gets no more of the
        environment than in a scan.
    """
    trivy, root = shutil.which("trivy"), Path.home() / SHARED
    if trivy is None:
        return "no trivy on PATH: install it, or stop kvb-trivy-database.timer; no database is kept fresh"
    try:
        if not claimed(root):
            return f"~/{SHARED} is a link or another user's"
        surroundings = runpy.run_path(str(Path(__file__).with_name("launch.py")))["surroundings"]
        found = filled(trivy, root, surroundings(root), AHEAD_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as fault:
        return f"~/{SHARED} is not usable: {fault}"
    if found is None:
        return f"no database for ~/{SHARED}: {trivy} names no version, or its download failed: let it reach {trivyfetch.HOSTS}"
    found[1].close()
    return None


if __name__ == "__main__":
    sys.exit(main())
