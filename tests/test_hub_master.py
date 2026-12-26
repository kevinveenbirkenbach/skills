from __future__ import annotations

import configparser
import json
import os
import shlex
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, key
from kvb_orchestrator.mastercleanup import PLAN, REQUEST

SYSTEMD = HUB / "systemd"


def unit_fields(path: Path) -> configparser.ConfigParser:
    """Args:
        path: a systemd unit file.

    Returns:
        its sections and keys as systemd reads them, case kept, no interpolation.
    """
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser


def entry(item_id: str, risk: str, signed: bool) -> dict:
    return {"id": item_id, "area": "cache", "name": item_id, "risk": risk, "owner": "kvb-cleanup", "breaks": "x", "signed": signed, "fingerprint": item_id[0] * 64,
            "command": ["true"], "cwd": "/", "size_bytes": 1, "operator": False, "earliest": None}


ITEMS = [entry("a" * 16, "low", False), entry("b" * 16, "medium", True), entry("c" * 16, "high", True)]


class TestHubMaster(HubCase):
    def setUp(self):
        super().setUp()
        self.spool = self.httpd.hub.master_spool
        (self.spool.root / PLAN).write_text(json.dumps({"generated_at": 1.0, "items": ITEMS, "warnings": []}), encoding="utf-8")

    def apply(self, picks: list[dict], proof: object) -> tuple[int, str]:
        status, _, body = self.post_json("/api/master", {"items": [{"id": item["id"], "fingerprint": item["fingerprint"]} for item in picks], "proof": proof}, self.guard(self.host))
        return status, body

    def test_the_view_shows_the_host_plan_and_a_missing_one_says_so(self):
        status, _, body = self.get("/api/master")
        view = json.loads(body)
        self.assertEqual((status, [item["id"] for item in view["items"]], view["missing"]), (200, [item["id"] for item in ITEMS], False))
        (self.spool.root / PLAN).unlink()
        missing = json.loads(self.get("/api/master")[2])
        self.assertTrue(missing["missing"])
        self.assertNotIn("urgency", missing)

    def request_plan(self) -> dict:
        status, _, body = self.post_json("/api/master/plan", {}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        return json.loads(body)

    def test_a_plan_request_writes_the_file_the_host_path_unit_watches_and_plans_until_a_newer_plan_arrives(self):
        request = self.spool.root / REQUEST
        watch = unit_fields(SYSTEMD / "kvb-orchestrator-master.path")["Path"]
        service = unit_fields(SYSTEMD / watch["Unit"])["Service"]
        plan_out = Path(shlex.split(service["ExecStart"])[shlex.split(service["ExecStart"]).index("--out") + 1])
        self.assertEqual(Path(watch["PathModified"]).relative_to(plan_out.parent), request.relative_to((self.spool.root / PLAN).parent))
        os.utime(self.spool.root / PLAN, (1.0, 1.0))
        view = self.request_plan()
        self.assertTrue(request.is_file())
        self.assertEqual((view["planning"], view["requested"]), (True, request.stat().st_mtime))
        os.utime(request, (100.0, 100.0))
        self.assertEqual(self.request_plan()["requested"], 100.0)
        os.utime(self.spool.root / PLAN, (200.0, 200.0))
        self.assertFalse(json.loads(self.get("/api/master")[2])["planning"])

    def test_negative_control_a_fresh_plan_writes_no_request_and_a_partial_plan_still_plans(self):
        view = self.request_plan()
        self.assertEqual((view["planning"], view["requested"]), (False, None))
        self.assertFalse((self.spool.root / REQUEST).exists())
        (self.spool.root / PLAN).write_text(json.dumps({"generated_at": 1.0, "items": ITEMS[:1], "warnings": [], "partial": True, "pending": ["pkgmgr", "skills"]}), encoding="utf-8")
        view = json.loads(self.get("/api/master")[2])
        self.assertEqual((view["planning"], view["pending"], len(view["items"])), (True, ["pkgmgr", "skills"], 1))

    def test_the_view_serves_the_stored_plans_age_keeps_it_while_planning_and_a_new_plan_renews_it(self):
        os.utime(self.spool.root / PLAN, (1.0, 1.0))
        self.assertEqual(json.loads(self.get("/api/master")[2])["generated_at"], 1.0)
        asked = self.request_plan()
        self.assertEqual((asked["planning"], asked["generated_at"]), (True, 1.0))
        (self.spool.root / PLAN).write_text(json.dumps({"generated_at": 5000.0, "items": ITEMS, "warnings": []}), encoding="utf-8")
        renewed = json.loads(self.get("/api/master")[2])
        self.assertEqual((renewed["planning"], renewed["generated_at"]), (False, 5000.0))
        (self.spool.root / PLAN).unlink()
        self.assertEqual(json.loads(self.get("/api/master")[2])["generated_at"], None)

    def test_without_a_plan_the_request_still_plans_and_a_get_of_the_request_route_is_refused(self):
        (self.spool.root / PLAN).unlink()
        view = self.request_plan()
        self.assertEqual((view["missing"], view["planning"], view["items"]), (True, True, []))
        self.assertEqual(self.get("/api/master/plan")[0], 405)
        self.assertEqual(self.post_json("/api/master/plan", {}, {})[0], 403)

    def test_an_unsigned_blue_pick_spools_without_proof_and_its_state_follows_the_result(self):
        status, body = self.apply([ITEMS[0]], None)
        self.assertEqual(status, 202, body)
        job_id = json.loads(body)["id"]
        job = json.loads((self.spool.jobs / f"{job_id}.json").read_text(encoding="utf-8"))
        self.assertEqual((job["items"], job["proof"]), ([{"id": ITEMS[0]["id"], "fingerprint": ITEMS[0]["fingerprint"]}], None))
        self.assertEqual(json.loads(self.get(f"/api/master/{job_id}")[2])["status"], "queued")
        (self.spool.results / f"{job_id}.json").write_text(json.dumps({"id": job_id, "items": [{"id": ITEMS[0]["id"], "status": "done"}]}), encoding="utf-8")
        self.assertEqual(json.loads(self.get(f"/api/master/{job_id}")[2])["status"], "done")

    def test_a_signed_pick_needs_the_signature_and_a_stale_or_unknown_pick_is_refused(self):
        self.assertEqual(self.apply([ITEMS[1]], None)[0], 400)
        signable = [{"kind": "master", "id": item["id"], "fingerprint": item["fingerprint"]} for item in ITEMS[1:]]
        status, body = self.apply(ITEMS, self.signed(signable, key(-7, "main")))
        self.assertEqual(status, 202, body)
        self.assertEqual(self.apply([{**ITEMS[0], "fingerprint": "f" * 64}], None)[0], 400)
        self.assertEqual(self.apply([{**ITEMS[0], "id": "d" * 16}], None)[0], 400)
        self.assertEqual(self.post_json("/api/sign", {"items": [{"kind": "master", "id": ITEMS[0]["id"], "fingerprint": ITEMS[0]["fingerprint"]}]}, self.guard(self.host))[0], 400)


if __name__ == "__main__":
    unittest.main()
