from __future__ import annotations

import time

from .choosing import decision_status
from .council import agent as radio_name
from .errors import Conflict, ToolError
from .fields import decode, expect, field
from .frozen import derived
from .handover import (
    SOURCES,
    add_args,
    handed_row,
    handover_item,
    latest_handed,
    signed_parts,
)
from .multichoice import bound_rows
from .records import stamp
from .register import adder
from .signed import ask_signed, review_signed, signing
from .skill_scripts import OPERATOR_SCRIPT


def retry_source(raw: object) -> tuple[str, str]:
    """Args:
        raw: the page's {"card"}: the approved card whose handed row failed,
            for a multi decision its progresscards.faced_id().

    Returns:
        (the card id "<kind>:<id>" of a SOURCES kind, the row task the card
        id names after it, "" for none).

    Raises:
        ToolError for a card of no SOURCES kind.
    """
    if not isinstance(raw, dict):
        raise ToolError("a retry names its card")
    expect(raw, ("card", *(("proof",) if "proof" in raw else ())))
    kind, _, ident = raw["card"].partition(":") if isinstance(raw["card"], str) else ("", "", "")
    if kind not in SOURCES:
        raise ToolError(f"card must be a {' or '.join(SOURCES)} card")
    ident, _, task = ident.partition(":")
    return f"{kind}:{field({'id': ident}, 'id')}", task


def failed_job(job: dict | None, source: str) -> bool:
    """Returns:
        Whether job, a row's latest handover job, failed after source handed
        the row over.
    """
    return job is not None and job["source"] == source and job["status"] == "failed"


def withheld(kind_name: str, record: dict) -> bool:
    """Args:
        kind_name: ask, review or decision.
        record: the request a stored rule may grant.

    Returns:
        Whether the request stays for the operator's own signature: a
        decision with an option that binds a row (383), or a commit or raw
        ask (signing.commit_ask()).
    """
    if kind_name == "decision":
        return any(option.get("row") for option in record.get("options", []))
    return kind_name == "ask" and signing.commit_ask(ask_signed(record))


def settle_rank(item: dict) -> int:
    """Returns:
        Where apply() settles item: a review first, then the row its
        approval hands over, then every other item, then the other operator
        rows; a handed commit row thus queues while its signature is fresh,
        never behind slow decision answers, and no row's job starts before
        the reviews its verify steps check are decided.
    """
    if item["kind"] == "review":
        return 0
    if item["kind"] != "operator":
        return 2
    return 1 if str(item.get("handover", "")).startswith("review:") else 3


def rehanded(item: dict, handed: list[dict]) -> bool:
    """Args:
        item: a checked inbox item.
        handed: the handover_item() list of the same batch.

    Returns:
        Whether item approves exactly the row a re-approved review hands
        over again (Re-approve and run of a lapsed commit row): an operator
        row without label or payload binding whose signed item equals that
        handover's, which then adds and runs it; a row whose signed item
        differs stays and is refused as a second approval of the row.
    """
    return item["kind"] == "operator" and item["verb"] == "approve" and not item["label"] and not item.get("bound") and any(each["id"] == item["id"] and each["signed"] == item["signed"] for each in handed)


class Handing:
    def handed_reviews(self, items: list[dict]) -> list[dict]:
        """Returns:
            The handover_item() of every approved review with a row.
        """
        return [handover_item(f"review:{record['id']}", record["row"]) for item in items if item["kind"] == "review" and item["verb"] == "approve" and (record := self.reviews.get(item["id"])) and record.get("row")]

    def handed_decisions(self, items: list[dict]) -> list[dict]:
        """Returns:
            The handover_item() of the row of every picked option that binds
            one, of every approved decision, in option order (bound_rows()).
        """
        picked = [item for item in items if item["kind"] == "decision" and item["verb"] == "approve" and item["note"] is None]
        return [handover_item(f"decision:{item['id']}", spec) for item in picked for spec in bound_rows(self.decisions.get(item["id"]), item["label"])]

    def handed_items(self, items: list[dict]) -> list[dict]:
        """Returns:
            The handover_item() of every approved review with a row and of
            every approved decision with an option that binds one.
        """
        return self.handed_reviews(items) + self.handed_decisions(items)

    def review_rows(self) -> list[tuple[str, dict]]:
        """Returns:
            (agent, row_spec()) of each pending review with a row that the
            operator did not dismiss.
        """
        hidden = self.hidden_refs()
        return [(review.get("agent"), review["row"]) for review in self.reviews.pending() if review.get("row") and not self.review_hidden(hidden, review["id"])]

    def choice_rows(self, inbox: list[dict]) -> list[tuple[str, dict]]:
        """Returns:
            (agent, row_spec()) of each option with a row of the choices the
            inbox lists and the operator did not snooze.
        """
        choices = [self.decisions.get(item["id"]) or {} for item in inbox if item["kind"] == "decision" and not item["until"]]
        return [(choice.get("agent"), option["row"]) for choice in choices for option in choice.get("options", []) if option.get("row")]

    def replaced_rows(self, tasks: dict[str, dict], inbox: list[dict]) -> set[str]:
        """Args:
            tasks: the register.
            inbox: the inbox items, which leave out a dismissed request and
                an expired choice and name when a snoozed one is back.

        Returns:
            The task of each row that a review or choice the deck lists, or a
            release in its undo window holds, hands over again for the agent
            that added it (419), none with a queued or running job: that card
            alone starts it, and checked() refuses a release that also
            approves the row's own card. Another agent's request never hides
            a row.
        """
        offered = {(radio_name(agent), handed_row(spec, "")["task"]) for agent, spec in self.review_rows() + self.choice_rows(inbox) if agent}
        return {task for agent, task in offered if task in tasks and adder(tasks[task]) == agent} - self.open_jobs()

    def hand_over(self, item: dict, proof: dict | None) -> str:
        """Returns:
            The outcome of a handover_item() (173, 383): its review must be
            approved by now, or its decision decided with the option that
            binds exactly the signed row, never an expired one (a release
            already leaves out a row whose job runs or waits); then
            operator.py add creates the row under the requesting agent with
            the handover marker, which refuses another adder's open row, and
            the runner gets it with the same proof.
        """
        kind_name = item["handover"].partition(":")[0]
        record, specs = self.handed_source(item["handover"])
        spec = next((spec for spec in specs if handover_item(item["handover"], spec)["signed"] == item["signed"]), None)
        if spec is None:
            return f"refused: its {kind_name} is not approved with this row"
        done = self.scripts.run(OPERATOR_SCRIPT, add_args(spec, item["handover"], record.get("agent", ""), record.get("agent_session", ""), False))
        if done["code"] != 0:
            return f"failed: operator.py add: {done['stderr'].strip()[-300:]}"
        return self.queue_job(item, proof)

    def handed_source(self, source: str) -> tuple[dict | None, list[dict]]:
        """Args:
            source: a card id of SOURCES.

        Returns:
            (record, row_spec() list): the row of an approved review, or the
            rows of the options a decided decision picked (bound_rows());
            (record or None, []) for any other.
        """
        kind_name, _, source_id = source.partition(":")
        if kind_name == "review":
            review = self.reviews.get(source_id)
            return review, [review["row"]] if review is not None and review["status"] == "approved" and review.get("row") else []
        if kind_name != "decision":
            return None, []
        decision = self.decisions.get(source_id)
        if decision is None or decision.get("hooked") or decision_status(decision, time.time()) != "decided" or not isinstance(decision.get("choice"), str):
            return decision, []
        return decision, bound_rows(decision, decision["choice"])

    def retried(self, raw: object) -> tuple[dict, list[dict], dict]:
        """Args:
            raw: the page's {"card"}: the approved card whose handed row
                failed.

        Returns:
            (handover_item(), the items a Retry signs: the review again for
            a commit card, as approval.py commit consumed its first
            approval, and the row; the failed job), of a multi decision for
            the row its card id names, else its first picked row that failed.

        Raises:
            ToolError for a card of no SOURCES kind and for a review whose
            diff the hub cannot show any more; Conflict while no row of it
            failed or each failed one runs.
        """
        source, task = retry_source(raw)
        record, specs = self.handed_source(source)
        if not specs:
            raise Conflict({"id": source, "status": "not approved"})
        handed, running = derived(self.jobs.rows(), latest_handed), self.open_jobs()
        items = [item for item in (handover_item(source, spec) for spec in specs) if task in ("", item["id"]) and item["id"] not in running]
        item = next((item for item in items if failed_job(handed.get(item["id"]), source)), None)
        if item is None:
            raise Conflict({"id": source, "status": "not failed"})
        return item, self.approved_again(source, record) + signed_parts(item), handed[item["id"]]

    def approved_again(self, source: str, record: dict) -> list[dict]:
        """Args:
            source: the card id a Retry names, record what it stands for.

        Returns:
            The item of a review, which the Retry approves once more; none
            for a decision.

        Raises:
            ToolError for a review whose diff the hub cannot show any more.
        """
        if not source.startswith("review:"):
            return []
        self.drawn("review", record)
        return [review_signed(record)]

    def sign_retry(self, body: bytes) -> dict:
        """Returns:
            challenge_for() over the items retried() names.
        """
        return self.challenge_for(self.retried(decode(body))[1])

    def retry_run(self, body: bytes) -> dict:
        """Args:
            body: {"card", "proof"}: a new passkey signature over retried()'s
                items; the proof of the failed run is refused.

        Returns:
            {"card", "outcome"}: once operator_proven() verified the new
            proof over the first item it signs (a commit card's review, a
            decision card's row), a commit card's review approved again
            under it, then hand_over() of its row.
        """
        payload = decode(body)
        item, signed, job = self.retried(payload)
        if "proof" not in payload:
            raise ToolError("a retry needs a new passkey signature")
        proof = self.covered(payload["proof"], signed, time.time())
        if (job.get("proof") or {}).get("payload") == proof["payload"]:
            raise ToolError("a retry is a new action: sign it again, the first signature is never replayed")
        kind_name, _, source_id = item["handover"].partition(":")
        self.operator_proven(proof, signed[0])
        if kind_name == "review":
            self.reviews.transition(source_id, "approved", {"proof": proof, "decided": stamp()})
        outcome = self.hand_over(item, proof)
        self.log.add({"kind": "approval", "title": f"Retry: {item['title']}", "text": outcome, "ref": {"kind": "operator", "id": item["id"], "verb": "retry", "source": item["handover"], "outcome": outcome}})
        return {"card": item["handover"], "outcome": outcome}
