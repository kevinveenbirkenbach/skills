"""Run git without hooks, prompts or the caller's repository variables."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from pins import Refused

QUIET = ("-c", f"core.hooksPath={os.devnull}", "-c", "gc.auto=0", "-c", "maintenance.auto=false")
SECONDS = 900


def run(folder: Path, *args: str) -> subprocess.CompletedProcess:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    try:
        return subprocess.run(["git", *QUIET, *args], cwd=folder, env=env, capture_output=True, text=True, errors="replace", check=False, timeout=SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"git {args[0]}: {type(error).__name__}") from error


def git(folder: Path, *args: str) -> str:
    done = run(folder, *args)
    if done.returncode:
        raise Refused(f"git {args[0]}: {' '.join(done.stderr.split())}")
    return done.stdout.strip()
