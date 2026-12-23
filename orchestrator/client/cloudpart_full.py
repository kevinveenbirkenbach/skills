"""Asks the agents of an account to hand over from 80 percent of its week on (requirement 439)."""

from __future__ import annotations

import importlib
import shutil
import time
from datetime import datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING

import github_actions

if TYPE_CHECKING:
    from cloudparts import Turn

SENDER = "Hub"
KIND = "handover"
RULE = "cloudfull"
SENT = "cloud-sent.jsonl"
TEXT = "The week of your Claude account is almost used up. Hand over now: run `cloud-agent handover`, so that the next account goes on where you stop."
HOUR = 3600
HOURLY = 30
BATCH = 15
WEEK = 7 * 86400
DONE, FAILED = "sent", "failed"
FULL = 80
VOICES = 2


def message(sending: ModuleType, lane: dict) -> dict:
    """Returns:
        One message of cloudsend.send() to the pull request of the lane.
    """
    number, body = sending.composed(KIND, SENDER, TEXT, None)
    return {"id": number, "body": body, "kind": KIND, "sender": SENDER, "text": TEXT, "answers": None, "topic": lane["topic"], "repo": lane["repository"], "number": lane["pull"]["number"]}


def room(asked: dict, now: float) -> int:
    """Returns:
        How many messages may go out now: a sender past HOURLY is refused, and
        BATCH keeps one run of the timer short.
    """
    return max(0, min(BATCH, HOURLY - sum(now - at < HOUR for at in asked.values())))


def reached(turn: Turn) -> dict[str, dict]:
    """Returns:
        The agents that can read a request, by topic: those with a status and
        a pull request.
    """
    return {lane["topic"]: lane for lane in turn.listed.get("lanes", []) if (lane.get("status") or {}).get("state") and lane.get("pull")}


def says_full(lane: dict, account: dict) -> bool:
    """Returns:
        Whether the agent, still at work, measured FULL or more itself in the
        week the account is in.
    """
    status = lane.get("status") or {}
    use = status.get("use")
    if lane["ended"] is not None or status.get("account") != account["label"] or not use or use["week"] < FULL:
        return False
    apart = datetime.fromisoformat(use["resets"]) - datetime.fromisoformat(account["use"]["resets"])
    return abs(apart.total_seconds()) < HOUR


def doubted(turn: Turn) -> set[str]:
    """Returns:
        The labels of the accounts only one of several agents calls full: a
        single wrong status must not send all the others home.
    """
    lanes = turn.listed.get("lanes", [])
    full = [account for account in turn.listed.get("accounts", []) if account["use"] and account["use"]["week"] >= FULL]
    return {account["label"] for account in full if sum(says_full(lane, account) for lane in lanes) < min(VOICES, account["agents"])}


def rule_here() -> ModuleType | None:
    """Returns:
        The module that decides who is asked, None while it is not installed;
        one that is there and cannot be loaded is an error.
    """
    try:
        return importlib.import_module(RULE)
    except ModuleNotFoundError as error:
        if error.name != RULE:
            raise
        return None


def ruled(turn: Turn, lanes: dict[str, dict], rule: ModuleType) -> tuple[list[dict], dict, list[str]]:
    """Returns:
        (requests, ledger, reasons) of the rule, which never sees an account
        in doubt; the reasons name it.
    """
    unsure = doubted(turn)
    accounts = [{"label": account["label"], "use": account["use"]} for account in turn.listed.get("accounts", []) if account["label"] not in unsure]
    agents = [{"topic": topic, "account": lane["account"], "state": lane["status"]["state"]} for topic, lane in lanes.items() if lane["account"] not in unsure]
    requests, ledger, reasons = rule.due(accounts, agents, turn.held().get("ledger", {}), turn.now)
    return requests, ledger, [*reasons, *(f"{label}: fewer than {VOICES} of its agents measured {FULL} percent" for label in sorted(unsure))]


def planned(turn: Turn, sending: ModuleType, rule: ModuleType) -> dict:
    """Returns:
        The part's file for this run: what the rule asks for waits in it
        beside what an earlier run could not send.
    """
    held, lanes = turn.held(), reached(turn)
    requests, ledger, reasons = ruled(turn, lanes, rule)
    return {
        "at": turn.now, "state": "on", "error": "", "ledger": ledger, "reasons": reasons,
        "asked": {topic: at for topic, at in held.get("asked", {}).items() if turn.now - at < WEEK},
        "waiting": [*held.get("waiting", []), *(message(sending, lanes[request["topic"]]) for request in requests)],
        "failed": {topic: reason for topic, reason in held.get("failed", {}).items() if topic in lanes},
    }


def tools() -> SimpleNamespace:
    gh = shutil.which("gh")
    if gh is None:
        raise FileNotFoundError("gh is not installed")
    return SimpleNamespace(gh=github_actions.gh_runner(Path(gh)), now=time.time)


def run(turn: Turn) -> None:
    """Returns:
        Nothing. Every request waits in the part's file under its id before
        it is sent, so a run that dies asks nobody twice and forgets nobody.
        Without the rule the part is off, and what waits stays as it is.
    """
    rule = rule_here()
    if rule is None:
        turn.save({**turn.held(), "at": turn.now, "state": "off", "error": ""})
        return
    sending = importlib.import_module("cloudsend")
    state = planned(turn, sending, rule)
    turn.save(state)
    waiting = state["waiting"]
    batch = waiting[:room(state["asked"], turn.now)]
    if not batch:
        return
    left = []
    for sent, result in zip(batch, sending.send(batch, tools(), turn.out / SENT), strict=True):
        if result["result"] == DONE:
            state["asked"][sent["topic"]] = turn.now
        elif result["result"] == FAILED:
            state["failed"][sent["topic"]] = result["reason"]
        else:
            left.append(sent)
    turn.save({**state, "waiting": [*left, *waiting[len(batch):]]})
