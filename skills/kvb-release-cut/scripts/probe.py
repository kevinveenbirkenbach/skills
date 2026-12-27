"""Ask the pkgmgr a release row runs for its version and for the repository it resolves a root to."""

import re
import subprocess
from pathlib import Path

VERSION = re.compile(r"^(?:Installed \((?:Python env|Nix profile)\):\s+)?(\d+)\.(\d+)\.(\d+)\b", re.MULTILINE)
REASON_CHARS = 200


def version(program: Path, seconds: int) -> tuple[int, ...] | None:
    """
    Args:
        program: The absolute pkgmgr.
        seconds: How long it may run.

    Returns:
        The lowest version `pkgmgr version` reports outside a repository,
        None when it reports none: the runner may start either install.
    """
    try:
        result = subprocess.run([str(program), "version"], cwd="/", capture_output=True, text=True, check=False, timeout=seconds)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = [tuple(int(part) for part in match) for match in VERSION.findall(result.stdout)]
    return min(found) if found else None


def unconfigured(root: Path, program: Path, seconds: int) -> str | None:
    """
    Args:
        root: The work tree to release.
        program: The absolute pkgmgr the release row runs.
        seconds: How long it may run.

    Returns:
        None once `pkgmgr release --list` in root exits 0: it picks the
        repository from the current directory as `pkgmgr release` does and
        lists it without releasing, or exits 1 where the release would
        match no configured repository. Otherwise why the row would fail.
    """
    try:
        result = subprocess.run([str(program), "release", "--list"], cwd=root, capture_output=True, text=True, check=False, timeout=seconds)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"{program} release --list could not ask about {root}: {error}"
    if result.returncode == 0:
        return None
    lines = result.stderr.strip().splitlines()
    shown = lines[-1] if lines else f"exit {result.returncode}"
    return f"pkgmgr resolves {root} to no configured repository ({shown[:REASON_CHARS]}): release from a clone pkgmgr manages"
