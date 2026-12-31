#!/usr/bin/env python3
"""
Args:
    TASK: the text of one new cloud agent, <topic>.txt in the folder of its
        round. It holds a line `repository: owner/name`, the files or folders
        (with a / at the end) the work touches, and the lines `Requirement:`.
        A file without an ending counts from the second folder on, a/b/name.
    --account LABEL: the account the agent would start on, such as account-1.
    --agents FILE: the list of agents, the JSON cloudstat.py --json prints. Of
        each entry of `lanes` this program reads topic, repository, account,
        state, url and, where the laptop adds it, files: the files and folders
        of its last task. Without files those of its newest package count.
    --packages DIR: the folder of packages, private/packages below the council
        root: one folder per week, in it one zip or folder <topic>-<time> per
        package.
    --rules FILE: cloud/CLAUDE.md of a checkout of the skills, which holds the
        block "Reuse before you build".
    --because TEXT: why a new agent starts although something can be reused.
        Kept with the start, as <topic>.reuse.json beside TASK.

    It reads these files and starts nothing.

Output:
    go: nothing fits, or the reason is kept
    reuse agent <topic>: a living agent of the account that worked in the same
        folder of the same repository; the task goes there
    reuse package <name>: work on the same topic or the same requirement; it
        goes along as the base
    unknown: <what this program could not judge>, never a reason to stop

Exit codes:
    0 go; 1 something can be reused and no reason was given; 2 refused: the
    text lacks a line of the block, or an input cannot be read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud_door import write
from cloud_reuse import DONE, files_in
from cloud_round import ACCOUNT
from cloudlanes import NAMED as BRANCH
from cloudlanes import REPOSITORY, matched
from cloudstat import ASKS, NEEDS, WORKS
from package_norm import START
from reuse import handedin, reuseblock

LIVING = DONE | {NEEDS, ASKS, WORKS}
FOLDER = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)+)(?![\w-]|\.\w)")
DEEP = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/){2,})[\w.-]*\w(?![\w/-])")
READ_OF_AGENT = ("topic", "repository", "account", "state", "url")
NAMED = 3
HANDING_IN = START.strip().partition(":")[0]


class Refused(Exception):
    pass


def folders_of(files: set[str]) -> set[str]:
    """Returns:
        The folder of each file, and each folder that ends with a /.
    """
    return {file.rstrip("/") if file.endswith("/") else str(Path(file).parent) for file in files} - {"."}


def places_in(text: str) -> set[str]:
    """Returns:
        The folders a text names. A branch it names and a day such as
        30/12/2026 are none.
    """
    branches = "|".join(re.escape(branch) for branch in BRANCH.findall(text))
    rest = re.sub(rf"(?<![\w/.-])(?:{branches})(?![\w/-]|\.\w)", " ", text) if branches else text
    return folders_of(files_in(rest) | {place for pattern in (FOLDER, DEEP) for place in pattern.findall(rest) if re.search(r"[^\W\d_]", place)})


def task_of(text: str, account: str) -> dict:
    """Returns:
        {repository, account, folders, numbers} of the new task. How to hand
        in, which package_norm.py puts below every task, is no part of it.

    Raises:
        Refused: the text names no repository.
    """
    own = text.partition(HANDING_IN)[0]
    repository = matched(REPOSITORY, own)
    if not repository:
        raise Refused("the text names no repository; give it a line `repository: owner/name`")
    return {"repository": repository, "account": account, "folders": places_in(own), "numbers": handedin.numbers_in(own)}


def agent_of(entry: dict) -> dict:
    """Returns:
        What this program reads of one agent of the list; files is None while
        the list does not name them.

    Raises:
        TypeError: one of them is no text, or files is no list.
    """
    told = {name: entry[name] for name in READ_OF_AGENT}
    files = entry.get("files", [])
    wrong = [repr(value) for value in (*told.values(), *files) if not isinstance(value, str)]
    if wrong or not isinstance(files, list):
        raise TypeError(f"no text: {', '.join(wrong)}" if wrong else f"files is no list: {files!r}")
    return {**told, "files": set(files) if "files" in entry else None}


def agents_in(file: Path) -> tuple[list[dict], str]:
    """Returns:
        (the agents of the list, why the list is not whole or "").

    Raises:
        Refused: the file is no such list.
    """
    try:
        listed = json.loads(file.read_text(encoding="utf-8"))
        return [agent_of(entry) for entry in listed["lanes"]], listed["error"]
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise Refused(f"{file} is no list of cloudstat.py --json: {error!r}; print it anew") from error


def same_place(one: dict, other: dict) -> bool:
    return one["repository"].lower() == other["repository"].lower()


def living_beside(task: dict, agents: list[dict], held: list[dict]) -> list[dict]:
    """Args:
        held: the packages.

    Returns:
        Each living agent of the same account and repository, with the files
        the list names or, without them, those of its newest package; None
        while neither tells them.
    """
    handed = {package["topic"]: package["files"] for package in held if package["files"]}
    here = [agent for agent in agents if agent["state"] in LIVING and agent["account"] == task["account"] and same_place(agent, task)]
    return [{**agent, "files": handed[agent["topic"]]} if agent["files"] is None and agent["topic"] in handed else agent for agent in here]


def best_of(task: dict, known: list[dict]) -> list[str]:
    """Args:
        known: living agents whose files are known.

    Returns:
        The line that names the one with most folders in common, none without
        one in common.
    """
    near = {agent["topic"]: sorted(folders_of(agent["files"]) & task["folders"]) for agent in known}
    if not any(near.values()):
        return []
    best = max(known, key=lambda agent: len(near[agent["topic"]]))
    return [f"reuse agent {best['topic']}: it works on {best['account']} and knows {best['repository']}, {', '.join(near[best['topic']][:NAMED])}; {best['url']}"]


def packages_near(topic: str, task: dict, held: list[dict]) -> list[tuple[dict, str]]:
    """Returns:
        (package, why it fits) of each one on the same topic or, in the same
        repository, on the same requirement.
    """
    found = []
    for package in held:
        shared = sorted(package["numbers"] & task["numbers"]) if same_place(package, task) else []
        if package["topic"] == topic:
            found.append((package, "it is work on the same topic"))
        elif shared:
            found.append((package, f"it is work on the same requirement, {', '.join(map(str, shared))}"))
    return found


def unknown_of(task: dict, agents: list[dict], living: list[dict]) -> list[str]:
    """Args:
        living: what living_beside() gives.

    Returns:
        The lines that name what could not be compared.
    """
    files = [f"unknown: nobody names the files of {agent['topic']}, a living agent of this account in {task['repository']}" for agent in living if agent["files"] is None]
    accounts = [f"unknown: the list names no account for {agent['topic']}, a living agent in {task['repository']}" for agent in agents if agent["state"] in LIVING and not agent["account"] and same_place(agent, task)]
    return [*files, *accounts, *([] if task["folders"] else ["unknown: the text names no file or folder, so no agent was compared"])]


def hints_for(topic: str, task: dict, agents: list[dict], held: list[dict]) -> tuple[list[str], list[str]]:
    """Returns:
        (the lines that name what can be reused, those that name what nobody
        knows).
    """
    living = living_beside(task, agents, held)
    hints = best_of(task, [agent for agent in living if agent["files"] is not None])
    hints += [f"reuse package {package['name']}: {why}; its state is {package['state']}" for package, why in packages_near(topic, task, held)]
    return hints, unknown_of(task, agents, living)


def checked(args: argparse.Namespace) -> int:
    text = args.task.read_text(encoding="utf-8")
    missing = reuseblock.missing_in(text, reuseblock.points_of(args.rules))
    if missing:
        raise Refused(f"{args.task} lacks a line of the block '{reuseblock.HEADING}'; let package_norm.py order write it. Missing: {' | '.join(missing)}")
    agents, gap = agents_in(args.agents)
    held, unread = handedin.packages_in(args.packages)
    hints, unknown = hints_for(args.task.stem, task_of(text, args.account), agents, held)
    unknown += [f"unknown: the package {name}: {reason}" for name, reason in unread.items()] + ([f"unknown: the list of agents is not whole: {gap}"] if gap else [])
    print("\n".join([*hints, *unknown, *([] if hints else ["go"])]))
    if not hints:
        return 0
    if args.because is None:
        return 1
    kept = args.task.with_suffix(".reuse.json")
    write(kept, {"task": hashlib.sha256(text.encode()).hexdigest(), "hints": hints, "because": args.because})
    print(f"go: the reason is kept in {kept}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="before_start.py", description="What a new cloud agent could reuse instead of starting from nothing (requirement 532).")
    parser.add_argument("task", type=Path)
    parser.add_argument("--account", required=True)
    for name in ("agents", "packages", "rules"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--because")
    args = parser.parse_args(argv)
    if not ACCOUNT.fullmatch(args.account):
        parser.error("--account is a label, never an address; use the one of the list of agents, such as account-1")
    if args.because is not None and not args.because.strip():
        parser.error("--because is empty; give the reason for a new agent in one sentence, or leave it out")
    try:
        return checked(args)
    except (OSError, ValueError, Refused) as error:
        print(f"before_start: refused: {error}; give each input in the form before_start.py --help names", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
