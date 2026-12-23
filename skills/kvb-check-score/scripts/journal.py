"""Labels and score journal shared by score.py and backfill.py of kvb-check-score.

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves, shared by every agent on the
        host. The journal is its scores.jsonl, display data for the hub's
        burndown and option score rings only, never a gate input.
    CLAUDE_CODE_SESSION_ID: the session whose name, as council.py of
        kvb-org-organize registers it, author() writes into score.py's rows.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple
from urllib.parse import urlsplit

LABELS = Path(__file__).resolve().parents[1] / "labels.json"
ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
NOFOLLOW = ORGANIZE / "nofollow.py"
COUNCIL_ROOT = ORGANIZE / "councilroot.py"
COUNCIL = ORGANIZE / "council.py"
JOURNAL = "scores.jsonl"
SCP = re.compile(r"(?:[^@/:]+@)?([^/:]+):(?!//)(.+)")
FILE_MODE = 0o600


class Source(NamedTuple):
    """Args:
        place: origin() of the repository.
        branch: the branch the block belongs to.
        sha: the commit holding the block, None for a render.
    """

    place: tuple[str | None, str | None]
    branch: str | None
    sha: str | None


def load_labels(path: Path) -> dict:
    """Args:
        path: a labels.json with "metrics" and "extras", each key mapped to
            {"emoji", "label", "former"}.

    Returns:
        The parsed file; metrics in block order.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def journal_path() -> Path:
    """Returns:
        scores.jsonl in the council root; OSError naming councilroot.py of
        kvb-org-organize when it is missing or unusable.
    """
    return helper(COUNCIL_ROOT, "kvb_score_councilroot", lambda loaded: loaded.root()) / JOURNAL


def git(repo: Path | str, *args: str) -> str:
    """Args:
        repo: the directory git runs in.
        args: the git arguments.

    Returns:
        The stripped stdout, bytes outside UTF-8 replaced; LookupError naming
        the command and git's stderr on one line when git is missing, the
        directory is gone or git fails.
    """
    try:
        done = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8", errors="replace", check=False)
    except OSError as error:
        raise LookupError(f"git {args[0]} in {repo}: {error}") from None
    if done.returncode != 0:
        raise LookupError(f"git {args[0]} in {repo}: {' '.join(done.stderr.split())}")
    return done.stdout.strip()


def git_read(repo: Path, *args: str) -> str | None:
    """Args:
        repo: the directory git runs in.
        args: the git arguments.

    Returns:
        The stdout of git(), or None when it raises.
    """
    try:
        return git(repo, *args)
    except LookupError:
        return None


def identity(url: str | None) -> str | None:
    """Args:
        url: a git remote URL: https, ssh, scp-like or a local path.

    Returns:
        host/path without .git for a hosted remote, so ssh, scp-like and https
        clones of one repository match; a local path unchanged; None for None.
    """
    if url is None:
        return None
    scp = SCP.fullmatch(url)
    if "://" in url:
        parts = urlsplit(url)
        host, path = parts.hostname, parts.path
    elif scp:
        host, path = scp.groups()
    else:
        return url
    if not host:
        return url
    return f"{host.lower()}/{path.strip('/').removesuffix('.git')}"


def origin(repo: Path) -> tuple[str | None, str | None]:
    """Args:
        repo: a directory inside a git work tree.

    Returns:
        (remote, path): the identity() of its origin remote and its top level
        path; None for what git cannot tell.
    """
    return identity(git_read(repo, "remote", "get-url", "origin")), git_read(repo, "rev-parse", "--show-toplevel")


def entry(time: int, source: Source, values: dict, block: str) -> dict:
    """Args:
        time: epoch seconds: the render for score.py, the commit for backfill.py.
        source: where the block stands, a Source or its three fields in order.
        values: per metric key its number, None where the block shows none.
        block: the message block text the digest covers.

    Returns:
        One journal row.
    """
    (remote, path), branch, sha = source
    digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
    return {"time": time, "remote": remote, "path": path, "branch": branch, "sha": sha, "values": values, "digest": digest}


def author() -> str | None:
    """Returns:
        The name council.py of kvb-org-organize gives this session's tasks
        in the rasci register: the session's name, else its id; None outside
        a Claude Code session or when council.py is unusable.
    """
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        return None
    try:
        name = helper(COUNCIL, "kvb_score_council", lambda loaded: loaded.live_sessions().get(session))
    except OSError:
        return None
    return name if isinstance(name, str) and name else session


def authored(row: dict) -> dict:
    """Args:
        row: an entry() row score.py writes for this session.

    Returns:
        row with its "author", author().
    """
    return {**row, "author": author()}


def line(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False) + "\n"


def unusable(path: Path, error: Exception) -> OSError:
    return OSError(f"helper {path} unusable ({type(error).__name__}): install or update kvb-org-organize")


def helper[T](path: Path, name: str, use: Callable[[ModuleType], T]) -> T:
    """Args:
        path: a script of kvb-org-organize.
        name: the module name it loads under.
        use: what to do with it.

    Returns:
        The result of use; its OSError unchanged, any other failure loading
        or using the helper as one OSError naming it, never a
        FileNotFoundError.
    """
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
    except Exception as error:  # noqa: BLE001
        raise unusable(path, error) from None
    try:
        return use(loaded)
    except OSError:
        raise
    except Exception as error:  # noqa: BLE001
        raise unusable(path, error) from None


def nofollow[T](use: Callable[[ModuleType], T]) -> T:
    """Args:
        use: what to do with nofollow.py of kvb-org-organize.

    Returns:
        helper() of it.
    """
    return helper(NOFOLLOW, "kvb_score_nofollow", use)


def append(path: Path, rows: list[dict]) -> None:
    """Args:
        path: the journal in the council root, made with the helper's mode
            0o700; a linked root, a link, FIFO or other non-regular file there
            raises OSError without blocking.
        rows: the rows to append, one JSON line each, in one write.
    """
    text = "".join(line(row) for row in rows)

    def write(helper: ModuleType) -> None:
        path.parent.mkdir(mode=helper.DIRECTORY_MODE, parents=True, exist_ok=True)
        helper.append(path.parent, path, text, FILE_MODE)

    nofollow(write)


def read(path: Path) -> str:
    """Args:
        path: the journal, guarded as for append(); a missing one raises
            FileNotFoundError.

    Returns:
        Its text, undecodable bytes replaced.
    """
    return nofollow(lambda helper: helper.read_text(path.parent, path))


def known(path: Path) -> set[tuple[str | None, str]]:
    """Args:
        path: the journal, read through read(); a missing one holds none.

    Returns:
        (remote, sha) of every row with a sha.
    """
    try:
        text = read(path)
    except FileNotFoundError:
        return set()
    keys = set()
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("sha"), str):
            keys.add((row.get("remote"), row["sha"]))
    return keys
