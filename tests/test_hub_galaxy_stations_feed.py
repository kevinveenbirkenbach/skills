from __future__ import annotations

import json
import unittest

import test_hub_galaxy_model
from kvb_orchestrator import galaxy_hosts
from kvb_orchestrator.galaxy import stations, world
from test_hub_galaxy_model import NOW, bare

INVENTORY_SUN = "github.com/infinito-nexus"
ONE = "github.com/alpha/one"
HOSTS = ("alpha", "beta", "gamma")
DEPLOY = "infinito deploy inventories/servers.yml --limit {}"


def inventory(hosts: tuple[str, ...]) -> str:
    rows = "".join(f"        {host}: {{}}\n" for host in hosts)
    return f"all:\n  children:\n    web-app-nextcloud:\n      hosts:\n{rows}"


def entry(ident: str, cmd: str, workdir: str, log: str) -> dict:
    return {"id": ident, "kind": "deploy", "status": "active", "enqueued": NOW - 60, "granted": NOW - 50, "cmd": cmd, "workdir": workdir, "log": log}


def row(ident: str, code: int, end: float, target: str) -> dict:
    return {"id": f"{ident}-1", "kind": "deploy", "signature": "infinito deploy", "workdir": "/srv", "log": f"{ident}-{end}-log", "start": end - 100, "end": end, "exit": code, stations.TARGET: target}


class StationsCase(test_hub_galaxy_model.GalaxyCase):
    def setUp(self):
        super().setUp()
        self.file = self.base / "core" / "inventories" / "servers.yml"
        self.file.parent.mkdir(parents=True)
        self.planets = [bare(self.repo_path(ONE), ["main"])]

    def hosts(self, names: tuple[str, ...]) -> dict:
        self.file.write_text(inventory(names), encoding="utf-8")
        return galaxy_hosts.setting_of({"machines": None, "deploys": [{"sun": INVENTORY_SUN, "path": str(self.file)}], "workstation": None})

    def queue(self, entries: list[dict]) -> None:
        (self.council / "queue.json").write_text(json.dumps({"seq": len(entries), "entries": entries}), encoding="utf-8")

    def feed(self, setting: dict | None, history: list[dict]) -> dict:
        sources = self.sources(self.planets, history)
        return stations.complete(world.view(sources, NOW), sources, setting, NOW)

    def by_id(self, feed: dict) -> dict[str, dict]:
        return {one["id"]: one for one in feed["stations"]}

    def home(self) -> str:
        return str(self.repo_path(ONE) / "deploy")


class TestStationsInTheFeed(StationsCase):
    def test_each_station_stands_at_its_inventorys_sun_on_a_stored_inner_slot(self):
        feed = self.feed(self.hosts(HOSTS), [])
        self.assertEqual((feed["hosts"], feed["hosts_errors"]), (stations.CONFIGURED, []))
        self.assertEqual({one["id"]: (one["sun"], one["orbit"]) for one in feed["stations"]}, {f"host:{host}": (INVENTORY_SUN, {"slot": at}) for at, host in enumerate(HOSTS)})
        suns = {one["id"]: one["orbit"] for one in feed["suns"]}
        self.assertEqual(set(suns), {"github.com/alpha", INVENTORY_SUN})
        self.assertIsNotNone(suns[INVENTORY_SUN])
        stored = json.loads((self.council / "galaxy-orbits.json").read_text(encoding="utf-8"))["stations"]
        self.assertEqual(stored, {INVENTORY_SUN: {f"host:{host}": at for at, host in enumerate(HOSTS)}})

    def test_removing_a_host_leaves_every_other_slot_and_its_own_stays_empty(self):
        before = {key: one["orbit"] for key, one in self.by_id(self.feed(self.hosts(HOSTS), [])).items()}
        after = {key: one["orbit"] for key, one in self.by_id(self.feed(self.hosts(("alpha", "gamma", "delta")), [])).items()}
        self.assertEqual((after["host:alpha"], after["host:gamma"]), (before["host:alpha"], before["host:gamma"]))
        self.assertNotIn("host:beta", after)
        self.assertEqual(after["host:delta"], {"slot": len(HOSTS)})

    def test_without_the_signed_setting_the_feed_has_no_station_and_says_not_configured(self):
        feed = self.feed(None, [])
        self.assertEqual((feed["stations"], feed["hosts"], feed["hosts_errors"]), ([], stations.NOT_CONFIGURED, []))

    def test_a_bay_shows_its_applications_last_probe_with_its_age_and_none_without_one(self):
        self.file.write_text(inventory(("alpha",)) + "    svc-db-postgres:\n      hosts:\n        alpha: {}\n", encoding="utf-8")
        setting = galaxy_hosts.setting_of({"machines": None, "deploys": [{"sun": INVENTORY_SUN, "path": str(self.file)}], "workstation": None})
        probes = {"probes": {"alpha": {"web-app-nextcloud": {"ok": True, "status": 200, "ts": NOW - 120}}}}
        (self.council / stations.HEALTH_FILE).write_text(json.dumps(probes), encoding="utf-8")
        bays = self.by_id(self.feed(setting, []))["host:alpha"]["bays"]
        self.assertEqual(bays, [{"application": "svc-db-postgres", "probe": None}, {"application": "web-app-nextcloud", "probe": {"ok": True, "status": 200, "age": 120}}])


class TestDeploys(StationsCase):
    def test_the_lamp_is_green_red_amber_and_dark_for_a_deploy_that_succeeded_failed_runs_or_is_unrecorded(self):
        history = [row("deploy-1", 0, NOW - 300, "alpha"), row("deploy-2", 2, NOW - 400, "beta")]
        entries = [entry("deploy-3", DEPLOY.format("gamma"), "/srv", "deploy-3-log")]
        lamps = {host: stations.lamp_of(stations.desk_of(host, entries, history), NOW) for host in ("alpha", "beta", "gamma", "delta")}
        self.assertEqual(lamps, {"alpha": {"state": "green", "age": 300}, "beta": {"state": "red", "age": 400}, "gamma": {"state": "amber", "age": 50}, "delta": {"state": "dark", "age": None}})

    def test_the_lamp_follows_the_newest_of_several_deploys_to_one_host(self):
        history = [row("deploy-1", 0, NOW - 900, "alpha"), row("deploy-2", 2, NOW - 100, "alpha"), row("deploy-4", 2, NOW - 800, "beta"), row("deploy-5", 0, NOW - 200, "beta")]
        entries = [entry("deploy-6", DEPLOY.format("gamma"), "/srv", "deploy-6-log")]
        older = [row("deploy-7", 2, NOW - 700, "gamma")]
        lamps = {host: stations.lamp_of(stations.desk_of(host, entries, history + older), NOW)["state"] for host in ("alpha", "beta", "gamma")}
        self.assertEqual(lamps, {"alpha": "red", "beta": "green", "gamma": "amber"})

    def test_a_deploy_that_ran_while_no_page_was_open_lights_its_station_from_its_history_row(self):
        later = self.by_id(self.feed(self.hosts(HOSTS), [row("deploy-7", 0, NOW - 10, "beta")]))
        self.assertEqual((later["host:beta"]["health"], later["host:alpha"]["health"]), ("green", "dark"))
        self.assertEqual([(job["job"], job["status"], job["cmd"]) for job in later["host:beta"]["desk"]], [(f"deploy-7-{NOW - 10}-log", "finished", "beta")])

    def test_a_queue_id_reused_after_its_counter_reset_keeps_each_run_at_its_own_host(self):
        history = [row("deploy-1", 0, NOW - 900, "alpha"), row("deploy-1", 2, NOW - 100, "beta")]
        desks = {host: [job["job"] for job in stations.desk_of(host, [], history)] for host in ("alpha", "beta")}
        self.assertEqual(desks, {"alpha": [f"deploy-1-{NOW - 900}-log"], "beta": [f"deploy-1-{NOW - 100}-log"]})

    def test_the_desk_lists_the_deploys_to_its_host_newest_first(self):
        history = [row("deploy-1", 0, NOW - 900, "alpha"), row("deploy-2", 1, NOW - 100, "alpha"), row("deploy-4", 0, NOW - 50, "beta")]
        entries = [entry("deploy-3", DEPLOY.format("alpha"), "/srv", "deploy-3-log"), {**entry("deploy-5", DEPLOY.format("alpha"), "/srv", "deploy-5-log"), "granted": None}]
        desk = stations.desk_of("alpha", entries, history)
        self.assertEqual([(job["job"], job["status"]) for job in desk], [("deploy-3-log", "running"), (f"deploy-2-{NOW - 100}-log", "finished"), (f"deploy-1-{NOW - 900}-log", "finished")])

    def test_a_deploy_whose_target_cannot_be_read_waits_at_its_planet_labelled_target_unknown(self):
        self.queue([
            entry("deploy-1", "infinito deploy inventories/servers.yml", self.home(), "deploy-1-log"),
            entry("deploy-2", DEPLOY.format("alpha"), self.home(), "deploy-2-log"),
            entry("deploy-3", "infinito deploy", "/elsewhere", "deploy-3-log"),
        ])
        ships = [ship for ship in self.feed(self.hosts(HOSTS), [])["ships"] if ship["kind"] == "deploy"]
        self.assertEqual(sorted(ships, key=lambda ship: ship["id"]), [
            {"id": "deploy:deploy-1", "kind": "deploy", "from": ONE, "to": None, "sails": [], "flag": stations.UNKNOWN, "progress": 0.0},
            {"id": "deploy:deploy-2", "kind": "deploy", "from": ONE, "to": "host:alpha", "sails": [], "flag": None, "progress": None},
        ])

    def test_a_deploy_run_inside_a_shell_script_is_one_ship_whether_its_target_is_read_or_not(self):
        self.queue([
            entry("deploy-4", "bash -lc 'infinito deploy inventories/servers.yml'", self.home(), "deploy-4-log"),
            entry("deploy-5", f"bash -lc '{DEPLOY.format('beta')}'", self.home(), "deploy-5-log"),
        ])
        ships = [(ship["id"], ship["to"], ship["flag"]) for ship in self.feed(self.hosts(HOSTS), [])["ships"] if ship["kind"] == "deploy"]
        self.assertEqual(sorted(ships, key=lambda ship: ship[0]), [("deploy:deploy-4", None, stations.UNKNOWN), ("deploy:deploy-5", "host:beta", None)])

    def test_the_target_is_the_deploy_commands_own_single_host_argument(self):
        cases = {
            "infinito deploy x.yml --limit alpha": "alpha",
            "infinito deploy x.yml -l alpha.example.org": "alpha.example.org",
            "infinito deploy x.yml --limit=beta": "beta",
            "infinito deploy x.yml -lgamma": "gamma",
            "infinito deploy x.yml --limit 'web:&prod'": None,
            "infinito deploy x.yml --limit alpha,beta": None,
            "infinito deploy x.yml": None,
            "infinito deploy x.yml --limit": None,
            "infinito deploy 'unclosed": None,
            "bash -lc 'infinito deploy x.yml --limit alpha'": "alpha",
            "/bin/sh -e -c \"cd /srv && infinito deploy x.yml -l beta\"": "beta",
            "bash -lc \"bash -c 'infinito deploy x.yml --limit=gamma'\"": "gamma",
            "bash -lc 'infinito deploy x.yml'": None,
            "bash -lc \"infinito deploy 'unclosed\"": None,
            "bash -lc": None,
            "ansible-playbook -c local site.yml --limit alpha": "alpha",
        }
        self.assertEqual({cmd: stations.target_of(cmd) for cmd in cases}, cases)
        self.assertIsNone(stations.target_of(None))


if __name__ == "__main__":
    unittest.main()
