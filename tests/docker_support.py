from __future__ import annotations

import importlib
import json
import os
import secrets
import shlex
import subprocess
import time
from pathlib import Path

from hub_support import GIT_ENV, ORIGIN, key, runner, signing, verifier
from stubs import stub

docker_jobs = runner.docker_jobs
docker_policy = docker_jobs.docker_policy
docker_workspace = docker_jobs.docker_workspace
docker_runner = importlib.import_module("docker_runner")
docker_status = docker_runner.docker_status
shown_files = runner.shown_files

IMAGE = "postgres:16@sha256:" + "a" * 64
UNPINNED = "postgres:16"
UNLISTED = "redis@sha256:" + "b" * 64
MARKER = "signed content\n"
EDITED = "edited after signing\n"
JOB_ID = "0123456789abcdef"
OTHER_ID = "fedcba9876543210"
REVIEW_ID = "1111222233334444"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def compose(binds: list[str], image: str) -> dict:
    """Returns:
        The compose config the fake docker prints for `compose config`:
        one service app with image and a bind volume per source, @CWD@
        standing for the checkout it runs in.
    """
    return {"name": "job", "services": {"app": {"image": image, "volumes": [{"type": "bind", "source": source, "target": f"/mnt/{at}"} for at, source in enumerate(binds)]}}}


def agent_repo(base: Path, config: dict) -> tuple[Path, str, str]:
    """Args:
        base: the test's directory.
        config: the compose.json the repository commits.

    Returns:
        (its git dir, the commit on main, that commit's tree); the worktree
        then holds an uncommitted edit of marker.txt, which no signed run
        may see.
    """
    repo = base / "agent"
    repo.mkdir(parents=True)
    git(repo, "init", "--quiet", "--initial-branch", "main")
    (repo / "marker.txt").write_text(MARKER, encoding="utf-8")
    (repo / "compose.json").write_text(json.dumps(config), encoding="utf-8")
    git(repo, "add", "marker.txt", "compose.json")
    git(repo, "commit", "--quiet", "-m", "signed tree")
    commit, tree = git(repo, "rev-parse", "HEAD"), git(repo, "rev-parse", "HEAD^{tree}")
    (repo / "marker.txt").write_text(EDITED, encoding="utf-8")
    return repo / ".git", commit, tree


def write_policy(path: Path, binds: list[str], images: list[str]) -> Path:
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "bind_sources": binds, "images": images}), encoding="utf-8")
    path.chmod(0o644)
    return path


def pinned_trust(base: Path) -> verifier.Trust:
    return trust_for(base, ORIGIN)


def trust_for(base: Path, origin: str) -> verifier.Trust:
    """Args:
        origin: the hub origin the test key is pinned for and the runner
            checks every signature against.
    """
    trust = verifier.Trust(approvers=base / "keys" / "approvers.json", replay=base / "keys" / "replay.json", origin=origin)
    key(-7, "docker").pin(trust.approvers, origin)
    return trust


def approved(items: list[dict]) -> dict:
    return approved_for(items, ORIGIN)


def approved_for(items: list[dict], origin: str) -> dict:
    """Returns:
        A proof the test key pinned for origin signed: one approval of
        exactly items.
    """
    payload = signing.approval_payload([signing.item_hash(item) for item in items], secrets.token_hex(16), int(time.time()) + 600)
    return key(-7, "docker").proof(payload, origin)


def ruled() -> dict:
    """Returns:
        A proof whose payload is a signed rule, which never signs a tree.
    """
    payload = signing.rule_payload("abcdefabcdefabcd", ["operator"], "Bash", "kvb-docker-job *", "*", int(time.time()) + 600)
    return key(-7, "docker").proof(payload, ORIGIN)


def command(repo: Path | str, tree: str | None, commit: str | None, argv: list[str], review: tuple[str, str, str] | None = None) -> str:
    """Args:
        review: (id, worktree, branch) of a review card, None for a row the
            operator signs itself.
    """
    words = [signing.DOCKER_JOB, "--repo", str(repo)]
    words += ["--tree", tree] if tree else []
    words += ["--commit", commit] if commit else []
    words += ["--review", review[0], "--worktree", review[1], "--branch", review[2]] if review else []
    return shlex.join([*words, "--", *argv])


def row(job_id: str, text: str, directory: Path, proof: dict | None) -> dict:
    return {"id": job_id, "task": f"operator/docker-{job_id[:4]}", "command": text, "directory": str(directory), "sha256": "", "shown": None, "proof": proof}


def carded_row(job_id: str, text: str, directory: Path) -> dict:
    """Returns:
        signed_row() of a job whose Match card listed the files the command
        names as they are now, both items under one signature.
    """
    found = row(job_id, text, directory, None)
    files = shown_files.bound(shown_files.listed(text, str(directory), []))
    items = [signing.operator_item(found["task"], text, str(directory)), signing.match_item(f"operator:{found['task']}", shown_files.payload_hash(text, str(directory), files))]
    return {**found, "shown": {"command": text, "files": files}, "proof": approved(items)}


def fake_docker(base: Path) -> Path:
    """Returns:
        The fake rootless docker client under base/bin: never a real socket.
    """
    return stub("hub/rootless-docker.py", base / "bin" / "docker")


def signed_row(job_id: str, text: str, directory: Path) -> dict:
    return signed_for(job_id, text, directory, ORIGIN)


def signed_for(job_id: str, text: str, directory: Path, origin: str) -> dict:
    """Returns:
        The job of a row the operator signed with a card that listed no
        files, both items under one signature.
    """
    found = row(job_id, text, directory, None)
    items = [signing.operator_item(found["task"], text, str(directory)), signing.match_item(f"operator:{found['task']}", "")]
    return {**found, "proof": approved_for(items, origin)}
