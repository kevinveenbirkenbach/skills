"""The rule sets of cloud_rules.py: how each one looks, and what a found one lacks."""

from __future__ import annotations

MAIN = "cloud-agents: main only through a pull request"
KEEP = "cloud-agents: nobody overwrites or deletes a branch"
TAGS = "cloud-agents: nobody sets or moves a tag"
STOP = "cloud-agents: stopped"
OURS = (MAIN, KEEP, TAGS, STOP)
RELEASE = "refs/heads/release/"
EVERY = "~ALL"
ROBOTS = ("refs/heads/dependabot/", "refs/heads/update/")
PULL = {"dismiss_stale_reviews_on_push": False, "require_code_owner_review": False, "require_last_push_approval": False, "required_review_thread_resolution": False}
UPDATE = {"type": "update", "parameters": {"update_allows_fetch_and_merge": False}}
HIDDEN = "this login may not see the exception"


def shaped(name: str, enforcement: str, refs: dict, rules: list[dict], operator: int) -> dict:
    """Args:
        name: the name of the rule set.
        enforcement: active or disabled.
        refs: the patterns it holds for, include and exclude.
        rules: its rules.
        operator: the number of the only account it does not hold for; MAIN
            lets it past only where it merges a pull request.
    """
    only = [{"actor_id": operator, "actor_type": "User", "bypass_mode": "pull_request" if name == MAIN else "exempt"}]
    return {"name": name, "target": "branch", "enforcement": enforcement, "bypass_actors": only, "conditions": {"ref_name": refs}, "rules": rules}


def lock(entry: dict, operator: int) -> dict:
    """Args:
        entry: one repository of the list; where bots merge, its own guard
            keeps others from merging, else one approval is needed besides.
        operator: the number of the operator's account.
    """
    alone, approvals = ([], 0) if entry["bots"] else ([UPDATE], 1)
    pull = {"type": "pull_request", "parameters": {**PULL, "required_approving_review_count": approvals}}
    refs = {"include": ["~DEFAULT_BRANCH", f"{RELEASE}**/*"], "exclude": []}
    return shaped(MAIN, "active", refs, [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "creation"}, pull, *alone], operator)


def free(entry: dict) -> tuple[str, ...]:
    """Returns:
        How the branches begin that robots rewrite: those of every
        repository and the ones the list names for this one.
    """
    return (*ROBOTS, *entry["robots"])


def kept(entry: dict, operator: int) -> dict:
    """Args:
        entry: one repository of the list; where bots merge, they also delete
            the merged branch.
        operator: the number of the operator's account.

    Returns:
        The rule for every branch but the free() ones: whoever pushes to a
        foreign one can only add to it, and that can be taken back.
    """
    refs = {"include": [EVERY], "exclude": [f"{robot}**/*" if robot.endswith("/") else robot for robot in free(entry)]}
    return shaped(KEEP, "active", refs, [*([] if entry["bots"] else [{"type": "deletion"}]), {"type": "non_fast_forward"}], operator)


def tagged(entry: dict, operator: int) -> dict:
    """Args:
        entry: one repository of the list, with the tags its workflows move.
        operator: the number of the operator's account.
    """
    rules = [{"type": "creation"}, UPDATE, {"type": "deletion"}]
    return {**shaped(TAGS, "active", {"include": [EVERY], "exclude": entry["tags"]}, rules, operator), "target": "tag"}


def halt(enforcement: str, operator: int) -> dict:
    """Args:
        enforcement: active while everybody but the operator has to stand
            still; the names of the branches do not tell an agent.
        operator: the number of the operator's account.
    """
    return shaped(STOP, enforcement, {"include": [EVERY], "exclude": []}, [{"type": "creation"}, UPDATE, {"type": "deletion"}], operator)


def weaker(found: dict, wanted: dict) -> list[str]:
    """Names the kinds of rule of wanted that found lacks or that let more through there."""
    have = {rule["type"]: rule.get("parameters") or {} for rule in found["rules"]}
    return [rule["type"] for rule in wanted["rules"] if rule["type"] not in have or any((have[rule["type"]].get(key) or False) != value for key, value in rule.get("parameters", {}).items())]


def covers(found: dict, wanted: dict) -> bool:
    """Tells whether found holds for the same branches as wanted and leaves none of them out."""
    if "target" in found and found["target"] != wanted["target"]:
        return False
    names = (found.get("conditions") or {}).get("ref_name")
    aim = wanted["conditions"]["ref_name"]
    return bool(names) and all(set(names[key]) == set(aim[key]) for key in ("include", "exclude"))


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
