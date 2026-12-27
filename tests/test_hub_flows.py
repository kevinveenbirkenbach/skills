from __future__ import annotations

import json
import unittest

from hub_case import HubCase
from hub_support import key
from kvb_orchestrator import flows

REPO = "/home/operator-example-01/Repositories/github.com/example/core"


def change(action: str, source: str, target: str) -> dict:
    return {"action": action, "repo": REPO, "from": source, "to": target}


class TestFlowsHub(HubCase):
    def signed(self, fields: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/flows/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/flows", {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def edges(self) -> list[tuple[str, str]]:
        status, _, body = self.get("/api/flows")
        self.assertEqual(status, 200, body)
        return [(edge["from"], edge["to"]) for edge in json.loads(body)["edges"]]

    def test_a_signed_add_is_listed_with_its_result_fields_and_a_signed_remove_drops_it(self):
        signer = self.pin()
        status, body = self.signed(change("add", "iam", "store"), signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["edge"]["by"], "operator")
        status, _, body = self.get("/api/flows")
        listed = json.loads(body)
        self.assertEqual(listed["results"], list(flows.RESULTS))
        self.assertEqual({key: listed["edges"][0][key] for key in ("repo", "from", "to", "last_run", "result", "reason", "files", "behind")},
                         {"repo": REPO, "from": "iam", "to": "store", "last_run": None, "result": None, "reason": None, "files": [], "behind": None})
        status, body = self.signed(change("remove", "iam", "store"), signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.edges(), [])

    def test_negative_control_an_unsigned_a_foreign_or_another_changes_signature_stores_nothing(self):
        signer = self.pin()
        status, _, body = self.post_json("/api/flows", {**change("add", "iam", "store"), "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"not signed", body)
        status, body = self.signed(change("add", "iam", "store"), key(-8, "stranger"))
        self.assertEqual(status, 400, body)
        status, _, body = self.post_json("/api/flows/sign", change("add", "iam", "store"), self.guard(self.host))
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/flows", {**change("add", "iam", "ha"), "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        status, _, body = self.post_json("/api/flows/sign", change("add", "iam", "store"), {"Host": self.host})
        self.assertEqual(status, 403, body)
        self.assertEqual(self.edges(), [])

    def test_a_cycle_a_self_edge_and_a_duplicate_are_refused_before_signing(self):
        signer = self.pin()
        for source, target in (("iam", "store"), ("store", "further")):
            self.assertEqual(self.signed(change("add", source, target), signer)[0], 200)
        for fields in (change("add", "further", "iam"), change("add", "iam", "iam"), change("add", "iam", "store"), change("remove", "iam", "further")):
            with self.subTest(fields=json.dumps(fields)):
                status, _, body = self.post_json("/api/flows/sign", fields, self.guard(self.host))
                self.assertEqual(status, 409, body)
                self.assertIn("reason", json.loads(body))
        status, _, body = self.post_json("/api/flows/sign", change("add", "a b", "c"), self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.edges(), [("iam", "store"), ("store", "further")])

    def test_a_signed_run_now_spools_one_job_for_the_host_unit(self):
        signer = self.pin()
        self.signed(change("add", "iam", "store"), signer)
        status, body = self.signed(change("run", "iam", "store"), signer)
        self.assertEqual(status, 200, body)
        jobs = list((self.state / flows.FLOWS_SPOOL / "jobs").glob("*.json"))
        self.assertEqual(len(jobs), 1)
        job = json.loads(jobs[0].read_text(encoding="utf-8"))
        self.assertEqual((job["edge"], job["item"]), (json.loads(body)["edge"]["id"], flows.item("run", REPO, "iam", "store")))


if __name__ == "__main__":
    unittest.main()
