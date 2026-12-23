#!/usr/bin/env python3
"""
Args:
    plan [--json]: reads only.
    apply --plan-file FILE [--only OWNER/NAME] [--invite public|all]: sets a
        plan somebody has read, one repository after the other: lock, read
        back, compare, and only then invite the cloud user.
    check [--json]: names what is open.
    stop, go: switch the second rule set in every repository of the list.
        Rule sets of another name are never touched.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

LISTED = Path(__file__).resolve().parents[1] / "cloud-repositories.json"
MAIN = "cloud-agents: main only through a pull request"
STOP = "cloud-agents: stopped"
AIMS = {"stop": "active", "go": "disabled"}
RELEASE = "refs/heads/release/"
AGENTS = ["refs/heads/cloud/**/*", "refs/heads/claude/**/*"]
PULL = {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": False, "require_code_owner_review": False, "require_last_push_approval": False, "required_review_thread_resolution": False}
UPDATE = {"type": "update", "parameters": {"update_allows_fetch_and_merge": False}}
AGREED = ("name", "invite", "private", "branch", "out", "sets")
HIDDEN = "this login may not see the exception"
UNGUARDED = "bots merge here, and the guard of its own that the list names does not stand"
ONE_WORD = Path.home() / ".cache" / "kvb-cloud-rules.lock"
CHANGES = ("push", "force_push", "branch_creation", "branch_deletion")
MERGES = ("pr_merge", "merge_queue_merge")
GH_SECONDS = 60
LONG_SECONDS = 240
AT_ONCE = 4


class Refused(Exception):
    """GitHub did not do or tell what was asked, with its reason."""


def reason(done: subprocess.CompletedProcess[str]) -> str:
    """Args:
        done: a run of gh that failed.
    """
    said = [line for line in done.stderr.splitlines() if line.strip()][:1]
    if not said:
        said = ["GitHub did not answer"]
    try:
        body = json.loads(done.stdout)
        said += [json.dumps(body["errors"])]
    except (ValueError, KeyError, TypeError):
        pass
    return ": ".join(said)[:300]


def asked(path: str, *flags: str, method: str, body: dict | None, seconds: int) -> object:
    """Args:
        path: the address below api.github.com.
        flags: more flags of gh api.
        method: GET, POST or PUT.
        body: what is sent, None for nothing.
        seconds: how long GitHub may take.
    """
    argv = ["gh", "api", *flags, "--method", method, path, *(["--input", "-"] if body is not None else [])]
    try:
        done = subprocess.run(argv, input=json.dumps(body) if body is not None else "", capture_output=True, text=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired as error:
        raise Refused("GitHub did not answer in time") from error
    if done.returncode:
        raise Refused(reason(done))
    return json.loads(done.stdout) if done.stdout.strip() else None


def read(path: str) -> dict:
    return asked(path, method="GET", body=None, seconds=GH_SECONDS)


def pages(path: str, seconds: int) -> list[dict]:
    """Args:
        path: an address that answers with a list.
        seconds: how long all its pages may take.
    """
    joined = "&" if "?" in path else "?"
    return [row for page in asked(f"{path}{joined}per_page=100", "--paginate", "--slurp", method="GET", body=None, seconds=seconds) for row in page]


@contextmanager
def one_word() -> Iterator[None]:
    """Lets no other word of this script change a rule meanwhile."""
    with ONE_WORD.open("a", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


def shaped(name: str, enforcement: str, branches: list[str], rules: list[dict], operator: int) -> dict:
    """Args:
        name: the name of the rule set.
        enforcement: active or disabled.
        branches: the patterns it holds for.
        rules: its rules.
        operator: the number of the only account it does not hold for.
    """
    only = [{"actor_id": operator, "actor_type": "User", "bypass_mode": "exempt"}]
    return {"name": name, "target": "branch", "enforcement": enforcement, "bypass_actors": only, "conditions": {"ref_name": {"include": branches, "exclude": []}}, "rules": rules}


def lock(entry: dict, operator: int) -> dict:
    """Args:
        entry: one repository of the list; where bots merge, its own guard
            keeps others from merging.
        operator: the number of the operator's account.
    """
    alone = [] if entry["bots"] else [UPDATE]
    return shaped(MAIN, "active", ["~DEFAULT_BRANCH", f"{RELEASE}**/*"], [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "creation"}, {"type": "pull_request", "parameters": PULL}, *alone], operator)


def halt(enforcement: str, operator: int) -> dict:
    """Args:
        enforcement: active while the agents have to stand still.
        operator: the number of the operator's account.
    """
    return shaped(STOP, enforcement, AGENTS, [{"type": "creation"}, UPDATE, {"type": "deletion"}], operator)


def weaker(found: dict, wanted: dict) -> list[str]:
    """Names the kinds of rule of wanted that found lacks or that let more through there."""
    have = {rule["type"]: rule.get("parameters") or {} for rule in found["rules"]}
    return [rule["type"] for rule in wanted["rules"] if rule["type"] not in have or any((have[rule["type"]].get(key) or False) != value for key, value in rule.get("parameters", {}).items())]


def covers(found: dict, wanted: dict) -> bool:
    """Tells whether found holds for the same branches as wanted and leaves none of them out."""
    if "target" in found and found["target"] != wanted["target"]:
        return False
    names = (found.get("conditions") or {}).get("ref_name")
    return bool(names) and set(names["include"]) == set(wanted["conditions"]["ref_name"]["include"]) and not names["exclude"]


def gap(found: dict, wanted: dict) -> str:
    """Args:
        found: a rule set as GitHub returns it.
        wanted: the rule set it should be.

    Returns:
        What is weaker or different, empty when nothing is.
    """
    missing = weaker(found, wanted)
    if found["enforcement"] != wanted["enforcement"]:
        return f"it is {found['enforcement']}"
    if not covers(found, wanted):
        return "it covers other branches"
    if missing:
        return f"missing or weaker: {', '.join(missing)}"
    if found.get("bypass_actors") is None:
        return HIDDEN
    except_for = [{key: actor[key] for key in ("actor_id", "actor_type", "bypass_mode")} for actor in found["bypass_actors"]]
    return "" if except_for == wanted["bypass_actors"] else "the operator is not the only exception"


def ours(name: str) -> dict[str, dict]:
    """Args:
        name: OWNER/NAME.

    Returns:
        The rule sets of this script in that repository, by name.
    """
    rows = pages(f"repos/{name}/rulesets?includes_parents=false", GH_SECONDS)
    return {row["name"]: read(f"repos/{name}/rulesets/{row['id']}") for row in rows if row["name"] in (MAIN, STOP)}


def hands(name: str, main: str, kinds: tuple[str, ...]) -> set[str]:
    """Args:
        name: OWNER/NAME.
        main: the ref of the default branch.
        kinds: the kinds of change that count.

    Returns:
        Who did that to the default or a release branch in the last month, also to one that is gone.
    """
    rows = [row for kind in kinds for row in pages(f"repos/{name}/activity?activity_type={kind}&time_period=month", LONG_SECONDS)]
    return {row["actor"]["login"] if row["actor"] else "somebody unknown" for row in rows if row["ref"] == main or row["ref"].startswith(RELEASE)}


def checked(branch: str, guard: dict) -> bool:
    """Tells whether nobody merges into branch without the check of the app that guard names."""
    needed = read(branch)["protection"].get("required_status_checks") or {}
    return needed.get("enforcement_level") == "everyone" and any(check["context"] == guard["context"] and check["app_id"] == guard["app"] for check in needed["checks"])


def guarded(entry: dict, branch: str) -> bool:
    """Args:
        entry: one repository of the list.
        branch: its default branch.

    Returns:
        Whether nobody but the operator can let a pull request in: nobody
        else may merge, or the guard the list names for the bots stands. That
        is a check only one app can give, or the approval of a code owner.
    """
    if not entry["bots"]:
        return True
    where, guard = f"repos/{entry['name']}", entry["guard"]
    if guard["kind"] == "check":
        return checked(f"{where}/branches/{branch}", guard)
    held = [rule["parameters"] for rule in pages(f"{where}/rules/branches/{branch}", GH_SECONDS) if rule["type"] == "pull_request"]
    return any(rule["require_code_owner_review"] and rule["required_approving_review_count"] and rule["dismiss_stale_reviews_on_push"] for rule in held)


def planned(entry: dict, listed: dict) -> dict:
    """Args:
        entry: one repository of the list.
        listed: the whole list.

    Returns:
        What was found there and the rule sets it should have.
    """
    name, number = entry["name"], listed["operator"]["id"]
    known = {listed["operator"]["login"], listed["cloud_login"]}
    row = {"name": name, "invite": entry["invite"], "private": None, "branch": None, "out": None, "sets": [], "pushed": [], "merged": [], "others": []}
    try:
        about = read(f"repos/{name}")
        main = f"refs/heads/{about['default_branch']}"
        pushed, merged = hands(name, main, CHANGES), hands(name, main, MERGES)
        others = [rule["name"] for rule in pages(f"repos/{name}/rulesets?includes_parents=true", GH_SECONDS) if rule["name"] not in (MAIN, STOP)]
        safe = guarded(entry, about["default_branch"])
    except Refused as why:
        return {**row, "out": f"GitHub: {why}"}
    row |= {"private": about["private"], "branch": about["default_branch"], "pushed": sorted(pushed), "merged": sorted(merged), "others": others}
    strangers = sorted((pushed - known) | (merged - known - set(entry["bots"])))
    if strangers:
        return {**row, "out": f"{', '.join(strangers)} changed {about['default_branch']} or a release branch in the last 30 days and could not any more"}
    if not safe:
        return {**row, "out": UNGUARDED}
    return {**row, "sets": [lock(entry, number), halt("disabled", number)]}


def agreed(row: dict) -> dict:
    """Picks what somebody agreed to with one repository of a plan, without what was only found."""
    return {key: row[key] for key in AGREED}


def set_one(name: str, wanted: dict) -> bool:
    """Args:
        name: OWNER/NAME.
        wanted: the rule set it should have; a stop that is on stays on.

    Returns:
        Whether something was written.
    """
    found = ours(name).get(wanted["name"])
    if found and wanted["name"] == STOP:
        wanted = {**wanted, "enforcement": found["enforcement"]}
    return written(name, found, wanted)


def written(name: str, found: dict | None, wanted: dict) -> bool:
    """Args:
        name: OWNER/NAME.
        found: the rule set of that name, None without one.
        wanted: the rule set it should be.

    Returns:
        False when it was so already, True once it reads back as wanted.
    """
    if found and not gap(found, wanted):
        return False
    where = f"repos/{name}/rulesets"
    asked(f"{where}/{found['id']}" if found else where, method="PUT" if found else "POST", body=wanted, seconds=GH_SECONDS)
    now = ours(name).get(wanted["name"])
    left = gap(now, wanted) if now else "it is not there"
    if left:
        raise Refused(f"'{wanted['name']}' was sent, but {left}")
    return True


def waits(name: str, login: str) -> bool:
    """Tells whether an invitation of login to the repository still waits for an answer."""
    waiting = [found for found in pages(f"repos/{name}/invitations", GH_SECONDS) if not found.get("expired")]
    return any((found["invitee"] or {}).get("login") == login for found in waiting)


def invited(row: dict, login: str, scope: str | None) -> str:
    """Args:
        row: one locked repository of the plan.
        login: the cloud user.
        scope: public, all, or None for nobody.

    Returns:
        What happened, for the report.
    """
    if scope is None or not row["invite"] or (scope == "public" and row["private"]):
        return "not invited"
    where = f"repos/{row['name']}/collaborators/{login}"
    may = read(f"{where}/permission")
    if may["permission"] == "admin" or may["role_name"] == "maintain":
        raise Refused(f"locked, but {login} is {may['role_name']} here and could change the rule")
    if may["permission"] == "write":
        return "is in already"
    if waits(row["name"], login):
        return "was invited already"
    asked(where, method="PUT", body=None, seconds=GH_SECONDS)
    return "invited"


def applied(row: dict, now: dict[str, dict], listed: dict, scope: str | None) -> str:
    """Returns:
        What was done, for the report; Refused when it is no longer as in
        the plan, was left out there, or does not read back.
    """
    if row["name"] not in now or agreed(planned(now[row["name"]], listed)) != agreed(row):
        raise Refused("it is no longer as in the plan, nothing was set here")
    if row["out"]:
        raise Refused(row["out"])
    with one_word():
        wrote = [set_one(row["name"], wanted) for wanted in row["sets"]]
    return f"{'locked' if any(wrote) else 'was locked already'}, {listed['cloud_login']} {invited(row, listed['cloud_login'], scope)}"


def apply(plan: dict, listed: dict, only: str | None, scope: str | None) -> int:
    """Args:
        plan: the plan somebody read.
        listed: the list of now.
        only: one repository, None for all.
        scope: whom to invite the cloud user to.

    Returns:
        How many repositories failed. The first one proves the way: without it none follows.
    """
    now = {entry["name"]: entry for entry in listed["repositories"]}
    rows = [row for row in plan["repositories"] if only in (None, row["name"])]
    if not rows:
        raise Refused("the plan holds no such repository")
    if scope:
        try:
            read(f"users/{listed['cloud_login']}")
        except Refused as why:
            raise Refused(f"the GitHub user {listed['cloud_login']} is not there yet, nothing was changed ({why})") from why
    failed = 0
    for row in rows:
        try:
            print(f"OK {row['name']}: {applied(row, now, listed, scope)}")
        except Refused as why:
            failed += 1
            print(f"NOT {row['name']}: {why}")
            if row is rows[0]:
                print("The first repository proves the way, so none of the others was touched.")
                return failed
    return failed


def state(entry: dict, operator: int) -> dict:
    """Args:
        entry: one repository of the list.
        operator: the number of the operator's account.

    Returns:
        Its row of the check.
    """
    row = {"name": entry["name"], "main": "unknown", "stop": "unknown", "note": ""}
    try:
        sets = ours(entry["name"])
        safe = guarded(entry, read(f"repos/{entry['name']}")["default_branch"])
    except Refused as why:
        return {**row, "note": str(why)}
    main, stop = sets.get(MAIN), sets.get(STOP)
    row["stop"] = "missing" if stop is None else "on" if gap(stop, halt("active", operator)) in ("", HIDDEN) else "off"
    if main is None:
        return {**row, "main": "open", "note": "the rule is missing"}
    left = gap(main, lock(entry, operator)) or ("" if safe else UNGUARDED)
    return {**row, "main": "locked" if not left else "unknown" if left == HIDDEN else "weaker", "note": left}


def switched(entry: dict, word: str, operator: int) -> str:
    """Args:
        entry: one repository of the list.
        word: stop or go.
        operator: the number of the operator's account.

    Returns:
        GitHub's reason when it did not work, else nothing.
    """
    try:
        found = ours(entry["name"]).get(STOP)
        if found is None and word == "go":
            return ""
        written(entry["name"], found, halt(AIMS[word], operator))
    except Refused as why:
        return str(why)
    return ""


def every(listed: dict, work: Callable[[dict], object]) -> list:
    """Args:
        listed: the list.
        work: what is done with each of its repositories, a few at once.
    """
    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(work, listed["repositories"]))


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan_word(listed: dict, as_json: bool) -> int:
    """Args:
        listed: the list.
        as_json: print the plan as apply takes it.
    """
    rows = every(listed, lambda entry: planned(entry, listed))
    if as_json:
        print(json.dumps({"v": 1, "at": stamp(), "repositories": rows}, indent=1))
        return 0
    for row in rows:
        held = [rule["type"] for rule in row["sets"][0]["rules"]] if row["sets"] else []
        print(f"{row['name']} | {'left out: ' + row['out'] if row['out'] else 'lock: ' + ', '.join(held)} | pushed {row['pushed']} | merged {row['merged']} | other rules {row['others']}")
    return 0


def stopped(rows: list[dict]) -> str:
    """Returns:
        on, off or partly; Refused while no stop is seen and one repository
        is silent.
    """
    on = sum(row["stop"] == "on" for row in rows)
    silent = [row for row in rows if row["stop"] == "unknown"]
    if silent and not on:
        raise Refused(f"nobody can tell whether the stop is on: {silent[0]['name']}: {silent[0]['note']}")
    return "off" if not on else "on" if on == len(rows) else "partly"


def check_word(listed: dict, as_json: bool) -> int:
    """Args:
        listed: the list.
        as_json: print the form of the contract.
    """
    rows = every(listed, lambda entry: state(entry, listed["operator"]["id"]))
    whole = stopped(rows)
    if as_json:
        print(json.dumps({"v": 1, "at": stamp(), "stop": whole, "repositories": rows}))
    else:
        print("\n".join(f"{row['name']}: main {row['main']}, stop {row['stop']} {row['note']}" for row in rows))
    return int(any(row["main"] != "locked" for row in rows))


def switch(word: str, listed: dict) -> int:
    """Args:
        word: stop or go.
        listed: the list.

    Returns:
        In how many repositories it did not work.
    """
    with one_word():
        answers = every(listed, lambda entry: (entry["name"], switched(entry, word, listed["operator"]["id"])))
    print("\n".join(f"{name}: {why or word}" for name, why in answers))
    return sum(bool(why) for _, why in answers)


def main() -> int:
    parser = argparse.ArgumentParser(description="The lock on main and the emergency stop on GitHub (requirements 436 and 440).")
    words = parser.add_subparsers(dest="word", required=True)
    for word in ("plan", "check"):
        words.add_parser(word).add_argument("--json", action="store_true")
    setter = words.add_parser("apply")
    setter.add_argument("--plan-file", type=Path, required=True)
    setter.add_argument("--only")
    setter.add_argument("--invite", choices=("public", "all"))
    for word in AIMS:
        words.add_parser(word)
    args = parser.parse_args()
    listed = json.loads(LISTED.read_text(encoding="utf-8"))
    listed["repositories"] = [entry for entry in listed["repositories"] if entry["lock"]]
    if args.word == "plan":
        return plan_word(listed, args.json)
    if args.word == "check":
        return check_word(listed, args.json)
    failed = apply(json.loads(args.plan_file.read_text(encoding="utf-8")), listed, args.only, args.invite) if args.word == "apply" else switch(args.word, listed)
    print(f"FAILED {failed}" if failed else "DONE")
    return int(bool(failed))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as refused:
        sys.exit(f"FAILED {refused}")
