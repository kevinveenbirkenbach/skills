#!/usr/bin/env python3
"""Run the installed quality binary by its absolute path over the index or a base range.

Args:
    --repo: the directory quality runs in, inside the git work tree to check.
    --staged: judge the exact git index (quality check --staged).
    --base: judge the range from the merge base with this ref to HEAD
        (quality check --base).
    --json: pass --json, so quality prints its JSON report.
    HOME: environment, an absolute path; the binary is
        $HOME/.nix-profile/bin/quality, where `nix profile install
        github:infinito-nexus/quality/<release-tag>` puts it (Quality
        requirement 001 decision 19). PATH is never searched.
    KVB_QUEUE_JOB, INFINITO_WORKER_CPU: environment, set by the queue for a
        command it holds: there quality gets --threads with that worker
        count, as it sizes semgrep by the host's cores and held 24 GB on a
        job's four cores where 6 do (requirement 428).

Output:
    quality's own report on stdout and stderr, unchanged; on a failure one
    line naming the binary and why it is no pass; one line more when the
    workflows of --repo pin another quality version, whose findings differ.

Exit codes:
    0 no finding, 1 findings, 2 usage error, HOME unset or relative, quality
    missing, not an executable file, not startable, or exiting with any code
    but 0 and 1.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

INSTALLED = Path(".nix-profile") / "bin" / "quality"
INSTALL = "nix profile install github:infinito-nexus/quality/<release-tag>"
PASSED = frozenset({0, 1})
JOB, WORKERS = "KVB_QUEUE_JOB", "INFINITO_WORKER_CPU"
PINNED = re.compile(r"infinito-nexus/quality/[^@\s]+@[0-9a-f]{40}\s+# v(\d+(?:\.\d+)+)")


class Failure(Exception):
    pass


def binary() -> Path:
    if "HOME" not in os.environ:
        raise Failure("HOME is unset; quality is resolved as $HOME/.nix-profile/bin/quality")
    home = Path(os.environ["HOME"])
    if not home.is_absolute():
        raise Failure(f"HOME must be an absolute path, got {str(home)!r}")
    path = home / INSTALLED
    if not path.is_file():
        raise Failure(f"{path} is missing; install it with `{INSTALL}`")
    if not os.access(path, os.X_OK):
        raise Failure(f"{path} is not executable; reinstall it with `{INSTALL}`")
    return path


def threads() -> list[str]:
    """Returns:
        quality's --threads with WORKERS inside a queue hold (JOB), [] outside
        one, where quality sizes itself by the host's memory and cores.
    """
    return ["--threads", os.environ[WORKERS]] if os.environ.get(JOB) and os.environ.get(WORKERS) else []


def differing(repo: Path, path: Path) -> list[str]:
    """Returns:
        the quality versions the workflows of repo pin beside the one path is.
    """
    files = sorted((repo / ".github" / "workflows").glob("*.y*ml"))
    pinned = {version for file in files for version in PINNED.findall(file.read_text(encoding="utf-8"))}
    if not pinned:
        return []
    said = subprocess.run([str(path), "--version"], capture_output=True, text=True, check=False).stdout.strip()
    return sorted(version for version in pinned if said != f"quality {version}")


def check(repo: Path, mode: list[str], as_json: bool) -> int:
    if not repo.is_dir():
        raise Failure(f"{repo} is not a directory")
    path = binary()
    command = [str(path), "check", *mode, *(["--json"] if as_json else []), *threads()]
    try:
        others = differing(repo, path)
        result = subprocess.run(command, cwd=repo, check=False)
    except OSError as error:
        reason = error.strerror
    else:
        reason = None
    if reason is not None:
        raise Failure(f"{path} did not start: {reason}")
    if result.returncode not in PASSED:
        raise Failure(f"{path} exited {result.returncode}")
    if others:
        print(f"quality_check: GitHub checks this repository with quality {', '.join(others)}, not with this one: findings may differ there; lift the pin", file=sys.stderr)
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--repo", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--base", metavar="REF")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        return check(Path(args.repo), ["--staged"] if args.staged else ["--base", args.base], args.json)
    except Failure as error:
        print(f"quality_check: {error}; a missing or failing quality is no pass", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
