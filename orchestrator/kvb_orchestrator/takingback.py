from __future__ import annotations

import time

from . import pictures
from .choosing import decision_status
from .errors import Conflict, ToolError
from .fields import expect, field
from .frozen import derived
from .records import iso_epoch

WITHDRAWN = "withdrawn"
TOOL = "decision_withdraw"
AUDIT = "decision.withdrawn"
REPLACED = "replaced by decision {0}"
FOREIGN = "decision {0} is not yours: only the agent that asked it with decision_request takes it back; nothing changed"
SETTLED = "decision {0} is {1}, not pending; nothing changed"
UNDER_WAY = "decision {0} has an answer under way: read it with decision_wait; nothing changed"
OTHER_DOORS = ("hooked", "lane", "principal")


def withdrawal(record: dict) -> dict:
    """Returns:
        withdrawn_reason, withdrawn_by and withdrawn_ts (epoch seconds) of a
        card its agent took back; {} for every other one.
    """
    if record["status"] != WITHDRAWN or not record.get("withdrawn_by"):
        return {}
    return {"withdrawn_reason": record["withdrawn_reason"], "withdrawn_by": record["withdrawn_by"], "withdrawn_ts": iso_epoch(record["decided"])}


def retracted(decisions: list[dict]) -> list[dict]:
    """Returns:
        The decisions their agents took back, each with its question as title,
        as reviewing.withdrawn_rows() reads them.
    """
    return [{**record, "title": record["question"]} for record in decisions if withdrawal(record)]


def asked_by(record: dict, asker: str) -> bool:
    """Returns:
        Whether asker asked the decision with decision_request, under exactly
        this name and through none of the OTHER_DOORS.
    """
    return record["agent"] == asker and not any(record.get(door) for door in OTHER_DOORS)


def ending(reason: str, asker: str) -> dict[str, str]:
    return {"status": WITHDRAWN, "withdrawn_reason": reason, "withdrawn_by": asker}


class TakingBack:
    def own_open(self, decision_id: str, asker: str) -> None:
        """Args:
            decision_id: the decision to take back.
            asker: the name the calling session's key is bound to.

        Raises:
            ToolError unless asker asked it with decision_request (a card of
            OTHER_DOORS closes through its own door) and it still waits
            without an answer, one inside its undo window included.
        """
        record = self.decisions.get(decision_id)
        if record is None:
            raise ToolError(f"no decision {decision_id}")
        if not asked_by(record, asker):
            raise ToolError(FOREIGN.format(decision_id))
        status = decision_status(record, time.time())
        if status != "pending":
            raise ToolError(SETTLED.format(decision_id, status))
        if self.batches.holds("decision", decision_id):
            raise ToolError(UNDER_WAY.format(decision_id))

    def withdraw_own(self, decision_id: str, asker: str, reason: str) -> dict:
        """Args:
            decision_id: the decision to take back.
            asker: the name the calling session's key is bound to.
            reason: the checked one-line reason.

        Returns:
            The decision, once withdrawn with reason, asker and the time; the
            lock own_open() is asked under lets no answer in between
            (still_open()). One AUDIT row records it.
        """
        with self.decisions.changed:
            self.own_open(decision_id, asker)
            record, _ = self.decisions.decide(decision_id, ending(reason, asker))
        self.told_back(record)
        return record

    def told_back(self, record: dict) -> None:
        asker, reason = record["withdrawn_by"], record["withdrawn_reason"]
        self.audit.append(AUDIT, asker, f"decision:{record['id']}", {"by": asker, "reason": reason, "title": record["question"]})

    def put_in_place(self, fields: dict, shown: list[tuple[dict, bytes]], replaced: str) -> dict:
        """Args:
            fields: the checked fields of a new decision.
            shown: its pictures, as pictures.taken() returns them.
            replaced: the asker's own open decision it takes the place of,
                "" for none.

        Returns:
            The new decision, pending; the other one is withdrawn in the same
            write, so neither a reader nor a restart sees both or none.
        """
        with self.decisions.changed:
            if replaced:
                self.own_open(replaced, fields["agent"])
            decision_id = self.decisions.fresh()
            pictures.store(self.reviews.pages, decision_id, shown)
            decided = {replaced: ending(REPLACED.format(decision_id), fields["agent"])} if replaced else {}
            record = self.decisions.insert_for(decision_id, {**fields, "status": "pending", "choice": None, "decided": None, "created_ts": time.time()}, decided)
        if replaced:
            self.told_back(self.decisions.get(replaced))
        return record

    def still_open(self, items: list[dict]) -> None:
        """Args:
            items: the checked items of a batch about to be stored, under the
                lock of the decisions.

        Raises:
            Conflict for a decision its agent took back since the check.
        """
        for item in items:
            record = self.decisions.get(item["id"]) if item["kind"] == "decision" else None
            if record is not None and record["status"] == WITHDRAWN:
                raise Conflict({"id": item["id"], "status": WITHDRAWN})

    def batched(self, items: list[dict], proof: dict) -> dict:
        """Returns:
            The batch as stored with its undo window, once still_open().
        """
        with self.decisions.changed:
            self.still_open(items)
            return self.batches.add(items, "operator", proof, self.apply)

    def taken_back(self) -> list[dict]:
        """Returns:
            retracted() of the stored decisions, computed once per change.
        """
        return derived(self.decisions.rows(), retracted)

    def decision_withdraw(self, arguments: dict) -> dict:
        expect(arguments, ("id", "reason", "agent"))
        record = self.withdraw_own(field(arguments, "id"), field(arguments, "agent").strip(), field(arguments, "reason"))
        return {"id": record["id"], "status": record["status"], "decided": record["decided"], **withdrawal(record)}
