"""How this host says something to one cloud agent (requirement 464)."""

from __future__ import annotations

import hashlib
import importlib
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import agentrun
import cloudanswer
import cloudpart_full

if TYPE_CHECKING:
    from cloudparts import Turn

SENT, FAILED, WAITS, LOST = "sent", "failed", "waits", "lost"
STATES = {"sent": SENT, "failed": FAILED, "unknown": WAITS, "waiting": WAITS}
KIND = "say"
NO_END = "claude did not end in time, so nobody knows whether it arrived"
GONE = "it went below a pull request this run does not see, so nobody knows whether it arrived"
NO_CLICK = "its session takes no message, and only an answer the operator clicked goes below its pull request, where everybody who may see it reads it"
NO_WAY = "no start log on this host names its session, and it has no pull request with a status"


def into_session(session: str, text: str) -> tuple[str, str]:
    """Args:
        session: the id a start log of this host names.

    Returns:
        (SENT, FAILED or LOST, why). The program documents no exit code of a
        failed call, only how such a line begins, so either counts as failed;
        LOST is a call that did not end, whose text may have arrived.
    """
    argv = [str(Path.home() / cloudanswer.PROGRAM), "-p", text, "--cloud", session]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=cloudanswer.SECONDS, check=False, cwd=Path.home(), env=agentrun.environment(), stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return LOST, NO_END
    except (OSError, subprocess.SubprocessError) as error:
        return FAILED, f"claude did not take it: {type(error).__name__}"
    failed = done.returncode != 0 or any(line.startswith(cloudanswer.FAILURE) for line in done.stdout.splitlines())
    return (FAILED, f"claude did not take it: exit {done.returncode}") if failed else (SENT, "")


def number_of(key: str) -> str:
    """Returns:
        The id of the one comment with the text of key, the same in every
        try, so that one which arrived unheard is found.
    """
    return f"m-{hashlib.sha256(key.encode()).hexdigest()[:12]}"


def tried_below(turn: Turn, key: str) -> bool:
    return number_of(key) in [row.get("id") for row in importlib.import_module("cloudsend").read(turn.out / cloudpart_full.SENT)]


def below_pull(turn: Turn, lane: dict, key: str, text: str) -> tuple[str, str]:
    """Returns:
        What became of one comment under the name of the hub; FAILED for one
        nobody may write, such as one that is too long.
    """
    sending = importlib.import_module("cloudsend")
    try:
        made, body = sending.composed(KIND, cloudpart_full.SENDER, text, None)
    except sending.signing.Refused as error:
        return FAILED, str(error)
    mail = {"id": number_of(key), "body": body.replace(made, number_of(key), 1), "kind": KIND, "sender": cloudpart_full.SENDER, "text": text, "answers": None, "topic": lane["topic"], "repo": lane["repository"], "number": lane["pull"]["number"]}
    (result,) = sending.send([mail], cloudpart_full.tools(), turn.out / cloudpart_full.SENT)
    return STATES[result["result"]], str(result["reason"])


def said(turn: Turn, topic: str, key: str, text: str, public: bool) -> tuple[str, str]:
    """Args:
        topic: that of an agent somebody on this host started.
        key: what names this one message in every try.
        public: whether it may go below the pull request.

    Returns:
        (SENT, FAILED or WAITS, why): into its session first, and below its
        pull request where this computer knows no session or the session
        does not take it. One that went below it once goes nowhere else, and
        one that may have arrived in the session goes out no more.
    """
    session, lane = cloudanswer.session_of(topic, turn.council), cloudpart_full.reached(turn)
    if tried_below(turn, key):
        return below_pull(turn, lane[topic], key, text) if topic in lane else (WAITS, GONE)
    state, reason = into_session(session, text) if session else (FAILED, NO_WAY)
    if state == LOST:
        return FAILED, reason
    if state != FAILED or topic not in lane:
        return state, reason
    return below_pull(turn, lane[topic], key, text) if public else (FAILED, NO_CLICK)
