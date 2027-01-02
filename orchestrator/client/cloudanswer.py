"""Args:
    The host runner's side of an answer to a cloud agent (requirement 423):
    the job the hub queued after the operator's passkey signed the answer.

Returns:
    refusal() before anything starts and launch() of the one documented call
    `claude -p <text> --cloud <session id>`, whose session this module reads
    from the start log on this host, never from the hub.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import agentrun
import signing
import verifier

KIND = "cloud-answer"
LANE = re.compile(r"cloud/([A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*)")
SESSION = re.compile(r"https://claude\.ai/code/((?:session|cse)_[A-Za-z0-9]{8,64})(?![A-Za-z0-9_-])")
CHOICE = "Choice for decision "
LOGS = "rows/cloud-*/logs"
PROGRAM = ".local/bin/claude"
FAILURE = "Error: "
SECONDS = 90.0
REFUSED = "refused: no valid operator signature for this answer"
MISSHAPEN = "refused: an answer to a cloud agent is one signed call of a decision to cloud/<topic>"
NO_COUNCIL = "refused: this runner was started without --council; reinstall its unit with make orchestrator-runner"
NO_SESSION = "refused: no start log on this host names the session of this agent: answer it on its session page"


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed answer with item and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why nothing may be sent: an item that is no plain answer of a
        decision to one cloud agent, a character in it that hides or
        reorders text, a signed rule in place of an approval, or no pinned
        key's approval listing the item; None once it may be sent.
    """
    item = job.get("item")
    text = item.get("text") if isinstance(item, dict) else None
    if not isinstance(text, str) or not text.startswith(CHOICE) or not LANE.fullmatch(str(item.get("to"))) or item != signing.message_item(item["to"], signing.CHOICE_CLASS, text, "", "", ""):
        return MISSHAPEN
    problem = signing.hidden_problem(text, "text")
    if problem:
        return f"refused: {problem}"
    if verifier.rule_proof(job.get("proof")):
        return f"{REFUSED}: a signed rule never answers a cloud agent"
    try:
        verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def session_of(topic: str, council: Path) -> str | None:
    """Returns:
        The id of the session the newest start log of the topic below
        council names, None without a log, for a link in its place and for
        an address of another form.
    """
    logs = [log for log in council.glob(f"{LOGS}/{topic}.log") if log.is_file() and not log.is_symlink()]
    if not logs:
        return None
    found = SESSION.search(max(logs, key=lambda log: log.stat().st_mtime_ns).read_text(encoding="utf-8", errors="replace"))
    return found.group(1) if found else None


def launch(job: dict, register: tuple[Path, Path, Path | None] | None, _hub: str, report: Callable[[dict], object], spawn: Callable[..., int]) -> int | None:
    """Args:
        job: a claimed answer refusal() let pass.
        register: (rasci.py, council, the folder of the agent settings) of
            the runner, None without them.
        _hub: unused; agentrun.launch() takes it in this place.
        report: called with {"output", "code", "refused"}.
        spawn: runner.spawn().

    Returns:
        The exit code of the call, None when it was refused for want of a
        council or a session. The program documents no exit code of a failed
        call, only the FAILURE it starts such a line with, so exit 0 with
        such a line is reported as exit 1.
    """
    session = session_of(LANE.fullmatch(job["item"]["to"]).group(1), register[1]) if register else None
    if session is None:
        report({"output": NO_SESSION if register else NO_COUNCIL, "code": None, "refused": True})
        return None

    def told(result: dict) -> object:
        failed = result["code"] == 0 and any(line.startswith(FAILURE) for line in result["output"].splitlines())
        return report({**result, "code": 1} if failed else result)

    return spawn([str(Path.home() / PROGRAM), "-p", job["item"]["text"], "--cloud", session], str(Path.home()), agentrun.environment(), told, SECONDS)
