#!/usr/bin/env python3
"""Stand-in for gh with whole repositories, for merge_routine.py and the scripts it runs.

Environment:
    FAKE_WORLD: a JSON file {"repos": {<owner/repo>: {"pulls": {number: pull
        request}, "files": {number: [row]}, "checks": {commit: [row]},
        "logs": {job: text or null for one GitHub no longer holds}, "notes":
        {check run: [message]}, "steps": {job: failed steps}, "alerts":
        {number: row}, "trees": {folder: [path]}, "contents": {path: text},
        "runs": [row], "issues": [row]}}, "refuses": {verb:
        first error line}}. A row has the fields the script's own --jq picks,
        since no jq runs here. What a call changes is written back.
    FAKE_CALLS: a file that receives one JSON list per call.
"""

import itertools
import json
import os
import re
import sys
from pathlib import Path

store = Path(os.environ["FAKE_WORLD"])
world = json.loads(store.read_text(encoding="utf-8"))
argv = sys.argv[1:]


def option(name: str) -> str:
    return argv[argv.index(name) + 1]


def save() -> None:
    store.write_text(json.dumps(world), encoding="utf-8")


def rows(found: list) -> None:
    print("\n".join(json.dumps(row) for row in found))


def one(found: dict, key: str) -> object:
    if found.get(key) is None:
        sys.exit("gh: Not Found (HTTP 404)")
    return found[key]


def notes_of(asked: list[str]) -> list[dict]:
    notes = {key: value for repo in world["repos"].values() for key, value in repo["notes"].items()}
    return [{"databaseId": int(each[1:]), "annotations": {"nodes": [{"message": message} for message in notes.get(each[1:], [])]}} for each in asked]


def resolve(name: str) -> None:
    for repo in world["repos"].values():
        for pull in repo["pulls"].values():
            for thread in pull["reviewThreads"]["nodes"]:
                thread["isResolved"] = thread["isResolved"] or thread["id"] == name
    save()


def graphql() -> None:
    fields = dict(item.split("=", 1) for flag, item in itertools.pairwise(argv) if flag in ("-f", "-F"))
    if "number" in fields:
        pull = world["repos"][f"{fields['owner']}/{fields['name']}"]["pulls"].get(fields["number"])
        if pull is None:
            sys.exit("Could not resolve to a PullRequest")
        most = int(re.search(r"isResolved comments\(first: (\d+)\)", fields["query"])[1])
        for thread in pull["reviewThreads"]["nodes"]:
            thread["comments"]["nodes"] = thread["comments"]["nodes"][:most]
        print(json.dumps({"data": {"repository": {"pullRequest": pull}}}))
        return
    if "ids[]" in fields:
        print(json.dumps({"data": {"nodes": notes_of([item.partition("=")[2] for item in argv if item.startswith("ids[]=")])}}))
        return
    if "resolveReviewThread" in fields["query"]:
        resolve(fields["id"])
    print("{}")


def pulls(repo: dict, rest: str) -> None:
    number = re.split(r"[/?]", rest)[0]
    if number.isdigit():
        rows(repo["files"][number])
    else:
        rows([{"number": int(number)} for number, pull in repo["pulls"].items() if pull["state"] == "OPEN"])


def commits(repo: dict, rest: str) -> None:
    head, what = re.split(r"[/?]", rest)[:2]
    rows(repo["checks"].get(head, []) if what == "check-runs" else [])


def alerts(repo: dict, rest: str) -> None:
    print(json.dumps(one(repo["alerts"], rest.partition("/")[2])))


def issues(repo: dict, _rest: str) -> None:
    rows([issue for issue in repo["issues"] if issue["body"].startswith("<!-- merge-routine:")])


def trees(repo: dict, rest: str) -> None:
    rows([{"path": each} for each in one(repo["trees"], rest.partition(":")[2].partition("?")[0])])


def contents(repo: dict, rest: str) -> None:
    sys.stdout.write(one(repo["contents"], rest.partition("?")[0]))


def actions(repo: dict, rest: str) -> None:
    kind, *parts = re.split(r"[/?]", rest)
    if "head_sha=" in rest and "--jq" not in argv:
        print(json.dumps({"total_count": 1, "workflow_runs": [{"name": "ci", "workflow_id": 1, "event": "push", "status": "completed", "conclusion": "success", "html_url": "https://ci/1"}]}))
    elif kind == "runs":
        rows(repo["runs"])
    elif parts[-1] == "logs":
        sys.stdout.write(one(repo["logs"], parts[0]))
    elif parts[0] in repo["steps"]:
        print(repo["steps"][parts[0]])
    else:
        print(1)


READS = {"pulls": pulls, "commits": commits, "code-scanning": alerts, "issues": issues, "git": trees, "contents": contents, "actions": actions}


def read(path: str) -> None:
    name, kind, rest = re.fullmatch(r"repos/([^/]+/[^/]+)/([^/?]+)[/?](.*)", path).groups()
    READS[kind](world["repos"][name], rest)


def create(repo: dict) -> None:
    number, name = 900 + len(repo["issues"]), option("--repo")
    url = f"https://github.com/{name}/issues/{number}"
    repo["issues"].append({"number": number, "url": url, "body": option("--body"), "title": option("--title"), "who": "NONE", "type": "Bot"})
    print(url)


def edit(repo: dict) -> None:
    next(issue for issue in repo["issues"] if str(issue["number"]) == argv[2])["body"] = option("--body")


def cancel(repo: dict) -> None:
    next(run for run in repo["runs"] if str(run["id"]) == argv[2])["status"] = "cancelling"


def ready(repo: dict) -> None:
    repo["pulls"][argv[2]]["isDraft"] = "--undo" in argv


def merge(repo: dict) -> None:
    repo["pulls"][argv[2]]["state"] = "MERGED"


def comment(repo: dict) -> None:
    repo["pulls"][argv[2]]["comments"]["nodes"].append({"author": {"__typename": "User", "login": "kevin"}, "url": "https://gh/answer", "body": option("--body"), "createdAt": "2026-12-22T23:00:00Z"})


CHANGES = {"issue create": create, "issue edit": edit, "run cancel": cancel, "pr ready": ready, "pr merge": merge, "pr comment": comment}


def change() -> None:
    verb = f"{argv[0]} {argv[1]}"
    if verb in world["refuses"]:
        sys.exit(world["refuses"][verb])
    CHANGES[verb](world["repos"][option("--repo")])
    save()


with Path(os.environ["FAKE_CALLS"]).open("a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\n")
if argv[0] != "api":
    change()
elif argv[1] == "graphql":
    graphql()
else:
    read(next(word for word in argv if word.startswith("repos/")))
