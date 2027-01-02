"""The card of a sign-off, and the proof that the operator answered it.

Returns:
    The card recommends nothing, so no stored rule answers it: it takes the
    operator's own click.
"""

from __future__ import annotations

import re
from pathlib import Path

import holdings
import record

sessiondoor = holdings.sibling("kvb-org-organize/scripts/parts/sessiondoor.py")

SIGN_OFF, NOT_NOW = "Sign off", "Not now"
CHOICE = re.compile(r"Choice for decision [0-9a-f]{16} (.*)")
QUESTION_SHOWN = 200
REREAD = "waived"
HUB_SECONDS = 15
PROCESSES = Path("/proc/self/stat")
SAME_AGAIN = "this says nothing against the signed answer, so ask for no second card: run the same signoff.py start once more"
FINISH_AGAIN = "run signoff.py finish once more"
NAMELESS = (-32001, -32003, -32005)
UNCHECKED = re.compile(r"\[Errno |the radio's ")


def order_line(agent: str, successor: str) -> str:
    return f"Sign {agent} off for good, with {successor} as successor?"


def order_card(agent: str, successor: str) -> dict:
    return {"tool": "decision_request", "arguments": {
        "question": f"{order_line(agent, successor)}\nTakes away: {agent} and its name in the hub. Every open point goes to a new owner first.",
        "options": [
            {"label": SIGN_OFF, "description": f"{successor} takes over, everybody is told, and {agent} ends its work."},
            {"label": NOT_NOW, "description": f"Nothing changes and {agent} goes on."},
        ],
        "recommended": "",
    }}


def reachable(agent: str) -> None:
    """Raises:
        Refused: this system can never lead a step to the door of its session.
    """
    if not PROCESSES.is_file():
        raise record.Refused(f"{PROCESSES} cannot be read here, and only it leads to the door of this session: a sign-off works on Linux only. Ask for no card: "
                             f"tell the operator that {agent} cannot sign off on this machine, and hand your work over with the skill kvb-agent-suspend")


def asked_hub(arguments: dict, again: str) -> object:
    """Args:
        arguments: those of the hub's tool operator_message.
        again: the next step once the door can be reached.

    Returns:
        What the hub answered over the session's own door.

    Raises:
        Refused: the door is out of reach or gave no answer.
    """
    reachable(arguments["to"])
    path = sessiondoor.door()
    if path is None:
        raise record.Refused(f"the door of this session to the hub is out of reach: this shell runs in a sandbox or outside its session; {again}, from a shell of this session outside the sandbox")
    try:
        return sessiondoor.checked(path, arguments, HUB_SECONDS)
    except (OSError, ValueError) as error:
        raise record.Refused(f"the hub proxy of this session at {path} gave no answer: {error}; {again}") from error


def unconfirmed(data: object, answer: str) -> str:
    """Args:
        data: what asked_hub() gave for the operator's answer.

    Returns:
        Why it does not confirm the answer, in the words of the hub where it
        gave any; "" once it does.
    """
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict):
        error = data.get("error") if isinstance(data, dict) else None
        return str(error.get("message")) if isinstance(error, dict) else "its answer has another form"
    proof = result.get("structuredContent")
    if result.get("isError") or not isinstance(proof, dict):
        content = result.get("content")
        return str(content[0].get("text")) if content else "its answer has another form"
    if proof.get("match") is not True:
        return str(proof.get("reason"))
    return "" if " ".join(str(proof.get("text")).split()) == " ".join(answer.split()) else "the operator signed another text"


def name_first(data: object, agent: str) -> str:
    """Returns:
        What comes before the next try: the name, where the hub refused the
        session itself and not the question.
    """
    error = data.get("error") if isinstance(data, dict) else None
    nameless = isinstance(error, dict) and error.get("code") in NAMELESS
    return f"take the name {agent} again with the hub tool caller_bind and wait until the operator signed it, then " if nameless else ""


def signed(order: dict, agent: str) -> bool:
    """Args:
        order: one of record.standing_orders().
        agent: the name the calling session is bound to, as it began.

    Returns:
        Whether the hub holds exactly this text under this id, signed by the
        operator for the agent. An answer to REREAD without an error says
        so, however old the message is, and the check spends nothing.

    Raises:
        Refused: the hub gave no verdict, so nobody can say now.
    """
    data = asked_hub({"id": order["id"], "text": order["text"], "to": agent, "purpose": REREAD}, FINISH_AGAIN)
    why = unconfirmed(data, order["text"])
    result = data.get("result") if isinstance(data, dict) else None
    if isinstance(result, dict):
        proof = result.get("structuredContent")
        if isinstance(proof, dict) and proof.get("id") == order["id"]:
            return True
        if result.get("isError") is True and not UNCHECKED.match(why):
            return False
    raise record.Refused(f"nobody can say now whether the operator signed message {order['id']}, so no page is written; the hub says: {holdings.untrusted.escaped(why)}; {name_first(data, agent)}{FINISH_AGAIN}")


def ordered(message: str, answer: str, agent: str, successor: str) -> None:
    """Args:
        message: the id of the operator's message.
        answer: its text, which the agent spent before with its own call of
            operator_message, purpose waive.
        agent: the name the calling session is bound to.

    Raises:
        Refused: nobody can say now that the operator signed exactly this
            order, or he did not.
    """
    question = " ".join(order_card(agent, successor)["arguments"]["question"].split())[:QUESTION_SHOWN]
    asked = CHOICE.fullmatch(" ".join(answer.split()))
    if asked is None or asked.group(1) != f"({question}): {SIGN_OFF}":
        raise record.Refused(f"missing: the operator's signed answer \"{SIGN_OFF}\" to \"{order_line(agent, successor)}\"; run signoff.py propose, call operator_message with the id and text of the answer and purpose waive, "
                             "then run signoff.py start --message <id> --answer \"<text>\" in the same session")
    why = unconfirmed(asked_hub({"id": message, "text": answer, "to": agent, "purpose": REREAD}, SAME_AGAIN), answer)
    if why:
        raise record.Refused(f"the hub does not confirm the signed answer \"{SIGN_OFF}\": {holdings.untrusted.escaped(why)}; call operator_message with its id and text and purpose waive, then run the same signoff.py start again; "
                             "only for an answer the operator never signed, or one older than a day, run signoff.py propose")
