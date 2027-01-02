from __future__ import annotations

import codecs
import json
import time
from collections.abc import Callable
from typing import NamedTuple

NEW_TOKENS = ("input_tokens", "cache_creation_input_tokens", "output_tokens")
TIMED_OUT, KILLED = 124, 137
TIME_OVER = "stopped: the signed {:g} h are over\n"
SPENT = "the agent used {} new tokens, its signed budget is {}. Only its call on this computer ended: in its box it may go on until the signed {:g} h are over; `agentbox --workspace <worktree> down` removes the box and ends it"
HOUR = 3600


class Given(NamedTuple):
    """Args:
        text: written to the program's input, which is then closed.
        heard: called with each piece of what the program writes, before a
            password prompt seals the lines the runner keeps; None when
            nobody does.
    """

    text: bytes
    heard: Callable[[bytes], None] | None


def counted(count: object) -> int:
    return count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 0


def message_of(line: str) -> tuple[str, int] | None:
    """Args:
        line: one line of the run's stream-json output.

    Returns:
        (the id of the model's message, the new tokens it took): what it read
        for the first time and what it wrote, not what the cache gave back;
        None for a line that is no such message.
    """
    try:
        event = json.loads(line)
        name, usage = event["message"]["id"], event["message"]["usage"]
        spent = sum(counted(usage[count]) for count in NEW_TOKENS if count in usage)
    except (ValueError, RecursionError, TypeError, LookupError):
        return None
    return (name, spent) if event.get("type") == "assistant" and isinstance(name, str) else None


class Bounds:
    """Args:
        limits: the signed limits, agentstart.LIMITS.
        report: called with {"output", "code", "refused"}, returns the hub's
            reply.
    """

    def __init__(self, limits: dict, report: Callable[[dict], object]) -> None:
        self.limits = limits
        self.report = report
        self.ends = time.monotonic() + limits["wall_seconds"]
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.partial = ""
        self.messages: dict[str, int] = {}
        self.spent = 0

    def heard(self, data: bytes) -> None:
        """Args:
            data: the next bytes the run wrote. Each message counts once, by
                its id, with the most it ever said of itself.
        """
        *lines, self.partial = (self.partial + self.decoder.decode(data)).split("\n")
        for name, spent in filter(None, map(message_of, lines)):
            before = self.messages.setdefault(name, 0)
            self.messages[name] = max(before, spent)
            self.spent += self.messages[name] - before

    def late(self, code: int | None) -> bool:
        """Returns:
            Whether the box ended the run for its time: with its own code, or
            with the kill a run needs that does not listen.
        """
        return code == TIMED_OUT or (code == KILLED and time.monotonic() >= self.ends)

    def __call__(self, result: dict) -> object:
        """Returns:
            The hub's reply; while the run goes on and has spent its budget
            the cancel with its reason in place of it. The last report of a
            run its box ended for the time says so.
        """
        if self.late(result["code"]):
            return self.report({**result, "output": result["output"] + TIME_OVER.format(self.limits["wall_seconds"] / HOUR)})
        reply = self.report(result)
        if result["code"] is None and not result["refused"] and self.spent > self.limits["tokens"]:
            return {"cancel": True, "why": SPENT.format(self.spent, self.limits["tokens"], self.limits["wall_seconds"] / HOUR)}
        return reply
