from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from test_harbour_galaxy_e2e import INIT
from test_hub_galaxy_view import FEED

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-406-host-stations-shots")
SUN = "github.com/infinito-nexus"
STATION = "host:alpha.example.org"
HOST = "http://alpha.example.org/"
HARDWARE = {"class": "server", "cpu": "AMD EPYC 7302, 16 cores", "ram": "128 GB", "disks": ["2 TB NVMe", "8 TB HDD"]}
JOB = {"job": "deploy-1-1700000000000000001", "kind": "deploy", "cmd": "alpha.example.org", "status": "finished", "exit": 0, "start": 1797539000, "end": 1797539600}
STATIONS_FEED = {
    **FEED,
    "suns": [*FEED["suns"], {"id": SUN, "galaxy": "hub:home", "provider": "github", "owner": "infinito-nexus", "kind": "organization", "linked": True, "orbit": {"slot": 2}}],
    "stations": [{
        "id": STATION, "sun": SUN, "type": "server", "health": "green", "lamp": {"state": "green", "age": 600}, "groups": ["web-app-nextcloud", "svc-db-postgres"],
        "applications": ["svc-db-postgres", "web-app-nextcloud"], "hardware": HARDWARE, "orbit": {"slot": 0}, "desk": [JOB],
        "bays": [{"application": "svc-db-postgres", "probe": None}, {"application": "web-app-nextcloud", "probe": {"ok": True, "status": 200, "age": 120}}],
    }],
    "hosts": "ok",
    "hosts_errors": [],
}
DOCK = """(async () => {@HELPERS@
  const SUN = @SUN@;
  const STATION = @STATION@;
  const HOST = @HOST@;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  await screenShown(8000);
  const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
  if (ready !== "true") {
    return {error: `galaxy not ready: ${ready}`};
  }
  await until(() => spot(SUN), 15000);
  spot(SUN).click();
  const z1 = await until(() => screen().dataset.level === "z1" && screen().dataset.sun, 8000);
  const station = await until(() => spot(STATION), 8000);
  if (!station) {
    return {error: "no station spot at Z1", z1};
  }
  const named = station.getAttribute("aria-label");
  station.click();
  const deck = await until(() => document.querySelector("#main .galaxy-dock"), 8000);
  if (!deck) {
    return {error: "no deck after flying to the station", z1, named};
  }
  const lamp = deck.querySelector(".galaxy-dock-lamp").dataset.lamp;
  const plaque = all(".galaxy-dock-line", deck).map((node) => node.textContent);
  const bays = all(".galaxy-dock-bay", deck).map((node) => [node.dataset.application, node.dataset.probe]);
  const desk = all(".joblog-pick", deck).map((node) => node.dataset.job);
  deck.querySelector(".joblog-pick").click();
  const blurred = await until(() => deck.querySelector(".joblog-term.blurred"), 4000);
  const ghost = blurred ? !blurred.textContent.includes("output") : null;
  const asked = performance.getEntriesByType("resource").map((entry) => entry.name);
  const refused = window.refused.slice();
  await fetch(HOST).catch(() => null);
  const control = await until(() => window.refused.length > refused.length && window.refused.slice(refused.length), 4000);
  return {z1, named, lamp, plaque, bays, desk, blurred: Boolean(blurred), ghost, asked, requests: window.galaxyRequests.slice(), origin: location.origin, refused, control};
})()"""
REFUSED = """
  window.refused = [];
  document.addEventListener("securitypolicyviolation", (event) => window.refused.push(event.blockedURI));
"""


def probe() -> str:
    return DOCK.replace("@HELPERS@", base.HELPERS).replace("@SUN@", json.dumps(SUN)).replace("@STATION@", json.dumps(STATION)).replace("@HOST@", json.dumps(HOST))


def init() -> str:
    return INIT.replace("@FEED@", json.dumps(STATIONS_FEED)).replace("@SURFACE@", "{}").replace("@EXTRA@", REFUSED)


@unittest.skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class TestHostStations(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def docked(self) -> dict:
        step = {"width": 1366, "height": 768, "url": f"{self.base}?406-dock#harbour/galaxy", "probe": probe(), "shot": str(OUT / "chromium-station-deck.png")}
        data = self.drive([step], None, init=init())
        (OUT / "chromium-station-deck.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_a_station_at_z1_docks_to_its_deck_with_one_bay_per_application_and_the_hardware_plaque(self):
        found = self.docked()
        self.assertEqual(found["z1"], SUN, found)
        self.assertTrue(found["named"].startswith("Station alpha.example.org"), found)
        self.assertEqual(found["lamp"], "green", found)
        self.assertEqual(found["plaque"], [f"CPU {HARDWARE['cpu']}", f"RAM {HARDWARE['ram']}", *(f"Disk {disk}" for disk in HARDWARE["disks"])], found)
        self.assertEqual(found["bays"], [["svc-db-postgres", "none"], ["web-app-nextcloud", "up"]], found)
        self.assertEqual(found["desk"], [JOB["job"]], found)
        self.assertEqual((found["blurred"], found["ghost"]), (True, True), found)

    def test_the_harbour_page_opens_no_connection_to_any_host_of_the_inventory(self):
        found = self.docked()
        hosts = {urlsplit(name).netloc for name in found["asked"] if not name.startswith(("data:", "blob:"))}
        self.assertEqual(hosts, {urlsplit(found["origin"]).netloc}, found["asked"])
        self.assertFalse(any("alpha.example.org" in name for name in found["asked"]), found["asked"])
        self.assertTrue(all(request.startswith("/api/galaxy") for request in found["requests"]), found["requests"])
        self.assertEqual((found["refused"], found["control"]), ([], [HOST]), found)


if __name__ == "__main__":
    unittest.main()
