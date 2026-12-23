"""The facts of a verdict, and the one card all repositories share (requirement 433)."""

from __future__ import annotations

import shlex
from pathlib import Path

import cloud_duty
import merge_round as merging
from routine_failures import fingerprint
from routine_text import TRACK, plain
from routine_verdict import TICKS, Case, Verdict, risk

INSTALLED = Path.home() / ".agents" / "skills" / "kvb-git-pr-merge" / "scripts" / "merge_routine.py"
SHOWN = 20
WORDS = merging.CARD_WORDS["routine"]


def job_url(repo: str, run: int, job: int) -> str:
    return f"https://github.com/{repo}/actions/runs/{run}/job/{job}" if job else ""


def proof_rows(case: Case) -> list[dict]:
    return [{"job": proof.check.name, "line": proof.line, "named": proof.named, "url": job_url(case.repo, proof.check.run, proof.check.job)} for proof in case.evidence.proofs]


def red_rows(case: Case) -> list[dict]:
    return [{"name": red.check.name, "error": red.place.error, "cause": red.cause, "fingerprint": fingerprint(red.check, red.place), "url": job_url(case.repo, red.check.run, red.check.job)} for red in case.reds]


def facts_of(case: Case, verdict: Verdict) -> dict:
    """Returns:
        What `look --json` prints and the card is written from; a list the
        verdict did not need stays empty and its jobs unread.
    """
    pull = case.pull
    judged, sure = "reds" in case.__dict__, verdict.kind == "proven" or verdict.reason == "review"
    return {
        "repo": case.repo, "number": case.number, "title": pull["title"], "draft": pull["isDraft"], "head": case.head, "kind": verdict.kind, "reason": verdict.reason, "detail": verdict.detail,
        "files": pull["changedFiles"], "additions": pull["additions"], "deletions": pull["deletions"], "risk": risk(case, verdict.kind) if verdict.kind in TICKS else "",
        "proofs": proof_rows(case) if sure else [],
        "running": case.running if judged else 0, "stopped": len(case.lost) if judged else 0,
        "red": red_rows(case) if judged else [],
        "minor": len(case.talks) if verdict.kind in TICKS else 0,
        "duty": cloud_duty.notes(pull), "base": merging.foreign_base(pull), "target": pull["baseRefName"],
        "skipped": case.skipped if verdict.kind == "proven" else [], "missing": case.missing if verdict.kind == "proven" else [],
    }


def label_of(facts: dict, words: dict[str, str]) -> str:
    draft = f" ({words['draft']})" if facts["draft"] else ""
    return f"{merging.short(facts)}{draft}: {plain(facts['title'])}"[:merging.LABEL_CHARS]


def proof_text(facts: dict, words: dict[str, str]) -> str:
    if facts["kind"] == "ready":
        return words["green"]
    first = facts["proofs"][0]
    said = f"{plain(first['job'])}: {plain(first['line'])}" if first["line"] else words["docs"]
    named = f" ({words['named']})" if any(proof["named"] for proof in facts["proofs"]) else ""
    more = f" +{len(facts['proofs']) - 1} {words['more']}" if len(facts["proofs"]) > 1 else ""
    return f"{words['proof']}{named}: {said}{more}"


def unrun_of(facts: dict) -> list[str]:
    """Returns:
        One mark per required check that never ran; the row holds them, so the
        merge refuses one the operator did not read.
    """
    return sorted({TRACK.fingerprint(name) for name in (*facts["skipped"], *facts["missing"])})


def unrun_text(facts: dict, words: dict[str, str]) -> list[str]:
    return [f"{words[word]}: {', '.join(map(plain, facts[word]))}" for word in ("skipped", "missing") if facts[word]]


def described(facts: dict, language: str) -> str:
    """Returns:
        What stands below the tick: its proof, what it does not wait for, its
        size and its risk.
    """
    words, risks, past = WORDS[language], merging.WORDS[language], facts["kind"] == "proven"
    counts = [(facts["running"], "running"), (len(facts["red"]), "red"), (facts["stopped"], "none"), (facts["minor"], "minor")]
    parts = [f"{risks['into']} {plain(facts['base'])}" if facts["base"] else "", words["past"] if past else "", *unrun_text(facts, words), proof_text(facts, words), *(f"{count} {words[word]}" for count, word in counts if count and past),
             f"{facts['files']} {risks['files']}, +{facts['additions']} −{facts['deletions']}", f"{risks['risk']} {risks[facts['risk']]}", *map(plain, facts["duty"]), facts["proofs"][0]["url"] if past else ""]
    return " · ".join(filter(None, parts))


def option_of(facts: dict, sides: list[str], language: str) -> dict:
    """Returns:
        The tick of a pull request and the row merge runs, pinned to the head
        commit of the facts.
    """
    repo, number, past, words = facts["repo"], facts["number"], facts["kind"] == "proven", WORDS[language]
    argv = ["python3", str(INSTALLED), "merge", f"https://github.com/{repo}/pull/{number}", "--head", facts["head"], "--base", facts["target"], *(["--past"] if past else []), *(word for mark in unrun_of(facts) for word in ("--without", mark)), *(word for side in sides for word in ("--side", side))]
    reason = f"Merge {repo}#{number} at {facts['head'][:12]}{' past checks that are not done' if past else ''}. {proof_text(facts, words)}"
    return {
        "label": label_of(facts, words),
        "description": described(facts, language),
        "row": {"slug": f"merge-{repo.replace('/', '-')}-{number}", "command": shlex.join(argv), "dir": str(INSTALLED.parent), "reason": reason[:merging.REASON_CHARS]},
    }


def key_of(facts: dict) -> str:
    return f"{facts['repo']}#{facts['number']}"


def ordered(found: list[dict]) -> tuple[list[dict], list[dict]]:
    """Returns:
        (ticks, looks): the pull requests that can be ticked, those with every
        check green first, and those the operator is asked to look at.
    """
    ticks = sorted((facts for facts in found if facts["kind"] in TICKS), key=lambda facts: (TICKS.index(facts["kind"]), facts["draft"], facts["repo"], facts["number"]))
    return ticks, [facts for facts in found if facts["kind"] == "look"]


def card_of(found: list[dict], sides: list[str], language: str) -> dict:
    """Returns:
        The arguments of one decision_request; {} without a tick. High risk,
        a draft and one whose required check never ran can be ticked but are
        never recommended.
    """
    words, (ticks, looks) = WORDS[language], ordered(found)
    if not ticks:
        return {}
    shown = ticks[:merging.TICKS]
    options = [option_of(facts, sides, language) for facts in shown]
    lines = [merging.WORDS[language]["question"]]
    if looks:
        rest = f" +{len(looks) - SHOWN}" if len(looks) > SHOWN else ""
        lines.append(f"{words['look']}: {' · '.join(f'{merging.short(facts)} {words[facts["reason"]]}' for facts in looks[:SHOWN])}{rest}")
    if len(ticks) > len(shown):
        lines.append(f"{len(ticks) - len(shown)} {words['later']}")
    good = [option["label"] for option, facts in zip(options, shown, strict=True) if facts["risk"] != "high" and not facts["draft"] and not unrun_of(facts)]
    return {"question": "\n".join(lines), "multi": True, "options": options, "recommended": "\n".join(good)}


def state_of(found: list[dict]) -> dict:
    ticks, looks = ordered(found)
    return {"ticks": {key_of(facts): [facts["head"], facts["kind"] == "proven", facts["target"], unrun_of(facts)] for facts in ticks[:merging.TICKS]}, "looks": [key_of(facts) for facts in looks]}


def outdated(old: list, new: list) -> bool:
    """Args:
        old: head, past, target and unrun marks of the tick the operator has.
        new: the same of this round.
    """
    return old[0] != new[0] or old[2] != new[2] or (new[1] and not old[1]) or not set(new[3]) <= set(old[3])


def differs(now: dict, sent: dict) -> bool:
    """Args:
        now: state_of() this round.
        sent: state_of() the card an agent sent last, {} before the first.

    Returns:
        Whether the operator gains something from a new card: a tick on a new
        commit or into another branch, a tick that now merges past checks or
        past a required one the card did not name, or a pull request to look
        at. A count that moved, or a pull request that left, changes nothing
        he can do.
    """
    if not now["ticks"]:
        return False
    old = sent.get("ticks", {})
    return any(key not in old or outdated(old[key], tick) for key, tick in now["ticks"].items()) or any(key not in sent.get("looks", []) for key in now["looks"])
