from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

GALAXY = HUB / "templates" / "harbour" / "galaxy"
SUN = "github.com/infinito-nexus"
CORE = f"{SUN}/core"
HARDWARE = {"class": "server", "cpu": "AMD EPYC 7302, 16 cores", "ram": "128 GB", "disks": ["2 TB NVMe", "8 TB HDD"]}
BAYS = [{"application": "svc-db-postgres", "probe": None}, {"application": "web-app-nextcloud", "probe": {"ok": True, "status": 200, "age": 125}},
        {"application": "web-app-gitea", "probe": {"ok": False, "status": None, "age": 7200}}]
LAMPS = {"green": 300, "red": 90000, "amber": 40, "dark": None}


def station(name: str, health: object, slot: int) -> dict:
    lamp = {"state": health, "age": LAMPS.get(health)}
    return {"id": f"host:{name}", "sun": SUN, "type": "server", "health": health, "lamp": lamp, "hardware": HARDWARE, "bays": BAYS, "desk": [], "orbit": {"slot": slot}}


FEED = {
    "galaxy": {"id": "hub:home", "label": "Orchestrator", "home": True},
    "suns": [{"id": SUN, "owner": "infinito-nexus", "provider": "github", "linked": True, "orbit": {"slot": 0}}],
    "planets": [{"id": CORE, "sun": SUN, "size": 10, "activity": 0, "ci": None, "sites": 0, "orbit": {"ring": 1, "slot": 0}}],
    "moons": [],
    "stations": [station(name, health, at) for at, (name, health) in enumerate([("alpha", "green"), ("beta", "red"), ("gamma", "amber"), ("delta", "dark"), ("omega", "bogus")])],
    "ships": [
        {"id": "deploy:deploy-1", "kind": "deploy", "from": CORE, "to": None, "sails": [], "flag": "target-unknown", "progress": 0.0},
        {"id": "deploy:deploy-2", "kind": "deploy", "from": CORE, "to": None, "sails": [], "flag": None, "progress": 0.0},
    ],
}
PROBE = r"""
const [orreryPath, worldPath, stationsPath, feedText] = process.argv.slice(1);
global.HarbourGalaxyOrrery = require(orreryPath);
const O = global.HarbourGalaxyOrrery;
const W = require(worldPath);
const S = require(stationsPath);
const feed = JSON.parse(feedText);
const world = W.build(feed);
const sun = world.bodies.get(feed.suns[0].id);
const out = {};
out.health = Object.fromEntries(world.stations.map((one) => [one.id, one.health]));
out.away = world.stations.map((one) => Math.hypot(one.pos[0] - sun.pos[0], one.pos[2] - sun.pos[2]));
out.inner = O.STATION.orbit;
out.firstRing = O.RING.first;
out.ships = world.ships.map((ship) => ({id: ship.id, at: ship.pos, name: ship.name}));
out.planet = world.bodies.get(feed.planets[0].id).pos;
out.decks = Object.fromEntries(feed.stations.map((one) => [one.id, S.deck(one)]));
out.bare = S.deck({id: "host:bare", type: "node", lamp: null, hardware: null, bays: [], desk: []});
console.log(JSON.stringify(out));
"""


def probed() -> dict:
    paths = [str(GALAXY / "world" / "orrery.js"), str(GALAXY / "world" / "world.js"), str(GALAXY / "world" / "stations.js")]
    done = subprocess.run(["node", "-e", PROBE, *paths, json.dumps(FEED)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStationsView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = probed()

    def test_the_lamp_keeps_green_red_amber_and_dark_and_names_each_with_the_jobs_age(self):
        self.assertEqual(self.out["health"], {"host:alpha": "green", "host:beta": "red", "host:gamma": "amber", "host:delta": "dark", "host:omega": None})
        lamps = {key: deck["lamp"] for key, deck in self.out["decks"].items()}
        ages = {key: lamp["words"].rpartition(", ")[2] if ", " in lamp["words"] else None for key, lamp in lamps.items()}
        self.assertEqual({key: lamp["state"] for key, lamp in lamps.items()}, {"host:alpha": "green", "host:beta": "red", "host:gamma": "amber", "host:delta": "dark", "host:omega": "dark"})
        self.assertEqual(ages, {"host:alpha": "5 min ago", "host:beta": "1 d ago", "host:gamma": "40 s ago", "host:delta": None, "host:omega": None})
        self.assertEqual(len({lamp["words"] for lamp in lamps.values()}), 4)

    def test_every_station_stands_on_the_inner_orbit_inside_the_first_planet_ring(self):
        self.assertTrue(all(abs(away - self.out["inner"]) < 1e-9 for away in self.out["away"]), self.out["away"])
        self.assertLess(self.out["inner"], self.out["firstRing"])

    def test_a_deploy_without_a_readable_target_waits_at_its_planet_labelled_target_unknown(self):
        self.assertEqual([ship["id"] for ship in self.out["ships"]], ["deploy:deploy-1"])
        ship = self.out["ships"][0]
        self.assertEqual(ship["at"], self.out["planet"])
        self.assertIn("target unknown", ship["name"])

    def test_the_deck_shows_each_bays_probe_with_its_age_and_no_probe_without_one_and_the_hardware_plaque(self):
        deck = self.out["decks"]["host:alpha"]
        self.assertEqual([(bay["application"], bay["words"]) for bay in deck["bays"]], [("svc-db-postgres", "no probe"), ("web-app-nextcloud", "up 200, 2 min ago"), ("web-app-gitea", "down, 2 h ago")])
        self.assertEqual(deck["plaque"], ["CPU AMD EPYC 7302, 16 cores", "RAM 128 GB", "Disk 2 TB NVMe", "Disk 8 TB HDD"])
        self.assertEqual((self.out["bare"]["plaque"], self.out["bare"]["bays"], self.out["bare"]["lamp"]["state"]), (["Hardware not in the computer inventory"], [], "dark"))


if __name__ == "__main__":
    unittest.main()
