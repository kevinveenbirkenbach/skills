from __future__ import annotations

import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import test_hub_galaxy_model
from kvb_orchestrator import galaxy_hosts, inventory_walk
from kvb_orchestrator.errors import ToolError

MACHINES_SUN = "git.example.org/operator"
DEPLOY_SUN = "github.com/infinito-nexus"
VAULT_TEXT = "6638643965326565313461303962396133"
PLAIN_VALUE = "plain-marker-4711"
BROKEN_MARKER = "broken-marker-0815"
SERVERS = f"""all:
  children:
    servers:
      hosts:
        alpha:
          hardware:
            class: server
            cpu: "AMD EPYC 7302, 16 cores"
            ram: 128 GB
            disks: [2 TB NVMe, 8 TB HDD]
            serial: !vault |
              $ANSIBLE_VAULT;1.1;AES256
              {VAULT_TEXT}
          ansible_become_password: !vault |
            $ANSIBLE_VAULT;1.1;AES256
            {VAULT_TEXT}
        beta:
          db_password: "{PLAIN_VALUE}"
          hardware:
            ram: !unsafe "{PLAIN_VALUE}"
    pcs:
      hosts:
        desk: {{}}
"""
DEPLOYED = """all:
  children:
    web-app-nextcloud:
      hosts:
        alpha: {}
        beta: {}
    svc-db-postgres:
      hosts:
        gamma: {}
"""
BROKEN = f"all:\n  children: [{BROKEN_MARKER}\n    : - {{\n"
TYPED = """all:
  children:
    svc-swarm-manager:
      hosts:
        manager: {}
        both: {}
    svc-bkp-remote-2-local:
      hosts:
        vault-box: {}
        both: {}
    web-app-nextcloud:
      hosts:
        manager: {}
        vault-box: {}
        pi: {}
        plain: {}
"""
BOARD = "hardware:\n  class: single-board\n  cpu: ARM Cortex-A76\n"
WIDTH = 300


class HostsCase(test_hub_galaxy_model.GalaxyCase):
    def setUp(self):
        super().setUp()
        self.base = Path(os.path.realpath(self.base))
        self.machines = self.base / "computer-inventory"
        (self.machines / galaxy_hosts.HOST_VARS).mkdir(parents=True)

    def write(self, path: Path, text: str) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def deploy(self, name: str, text: str) -> dict:
        return {"sun": DEPLOY_SUN, "path": self.write(self.base / "core" / "inventories" / name, text)}

    def setting(self, machines: bool, deploys: list[dict], workstation: str | None) -> dict:
        return galaxy_hosts.setting_of({"machines": {"sun": MACHINES_SUN, "path": str(self.machines)} if machines else None, "deploys": deploys, "workstation": workstation})

    def stations(self, machines: bool, deploys: list[dict], workstation: str | None) -> dict:
        return galaxy_hosts.stations_of(self.setting(machines, deploys, workstation))


class TestHostReader(HostsCase):
    def test_three_hosts_in_two_groups_yield_three_stations_with_their_groups_and_applications(self):
        found = self.stations(False, [self.deploy("servers.yml", DEPLOYED)], None)
        shown = [(one["id"], one["sun"], one["groups"], one["applications"]) for one in found["stations"]]
        self.assertEqual(shown, [
            ("host:alpha", DEPLOY_SUN, ["web-app-nextcloud"], ["web-app-nextcloud"]),
            ("host:beta", DEPLOY_SUN, ["web-app-nextcloud"], ["web-app-nextcloud"]),
            ("host:gamma", DEPLOY_SUN, ["svc-db-postgres"], ["svc-db-postgres"]),
        ])
        self.assertEqual(found["hosts_errors"], [])

    def test_neither_vault_text_nor_a_plain_password_reaches_the_answer(self):
        self.write(self.machines / "servers.yml", SERVERS)
        text = json.dumps(self.stations(True, [], None))
        self.assertEqual((text.count(VAULT_TEXT), text.count("ANSIBLE_VAULT"), text.count(PLAIN_VALUE)), (0, 0, 0))
        self.assertIn("host:beta", text)

    def test_a_file_that_is_no_yaml_yields_no_station_and_one_error_naming_it_without_its_content(self):
        broken = self.deploy("broken.yml", BROKEN)
        found = self.stations(False, [self.deploy("servers.yml", DEPLOYED), broken], None)
        self.assertEqual([one["id"] for one in found["stations"]], ["host:alpha", "host:beta", "host:gamma"])
        self.assertEqual(found["hosts_errors"], [{"file": broken["path"], "reason": galaxy_hosts.NOT_YAML}])
        self.assertEqual(json.dumps(found).count(BROKEN_MARKER), 0)

    def test_a_host_of_both_sources_is_one_station_with_machine_hardware_and_deploy_applications(self):
        self.write(self.machines / "servers.yml", SERVERS)
        found = {one["id"]: one for one in self.stations(True, [self.deploy("servers.yml", DEPLOYED)], None)["stations"]}
        alpha = found["host:alpha"]
        self.assertEqual((alpha["sun"], alpha["applications"], alpha["groups"]), (MACHINES_SUN, ["web-app-nextcloud"], ["servers", "web-app-nextcloud"]))
        self.assertEqual(alpha["hardware"], {"class": "server", "cpu": "AMD EPYC 7302, 16 cores", "ram": "128 GB", "disks": ["2 TB NVMe", "8 TB HDD"]})
        self.assertEqual((found["host:gamma"]["sun"], found["host:gamma"]["hardware"]), (DEPLOY_SUN, None))
        self.assertEqual(sorted(found), ["host:alpha", "host:beta", "host:desk", "host:gamma"])

    def test_the_machine_the_hub_runs_on_is_no_station(self):
        self.write(self.machines / "servers.yml", SERVERS)
        found = self.stations(True, [self.deploy("servers.yml", DEPLOYED)], "desk")
        self.assertNotIn("host:desk", [one["id"] for one in found["stations"]])
        self.assertIn("host:alpha", [one["id"] for one in found["stations"]])

    def test_a_swarm_manager_a_backup_target_a_single_board_machine_and_a_plain_host_are_the_four_types(self):
        self.write(self.machines / "nodes.yml", "all:\n  hosts:\n    pi: {}\n")
        self.write(self.machines / galaxy_hosts.HOST_VARS / "pi.yml", BOARD)
        found = {one["name"]: one["type"] for one in self.stations(True, [self.deploy("typed.yml", TYPED)], None)["stations"]}
        self.assertEqual(found, {"manager": "cluster", "vault-box": "storage", "pi": "node", "plain": "server", "both": "cluster"})

    def test_children_groups_pass_their_hosts_up_and_a_group_cycle_ends(self):
        text = "all:\n  children:\n    prod:\n      children:\n        web:\n          hosts:\n            alpha: {}\n          children:\n            prod: {}\n"
        found = self.stations(False, [self.deploy("nested.yml", text)], None)["stations"]
        self.assertEqual([(one["id"], one["groups"]) for one in found], [("host:alpha", ["prod", "web"])])

    def test_a_setting_without_a_source_or_with_a_path_off_its_normal_form_or_through_a_link_is_refused(self):
        source = {"sun": DEPLOY_SUN, "path": self.write(self.base / "real" / "inventory.yml", DEPLOYED)}
        (self.base / "linked").symlink_to(self.base / "real")
        paths = ["inventory.yml", "/srv/../etc/shadow", "//etc/shadow", "/srv/./inventory.yml", "/srv//inventory.yml", "/srv/inventory.yml/", str(self.base / "linked" / "inventory.yml")]
        cases = [
            {"machines": None, "deploys": [], "workstation": None},
            *({"machines": None, "deploys": [{**source, "path": path}], "workstation": None} for path in paths),
            {"machines": {**source, "path": str(self.base / "linked")}, "deploys": [], "workstation": None},
            {"machines": None, "deploys": [{**source, "sun": "nobody"}], "workstation": None},
            {"machines": None, "deploys": [source], "workstation": "two words"},
            {"machines": None, "deploys": [source]},
        ]
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                galaxy_hosts.setting_of(raw)
        self.assertEqual(galaxy_hosts.setting_of({"machines": None, "deploys": [source], "workstation": None})["deploys"], [source])


class Counted(dict):
    """Args:
        A mapping of an inventory that counts how often its children are
        read.
    """

    reads = 0

    def get(self, key: str) -> object:
        if key == "children":
            self.reads += 1
        return super().get(key)


def fan(width: int) -> str:
    return "l0: &l0\n  hosts:\n    h1:\nl1: &l1\n  children:\n" + "".join(f"    a{at}: *l0\n" for at in range(width)) + "l2:\n  children:\n" + "".join(f"    b{at}: *l1\n" for at in range(width))


def failing_on(host: str, real: object) -> object:
    def inventory(data: object) -> dict:
        if host in json.dumps(data):
            raise TypeError(host)
        return real(data)
    return inventory


class TestHostReaderLimits(HostsCase):
    def test_a_mapping_an_alias_repeats_is_walked_once_and_its_hosts_reach_every_group_above(self):
        leaf = Counted(hosts={"h1": None})
        middle = Counted(children={f"a{at}": leaf for at in range(WIDTH)})
        found = galaxy_hosts.inventory({"l1": middle, "l2": {"children": {f"b{at}": middle for at in range(WIDTH)}}})
        self.assertEqual((leaf.reads, middle.reads), (1, 1))
        self.assertEqual(len(found["h1"]["groups"]), 2 * WIDTH + 2)

    def test_an_inventory_past_the_group_limit_is_one_error_and_the_other_files_still_count(self):
        width = inventory_walk.GROUPS_LIMIT // 2 + 1
        large = self.deploy("fan.yml", fan(width))
        found = self.stations(False, [large, self.deploy("servers.yml", DEPLOYED)], None)
        self.assertEqual(found["hosts_errors"], [{"file": large["path"], "reason": galaxy_hosts.TOO_LARGE}])
        self.assertEqual([one["name"] for one in found["stations"]], ["alpha", "beta", "gamma"])

    def test_any_failure_inside_one_file_is_only_its_error(self):
        failing = self.deploy("failing.yml", DEPLOYED.replace("alpha", "delta"))
        with mock.patch.object(galaxy_hosts, "inventory", side_effect=failing_on("delta", galaxy_hosts.inventory)):
            found = self.stations(False, [failing, self.deploy("servers.yml", DEPLOYED)], None)
        self.assertEqual(found["hosts_errors"], [{"file": failing["path"], "reason": galaxy_hosts.UNREADABLE}])
        self.assertEqual([one["name"] for one in found["stations"]], ["alpha", "beta", "gamma"])

    def test_an_unchanged_file_is_parsed_once_and_a_changed_one_again(self):
        source = self.deploy("servers.yml", DEPLOYED)
        with mock.patch.object(galaxy_hosts, "parsed", wraps=galaxy_hosts.parsed) as parsing:
            first = self.stations(False, [source], None)
            self.assertEqual(self.stations(False, [source], None), first)
            self.write(Path(source["path"]), DEPLOYED.replace("gamma", "delta"))
            os.utime(source["path"], ns=(time.time_ns(), time.time_ns() + 1))
            changed = self.stations(False, [source], None)
        self.assertEqual(parsing.call_count, 2)
        self.assertEqual([one["name"] for one in changed["stations"]], ["alpha", "beta", "delta"])

    def test_a_directory_swapped_for_a_link_after_signing_yields_no_station_and_its_error(self):
        source = self.deploy("servers.yml", DEPLOYED)
        setting = self.setting(False, [source], None)
        real = self.base / "core"
        real.rename(self.base / "moved")
        real.symlink_to(self.base / "moved")
        found = galaxy_hosts.stations_of(setting)
        self.assertEqual((found["stations"], found["hosts_errors"]), ([], [{"file": source["path"], "reason": galaxy_hosts.UNREADABLE}]))


if __name__ == "__main__":
    unittest.main()
