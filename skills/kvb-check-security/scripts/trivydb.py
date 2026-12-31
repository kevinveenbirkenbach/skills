from __future__ import annotations

import contextlib
import ctypes
import fcntl
import functools
import json
import os
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import IO

SHARED = Path(".cache") / "kvb-security" / "trivy"
RECENT_SECONDS = 3600
LIFE_SECONDS = 24 * 3600
AHEAD_SECONDS = 6 * 3600
DOWNLOAD_SECONDS = 600
VERSION_SECONDS = 60
RETRY_SECONDS = 0.1
PR_SET_PDEATHSIG = 1
VERSION = re.compile(r"^Version: ([0-9A-Za-z.+-]+)$", re.MULTILINE)
DATABASE = "db-"
PARTIAL = "partial-"
FAILED = "failed"
FALLBACK = "trivy's shared database is not usable; each scan's trivy fetches its own"
BLIND = f"trivy finds nothing in a planted fault: start kvb-trivy-database.service, let trivy reach its download server, or, while no scan runs, remove ~/{SHARED} when the database there is damaged"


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


@contextlib.contextmanager
def held(path: Path, seconds: float) -> Iterator[None]:
    """Args:
        path: a lock file, held for this process alone while the block runs.
        seconds: how long to try for it; BlockingIOError after that.
    """
    with opened(path) as handle:
        until = time.monotonic() + seconds
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise
                time.sleep(RETRY_SECONDS)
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
        ahead: how many seconds from now it has to stay valid; one
            downloaded within half that time counts while it is valid, as the
            next download would bring the same one.

    Returns:
        Whether it holds a database trivy would not download again now: one
        before its NextUpdate or downloaded within RECENT_SECONDS, but never
        one downloaded after now or more than LIFE_SECONDS ago.
    """
    try:
        said = json.loads((folder / "db" / "metadata.json").read_text(encoding="utf-8"))
        since = moment(said["DownloadedAt"])
        until = max(min(moment(said["NextUpdate"]), since + LIFE_SECONDS), since + RECENT_SECONDS)
    except (OSError, ValueError, KeyError, TypeError):
        return False
    now = time.time()
    return (folder / "db" / "trivy.db").is_file() and since <= now < until and (until - now > ahead or now - since < ahead / 2)


def downloaded(trivy: str, root: Path, prefix: str, env: dict[str, str]) -> Path | None:
    """Args:
        root: the folder of all shared databases.
        prefix: the start of the new folder's name.

    Returns:
        A new folder of root with a whole, fresh database and its lock file,
        None when trivy did not fetch one. It gets its name only then, so a
        download that broke off is never read.
    """
    staging = Path(tempfile.mkdtemp(prefix=PARTIAL, dir=root))
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        done = subprocess.run(
            [trivy, "image", "--download-db-only", "--quiet", "--cache-dir", str(staging)], cwd=staging, env=env,
            stdin=subprocess.DEVNULL, preexec_fn=deathsig(), capture_output=True, check=False, timeout=DOWNLOAD_SECONDS,
        )
        if done.returncode == 0 and fresh(staging, 0):
            opened(staging / "lock").close()
            return staging.rename(root / f"{prefix}{staging.name.removeprefix(PARTIAL)}")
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
        ahead, failed to download, no scan starts another download within
        RECENT_SECONDS, so the parts of a review do not each wait for it.
    """
    version = versioned(trivy, root, env)
    if version is None:
        return None
    prefix, marker = f"{DATABASE}{version}@", root / f"{FAILED}-{version}"
    valid = [folder for folder in folders(root, prefix) if fresh(folder, ahead)]
    found = max(valid, key=lambda folder: (folder / "db" / "metadata.json").stat().st_mtime, default=None)
    if found is None and (ahead or not failed_lately(marker)):
        found = downloaded(trivy, root, prefix, env)
        if found is None and not ahead:
            with opened(marker) as handle:
                os.utime(handle.fileno())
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
        download it once; one waits DOWNLOAD_SECONDS at most.
    """
    with held(root / "lock", DOWNLOAD_SECONDS):
        folder = current(trivy, root, env, ahead)
        if folder is None:
            return None
        lock = opened(folder / "lock")
        fcntl.flock(lock, fcntl.LOCK_SH)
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


def reserved(trivy: str, root: Path, env: dict[str, str]) -> tuple[Path, IO[bytes]] | None:
    """Returns:
        The database folder to read and the open lock that keeps it, None
        without one. A scan waits for a download only when no database lies
        there. A root claimed() refuses is left alone, and every None is said
        on stderr.
    """
    found = None
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        if claimed(root):
            found = lent(trivy, root, env) or filled(trivy, root, env, 0)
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
            stdin=subprocess.DEVNULL, preexec_fn=deathsig(), capture_output=True, text=True, check=False, timeout=DOWNLOAD_SECONDS,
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
    found = reserved(trivy, Path.home() / SHARED, env) if trivy else None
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
        return f"no database for ~/{SHARED}: {trivy} names no version or its download failed"
    found[1].close()
    return None


if __name__ == "__main__":
    sys.exit(main())
