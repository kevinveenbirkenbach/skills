from __future__ import annotations

import hashlib
import json
import time
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import galaxy, galaxy_hosts, harbour_steer
from kvb_orchestrator.galaxy import citadel, orders, world
from kvb_orchestrator.register import REGISTER
from test_hub_galaxy_model import bare
from test_hub_harbour_steer_routes import real_adds

ONE = "github.com/alpha/one"
NEW = "github.com/alpha/new-dock"
ORDER = {"planet": ONE, "title": "Dock", "intent": "Ships need a dock."}
SUN = "github.com/alpha"
READS = {*world.ROUTES, citadel.ROUTE}
LAYOUT = (harbour_steer.QUAY_ROUTE, harbour_steer.MOVE_ROUTE)
SIGNS = {orders.SIGN_ROUTE, galaxy_hosts.SIGN_ROUTE}
CREATES = {harbour_steer.PIER_ROUTE}


class TestGuarantee(HubCase):
    def setUp(self):
        super().setUp()
        root = self.outside / "scan"
        self.tree_file.write_text(json.dumps({"generated_at": iso(time.time()), "delete_ready": False, "delete_reason": "", "repos": [bare(root / ONE, ["main"])]}), encoding="utf-8")
        inventory = self.outside / "servers.yml"
        inventory.write_text("all:\n  hosts:\n    alpha: {}\n", encoding="utf-8")
        hosts = {"machines": None, "deploys": [{"sun": SUN, "path": str(inventory)}], "workstation": None}
        self.bodies = {
            orders.SIGN_ROUTE: ORDER, orders.ORDER_ROUTE: {**ORDER, "proof": None},
            galaxy_hosts.SIGN_ROUTE: {"hosts": hosts}, galaxy_hosts.SAVE_ROUTE: {"hosts": hosts, "proof": None},
            harbour_steer.MOVE_ROUTE: {"kind": "piers", "name": ONE, "dx": 1, "expect": None}, harbour_steer.QUAY_ROUTE: {}, harbour_steer.PIER_ROUTE: {"repo": NEW},
        }
        self.pin()
        self.get(world.VIEW_ROUTE)

    def digests(self) -> dict[Path, str]:
        roots = (self.council, self.state, self.kept, self.tree_file.parent)
        return {path: hashlib.sha256(path.read_bytes()).hexdigest() for root in roots for path in root.rglob("*") if path.is_file()}

    def posted(self, route: str) -> tuple[int, set[str]]:
        """Returns:
            The status of a post to route without a proof, and the names of
            the files that changed by it.
        """
        before = self.digests()
        status, _, _ = self.post_json(route, self.bodies.get(route, {}), self.guard(self.host))
        after = self.digests()
        return status, {path.name for path in before.keys() | after.keys() if before.get(path) != after.get(path)}

    def test_every_route_of_the_galaxy_that_acts_refuses_a_post_without_a_proof_and_changes_no_file(self):
        acting = set(galaxy.ANSWERS) - READS - set(LAYOUT) - SIGNS - CREATES
        self.assertEqual(acting, {orders.ORDER_ROUTE, galaxy_hosts.SAVE_ROUTE})
        for route in sorted(acting):
            with self.subTest(route=route):
                status, changed = self.posted(route)
                self.assertIn(status, (401, 403))
                self.assertEqual(changed, set())

    def test_a_route_that_only_reads_or_prepares_a_signature_changes_no_file(self):
        for route in sorted(READS | SIGNS):
            with self.subTest(route=route):
                status, changed = self.posted(route)
                self.assertIn((route in READS, status), ((True, 405), (False, 200)))
                self.assertEqual(changed, set())

    def test_the_layout_of_the_map_writes_its_own_store_and_nothing_else(self):
        for route in LAYOUT:
            with self.subTest(route=route):
                self.assertEqual(self.posted(route), (200, {harbour_steer.PIERS_FILE}))

    def test_a_new_repository_only_adds_a_row_that_waits_for_the_passkey(self):
        real_adds(self)
        status, changed = self.posted(harbour_steer.PIER_ROUTE)
        self.assertEqual(status, 201)
        self.assertEqual({name for name in changed if name.endswith(".json")}, {Path(REGISTER).name})


if __name__ == "__main__":
    unittest.main()
