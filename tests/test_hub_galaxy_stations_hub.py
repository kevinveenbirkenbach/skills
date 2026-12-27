from __future__ import annotations

import json
import time
import unittest

from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import galaxy_hosts
from kvb_orchestrator.galaxy import stations, world

SUN = "github.com/infinito-nexus"
INVENTORY = "all:\n  children:\n    web-app-nextcloud:\n      hosts:\n        alpha: {}\n        beta: {}\n"
DEPLOY = "infinito deploy inventories/servers.yml --limit alpha"
RUNNING = "deploy-9-1700000000000000009"
FIRST = "deploy-1-1700000000000000001"
SECOND = "deploy-2-1700000000000000002"
CHAIN = 1500


class TestStationsHub(HubCase):
    def setUp(self):
        super().setUp()
        self.tree_file.write_text(json.dumps({"generated_at": iso(time.time()), "delete_ready": False, "delete_reason": "", "repos": []}), encoding="utf-8")
        inventory = self.outside / "core" / "inventories" / "servers.yml"
        inventory.parent.mkdir(parents=True)
        inventory.write_text(INVENTORY, encoding="utf-8")
        self.hosts = {"machines": None, "deploys": [{"sun": SUN, "path": str(inventory)}], "workstation": None}
        self.logs = self.council / "logs"
        self.logs.mkdir(parents=True)
        for name in (RUNNING, FIRST, SECOND):
            (self.logs / f"{name}.log").write_text(f"{name} output\n", encoding="utf-8")

    def feed(self) -> dict:
        status, _, body = self.get(world.VIEW_ROUTE)
        self.assertEqual(status, 200, body[:300])
        return json.loads(body)

    def post(self, route: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(route, payload, self.guard(self.host))
        return status, body

    def configure(self) -> None:
        signer = self.pin()
        status, body = self.post(galaxy_hosts.SIGN_ROUTE, {"hosts": self.hosts})
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, body = self.post(galaxy_hosts.SAVE_ROUTE, {"hosts": self.hosts, "proof": proof})
        self.assertEqual(status, 200, body)

    def queue(self, entries: list[dict], rows: list[dict]) -> None:
        (self.council / "queue.json").write_text(json.dumps({"seq": len(entries), "entries": entries}), encoding="utf-8")
        (self.council / "queue-history.jsonl").write_text(self.jsonl(rows), encoding="utf-8")

    def desk(self, host: str) -> list[dict]:
        return {one["id"]: one for one in self.feed()["stations"]}[f"host:{host}"]["desk"]

    def test_without_the_signed_setting_the_feed_holds_no_station_and_says_not_configured(self):
        found = self.feed()
        self.assertEqual((found["stations"], found["hosts"], found["hosts_errors"]), ([], stations.NOT_CONFIGURED, []))

    def test_a_setting_saved_without_its_passkey_proof_configures_nothing(self):
        self.pin()
        self.assertEqual(self.post(galaxy_hosts.SAVE_ROUTE, {"hosts": self.hosts, "proof": None})[0], 400)
        self.assertEqual(self.post(galaxy_hosts.SAVE_ROUTE, {"hosts": {**self.hosts, "deploys": []}, "proof": None})[0], 400)
        self.assertEqual((self.feed()["hosts"], self.feed()["stations"]), (stations.NOT_CONFIGURED, []))

    def test_the_signed_setting_brings_the_inventorys_stations_and_a_changed_stored_setting_drops_them(self):
        self.configure()
        found = self.feed()
        self.assertEqual((found["hosts"], [(one["id"], one["sun"], one["type"]) for one in found["stations"]]), (stations.CONFIGURED, [("host:alpha", SUN, "server"), ("host:beta", SUN, "server")]))
        stored = self.state / galaxy_hosts.SETTING_FILE
        kept = json.loads(stored.read_text(encoding="utf-8"))
        stored.write_text(json.dumps({**kept, "hosts": {**self.hosts, "workstation": "alpha"}}), encoding="utf-8")
        self.assertEqual((self.feed()["hosts"], self.feed()["stations"]), (stations.NOT_CONFIGURED, []))

    def test_the_log_desk_lists_the_deploys_to_its_host_from_the_queue_history_newest_first(self):
        self.configure()
        now = time.time()
        running = {"id": "deploy-9", "kind": "deploy", "status": "active", "enqueued": now - 30, "granted": now - 20, "cmd": DEPLOY, "workdir": "/srv", "log": RUNNING}
        first = {"id": "deploy-1", "kind": "deploy", "status": "active", "enqueued": now - 900, "granted": now - 890, "cmd": DEPLOY, "workdir": "/srv", "log": FIRST}
        second = {**first, "id": "deploy-2", "log": SECOND}
        self.queue([first, second], [])
        self.assertEqual([job["job"] for job in self.desk("alpha")], [FIRST, SECOND])
        rows = [
            {"id": "deploy-1-1", "kind": "deploy", "signature": "infinito deploy", "workdir": "/srv", "log": FIRST, "start": now - 890, "end": now - 600, "exit": 0, stations.TARGET: "alpha"},
            {"id": "deploy-2-1", "kind": "deploy", "signature": "infinito deploy", "workdir": "/srv", "log": SECOND, "start": now - 590, "end": now - 300, "exit": 2, stations.TARGET: "alpha"},
        ]
        self.queue([running], rows)
        desk = self.desk("alpha")
        self.assertEqual([(job["job"], job["status"], job["exit"]) for job in desk], [(RUNNING, "running", None), (SECOND, "finished", 2), (FIRST, "finished", 0)])
        self.assertEqual(self.desk("beta"), [])
        self.assertNotIn(b"output", json.dumps(desk).encode())

    def test_a_group_chain_deeper_than_the_interpreters_recursion_still_answers_the_feed(self):
        chain = self.outside / "core" / "inventories" / "chain.yml"
        chain.write_text("".join(f"g{at}:\n  children:\n    g{at + 1}:\n" for at in range(CHAIN)) + f"g{CHAIN}:\n  hosts:\n    alpha:\n", encoding="utf-8")
        self.hosts = {**self.hosts, "deploys": [{"sun": SUN, "path": str(chain)}]}
        self.configure()
        found = self.feed()
        self.assertEqual(([one["id"] for one in found["stations"]], found["hosts_errors"]), (["host:alpha"], []))
        self.assertEqual(len(found["stations"][0]["groups"]), CHAIN + 1)

    def test_a_desk_log_opens_only_through_the_queues_signed_log_opening(self):
        self.configure()
        now = time.time()
        self.queue([], [{"id": "deploy-1-1", "kind": "deploy", "signature": "infinito deploy", "workdir": "/srv", "log": FIRST, "start": now - 200, "end": now - 100, "exit": 0, stations.TARGET: "alpha"}])
        job = self.desk("alpha")[0]["job"]
        self.assertEqual(job, FIRST)
        refused = [self.post("/api/queue/log/open", {"job": job, "proof": None}), self.post("/api/queue/log/read", {"token": None, "offset": -1})]
        self.assertEqual([status for status, _ in refused], [400, 403])
        self.assertTrue(all(b"output" not in body for _, body in refused))
        signer = self.pin()
        status, body = self.post("/api/queue/log/sign", {"job": job})
        opened = self.post("/api/queue/log/open", {"job": job, "proof": signer.proof(json.loads(body)["payload"], self.origin)})
        self.assertEqual((status, opened[0]), (200, 200), opened[1])
        status, body = self.post("/api/queue/log/read", {"token": json.loads(opened[1])["token"], "offset": -1})
        self.assertEqual((status, json.loads(body)["text"]), (200, f"{FIRST} output\n"))


if __name__ == "__main__":
    unittest.main()
