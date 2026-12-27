from __future__ import annotations

import importlib.util
import json
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path

from hub_support import HUB, ORIGIN, key, signing, verifier

SPEC = importlib.util.spec_from_file_location("kvb_orchestrator_master_runner", HUB / "client" / "master.py")
host = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(host)
FAKE_MASTER = """import json, sys
from pathlib import Path
Path(__file__).with_name("argv.json").write_text(json.dumps(sys.argv[1:]))
ids = [sys.argv[i + 1] for i, part in enumerate(sys.argv) if part == "--id"]
print(json.dumps([{"id": item, "status": "done", "reason": ""} for item in ids]))
"""
FIRST, SECOND = {"id": "a" * 16, "fingerprint": "1" * 64}, {"id": "b" * 16, "fingerprint": "2" * 64}


class TestMasterExecutor(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.jobs, self.results = base / "jobs", base / "results"
        self.jobs.mkdir(mode=0o700)
        self.results.mkdir(mode=0o700)
        self.fake = base / "master.py"
        self.fake.write_text(FAKE_MASTER, encoding="utf-8")
        approvers = base / "approvers.json"
        self.trust = verifier.Trust(approvers=approvers, replay=base / "replay.json", origin=ORIGIN)
        self.signer = key(-7, "main")
        self.signer.pin(approvers, ORIGIN)

    def proof(self, items: list[dict]) -> dict:
        hashes = [signing.item_hash(signing.master_item(item["id"], item["fingerprint"])) for item in items]
        return self.signer.proof(signing.approval_payload(hashes, secrets.token_hex(16), int(time.time()) + 600), ORIGIN)

    def run_job(self, items: object, proof: object) -> tuple[dict, list[str]]:
        job_id = secrets.token_hex(8)
        (self.jobs / f"{job_id}.json").write_text(json.dumps({"v": 1, "id": job_id, "created": "x", "items": items, "proof": proof}), encoding="utf-8")
        self.assertEqual(host.cycle(self.jobs, self.results, host.Master(self.trust, self.fake, Path(sys.executable), "")), 1)
        argv_file = self.fake.with_name("argv.json")
        argv = json.loads(argv_file.read_text(encoding="utf-8")) if argv_file.exists() else []
        argv_file.unlink(missing_ok=True)
        return json.loads((self.results / f"{job_id}.json").read_text(encoding="utf-8")), argv

    def test_only_the_items_the_signature_covers_are_passed_as_signed_and_every_pick_carries_its_fingerprint(self):
        result, argv = self.run_job([FIRST, SECOND], self.proof([SECOND]))
        self.assertEqual([item["status"] for item in result["items"]], ["done", "done"])
        self.assertEqual(argv[argv.index("--id"):], ["--id", FIRST["id"], "--expect", f"{FIRST['id']}={FIRST['fingerprint']}", "--id", SECOND["id"], "--expect", f"{SECOND['id']}={SECOND['fingerprint']}", "--signed", SECOND["id"]])

    def test_a_forged_proof_signs_nothing_and_a_malformed_job_runs_nothing(self):
        other = key(-7, "stranger")
        hashes = [signing.item_hash(signing.master_item(FIRST["id"], FIRST["fingerprint"]))]
        forged = other.proof(signing.approval_payload(hashes, secrets.token_hex(16), int(time.time()) + 600), ORIGIN)
        _, argv = self.run_job([FIRST], forged)
        self.assertNotIn("--signed", argv)
        for items in ([], [{"id": "x", "fingerprint": "1" * 64}], [FIRST, FIRST], [{**FIRST, "extra": 1}]):
            with self.subTest(items=items):
                result, argv = self.run_job(items, None)
                self.assertEqual((result["error"], argv), ("malformed job: refused, nothing deleted", []))


if __name__ == "__main__":
    unittest.main()
