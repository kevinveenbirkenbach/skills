#!/usr/bin/env python3
"""Args:
    --repo DIR: a work tree whose HEAD was pushed and scanned on GitHub.
    --key PEM: the private key of the certificate in the repository.

Returns:
    `taken: <n> files` once the answer of the script review on GitHub lies in
    the memory per file of security.py, so that `review.py run --here` starts
    no scanner for these files, or `no answer: <why>`, after which the scan
    runs here. The exit code is 0 for taken, 1 for no answer that counts and
    2 for a usage error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import review_github
import review_pins
import review_scope
import review_tiers
from review_lenses import SECURITY

HOST = "github.com/"
HOME = "kevinveenbirkenbach/skills"
WORKFLOW = ".github/workflows/scan.yml"
CERTIFICATE = ".github/script-review.pem"
SCRIPTS = "skills/kvb-check-security/scripts"
TRUSTED = (WORKFLOW, ".github/scripts/scan.sh", ".github/scripts/launch.py", CERTIFICATE, SCRIPTS)
SCANNED = ("feature/", "fix/", "hotfix/", "update/", "chore/", "documentation/", "agent/")
ARTIFACT = "script-review"
ANSWER = "script-review.cms"
TAKER = SECURITY.with_name("answer.py")
LENS = "security"
GH_SECONDS = 300


class Refused(Exception):
    pass


def held(repo: Path, commit: str | None) -> frozenset[tuple[str, str, str]]:
    """Args:
        commit: None for what is staged.

    Returns:
        Mode, blob and path of every file of TRUSTED.
    """
    words, blob = (("ls-files", "-s", "--full-name"), 1) if commit is None else (("ls-tree", "-r", "--full-tree", commit), 2)
    rows = [line.split("\t", 1) for line in review_scope.git(repo, *words, "--", *TRUSTED).splitlines()]
    return frozenset((about.split()[0], about.split()[blob], path) for about, path in rows)


def locked(repo: Path) -> list[str]:
    """Returns:
        Each branch of the remote nobody pushes to directly: the one default
        branch and the release branches, no other branch called main or
        master.
    """
    default = review_scope.default_ref(repo)
    releases = review_scope.git(repo, "for-each-ref", "--format=%(refname)", f"refs/remotes/{review_scope.remote(repo)}/release/").split()
    return [*([default] if default else []), *releases]


def landed(repo: Path, commit: str) -> bool:
    return any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", commit, ref) for ref in locked(repo))


def untouched(repo: Path, head: str | None) -> bool:
    """Args:
        head: None for what is staged.

    Returns:
        Whether head holds TRUSTED as one of the locked() branches does.
    """
    own = held(repo, head)
    return any(path == WORKFLOW for _, _, path in own) and any(held(repo, ref) == own for ref in locked(repo))


def scanned(url: str) -> bool:
    return review_scope.address(url) == f"{HOST}{HOME}"


def home(repo: Path) -> bool:
    return scanned(review_scope.push_url(repo, None))


def left(repo: Path, scope: review_scope.Scope, tiering: argparse.Namespace | None) -> str | None:
    """Args:
        tiering: the call's --occasion and --here, None for a push.

    Returns:
        WORKFLOW when GitHub scans the change once it is pushed, so that LENS
        need not run here: not with --here, not for a merge, a release or a
        change that tells GitHub to run nothing, only on a branch WORKFLOW
        runs for and only where the answer would count.
    """
    pushed = review_tiers.asked(tiering, "occasion", review_tiers.PUSH) == review_tiers.PUSH and not review_tiers.asked(tiering, "here", False)
    here = review_scope.branch(repo)
    return WORKFLOW if pushed and here and here.startswith(SCANNED) and home(repo) and not review_github.skipped(repo, scope) and untouched(repo, scope.head) else None


def without(lenses: list[dict], scan: str | None) -> list[dict]:
    """Args:
        scan: what left() says.

    Returns:
        The lenses, but not LENS while the scan is left to GitHub and the
        memory holds no answer of it.
    """
    return [item for item in lenses if not scan or item["lens"].name != LENS or not item["missing"]]


def counts(run: dict, head: str) -> bool:
    """Args:
        run: a workflow run as GitHub lists it.
    """
    places = {run["repository"]["full_name"], run["head_repository"]["full_name"]}
    return (run["event"], run["path"], run["head_sha"], run["conclusion"]) == ("push", WORKFLOW, head, "success") and places == {HOME}


def run_of(head: str) -> int:
    """Returns:
        The id of the newest run that counts() for head; Refused without one.
    """
    name = Path(WORKFLOW).name
    try:
        listed = review_pins.asked(f"repos/{HOME}/actions/workflows/{name}/runs?event=push&head_sha={head}")["workflow_runs"]
        found = next((run["id"] for run in listed if counts(run, head)), None)
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise Refused(f"GitHub lists the runs in another shape: {error!r}") from error
    if found is None:
        raise Refused(f"no green run of {name} for {head}")
    return found


def fetched(run: int, folder: Path) -> Path:
    done = subprocess.run(["gh", "run", "download", str(run), "--repo", HOME, "--name", ARTIFACT, "--dir", str(folder)], capture_output=True, text=True, check=False, timeout=GH_SECONDS)
    if done.returncode or not (folder / ANSWER).is_file():
        raise Refused(f"run {run} gives no artifact {ARTIFACT}")
    return folder / ANSWER


def taken(repo: Path, key: Path) -> str:
    """Returns:
        What answer.py says once it kept the findings; Refused otherwise.
    """
    head = review_scope.commit(repo, "HEAD")
    if not home(repo):
        raise Refused("GitHub scans only the repository of these skills")
    if not untouched(repo, head):
        raise Refused("the change touches the scan itself, or no locked branch holds it yet")
    with tempfile.TemporaryDirectory(prefix="kvb-answer-") as name:
        folder = Path(name)
        certificate = folder / "certificate.pem"
        certificate.write_text(review_scope.git(repo, "show", f"{head}:{CERTIFICATE}"), encoding="utf-8")
        answer = fetched(run_of(head), folder)
        base = review_scope.git(repo, "merge-base", "HEAD", *locked(repo)).strip()
        argv = [sys.executable, str(TAKER), "take", "--repo", str(repo), "--base", base, "--head", head, "--answer", str(answer), "--certificate", str(certificate), "--key", str(key)]
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode:
        said = done.stdout.strip().removeprefix("refused: ")
        raise Refused(said if said else f"{TAKER.name} broke off")
    return done.stdout.strip()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(taken(args.repo, args.key))
    except (Refused, review_pins.Unanswered, review_scope.ScopeError, subprocess.TimeoutExpired, OSError) as error:
        print(f"no answer: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
