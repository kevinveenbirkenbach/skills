from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
import unittest
import unittest.mock

from hub_case import HubCase
from hub_support import HUB, runner, signing, verifier
from kvb_orchestrator import batches

COMMAND = "echo cleaned"
SHA = hashlib.sha256(COMMAND.encode()).hexdigest()
TASK = "operator/clean"
PROBE = r"""
const S = require(process.argv[1]);
const [shown, needs] = JSON.parse(process.argv[2]);
const row = (need) => ({...shown, need_gb: need});
const signed = (need) => S.subject(row(need), {verb: "approve", label: ""});
console.log(JSON.stringify({
  signed: needs.map(signed), sent: needs.map((need) => S.needEntry(row(need))), notes: needs.map((need) => S.needNote(row(need))),
  same: needs.map((need) => S.differs(row(need), row(need), shown.sha256, "")), other: S.differs(row(5), row(0), shown.sha256, ""), none: S.differs(row(null), row(0), shown.sha256, ""),
  unseen: S.unrendered([signed(0)], [shown.command, shown.directory]), seen: S.unrendered([signed(0)], [shown.command, shown.directory, "0 GB"]),
}));
"""


class TestStatedNeed(HubCase):
    def stating(self, need: int | None) -> None:
        row = {"title": COMMAND, "workdir": str(self.outside), "description": "free the disk", "check": "manual", "status": "queued", "roles": {}, "queue_kind": "operator"}
        self.write_council({"rasci.json": {TASK: row if need is None else {**row, "need_gb": need}}})

    def shown(self) -> dict:
        return next(item for item in self.snapshot()["inbox"] if item["id"] == TASK)

    def refused(self, entry: dict) -> int:
        return self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))[0]

    def test_an_approval_that_names_another_need_than_the_row_states_is_refused(self):
        self.pin()
        bare = self.entry("operator", TASK, "", SHA)
        for stated, sent in ((0, None), (0, 5), (None, 0), (5, 0)):
            with self.subTest(stated=stated, sent=sent):
                self.stating(stated)
                self.assertEqual(self.shown()["need_gb"], stated)
                self.assertEqual(self.refused(bare if sent is None else {**bare, "need_gb": sent}), 409)
        self.assertEqual(self.refused({**bare, "need_gb": 5}), 200)

    def test_the_approval_signs_the_need_and_the_runner_refuses_the_job_with_another(self):
        self.stating(0)
        signer, entry = self.pin(), {**self.entry("operator", TASK, "", SHA), "need_gb": 0}
        item = {**signing.operator_item(TASK, COMMAND, str(self.outside)), "need": "0 GB"}
        self.assertIn(signing.item_hash(item), self.prepare([entry])["payload"]["items"])
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.settle(lambda: self.runner_jobs() != [])
        job = self.runner_jobs()[0]
        self.assertEqual(job["need_gb"], 0)
        trust = [verifier.Trust(approvers=self.approvers, replay=self.replay / f"{name}.json", origin=self.origin) for name in ("lower", "none", "same")]
        without = {key: value for key, value in job.items() if key != "need_gb"}
        for changed, one in (({**job, "need_gb": 5}, trust[0]), (without, trust[1])):
            self.assertIn("does not list this item", runner.refusal(changed, one, time.time()))
        self.assertIsNone(runner.refusal(job, trust[2], time.time()))

    def test_a_row_added_again_with_another_need_after_the_click_never_becomes_a_job(self):
        self.stating(None)
        signer, entry = self.pin(), self.entry("operator", TASK, "", SHA)
        with unittest.mock.patch.object(batches, "UNDO", 1.0):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.stating(0)
            self.drained()
        self.assertEqual(self.runner_jobs(), [])

    def test_the_match_card_carries_the_need_of_its_row(self):
        for need in (0, None):
            with self.subTest(need=need):
                self.stating(need)
                status, _, body = self.call("GET", "/api/match", None, self.guard(self.host))
                self.assertEqual(status, 200, body)
                self.assertEqual([card["need_gb"] for card in json.loads(body)["cards"] if card["id"] == f"operator:{TASK}"], [need])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPage(unittest.TestCase):
    def test_the_page_signs_and_sends_the_need_it_shows_and_refuses_a_card_that_showed_another(self):
        shown = {"kind": "operator", "id": TASK, "command": COMMAND, "directory": "/r", "agent": "LIM", "check": "manual", "sha256": SHA}
        done = subprocess.run(["node", "-e", PROBE, str(HUB / "templates" / "signitems.js"), json.dumps([shown, [0, 5, None]])], capture_output=True, text=True, timeout=60, check=True)
        seen, item = json.loads(done.stdout), signing.operator_item(TASK, COMMAND, "/r")
        self.assertEqual(seen["signed"], [{**item, "need": "0 GB"}, {**item, "need": "5 GB"}, item])
        self.assertEqual(seen["sent"], [{"need_gb": 0}, {"need_gb": 5}, {}])
        self.assertEqual(seen["notes"], ["of disk stated: a full disk does not hold it back", "of disk stated", ""])
        self.assertEqual((seen["same"], seen["other"], seen["none"]), (["", "", ""], "need_gb", "need_gb"))
        self.assertEqual((seen["unseen"], seen["seen"]), (["0 GB"], []))


if __name__ == "__main__":
    unittest.main()
