"""Args:
    The door of decision_request for agents (requirement 457): a card that is
    hard to read is named to its agent for the days of cardrules.grace() after
    this hub first started with the rules, and refused afterwards; a second
    card on a pull request or a requirement is refused until its agent names
    the first one.

Returns:
    CardGate.gated_decision(), and RulesSince, the moment the rules came.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .cardrules import faults, grace
from .cardsubjects import subjects, twins
from .errors import ToolError
from .multichoice import multi_of
from .records import read_json, write_atomic
from .register import REGISTER, operator_rows, read_register

RULES_FILE = "card-rules.json"
ALSO_LIMIT = 20
TWINS_SHOWN = 5


class RulesSince:
    """Args:
        path: the file in the hub's state folder that holds the moment; a hub
            that finds none writes the one of its start.
    """

    def __init__(self, path: Path) -> None:
        held = read_json(path)
        kept = held.get("since") if isinstance(held, dict) else None
        self.at = float(kept) if isinstance(kept, int | float) and not isinstance(kept, bool) else time.time()
        if kept != self.at:
            write_atomic(path, json.dumps({"since": self.at}).encode("utf-8"))


def also_of(arguments: dict) -> list[str]:
    if "also" not in arguments:
        return []
    also = arguments["also"]
    if not isinstance(also, list) or len(also) > ALSO_LIMIT or not all(isinstance(card, str) and card for card in also):
        raise ToolError(f"also must be a list of at most {ALSO_LIMIT} card ids")
    return also


def drawn(arguments: dict) -> tuple[str, list[dict]]:
    """Returns:
        The question and the options as far as they are texts; what is none is
        refused by decision_request() itself.
    """
    question, options = arguments.get("question"), arguments.get("options")
    whole = [option for option in options if isinstance(option, dict) and all(isinstance(option.get(name), str) for name in ("label", "description"))] if isinstance(options, list) else []
    return question if isinstance(question, str) else "", whole


def named(card: dict) -> str:
    return f"{card['id']} ({card['state']}{', of ' + card['agent'] if card['agent'] else ''}): {card['title']}"


class CardGate:
    def unread_twins(self, arguments: dict, also: list[str], now: float) -> list[dict]:
        """Returns:
            The twins() of a new card its agent has to read first: each open
            one it did not name in also, and the answered ones while it named
            none at all; never the one it replaces.
        """
        question, options = drawn(arguments)
        about = subjects(question, options, "multi" in arguments and multi_of(arguments))
        if not about:
            return []
        found = [card for card in twins(about, self.decisions.listed(), operator_rows(read_register(self.council / REGISTER)), now) if card["id"] != arguments.get("replaces")]
        told = any(card["id"] in also for card in found)
        return [card for card in found if card["id"] not in also and (card["state"] == "open" or not told)]

    def gated_decision(self, arguments: dict) -> dict:
        """Args:
            arguments: those of decision_request() and, optional, also, the
                ids of the cards on the same subject its agent has read.

        Returns:
            decision_request() of the card; with faults and refused_from (epoch
            seconds) while a card with faults still goes through.
        """
        also, now, until = also_of(arguments), time.time(), grace(self.rules_since.at)
        wrong = faults(*drawn(arguments))
        if wrong and now >= until:
            raise ToolError(f"the card is hard to read: {'; '.join(wrong)}. Nothing was asked: repair it and send it again")
        unread = self.unread_twins(arguments, also, now)
        if unread:
            others = "; ".join(map(named, unread[:TWINS_SHOWN]))
            raise ToolError(f"{unread[0]['subject']} already has a card: {others}. Nothing was asked: read it, and when yours still adds something, send it again with also {json.dumps([card['id'] for card in unread])}, or with replaces when that open card is your own")
        answer = self.decision_request({name: value for name, value in arguments.items() if name != "also"}, "")
        return {**answer, **({"faults": wrong, "refused_from": int(until)} if wrong else {})}
