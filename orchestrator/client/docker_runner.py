#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --interval: seconds between two polls of the hub.
    --approvers: the pinned passkeys, a root-owned copy the runner user may
        read, e.g. /etc/kvb-runner/approvers.json.
    --replay: the runner user's own replay store, e.g.
        /var/lib/kvb-runner/state/replay.json.
    --state: the runner user's state dir, one marker per running job in
        runner-jobs/.
    --workspaces: the runner user's workspace root, mode 0700, e.g.
        /var/lib/kvb-runner/workspaces: one bare mirror per repository and
        one checkout per job.
    --policy: Quality's Docker policy file, docker_policy.POLICY by default.
    --docker: the docker client program, docker by default.
    --once: handle the queued Docker jobs once and exit.

Environment:
    DOCKER_HOST: unix:///run/user/<own uid>/docker.sock, the rootless
        daemon of this user; any other value refuses the start.
    SHELL: the shell a job's argv runs in.

Returns:
    The rootless Docker runner of requirement 282: the hub runner's cycle as
    the unprivileged runner user, claiming only Docker jobs
    (docker_jobs.ours()), each admitted by docker_jobs.refusal() and run by
    docker_jobs.run() in its own checkout of the signed tree once the hub
    granted the job's slot in the operator's queue, which the operator's
    runner holds; this user never writes the council (requirement 284,
    docker_jobs.admission()). Every docker_status.SECONDS it posts the daemon's
    containers and the job containers' last log lines to the hub
    (docker_status.post()), which shows them read-only. At start it fails
    only the Docker jobs an earlier run left running (docker_jobs.SCOPE).
    Exit 2 before any poll when started as root, in the docker group or
    without its own rootless DOCKER_HOST; else 0 after --once.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import grp
import os
import sys
import time
from pathlib import Path

import docker_jobs
import docker_policy
import docker_status
import runner

DOCKER_GROUP = "docker"
ROOTLESS = "unix:///run/user/{uid}/docker.sock"


def startup_problem(env: dict[str, str], uid: int, groups: list[str]) -> str | None:
    """Args:
        env: the runner's environment.
        uid: its uid.
        groups: the names of its groups.

    Returns:
        Why the rootless runner must not start: it runs as root, it may
        reach the rootful socket through the docker group, or DOCKER_HOST is
        not its own rootless socket; None otherwise.
    """
    if uid == 0:
        return "docker_runner: refused: it runs as root; run it as the runner user (requirement 282)"
    if DOCKER_GROUP in groups:
        return "docker_runner: refused: its user is in the docker group, which reaches the rootful socket; run make runner-check"
    if env.get("DOCKER_HOST") != ROOTLESS.format(uid=uid):
        return f"docker_runner: refused: DOCKER_HOST is not {ROOTLESS.format(uid=uid)}, the rootless daemon of this user"
    return None


def group_names() -> list[str]:
    names = []
    for gid in os.getgroups():
        with contextlib.suppress(KeyError):
            names.append(grp.getgrgid(gid).gr_name)
    return names


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="docker_runner")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--interval", type=float, required=True)
    parser.add_argument("--approvers", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--workspaces", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=docker_policy.POLICY)
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def serve(args: argparse.Namespace, owner: int) -> int:
    """Args:
        args: arguments() of the command line.
        owner: the uid that must own the policy file, 0 outside tests.

    Returns:
        0 after a --once pass; it loops for good otherwise.
    """
    base = runner.hub_api.base_url(args.port)
    trust = runner.verifier.Trust(approvers=args.approvers, replay=args.replay, origin=runner.signing.origin_of(args.port))
    docker = docker_jobs.Docker(workspaces=args.workspaces, policy=args.policy, review=lambda review_id: runner.call(base, f"/api/reviews/{review_id}", None), owner=owner, docker=args.docker,
                                admit=lambda job_id, payload: runner.call(base, f"/api/runner/{job_id}/admit", payload))
    host = runner.Host(shell=os.environ.get("SHELL") or "/bin/sh", operator=None, council=None, markers=args.state / runner.MARKERS, session=dict, docker=docker)
    scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
    forged = runner.Forge(sample=None, gh=None, audit=args.replay.with_name(runner.AUDIT), sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
    env = {"PATH": runner.SAFE_PATH, **docker_jobs.job_env(dict(os.environ))}
    rows, sampled, steps = runner.Rows(runner.ROWS), None, runner.runnercall.Steps()
    runner.restart(base, host.markers, docker_jobs.SCOPE)
    while True:
        steps.run("the waiting Docker jobs are not run", functools.partial(runner.cycle, base, trust, scripts, host, forged, rows))
        if sampled is None or time.monotonic() - sampled >= docker_status.SECONDS:
            sampled = time.monotonic()
            steps.run("the hub gets no state of the containers", functools.partial(docker_status.post, base, runner.call, args.docker, args.workspaces, env))
        if args.once:
            rows.join()
            return 0
        time.sleep(args.interval)


def main() -> int:
    problem = startup_problem(dict(os.environ), os.getuid(), group_names())
    if problem:
        print(problem, file=sys.stderr)
        return 2
    return serve(arguments(None), 0)


if __name__ == "__main__":
    raise SystemExit(main())
