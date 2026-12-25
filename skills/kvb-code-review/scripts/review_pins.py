#!/usr/bin/env python3
"""Read which repositories let GitHub run Quality on every pull request.

Args:
    repositories: OWNER/NAME of each repository on GitHub to read.
    --write: replace review_github.json by what was read; a repository that
        is not named leaves the list.

Output:
    the list as review_github.json holds it, on stdout; on stderr one line per
    repository no workflow of its default branch qualifies for.

Exit codes:
    0 done, 1 a repository did not qualify, 2 usage error or no answer of gh.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import review_github
import yaml

NAME = re.compile(r"[\w.-]+/[\w.-]+")
GH_SECONDS = 60
QUALITY = re.compile(r"infinito-nexus/quality/\.github/workflows/quality\.yml@[0-9a-f]{40}")

TYPES = frozenset({"opened", "synchronize", "reopened", "ready_for_review"})
UNDRAFTED = "github.event.pull_request.draft != true"
READ = frozenset({
    "github.event_name == 'pull_request' || github.ref == 'refs/heads/main'",
    "${{ github.event_name == 'workflow_dispatch' && 'HEAD^' || '' }}",
})


class Unanswered(Exception):
    pass


class Missing(Unanswered):
    pass


def asked(route: str) -> object:
    try:
        done = subprocess.run(["gh", "api", route], capture_output=True, text=True, check=False, timeout=GH_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unanswered(f"gh does not answer: {error}") from error
    if done.returncode:
        raise (Missing if "HTTP 404" in done.stderr else Unanswered)(f"{route}: {done.stderr.strip()[-200:]}")
    return json.loads(done.stdout)


def requested(workflow: dict) -> frozenset[str] | None:
    """Returns:
        The conditions a job of the workflow may carry and still run for every
        pull request before its merge, None when the trigger leaves some out.
        YAML 1.1 reads the key `on` as true.
    """
    trigger = workflow["on"] if "on" in workflow else workflow.get(True)
    if not isinstance(trigger, dict):
        return READ if "pull_request" in (trigger if isinstance(trigger, list) else [trigger]) else None
    if "pull_request" not in trigger:
        return None
    held = trigger["pull_request"]
    if not held:
        return READ
    return READ | {UNDRAFTED} if held.keys() == {"types"} and set(held["types"]) >= TYPES else None


def unconditional(jobs: dict, name: str, read: frozenset[str]) -> bool:
    """Returns:
        Whether nothing skips the job: neither it nor a job it needs carries
        an `if` or an input that is not in read.
    """
    job = jobs[name]
    needs = job.get("needs") or []
    said = {str(value) for value in (*([job["if"]] if "if" in job else []), *(job.get("with") or {}).values())}
    return said <= read and all(unconditional(jobs, needed, read) for needed in ([needs] if isinstance(needs, str) else needs))


def checks_all(workflow: object) -> bool:
    """Returns:
        Whether the workflow runs Quality, pinned by commit, on every pull
        request before its merge.
    """
    jobs = workflow.get("jobs") if isinstance(workflow, dict) else None
    read = requested(workflow) if isinstance(jobs, dict) else None
    return read is not None and any(QUALITY.fullmatch(str(job.get("uses"))) and unconditional(jobs, name, read) for name, job in jobs.items())


def workflows(repository: str) -> dict[str, str]:
    """Returns:
        Path to blob of every workflow of the default branch that
        checks_all(); none where GitHub shows no folder of workflows.
    """
    found = {}
    try:
        listed = asked(f"repos/{repository}/contents/.github/workflows")
    except Missing:
        return found
    for entry in listed:
        if entry["type"] == "file" and entry["name"].endswith((".yml", ".yaml")):
            text = base64.b64decode(asked(f"repos/{repository}/git/blobs/{entry['sha']}")["content"])
            if checks_all(yaml.safe_load(text)):
                found[entry["path"]] = entry["sha"]
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("repositories", nargs="+")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    names = sorted(set(args.repositories))
    if not all(map(NAME.fullmatch, names)):
        parser.error("name each repository as OWNER/NAME")
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            read = dict(zip(names, pool.map(workflows, names), strict=True))
    except (Unanswered, yaml.YAMLError, binascii.Error) as error:
        print(f"review_pins: {error}", file=sys.stderr)
        return 2
    without = [name for name, found in read.items() if not found]
    lines = ",\n".join(f"  {json.dumps(f'github.com/{name}')}: {json.dumps(found)}" for name, found in read.items() if found)
    text = f"{{\n{lines}\n}}\n"
    if args.write:
        review_github.PINS.write_text(text, encoding="utf-8")
    print(text, end="")
    for name in without:
        print(f"review_pins: {name}: no workflow runs Quality on every pull request", file=sys.stderr)
    return 1 if without else 0


if __name__ == "__main__":
    sys.exit(main())
