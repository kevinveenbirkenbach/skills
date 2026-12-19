"""Returns:
    sample(): the rootless daemon's containers and the last log lines of
        each Docker job's containers, read with `docker ps` and
        `docker logs` only (requirement 282, decision 4).
    post(): that sample sent to the hub, which shows it read-only; the hub
        never reaches the daemon itself.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import docker_workspace

ROUTE = "/api/runner/containers"
SECONDS = 15.0
CONTAINER_LIMIT = 24
LOG_LINES = 40
LINE_LIMIT = 240
READ_LIMIT = 30.0
WORKDIR_LABEL = "com.docker.compose.project.working_dir"
CONTROL = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0a-\x1f\x7f]")
HEX_ID = re.compile(r"[0-9a-f]{12}")
FIELDS = {"id": ("ID", 12), "name": ("Names", 128), "image": ("Image", 256), "state": ("State", 32), "status": ("Status", 128)}


def read(argv: list[str], env: dict[str, str]) -> str:
    """Returns:
        The program's stdout and stderr, "" when it fails or does not end
        within READ_LIMIT seconds.
    """
    try:
        done = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=READ_LIMIT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout if done.returncode == 0 else ""


def printable(value: object) -> str:
    """Returns:
        value as text without control characters (terminal colours, carriage
        returns), which the hub refuses.
    """
    return CONTROL.sub("", str(value))


def labels(text: object) -> dict[str, str]:
    pairs = (part.partition("=") for part in str(text or "").split(","))
    return {key: value for key, _, value in pairs if key}


def job_of(workdir: str | None, workspaces: Path) -> str:
    """Returns:
        The hub job whose checkout (docker_workspace.checkout()) a compose
        project's working directory lies in, "" for any other container.
    """
    if not workdir:
        return ""
    jobs = workspaces / docker_workspace.JOBS
    path = Path(workdir)
    if not path.is_relative_to(jobs):
        return ""
    found = path.relative_to(jobs).parts[:1]
    return found[0] if found and docker_workspace.JOB.fullmatch(found[0]) else ""


def listing(docker: str, env: dict[str, str]) -> list[str]:
    """Returns:
        One `docker ps --all` JSON line per container of the daemon, every
        one of them, [] when the daemon does not answer.
    """
    return [line for line in read([docker, "ps", "--all", "--no-trunc", "--format", "{{json .}}"], env).splitlines() if line.strip()]


def sample(docker: str, workspaces: Path, env: dict[str, str]) -> list[dict]:
    """Args:
        docker: the docker client program.
        workspaces: the runner's workspace root.
        env: the client's environment, DOCKER_HOST the rootless socket.

    Returns:
        kept() of listing().
    """
    return kept(listing(docker, env), docker, workspaces, env)


def kept(lines: list[str], docker: str, workspaces: Path, env: dict[str, str]) -> list[dict]:
    """Args:
        lines: listing()'s lines.
        docker: the docker client program.
        workspaces: the runner's workspace root.
        env: the client's environment, DOCKER_HOST the rootless socket.

    Returns:
        At most CONTAINER_LIMIT containers {id, name, image, state, status,
        job, logs}: job the hub job whose checkout started it, and logs its
        last LOG_LINES lines, each cut to LINE_LIMIT characters, [] for a
        container no job started.
    """
    found = []
    for line in lines[:CONTAINER_LIMIT]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        entry = {key: printable(row.get(name, ""))[:limit] for key, (name, limit) in FIELDS.items()}
        if not HEX_ID.fullmatch(entry["id"]):
            continue
        entry["job"] = job_of(labels(row.get("Labels")).get(WORKDIR_LABEL), workspaces)
        logs = read([docker, "logs", "--tail", str(LOG_LINES), entry["id"]], env) if entry["job"] else ""
        entry["logs"] = [printable(text)[:LINE_LIMIT] for text in logs.splitlines()[-LOG_LINES:]]
        found.append(entry)
    return found


def post(base: str, call: Callable[[str, str, dict | None], dict], docker: str, workspaces: Path, env: dict[str, str]) -> None:
    lines = listing(docker, env)
    call(base, ROUTE, {"containers": kept(lines, docker, workspaces, env), "reported": len(lines)})
