#!/usr/bin/env python3
"""
Args:
    --state FILE: the work list, one per form; a lock file stands beside it.
    --policy FILE: the form, its two accounts, the approved tasks and the
        questions, as worker.md shows it.
    intake --form FILE --submissions FILE --trigger scheduled|manual [--new]:
        check the form and take over new, changed and withdrawn answers. The
        files hold the `data` of the two API answers. --new starts a list; a
        missing list is refused without it, for finished work would run again.
    release --item ID --fingerprint F [--task NAME ...] [--checked TEXT]
        [--confirmed REFERENCE]: make an item in review or blocked ready.
        --checked, required for a blocked one, says what was looked at;
        --confirmed names the operator's message in the authenticated chat,
        required for a task that is not approved as reversible.
    claim --trigger scheduled|manual: start the first ready item and print
        it. A scheduled claim leaves out confirmed tasks.
    finish --item ID --fingerprint F --evidence TEXT: close started work.
    block --item ID --fingerprint F --reason TEXT: stop an item.
    section --form FILE: print the description with the progress section.
    remind: print the codes without an answer, at most once in 24 hours.
    status: print state and age of every item and the last runs.

Exit codes:
    0 done, 2 usage error, 1 refused: the reason is on stderr, or under
    `refused` when finish kept the evidence of an answer that changed.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake
from intake import Refused

BLOCKED, REVIEW, READY, RUNNING, DONE = STATES = ("blocked", "review", "ready", "in-progress", "done")
TRIGGERS = ("scheduled", "manual")
FRESH_SECONDS = 600
DAY_SECONDS = 86400
DESCRIPTION_LIMIT = 8192
START, END = "[//]: # (progress:start)", "[//]: # (progress:end)"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, state: dict) -> None:
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as handle:
        json.dump(state, handle, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


@contextmanager
def opened(path: Path, policy: dict, new: bool) -> Iterator[dict]:
    """Yields:
        The work list under an exclusive lock; it is saved when the block ends
        without an exception.
    """
    if new:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_name(f"{path.name}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists() == new:
            raise Refused("the work list exists already" if new else "the work list is missing; look for it before you start a new one")
        state = {"hash": policy["hash"], "items": {}, "open": [], "taken": 0, "reminded": 0, "runs": {}} if new else read(path)
        if state["hash"] != policy["hash"]:
            raise Refused("the work list belongs to another form")
        yield state
        save(path, state)


def approved(policy: dict, name: str) -> bool:
    if name not in policy["tasks"]:
        raise Refused(f"the policy has no task {name}")
    task = policy["tasks"][name]
    return task["reversible"] is True and all(task[key] for key in ("scope", "undo", "approved"))


def move(item: dict, target: str, note: str) -> None:
    item["state"], item["since"] = target, int(time.time())
    item["history"].append({"time": item["since"], "state": target, "fingerprint": item["fingerprint"], "note": note})


def verdict(policy: dict, key: str, seen: dict) -> tuple[str, str, list[str]]:
    """Returns:
        The state of a new answer, the reason and its tasks.
    """
    if seen["free"]:
        return REVIEW, "the respondent wrote a text", []
    rule = policy["questions"].get(key)
    names = [rule["options"].get(str(option)) for option in seen["picked"]] if rule else []
    if not names or None in names:
        return REVIEW, "no task is fixed for this answer", []
    if not all([approved(policy, name) for name in names]):
        return BLOCKED, "needs the operator's word in the authenticated chat", names
    return READY, "approved task", names


def take(state: dict, policy: dict, key: str, seen: dict) -> bool:
    """Returns:
        Whether the answer is new or changed.
    """
    old = state["items"].get(key)
    if old and old["fingerprint"] == seen["fingerprint"]:
        return False
    target, note, names = verdict(policy, key, seen)
    item = old or {"history": [], "started": False, "asked": seen["asked"]}
    if item["asked"] != seen["asked"]:
        target, note = BLOCKED, "the question changed after it was answered"
    elif item["started"]:
        target = BLOCKED if item["state"] in (RUNNING, BLOCKED) else REVIEW
        note = "the answer changed after work on it had started"
    item.update(seen, tasks=names, confirmed="")
    state["items"][key] = item
    move(item, target, note)
    return True


def withdraw(state: dict, answered: set[str]) -> list[str]:
    gone = [key for key, item in state["items"].items() if key not in answered and item["fingerprint"]]
    for key in gone:
        item = state["items"][key]
        item.update(fingerprint="", tasks=[], confirmed="")
        move(item, BLOCKED, "the answer was withdrawn")
    return gone


def code(policy: dict, key: str) -> str:
    return policy["questions"][key]["code"] if key in policy["questions"] else f"#{key}"


def codes(policy: dict, keys: list[str]) -> list[str]:
    return [code(policy, key) for key in sorted(keys, key=int)]


def ran(state: dict, args: argparse.Namespace) -> None:
    state["runs"][f"{args.command} {args.trigger}"] = int(time.time())


def fresh(state: dict) -> None:
    if time.time() - state["taken"] > FRESH_SECONDS:
        raise Refused("the answers were not read in the last ten minutes; run intake first")


def do_intake(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    form = read(args.form)
    intake.checked(form, policy)
    texts, foreign = intake.answers(read(args.submissions), policy)
    fields = {key: int(rule["text"]) for key, rule in policy["questions"].items() if "text" in rule}
    seen = {}
    for question in form["questions"]:
        given = texts.get(question["id"], [])
        note = texts.get(fields.get(str(question["id"])), [])
        if question["id"] not in fields.values() and (given or note):
            seen[str(question["id"])] = intake.reading(form, question, given, note)
    changed = [key for key, answer in seen.items() if take(state, policy, key, answer)]
    gone = withdraw(state, set(seen))
    state["open"] = [key for key in policy["questions"] if key not in seen]
    state["taken"] = int(time.time())
    ran(state, args)
    return {
        "changed": codes(policy, changed),
        "withdrawn": codes(policy, gone),
        "open": codes(policy, state["open"]),
        "foreign_submissions": foreign,
        "without_text": codes(policy, [str(key) for key in intake.without_text(form)]),
    }


def held(state: dict, args: argparse.Namespace, states: tuple[str, ...]) -> dict:
    """Raises:
        Refused: the item is unknown, has another answer by now or is in none
            of the states.
    """
    item = state["items"].get(args.item)
    if not item or not args.fingerprint or item["fingerprint"] != args.fingerprint:
        raise Refused("no item with this answer; read the list again")
    if item["state"] not in states:
        raise Refused(f"the item is {item['state']}, not {' or '.join(states)}")
    return item


def do_release(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    item = held(state, args, (REVIEW, BLOCKED))
    names = args.task or item["tasks"]
    if not names:
        raise Refused("name the task of the policy that fits the answer")
    if item["state"] == BLOCKED and not args.checked:
        raise Refused("a blocked item needs --checked: look at the real effect first")
    if not all([approved(policy, name) for name in names]) and not args.confirmed:
        raise Refused("the task needs --confirmed with the operator's message in the authenticated chat")
    item.update(tasks=names, confirmed=args.confirmed)
    move(item, READY, "; ".join(filter(None, (args.checked, args.confirmed))))
    return {"item": args.item, "state": READY}


def do_claim(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    fresh(state)
    ran(state, args)
    for key in sorted(state["items"], key=int):
        item = state["items"][key]
        if item["state"] != READY:
            continue
        safe = all([approved(policy, name) for name in item["tasks"]])
        if safe or (item["confirmed"] and args.trigger == "manual"):
            item["started"] = True
            move(item, RUNNING, args.trigger)
            tasks = {name: policy["tasks"][name] for name in item["tasks"]}
            return {"item": key, "code": code(policy, key), "fingerprint": item["fingerprint"], "tasks": tasks}
    return {"item": None}


def do_finish(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    item = state["items"].get(args.item)
    started = item and any((entry["state"], entry["fingerprint"]) == (RUNNING, args.fingerprint) for entry in item["history"])
    if started and item["fingerprint"] != args.fingerprint:
        item["history"].append({"time": int(time.time()), "state": item["state"], "fingerprint": args.fingerprint, "note": args.evidence})
        return {"item": args.item, "state": item["state"], "refused": "the answer changed meanwhile; the evidence is kept in the history"}
    move(held(state, args, (RUNNING,)), DONE, args.evidence)
    return {"item": args.item, "state": DONE}


def do_block(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    move(held(state, args, (REVIEW, READY, RUNNING)), BLOCKED, args.reason)
    return {"item": args.item, "state": BLOCKED}


def progress(state: dict, policy: dict) -> str:
    groups = defaultdict(list, {"open": state["open"]})
    for key, item in state["items"].items():
        if item["fingerprint"]:
            groups[item["state"]].append(key)
    labels = policy["labels"]
    lines = [f"- {labels[name]}: {', '.join(codes(policy, groups[name]))}" for name in ("open", *STATES) if groups[name]]
    return "\n".join([START, "", f"**{labels['title']}**", "", *lines, "", END])


def do_section(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    form = read(args.form)
    intake.checked(form, policy)
    old = form["description"] or ""
    before, start, rest = old.partition(START)
    _, end, after = rest.partition(END)
    if (old.count(START), old.count(END)) not in ((0, 0), (1, 1)) or bool(start) != bool(end):
        raise Refused("the markers of the progress section are damaged")
    text = progress(state, policy)
    new = f"{before}{text}{after}" if start else "\n\n".join(filter(None, (old, text)))
    if len(new) > DESCRIPTION_LIMIT:
        raise Refused(f"the description would be longer than {DESCRIPTION_LIMIT} characters")
    return {"changed": new != old, "description": new}


def do_remind(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    fresh(state)
    if not state["open"] or time.time() - state["reminded"] < DAY_SECONDS:
        return {"remind": []}
    state["reminded"] = int(time.time())
    return {"remind": codes(policy, state["open"])}


def do_status(state: dict, policy: dict, args: argparse.Namespace) -> dict:
    shown = ("state", "since", "fingerprint", "picked", "free", "tasks", "history")
    items = {key: {"code": code(policy, key), **{name: item[name] for name in shown}} for key, item in state["items"].items()}
    return {"items": items, "open": codes(policy, state["open"]), "runs": state["runs"], "reminded": state["reminded"]}


COMMANDS = {
    "intake": do_intake,
    "release": do_release,
    "claim": do_claim,
    "finish": do_finish,
    "block": do_block,
    "section": do_section,
    "remind": do_remind,
    "status": do_status,
}


def filled(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description="Keep the work that follows from the answers of one private form.")
    top.add_argument("--state", required=True, type=Path)
    top.add_argument("--policy", required=True, type=Path)
    subs = top.add_subparsers(dest="command", required=True)
    calls = {name: subs.add_parser(name) for name in COMMANDS}
    for name in ("intake", "section"):
        calls[name].add_argument("--form", required=True, type=Path)
    calls["intake"].add_argument("--submissions", required=True, type=Path)
    calls["intake"].add_argument("--new", action="store_true")
    for name in ("intake", "claim"):
        calls[name].add_argument("--trigger", required=True, choices=TRIGGERS)
    for name in ("release", "finish", "block"):
        calls[name].add_argument("--item", required=True)
        calls[name].add_argument("--fingerprint", required=True)
    calls["release"].add_argument("--task", action="append")
    calls["release"].add_argument("--checked", type=filled)
    calls["release"].add_argument("--confirmed", type=filled, default="")
    calls["finish"].add_argument("--evidence", required=True, type=filled)
    calls["block"].add_argument("--reason", required=True, type=filled)
    return top


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        policy = read(args.policy)
        with opened(args.state, policy, args.command == "intake" and args.new) as state:
            result = COMMANDS[args.command](state, policy, args)
    except Refused as error:
        print(f"worklist: refused: {error}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(f"worklist: refused: unreadable or incomplete input ({type(error).__name__}: {error})", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 1 if "refused" in result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
