#!/usr/bin/env python3
"""
Args:
    card ENTRIES [--language de|en] [--side LOGIN ...]: de without
        --language. ENTRIES is a JSON
        file, one object per pull request in merge order: pull
        (owner/repo#number), brings (what the operator gets), audit (the
        verdict of the model that did not write it) and risk (low, medium or
        high), each text one line in the operator's language. Prints the
        arguments of one decision_request: a tick per pull request the merge
        gate lets through, which runs merge below; the others stand in the
        question with their reason.
    merge URL --head SHA --base BRANCH [--side LOGIN ...] [--wait SECONDS]:
        what a tick runs. Asks the merge gate again and merges exactly SHA into
        BRANCH, the one the card showed. A draft is
        marked ready first, its checks get SECONDS (1200) to finish, and it
        goes back to a draft when it does not merge.

Exit codes:
    0 card printed, or merged (also by someone else in the meantime); 1 no
    pull request passes the gate, or not merged, each reason on stderr; 2 a
    bad argument, or GitHub did not answer.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import cloud_duty
import merge_gate as gate
from routine_text import plain

INSTALLED = Path.home() / ".agents" / "skills" / "kvb-git-pr-merge" / "scripts" / "merge_round.py"
PULL = re.compile(rf"({gate.REPO.pattern})#([1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")
TEXTS = ("brings", "audit")
RISKS = ("low", "medium", "high")
TEXT_CHARS = 200
LABEL_CHARS = 110
REASON_CHARS = 300
TICKS = 12
STEP = 5
SETTLE = 60
WAIT = 1200
LOOKS = 4
FINAL = ("red", "conflict", "talk", "duty", "scan", "gone", "full")
OF_MERGE = (("dirty", "conflict"), ("gone", "gone"), ("done", "gone"), ("full", "full"))
DONE = "merge done:"
UNANSWERED = "merge unanswered:"
STILL_DRAFT = "merge draft -"
DRAFT_ONLY = (gate.BLOCKED, STILL_DRAFT, "merge blocked: it is a draft -")
RUNNING = ("pending", "queued", "in_progress", "waiting", "requested", "expected", "missing")
CARD_WORDS = json.loads(Path(__file__).resolve().parents[1].joinpath("card-words.json").read_text(encoding="utf-8"))
WORDS = CARD_WORDS["round"]


def rollup_item(pull: dict) -> list[str]:
    """Returns:
        One item when GitHub's own sum over every check is not green; the
        gate reads the first 100 checks only.
    """
    commits = pull["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    return [f"check rollup {rollup['state'].lower()} -"] if rollup and rollup["state"] != "SUCCESS" else []


def blockers(pull: dict, read: Callable[[dict], list[str]]) -> list[str]:
    """Args:
        read: the merge gate, open_items() or every_item() of it.

    Returns:
        What read finds, for a draft without the state GitHub gives every
        draft on a protected branch and without the runs that start once it
        is ready; one item for a pull request that is no longer open or
        holds more talk than the gate can read.
    """
    if pull["state"] != "OPEN":
        return [f"merge gone: {pull['state'].lower()} -"]
    if gate.unread(pull):
        return gate.unread(pull)
    items = read(pull)
    early = (*DRAFT_ONLY, gate.NONE_RAN.format(pull["headRefOid"][:12]))
    left = [item for item in items if item not in early] if pull["isDraft"] else items
    return left or rollup_item(pull)


def kinds(items: list[str]) -> list[str]:
    """Returns:
        The WORDS key of every kind of open item, each once.
    """
    found = []
    for item in items:
        kind, rest = item.split(" ", 1)
        if kind in ("check", "run"):
            found.append("running" if item.rsplit(" ", 2)[1] in RUNNING else "red")
        elif kind == "merge":
            found.append(next((word for start, word in OF_MERGE if rest.startswith(start)), "blocked"))
        else:
            found.append(kind if kind in ("duty", "scan") else "talk")
    return list(dict.fromkeys(found))


def fits(text: object) -> bool:
    """Returns:
        Whether text is one line a card has room for.
    """
    return isinstance(text, str) and bool(text.strip()) and len(text) <= TEXT_CHARS and len(text.splitlines()) == 1


def entry_of(raw: object) -> dict:
    """Returns:
        {repo, number, brings, audit, risk} of one ENTRIES object; ValueError
        for one that names no pull request, leaves a text out or breaks it
        over lines.
    """
    found = PULL.fullmatch(str(raw.get("pull"))) if isinstance(raw, dict) else None
    if found is None:
        raise ValueError(f"{raw!r} names no pull request as owner/repo#number")
    texts = {name: raw.get(name) for name in TEXTS}
    for name, text in texts.items():
        if not fits(text):
            raise ValueError(f"{found[0]}: {name} is one line of at most {TEXT_CHARS} characters")
    if raw.get("risk") not in RISKS:
        raise ValueError(f"{found[0]}: risk is one of {', '.join(RISKS)}")
    return {"repo": found[1], "number": int(found[2]), "risk": raw["risk"], **{name: text.strip() for name, text in texts.items()}}


def entries_of(file: Path) -> list[dict]:
    raw = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{file} holds no list of pull requests")
    entries = [entry_of(item) for item in raw]
    if len({(entry["repo"], entry["number"]) for entry in entries}) != len(entries):
        raise ValueError(f"{file} names a pull request twice")
    return entries


def short(entry: dict) -> str:
    return f"{entry['repo'].split('/')[1]} #{entry['number']}"


def foreign_base(pull: dict) -> str:
    """Returns:
        The branch the pull request goes into, "" for the default one.
    """
    return "" if pull["baseRefName"] == pull["baseRepository"]["defaultBranchRef"]["name"] else pull["baseRefName"]


def option_of(entry: dict, pull: dict, sides: list[str], words: dict[str, str]) -> dict:
    """Returns:
        The tick of a pull request that passes the gate: its label, one line
        of facts and the row merge runs, pinned to the head commit and the
        base branch the gate saw.
    """
    repo, number, head = entry["repo"], entry["number"], pull["headRefOid"]
    ran = len(gate.contexts(pull))
    base = foreign_base(pull)
    into = f"{words['into']} {plain(base)} · " if base else ""
    checks = f"{ran} {words['passed']}" if ran else words["none"]
    size = f"{pull['changedFiles']} {words['files']}, +{pull['additions']} −{pull['deletions']}"
    argv = ["python3", str(INSTALLED), "merge", f"https://github.com/{repo}/pull/{number}", "--head", head, "--base", pull["baseRefName"], *(word for side in sides for word in ("--side", side))]
    return {
        "label": f"{short(entry)}: {entry['brings']}"[:LABEL_CHARS],
        "description": " · ".join([f"{into}{entry['audit']}", checks, size, f"{words['risk']} {words[entry['risk']]}", *map(plain, cloud_duty.notes(pull))]),
        "row": {"slug": f"merge-{repo.replace('/', '-')}-{number}", "command": shlex.join(argv), "dir": str(INSTALLED.parent),
                "reason": f"Merge {repo}#{number} at {head[:12]} through the merge gate. {entry['audit']}"[:REASON_CHARS]},
    }


def steady(repo: str, number: int, fetch: Callable[[str, int], dict]) -> dict:
    """Args:
        fetch: gate.fetch, or a caller's own that asks for more.

    Returns:
        What fetch() answers, asked again while GitHub still works out
        whether the pull request can merge.
    """
    for look in range(LOOKS):
        if look:
            time.sleep(STEP)
        pull = fetch(repo, number)
        if pull["mergeStateStatus"] != "UNKNOWN":
            break
    return pull


def moved(pull: dict, head: str, base: str) -> str:
    """Returns:
        What differs from the commit and the branch the card named, "" when
        nothing does.
    """
    if pull["headRefOid"] != head:
        return f"the head is {pull['headRefOid'][:12]}, the card named {head[:12]}"
    return "" if pull["baseRefName"] == base else f"it goes into {plain(pull['baseRefName'])}, the card named {plain(base)}"


def held(repo: str, pull: dict, args: argparse.Namespace) -> list[str]:
    other = moved(pull, args.head, args.base)
    return [f"merge gone: {other} -"] if other else blockers(pull, functools.partial(gate.every_item, repo, sides=args.side))


def cmd_card(args: argparse.Namespace) -> int:
    entries, words = entries_of(args.entries), WORDS[args.language]
    if not INSTALLED.is_file():
        raise ValueError(f"{INSTALLED} is not installed; a row runs only the installed script, never one an agent may still change")
    options, recommended, waiting = [], [], []
    for entry in entries:
        pull = steady(entry["repo"], entry["number"], gate.fetch)
        items = blockers(pull, functools.partial(gate.every_item, entry["repo"], sides=args.side))
        if items:
            waiting.append(f"{short(entry)}: {', '.join(words[kind] for kind in kinds(items))}")
            print(f"{entry['repo']}#{entry['number']}: {'; '.join(items)}", file=sys.stderr)
            continue
        option = option_of(entry, pull, args.side, words)
        options.append(option)
        if entry["risk"] != "high" and gate.contexts(pull):
            recommended.append(option["label"])
    if len(options) > TICKS:
        raise ValueError(f"{len(options)} pull requests are ready and one card holds {TICKS} ticks; split {args.entries}")
    if not options:
        return 1
    question = "\n".join([words["question"], *([f"{words['open']} {' · '.join(waiting)}"] if waiting else [])])
    print(json.dumps({"question": question, "multi": True, "options": options, "recommended": "\n".join(recommended)}, ensure_ascii=False, indent=1))
    return 0


def gh(*argv: str) -> list[str]:
    """Returns:
        [] once gh did it, else one open item with its first error line.
    """
    done = subprocess.run(["gh", "pr", *argv], capture_output=True, text=True, check=False)
    return [f"merge refused: {gate.complaint(done.stderr, f'gh exit {done.returncode}')} -"] if done.returncode else []


def attempt(repo: str, number: int, args: argparse.Namespace) -> list[str]:
    """Returns:
        [] once the pull request is merged at args.head into args.base, one
        DONE item when someone merged it otherwise, else what holds it now.
    """
    try:
        pull = gate.fetch(repo, number)
        items = held(repo, pull, args) if pull["state"] != "MERGED" else []
        items = items or ([STILL_DRAFT] if pull["isDraft"] and pull["state"] != "MERGED" else [])
    except gate.Unanswered as error:
        return [f"{UNANSWERED} {error} -"]
    if pull["state"] == "MERGED":
        other = moved(pull, args.head, args.base)
        return [f"{DONE} someone else merged it, {other} -"] if other else []
    admin = [gate.ADMIN] if pull["mergeStateStatus"] == "BLOCKED" else []
    return items or gh("merge", str(number), "--repo", repo, "--merge", *admin, gate.PINNED, args.head)


def settled(repo: str, number: int, args: argparse.Namespace) -> list[str]:
    """Returns:
        What attempt() still names once waiting helps no more: at once for a
        FINAL kind, after args.wait seconds while checks run, after SETTLE
        for a state GitHub is still working out; one question without an
        answer changes nothing about how long that is.
    """
    begun, patience = time.monotonic(), SETTLE
    while True:
        items = attempt(repo, number, args)
        found = kinds(items)
        if not any(item.startswith(UNANSWERED) for item in items):
            patience = 0 if set(FINAL) & set(found) else args.wait if "running" in found else SETTLE
        if not items or time.monotonic() - begun >= patience:
            return items
        time.sleep(STEP)


def pull_of(url: str, head: str) -> tuple[str, int]:
    """Returns:
        (owner/repo, number) of the address a row names; ValueError when it
        is none or head is no full commit.
    """
    found = gate.PR_URL.fullmatch(url)
    if found is None or not SHA.fullmatch(head):
        raise ValueError("merge takes the address of a pull request and --head with its full commit")
    return found[1], int(found[2])


def cmd_merge(args: argparse.Namespace) -> int:
    repo, number = pull_of(args.url, args.head)
    pull = steady(repo, number, gate.fetch)
    draft = pull["state"] == "OPEN" and pull["isDraft"]
    items = held(repo, pull, args) or gh("ready", str(number), "--repo", repo) if draft else []
    ready = draft and not items
    if ready:
        time.sleep(STEP)
    items = items or settled(repo, number, args)
    if not items:
        print(f"merged {repo}#{number} at {args.head[:12]}")
        return 0
    if ready and not items[0].startswith(DONE):
        items += gh("ready", str(number), "--repo", repo, "--undo")
    print("\n".join([f"this tick merged nothing: {repo}#{number}", *items]), file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="merge_round.py", description="Merge a round of pull requests with one signature (requirement 424).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    card = sub.add_parser("card")
    card.add_argument("entries", type=Path)
    card.add_argument("--language", choices=sorted(WORDS), default="de")  # nocheck: clean.default-value -- German, the operator's language
    merge = sub.add_parser("merge")
    merge.add_argument("url")
    merge.add_argument("--head", required=True)
    merge.add_argument("--base", required=True)
    merge.add_argument("--wait", type=int, default=WAIT)  # nocheck: clean.default-value -- twenty minutes for the checks of a draft
    for one in (card, merge):
        one.add_argument("--side", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        return {"card": cmd_card, "merge": cmd_merge}[args.cmd](args)
    except (OSError, ValueError, gate.Unanswered) as error:
        print(f"merge_round: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
