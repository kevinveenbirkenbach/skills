"""A pull request as a deck needs it: diff, marks, review stamp and runs, kept in a folder."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from comic import marks
from comic.content import Stop
from comic.diff import Diff

sys.path.append(str(marks.SKILLS / "kvb-code-review" / "scripts"))
sys.path.append(str(marks.SKILLS / "kvb-ci-observe" / "scripts"))

import rest
import review_left
import review_scope

FACTS, CHANGE = "pull.json", "change.diff"
RUNS = '.workflow_runs[] | {id, name, event, branch: .head_branch, file: .path, status, conclusion, url: .html_url, started: .run_started_at, commit: .head_sha, home: .repository.full_name, source: .head_repository.full_name}'
WORKFLOWS = ".github/workflows/"
COLUMNS = 3


def told(repo: Path, *args: str) -> str:
    """Returns:
        What git prints, each line end as it is: one inside a line must never
        look like the end of it. A byte that is no text shows as its number,
        so two names never become one.
    """
    return review_scope.git_bytes(repo, list(args), None).decode("utf-8", "backslashreplace")


def present(repo: Path, *commits: str) -> None:
    """Fetches the commits of a pull request this clone does not hold yet."""
    missing = [sha for sha in commits if not review_scope.succeeds(repo, "cat-file", "-e", f"{sha}^{{commit}}")]
    if missing:
        review_scope.git(repo, "fetch", "--quiet", "origin", *missing)


def scored(repo: Path, base: str, head: str) -> list[dict]:
    """Returns:
        The commits of the pull request whose message holds a score block,
        the newest first.
    """
    log = told(repo, "log", "--format=%H%x00%B%x1e", f"{base}..{head}")
    commits = [record.strip("\n").split("\0", 1) for record in log.split("\x1e") if "\0" in record]
    return [{"sha": sha, "marks": found} for sha, message in commits if (found := marks.marks_of(message))]


def own(run: dict, repository: str, head: str) -> bool:
    """Returns:
        Whether the run is one of a workflow file of the repository itself on
        that commit; a fork brings files of its own, which may say anything.
    """
    return run["commit"] == head and run["file"].startswith(WORKFLOWS) and {run["home"], run["source"]} == {repository}


def runs(repository: str, head: str) -> list[dict]:
    """Returns:
        Of each workflow file, event and branch or tag the newest run on the
        commit that is its own(), by name; two that share their name say which
        one they are, so a green one never hides a red one. Of two that
        started in the same second the one with the higher id is newer.
    """
    bodies = rest.pages(f"/repos/{repository}/actions/runs?head_sha={head}", RUNS)
    newest = {}
    listed = (json.loads(line) for body in bodies for line in body.splitlines())
    for run in sorted((run for run in listed if own(run, repository, head)), key=lambda run: (run["started"], run["id"])):
        newest[run["file"], run["event"], run["branch"]] = run
    names = Counter(run["name"] for run in newest.values())
    shown = [{"name": run["name"] if names[run["name"]] == 1 else f"{run['name']} ({run['event']}, {run['branch']}, {run['file']})", "state": marks.run_state(run["status"], run["conclusion"]), "url": run["url"]} for run in newest.values()]
    return sorted(shown, key=lambda run: run["name"])


def reviewed(repo: Path, head: str) -> str | None:
    """Returns:
        The verdict the review stamp of the head gives, None without a stamp.
    """
    stamp = review_left.stamp_of(repo, review_scope.tree_of(repo, head))
    if stamp is None:
        return None
    if "verdict" not in stamp:
        raise Stop("the review stamp of the head has no verdict: run the review again")
    return stamp["verdict"]


def write(repo: Path, number: int, folder: Path) -> None:
    """Args:
        repo: a clone whose origin is the repository of the pull request.
        folder: where FACTS and CHANGE go.
    """
    try:
        repository = review_scope.git(repo, "remote", "get-url", "origin")
        name = rest.ORIGIN.search(repository.strip())
        if name is None:
            raise Stop("the clone names no repository of GitHub as origin")
        pull = json.loads(rest.get(f"/repos/{name[1]}/pulls/{number}"))
        base, head, home = pull["base"]["sha"], pull["head"]["sha"], pull["base"]["repo"]["full_name"]
        present(repo, base, head)
        facts = {"repository": home, "number": number, "url": pull["html_url"], "base": base, "head": head,
                 "commits": scored(repo, base, head), "review": reviewed(repo, head), "runs": runs(home, head)}
        change = told(repo, "diff", "--no-renames", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", f"{base}...{head}")
    except (rest.Refused, review_scope.ScopeError, ValueError) as error:
        raise Stop(f"pull request {number}: {error}") from error
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FACTS).write_text(json.dumps(facts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / CHANGE).write_bytes(change.encode())


def read(folder: Path) -> tuple[dict, Diff]:
    """Returns:
        What write() kept in the folder, each file's numbers among it.
    """
    try:
        facts = json.loads((folder / FACTS).read_text(encoding="utf-8"))
        return facts, Diff((folder / CHANGE).read_bytes().decode("utf-8"))
    except (OSError, ValueError) as error:
        raise Stop(f"the record of the pull request is not readable: {error}") from error
