from __future__ import annotations

import secrets
import time

from .errors import Conflict, ToolError
from .fields import decode, expect
from .flows import KIND, RESULTS, NewEdge, Refused, item, item_problem, refusal
from .signed import signing

FLOWS_ROUTE = "/api/flows"
FLOWS_SIGN = "/api/flows/sign"
FLOW_ACTIONS = {FLOWS_SIGN: "sign_flow", FLOWS_ROUTE: "change_flow"}
FLOW_FIELDS = ("action", "repo", "from", "to")
TITLES = {"add": "Flow added", "remove": "Flow removed", "run": "Flow run requested"}


class Flowing:
    def flows_view(self) -> dict:
        """Returns:
            {edges, results}: every edge as Flows.listed() gives it and the
            results an edge's last run may hold.
        """
        return {"edges": self.flows.listed(), "results": list(RESULTS)}

    def flow_change(self, payload: dict) -> dict:
        """Returns:
            The signed item of the change payload names, once it is well
            formed and, for add, refusal() lets it in, for remove and run,
            it names a stored edge; Conflict with the reason otherwise, so
            nothing reaches a signature that the store would refuse.
        """
        change = item(*(payload[key] for key in FLOW_FIELDS))
        problem = item_problem(change) or signing.encoding_problem(change, KIND) or signing.hidden_problem(change, KIND)
        if problem:
            raise ToolError(f"flow: {problem}")
        edges = self.flows.listed()
        if change["action"] == "add":
            refused = refusal(edges, change["repo"], change["from"], change["to"])
            if refused:
                raise Conflict({"reason": refused})
        elif not any((edge["repo"], edge["from"], edge["to"]) == (change["repo"], change["from"], change["to"]) for edge in edges):
            raise Conflict({"reason": f"{change['from']} does not flow into {change['to']} in {change['repo']}"})
        return change

    def sign_flow(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, FLOW_FIELDS)
        return self.challenge_for([self.flow_change(payload)])

    def change_flow(self, body: bytes) -> dict:
        """Args:
            body: {action, repo, from, to, proof}: add or remove the edge
                from -> to of repo, or run it now, and the proof over
                flows.item() of exactly that change.

        Returns:
            {action, edge}: the edge added, removed or queued for a run on
            the host, only once a pinned key signed exactly this change, used
            here for the first time.
        """
        payload = decode(body)
        expect(payload, (*FLOW_FIELDS, "proof"))
        change = self.flow_change(payload)
        proof = self.operator_proven(payload["proof"], change)
        try:
            if change["action"] == "add":
                edge = self.flows.add(NewEdge(repo=change["repo"], source=change["from"], target=change["to"], added_by="operator", proof=proof, now=time.time()))
            elif change["action"] == "remove":
                edge = self.flows.remove(change["repo"], change["from"], change["to"])
            else:
                edge = self.flows.find(change["repo"], change["from"], change["to"])
                if edge is None:
                    raise Refused(f"{change['from']} no longer flows into {change['to']}")
                self.flow_spool.put(secrets.token_hex(8), {"edge": edge["id"], "item": change, "proof": proof})
        except Refused as error:
            raise Conflict({"reason": str(error)}) from None
        self.log.add({"kind": "approval", "title": TITLES[change["action"]], "text": f"{change['from']} -> {change['to']}", "ref": {"flow": edge["id"], "repo": change["repo"]}})
        return {"action": change["action"], "edge": edge}
