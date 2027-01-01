from __future__ import annotations

import hashlib
import hmac

from .errors import ToolError
from .fields import TEXT_LIMIT, bounded, field, visible

AGENT_ID_LIMIT = 200
ANSWERS_LIMIT = 8
ANSWER_LIMIT = 4000


def ran_answers(raw: object) -> dict[str, str]:
    """Args:
        raw: {question: answer} of an AskUserQuestion call that ran, at most
            ANSWERS_LIMIT texts of at most ANSWER_LIMIT characters each.

    Returns:
        The answers by stripped question, each answer stripped.
    """
    if not isinstance(raw, dict) or len(raw) > ANSWERS_LIMIT or not all(isinstance(question, str) and isinstance(answer, str) and len(question) <= TEXT_LIMIT and len(answer) <= ANSWER_LIMIT for question, answer in raw.items()):
        raise ToolError(f"answers must map at most {ANSWERS_LIMIT} questions to answers of at most {ANSWER_LIMIT} characters")
    visible([{"question": question, "answer": answer} for question, answer in raw.items()])
    return {question.strip(): answer.strip() for question, answer in raw.items()}


def agent_id_of(payload: dict) -> str:
    """Returns:
        The optional agent_id of the subagent whose call a registration
        mirrors, by which its SUBAGENT_STOP closes it, popped from payload;
        empty when absent, as for a main agent's call or an older hook.
    """
    found = bounded(payload, "agent_id", AGENT_ID_LIMIT) if "agent_id" in payload else ""
    payload.pop("agent_id", None)
    visible({"agent_id": found})
    return found


def sent_of(payload: dict) -> str:
    """Returns:
        The optional sent of a registration, one id for every time the hook
        sends the same question, popped from payload; empty when absent, as
        an older hook sends it.
    """
    found = field(payload, "sent") if "sent" in payload else ""
    payload.pop("sent", None)
    return found


def taken_before(records: list[dict], sent: str, session: str, said: dict) -> dict | None:
    """Args:
        said: the fields of the question that a card shows.

    Returns:
        The record a question of session made the first time it was sent;
        None for one the hub never took, also for other words under a sent
        it knows, which get a card of their own.
    """
    return next((record for record in records if sent and record.get("sent") == sent and record["session"] == session and all(record.get(key) == value for key, value in said.items())), None)


def closer_of(payload: dict) -> str:
    """Args:
        payload: a registration or a close report, holding the optional
            closer, the hook's per-session token (sessions.closer_token()).

    Returns:
        The sha256 hex digest of the closer, popped from payload, the only
        form the hub keeps; empty when absent, as an older hook sends it.
    """
    if "closer" not in payload:
        return ""
    token = field(payload, "closer")
    payload.pop("closer")
    return hashlib.sha256(token.encode()).hexdigest()


def closes(record: dict, presented: str) -> bool:
    """Args:
        record: an ask or a decision.
        presented: closer_of() a close report, empty without a closer.

    Returns:
        True only when the record stores a closer digest (closer_of() of its
        registration) and presented equals it, compared in constant time.
    """
    stored = record.get("closer_digest", "")
    return bool(stored) and bool(presented) and hmac.compare_digest(stored, presented)


def ran_closes(record: dict, presented: str) -> bool:
    """Returns:
        Whether a RAN report with presented may close the record: by
        closes(), or for a record of an older hook, which stores no closer
        digest, by its call_key alone.
    """
    return closes(record, presented) or not record.get("closer_digest")
