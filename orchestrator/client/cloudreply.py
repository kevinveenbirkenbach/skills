"""Returns:
    What the host runner does with the operator's signed answer to the
    question of one cloud agent (437): it goes below the pull request the
    list of this host names, by the means of cloudorders.
"""

from __future__ import annotations

from pathlib import Path

import cloudanswer
import cloudorders
import drain
import signing

NOT_ASKED = "refused: the list of this host names no open question of this agent with these words, or more than one"


def running(lane: dict, topic: str) -> bool:
    """Returns:
        Whether that lane is the agent of the topic, with a pull request and
        not ended.
    """
    return lane["topic"] == topic and bool(lane["pull"]) and lane["ended"] is None


def to_operator(agents: Path | None, topic: str) -> list[tuple[dict, dict]]:
    """Args:
        agents: as Desk takes it.
        topic: that of a cloud agent.

    Returns:
        (lane, question) per question of that running agent to the operator,
        from the list of this host; none without a list.
    """
    found = drain.read(agents) if agents else None
    if not isinstance(found, dict):
        return []
    lanes = [lane for lane in found["lanes"] if running(lane, topic)]
    return [(lane, question) for lane in lanes for question in lane["questions"] if question["id"] and question["to"] == cloudorders.OPERATOR.lower()]


def asked_by(item: dict, agents: Path | None) -> tuple[dict, str]:
    """Args:
        item: the signed answer refusal() let pass.
        agents: as Desk takes it.

    Returns:
        ({repo, number, topic} of the pull request, the id of the question) it
        answers, both from the list of this host and never from the hub.

    Raises:
        signing.Refused unless exactly one open question to the operator of
        that agent has the words the signature repeats.
    """
    topic, words = cloudanswer.LANE.fullmatch(item["to"]).group(1), item["text"].removeprefix(cloudanswer.CHOICE).partition(" ")[2]
    asked = [(lane, question) for lane, question in to_operator(agents, topic) if words.startswith(f"({signing.choice_question(signing.cloud_question(question))}): ")]
    if len(asked) != 1:
        raise signing.Refused(NOT_ASKED)
    ((lane, question),) = asked
    return {"repo": lane["repository"], "number": lane["pull"]["number"], "topic": topic}, question["id"]


def send_reply(job: dict, desk: cloudorders.Desk, report: cloudorders.Report) -> None:
    """Args:
        job: a claimed answer refusal() let pass, sent word for word as it
            was signed.
        report: as send_order() takes it.

    Raises:
        signing.Refused as asked_by() does and for words that hold a secret.
    """
    text, sender = job["item"]["text"], cloudorders.mailer()
    if sender is None:
        raise signing.Refused(f"refused: {cloudorders.NO_SENDER}")
    target, question = asked_by(job["item"], desk.agents)
    cloudorders.kept_back(text, sender)
    words = {"kind": "answer", "sender": cloudorders.OPERATOR, "text": text, "answers": question}
    delivery = cloudorders.Delivery([target], lambda: False, report)
    delivery.deliver([cloudorders.mail_of(target, sender.signed_body("answer", text, question), words)], cloudorders.order_poster(desk, sender, delivery, False))
    delivery.end()
