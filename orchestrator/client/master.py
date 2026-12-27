#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator; the signature's origin is
        http://localhost:<port>.
    --jobs: the directory the hub writes signed master cleanup jobs into,
        e.g. ~/.local/state/kvb-orchestrator/master/jobs.
    --results: the directory each job's result goes to as <id>.json.
    --approvers: the pinned passkeys.
    --replay: this runner's replay store, outside the hub's reach.
    --master: the kvb-cleanup master.py the skills installed.
    --pkgmgr: the pkgmgr executable built from a signed tag.
    --skills-repo: the skills repository legacy.py reads, or empty.

Returns:
    Runs once over every job in --jobs, as the operator on the host
    (requirement 198): per item {id, fingerprint} it verifies the operator's
    passkey signature over signing.master_item; then one `master.py apply`
    with every item as --id and --expect, and --signed for each verified
    one. master.py plans afresh and refuses an item that changed, needs a
    signature it lacks, or has no command. Writes the results and removes
    the job. The exit code is 0.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import signing
import verifier

JOB = re.compile(r"[0-9a-f]{16}\.json")
ITEM = re.compile(r"[0-9a-f]{16}")
FINGERPRINT = re.compile(r"[0-9a-f]{64}")
TIMEOUT = 3600


def shaped(item: object) -> bool:
    return isinstance(item, dict) and set(item) == {"id", "fingerprint"} and isinstance(item["id"], str) and ITEM.fullmatch(item["id"]) is not None \
        and isinstance(item["fingerprint"], str) and FINGERPRINT.fullmatch(item["fingerprint"]) is not None


class Master:
    def __init__(self, trust: verifier.Trust, master: Path, pkgmgr: Path, skills_repo: str) -> None:
        self.trust = trust
        self.master = master
        self.pkgmgr = pkgmgr
        self.skills_repo = skills_repo

    def signed(self, item: dict, proof: object, now: float) -> bool:
        try:
            verifier.check(proof, signing.master_item(item["id"], item["fingerprint"]), "", self.trust, now)
        except (signing.Refused, OSError):
            return False
        return True

    def argv(self, items: list[dict], signed: list[str]) -> list[str]:
        found = [sys.executable, "-I", str(self.master), "apply", "--pkgmgr", str(self.pkgmgr)]
        found += ["--skills-repo", self.skills_repo] if self.skills_repo else []
        for item in items:
            found += ["--id", item["id"], "--expect", f"{item['id']}={item['fingerprint']}"]
        return found + [part for item_id in signed for part in ("--signed", item_id)]

    def job(self, folder: int, path: Path, now: float) -> dict:
        try:
            job = json.loads(verifier.read_regular(path, folder))
        except (OSError, ValueError) as error:
            return {"id": path.stem, "finished": now, "items": [], "error": f"unreadable job: {error}"}
        items = job.get("items") if isinstance(job, dict) else None
        if not isinstance(items, list) or not items or not all(map(shaped, items)) or job.get("id") != path.stem or len({item["id"] for item in items}) != len(items):
            return {"id": path.stem, "finished": now, "items": [], "error": "malformed job: refused, nothing deleted"}
        signed = [item["id"] for item in items if self.signed(item, job.get("proof"), now)]
        try:
            done = subprocess.run(self.argv(items, signed), capture_output=True, text=True, timeout=TIMEOUT, check=False)
            results = json.loads(done.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            return {"id": path.stem, "finished": time.time(), "items": [], "error": f"master.py apply failed: {str(error)[-300:]}"}
        return {"id": path.stem, "finished": time.time(), "items": results}


def cycle(jobs: Path, results: Path, master: Master) -> int:
    def run(folder: int, name: str) -> dict | None:
        return master.job(folder, Path(name), time.time()) if JOB.fullmatch(name) else None

    return verifier.drain(jobs, results, run)


def main() -> int:
    parser = argparse.ArgumentParser(prog="master")
    parser.add_argument("--port", type=int, required=True)
    for name in ("--jobs", "--results", "--approvers", "--replay", "--master", "--pkgmgr"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--skills-repo", default="")
    args = parser.parse_args()
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    cycle(args.jobs, args.results, Master(trust, args.master, args.pkgmgr, args.skills_repo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
