from __future__ import annotations

import json
import threading
from pathlib import Path

from .callers import SIGNED, UNBOUND_CALL, UNSIGNED_CALL
from .council import CHAIR_OFFICE, agent
from .errors import ToolError
from .records import read_json, write_atomic
from .signed import signing

ORDERS_FILE = "chair-orders.json"
ORDERS_KEPT = 8
ORDER = ("job", "name", "order", "proof")
CLAIM = "claim.json"
VACANT = "no readable claim names a chairman, so only the operator changes the board now"
ANOTHER = "the chair is held by {0}, not by {1}: only the chairman and the operator change the board"
UNCONFIRMED = "the operator's newest order for the chair does not give it to {0}, or the host has not carried it out: until one does, only the operator changes the board"


def holder_of(council: Path) -> str:
    """Returns:
        The agent name the claim of the chair names now, its session id for a
        session without a name, "" for a missing or unreadable claim; read
        from the file each time, so a moved office counts at once.
    """
    claim = read_json(council / CHAIR_OFFICE / CLAIM)
    if not isinstance(claim, dict):
        return ""
    session = claim.get("session")
    return agent(claim.get("name")) or (session if isinstance(session, str) else "")


class ChairOrders:
    """Args:
        file: the hub's own file with the last ORDERS_KEPT signed orders for
            the chair, oldest first, each {job, name, order, proof}.
    """

    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()

    def listed(self) -> list[dict]:
        kept = read_json(self.file)
        return [row for row in kept if isinstance(row, dict) and set(row) == set(ORDER)] if isinstance(kept, list) else []

    def keep(self, row: dict) -> None:
        with self.lock:
            write_atomic(self.file, json.dumps([*self.listed(), row][-ORDERS_KEPT:], sort_keys=True).encode("utf-8"))


class Chairman:
    def order_signed(self, proof: object, order: dict) -> bool:
        try:
            self.still_signed(proof, signing.office_item(**order))
        except (ToolError, KeyError, TypeError, ValueError, AttributeError):
            return False
        return True

    def host_name(self, session: str) -> str:
        """Returns:
            The name the host's own report gives the session, however old the
            report is, the session id without one; no claim counts, since
            every agent may write one.
        """
        report = read_json(self.agent_sessions)
        records = report.get("sessions") if isinstance(report, dict) else None
        record = records.get(session) if isinstance(records, dict) else None
        return (agent(record.get("name")) if isinstance(record, dict) else "") or session

    def keep_chair(self, job: str, orders: list[dict], proof: object) -> None:
        """Args:
            job: the id of the office job about to be queued.
            orders: its office orders, each with signing.OFFICE_KEYS.
            proof: the operator's proof.

        Raises:
            ToolError for an order for the chair the proof does not sign, now
            and for the first time.
        """
        for order in orders:
            if order["office"] == CHAIR_OFFICE:
                self.operator_proven(proof, signing.office_item(**order))
                self.chair_orders.keep({"job": job, "name": self.host_name(order["session"]), "order": order, "proof": proof})

    def carried_out(self, row: dict) -> bool:
        result = read_json(self.office_spool.results / f"{row['job']}.json")
        entries = result.get("items") if isinstance(result, dict) else None
        listed = entries if isinstance(entries, list) else []
        carried = [{name: entry.get(name) for name in signing.OFFICE_KEYS} for entry in listed if isinstance(entry, dict) and entry.get("status") == "done"]
        return row["order"] in carried

    def signed_chairman(self) -> str:
        """Returns:
            The name the operator's newest order gives the chair to; "" for
            none, for a recall, which names no session, for one the host has
            not carried out, whether it waits or failed, and for one the
            pinned passkeys no longer verify. An older order never counts
            again.
        """
        newest = next(reversed(self.chair_orders.listed()), None)
        if newest is None or not self.carried_out(newest) or not self.order_signed(newest["proof"], newest["order"]):
            return ""
        return newest["name"]

    def chair_refusal(self, caller: dict | None) -> str | None:
        """Args:
            caller: mcp_caller() of the call, past caller_gate().

        Returns:
            Why the call is not the chairman's, None when the name its key is
            bound to is the one the chair's claim names now and the one the
            operator signed for the chair.
        """
        if caller is None or caller["state"] != SIGNED:
            return UNSIGNED_CALL
        if not caller["agent"]:
            return UNBOUND_CALL
        holder = holder_of(self.council)
        if not holder:
            return VACANT
        if holder != caller["agent"]:
            return ANOTHER.format(holder, caller["agent"])
        return None if self.signed_chairman() == holder else UNCONFIRMED.format(holder)
