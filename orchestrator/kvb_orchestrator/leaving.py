"""An agent that signs off gives its name back (requirement 506)."""

from __future__ import annotations

import time
from collections.abc import Collection

from .callers import BIND_TOOL, SIGNED, UNBOUND_CALL, UNSIGNED_CALL
from .errors import ToolError
from .fields import expect
from .rebinding import CALLER_SECONDS, alike, shown

LEAVE_TOOL = "caller_leave"
LEFT = (f"the name {{0}} left the hub with the sign-off of its agent, so this session key is never taken again: the window can be closed; "
        f"do not ask for a name unless the operator left the window open, then call {BIND_TOOL}")


def leave_tool() -> dict:
    """Returns:
        The tool as tools/list shows it.
    """
    return {
        "name": LEAVE_TOOL,
        "description": "Give back the name this session is bound to, as the last step of kvb-agent-signoff. The binding ends at once and the session asks for no name again. It takes no argument: only a session itself can leave.",
        "inputSchema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    }


class Leaving:
    def keys_of(self, name: str, before: float) -> list[str]:
        """Returns:
            The fingerprints of the session keys bound to the name now, of
            those the operator bound to it up to that second: a signed order
            carries no finer time.
        """
        return [shown(row["key"]) for row in self.caller_desk.listed(time.time(), True) if alike(row["agent"]) == alike(name) and int(row["since"]) <= before]

    def end_name(self, name: str, keys: Collection[str]) -> int:
        """Args:
            name: an agent that ends for good.
            keys: keys_of() it at the moment its end was asked for: a session
                that took the name later keeps it.

        Returns:
            How many of them were still bound to it. Each is refused from now
            on, so its proxy asks for no name by itself; the session and its
            window stay as they are.
        """
        now = time.time()
        bound = [row for row in self.caller_desk.listed(now, True) if alike(row["agent"]) == alike(name) and shown(row["key"]) in keys]
        for row in bound:
            fingerprint = shown(row["key"])
            self.caller_desk.holds.hold(row["key"], LEFT.format(name), row["since"] + CALLER_SECONDS, now)
            self.caller_desk.unbind(fingerprint)
            self.log.add({"kind": "approval", "title": f"Signed off: {name}", "text": f"session key {fingerprint} gave the name back", "ref": {"caller": fingerprint}})
        return len(bound)

    def caller_leave(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: none.
            caller: mcp_caller() of the call, past caller_gate().

        Returns:
            {"left": the name the caller's key was bound to}.
        """
        expect(arguments, ())
        if caller is None or caller["state"] != SIGNED:
            raise ToolError(UNSIGNED_CALL)
        if not caller["agent"]:
            raise ToolError(UNBOUND_CALL)
        self.end_name(caller["agent"], self.keys_of(caller["agent"], time.time()))
        return {"left": caller["agent"]}
