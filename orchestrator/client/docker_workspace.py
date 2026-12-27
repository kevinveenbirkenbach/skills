"""Returns:
    checkout(): the rootless runner's own checkout of exactly the signed tree
        of a Docker job (requirement 282, decision 5), never the agent's
        worktree.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import signing

SAFE_PATH = "/usr/bin:/bin"
GIT_LIMIT = 900.0
ERROR_LIMIT = 300
JOB = re.compile(r"[0-9a-f]{16}")
MIRRORS = "mirrors"
JOBS = "jobs"


def git_env(repo: str, home: Path) -> dict[str, str]:
    """Args:
        repo: the signed repository, the only one git may read besides the
            runner's own.
        home: the runner's workspace root, git's HOME.

    Returns:
        git's whole environment: no system or global config, no prompt, no
        hooks, no submodules, only the local file transport, and the signed
        repository (and the worktree above a .git) as safe.directory, so a
        repository of the operator's uid can be read.
    """
    safe = [repo, str(Path(repo).parent)] if Path(repo).name == ".git" else [repo]
    pairs = [("core.hooksPath", "/dev/null"), ("submodule.recurse", "false"), ("protocol.allow", "never"), ("protocol.file.allow", "always"), *(("safe.directory", path) for path in safe)]
    env = {"PATH": SAFE_PATH, "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": str(len(pairs))}
    for at, (key, value) in enumerate(pairs):
        env[f"GIT_CONFIG_KEY_{at}"] = key
        env[f"GIT_CONFIG_VALUE_{at}"] = value
    return env


def git(args: list[str], cwd: Path, env: dict[str, str]) -> str:
    """Returns:
        git's stripped stdout.

    Raises:
        signing.Refused with git's last error line when it fails.
    """
    try:
        done = subprocess.run(["git", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=GIT_LIMIT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise signing.Refused(f"git {args[0]} did not run: {error}") from error
    if done.returncode != 0:
        raise signing.Refused(f"git {args[0]} failed: {done.stderr.strip()[-ERROR_LIMIT:]}")
    return done.stdout.strip()


def mirror_of(repo: str, root: Path) -> Path:
    return root / MIRRORS / f"{hashlib.sha256(repo.encode('utf-8')).hexdigest()[:16]}.git"


def checkout(repo: str, commit: str, tree: str, root: Path, job_id: str) -> Path:
    """Args:
        repo: the signed repository, an absolute path the runner's uid may
            read.
        commit: a commit on one of its branches whose tree is tree.
        tree: the tree the operator signed.
        root: the runner's workspace root, mode 0700.
        job_id: the hub job, which names the checkout.

    Returns:
        root/jobs/<job id>: a fresh clone of the runner's bare mirror of repo,
        fetched from its branches, HEAD detached at commit, whose
        `git rev-parse HEAD^{tree}` is tree; an edit to the agent's worktree
        after signing never reaches it, since only committed objects are
        fetched.

    Raises:
        signing.Refused for a commit on no branch, a commit whose tree is
        not the signed one (tree mismatch), or a failed git step.
    """
    if not JOB.fullmatch(job_id):
        raise signing.Refused(f"the job id {job_id!r} names no checkout")
    env = git_env(repo, root)
    mirror = mirror_of(repo, root)
    (root / MIRRORS).mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / JOBS).mkdir(mode=0o700, exist_ok=True)
    if not (mirror / "HEAD").is_file():
        git(["init", "--quiet", "--bare", str(mirror)], root, env)
    git(["fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "--", repo, "+refs/heads/*:refs/heads/*"], mirror, env)
    try:
        found = git(["rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{tree}}"], mirror, env)
    except signing.Refused as error:
        raise signing.Refused(f"commit {commit} is on no branch of {repo}, so the runner cannot check it out; commit the signed tree on a branch first") from error
    if found != tree:
        raise signing.Refused(f"tree mismatch: commit {commit} holds tree {found}, not the signed tree {tree}")
    workspace = root / JOBS / job_id
    if workspace.exists():
        shutil.rmtree(workspace)
    git(["clone", "--quiet", "--no-checkout", "--no-hardlinks", "--", str(mirror), str(workspace)], root, env)
    git(["checkout", "--quiet", "--detach", commit], workspace, env)
    head = git(["rev-parse", "HEAD^{tree}"], workspace, env)
    if head != tree:
        raise signing.Refused(f"tree mismatch: the checkout holds tree {head}, not the signed tree {tree}")
    return workspace
