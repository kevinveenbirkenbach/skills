from __future__ import annotations

import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from docker_support import docker_status
from hub_case import HubCase
from kvb_orchestrator.audit import Audit
from kvb_orchestrator.containers import CONTAINER_LIMIT, CONTAINERS_POST
from kvb_orchestrator.galaxy import citadel
from kvb_orchestrator.github import GITHUB
from kvb_orchestrator.resources import RESOURCES, SAMPLES
from test_hub_galaxy_model import pull, write_sample
from test_resources_clock import (
    AFTER,
    BEFORE,
    BUSY,
    FOUR,
    TOP,
    Fixture,
    T,
    cpuclock,
    sampler,
    stat,
)

MACHINE = {"temp_c": 71.0, "temp_cap_c": 90.0, "cpu": 42.0, "bands": {"cpu": {"lower": 20.0, "upper": 70.0}, "ram": {"lower": 55.0, "upper": 80.0}}, "stops": {"cpu": 95.0, "ram": 92.0}}
SAMPLE = {
    "ram": 63.4, "swap": 25.0, "swap_total": 8388604,
    "cores": [{"core": 0, "load": 0.0}, {"core": 1, "load": 37.5}, {"core": 3, "load": 100.0}, {"core": 4, "load": 12.0}, {"core": 6, "load": 88.0}, {"core": 7, "load": 50.0}],
    "disks": [{"mount": "/", "used": 300, "total": 1000}, {"mount": "/home", "used": 750, "total": 1000}],
    "gpus": [{"name": "0000:01:00.0", "util": 40.0, "vram_used": 2 << 30, "vram_total": 8 << 30}],
}


def board(states: list[str]) -> dict:
    return {"at": 1.0, "containers": [{"id": f"{index:012x}", "name": f"app-{index}", "image": "img", "state": state, "status": "", "job": "", "logs": []} for index, state in enumerate(states)]}


def room(view: dict, sample: dict, containers: dict) -> dict:
    return citadel.engine_room(view, sample, containers)


class TestEngineRoom(unittest.TestCase):
    def test_a_sample_with_n_cores_yields_n_furnaces_from_the_least_to_the_most_flame(self):
        furnaces = room(MACHINE, SAMPLE, board([]))["furnaces"]
        self.assertEqual([(furnace["core"], furnace["load"]) for furnace in furnaces], [(core["core"], core["load"]) for core in SAMPLE["cores"]])
        flames = {furnace["load"]: furnace["flame"] for furnace in furnaces}
        self.assertEqual((flames[0.0], flames[100.0]), citadel.FLAME)
        self.assertEqual(sorted(flames.values()), [flames[load] for load in sorted(flames)])
        self.assertEqual(len(set(flames.values())), len(flames))

    def test_negative_control_a_sample_without_a_per_core_reading_lights_no_furnace(self):
        self.assertEqual(room(MACHINE, {**SAMPLE, "cores": None}, board([]))["furnaces"], [])

    def test_the_tank_level_is_the_used_ram_share_and_its_glass_marks_every_band_edge(self):
        tank = room(MACHINE, SAMPLE, board([]))["tank"]
        self.assertLessEqual(abs(tank["level"] - SAMPLE["ram"] / 100), 0.01)
        edges = [*MACHINE["bands"]["ram"].values(), MACHINE["stops"]["ram"]]
        self.assertEqual(tank["marks"], sorted(edge / 100 for edge in edges))

    def test_negative_control_without_limits_in_force_the_glass_carries_no_mark(self):
        self.assertEqual(room({**MACHINE, "bands": None, "stops": {"cpu": None, "ram": None}}, SAMPLE, board([]))["tank"]["marks"], [])

    def test_the_pressure_gauge_reads_the_used_swap_share(self):
        gauge = room(MACHINE, SAMPLE, board([]))["gauge"]
        self.assertAlmostEqual(gauge["value"], SAMPLE["swap"] / 100)
        self.assertNotEqual(gauge["label"], citadel.NO_SWAP)

    def test_without_a_swap_device_the_gauge_rests_at_zero_labelled_no_swap(self):
        self.assertEqual(room(MACHINE, {**SAMPLE, "swap": 0.0, "swap_total": 0}, board([]))["gauge"], {"value": 0.0, "label": "no swap"})

    def test_a_row_from_before_swap_total_reading_zero_shows_unknown_not_a_share(self):
        old = {key: value for key, value in SAMPLE.items() if key != "swap_total"}
        self.assertEqual(room(MACHINE, {**old, "swap": 0.0}, board([]))["gauge"], {"value": None, "label": "unknown"})
        self.assertAlmostEqual(room(MACHINE, old, board([]))["gauge"]["value"], SAMPLE["swap"] / 100)

    def test_each_disk_is_one_silo_filled_to_its_used_share(self):
        silos = room(MACHINE, SAMPLE, board([]))["silos"]
        self.assertEqual([(silo["mount"], silo["fill"]) for silo in silos], [(disk["mount"], disk["used"] / disk["total"]) for disk in SAMPLE["disks"]])

    def test_an_unnamed_disk_or_container_reads_unknown_never_none(self):
        found = room(MACHINE, {**SAMPLE, "disks": [{"used": 1, "total": 2}]}, {"containers": [{"state": "running"}]})
        self.assertEqual((found["silos"][0]["mount"], found["machines"][0]["name"]), ("unknown", "unknown"))

    def test_the_dynamo_turns_with_the_gpu_load_and_glows_with_its_memory_in_use(self):
        dynamo = room(MACHINE, SAMPLE, board([]))["dynamo"]
        gpu = SAMPLE["gpus"][0]
        self.assertEqual((dynamo["speed"], dynamo["glow"]), (gpu["util"] / 100, gpu["vram_used"] / gpu["vram_total"]))

    def test_a_sample_without_a_gpu_stands_the_dynamo_labelled_no_gpu_reading(self):
        for gpus in ([], None, [{"name": "0000:01:00.0", "util": None, "vram_used": None, "vram_total": None}]):
            with self.subTest(gpus=gpus):
                self.assertEqual(room(MACHINE, {**SAMPLE, "gpus": gpus}, board([]))["dynamo"], {"speed": None, "glow": None, "label": "no GPU reading"})

    def test_the_thermometer_shows_the_sampled_temperature_and_tints_the_room(self):
        thermometer = room(MACHINE, SAMPLE, board([]))["thermometer"]
        self.assertEqual(thermometer["temp"], MACHINE["temp_c"])
        self.assertIn(f"{MACHINE['temp_c']:g}", thermometer["label"])
        self.assertNotEqual(thermometer["tint"], citadel.NEUTRAL)

    def test_a_missing_temperature_shows_unknown_and_the_neutral_tint(self):
        self.assertEqual(room({**MACHINE, "temp_c": None}, SAMPLE, board([]))["thermometer"], {"temp": None, "label": "unknown", "tint": "neutral"})

    def test_a_running_container_turns_and_an_exited_one_stands(self):
        found = room(MACHINE, SAMPLE, board(["running", "exited"]))
        self.assertEqual([machine["turning"] for machine in found["machines"]], [True, False])
        self.assertEqual((found["hidden"], found["sign"]), (0, None))

    def test_the_forge_smoke_rises_with_the_cpu_load_and_an_unread_one_stays_unknown(self):
        self.assertEqual(room(MACHINE, SAMPLE, board([]))["smoke"], MACHINE["cpu"] / 100)
        self.assertIsNone(room({**MACHINE, "cpu": None}, {}, board([]))["smoke"])


class TestCitadelReadings(unittest.TestCase):
    def test_the_archive_counts_the_audit_rows_since_local_midnight_in_the_store(self):
        now = time.time()
        start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with tempfile.TemporaryDirectory() as folder:
            audit = Audit(Path(folder) / "audit.db")
            stamps = iter([start - 1, start, now - 1, now + 60])
            with mock.patch.object(time, "time", lambda: next(stamps)):
                for item in ("yesterday", "midnight", "today", "ahead"):
                    audit.append("galaxy-test", "hub", item, {})
            with mock.patch.object(Audit, "rows", side_effect=AssertionError("the archive reads every row")):
                self.assertEqual(citadel.archive(audit, now), 2)

    def test_the_goods_entrance_counts_the_open_issues_and_pull_requests(self):
        forge = {"issues": [{"state": "OPEN"}, {"state": "closed"}], "prs": [{"state": "open"}, {"state": "OPEN"}, {"state": "MERGED"}]}
        self.assertEqual(citadel.inbox(forge), {"issues": 1, "requests": 2})


class TestSamplerCores(Fixture):
    def cores(self, root: Path, ticks: dict[int, tuple[int, int]], t: int) -> list[float] | None:
        (self.proc / "stat").write_text(stat(ticks), encoding="utf-8")
        return cpuclock.clock_since(self.proc, root, self.state, t, sampler.BUCKET, (sampler.read_text, sampler.read_json, sampler.replace))[cpuclock.CORES]

    def test_the_sampler_reports_the_load_of_every_core_after_its_second_run(self):
        root = self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set())
        self.cores(root, BEFORE, T)
        self.assertEqual(self.cores(root, AFTER, T + 60), [{"core": core, "load": 100 * BUSY[core]} for core in sorted(BUSY)])

    def test_an_offline_core_keeps_the_numbers_of_the_others_through_to_the_furnaces(self):
        online = [core for core in FOUR if core != 1]
        root = self.tree("gap", {core: (mhz, TOP) for core, mhz in FOUR.items()}, {1})
        self.cores(root, {core: BEFORE[core] for core in online}, T)
        loads = self.cores(root, {core: AFTER[core] for core in online}, T + 60)
        furnaces = citadel.furnaces(loads)
        self.assertEqual([(furnace["core"], furnace["load"]) for furnace in furnaces], [(core, 100 * BUSY[core]) for core in online])
        self.assertEqual([furnace["core"] for furnace in citadel.furnaces(cpuclock.loads({3: 0.5, 5: 0.9}))], [3, 5])

    def test_negative_control_the_first_run_reports_no_core_load(self):
        root = self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set())
        self.assertIsNone(self.cores(root, BEFORE, T))


class TestCitadelRoute(HubCase):
    def test_the_citadel_read_builds_the_engine_room_from_what_the_hub_keeps(self):
        now = time.time()
        (self.kept / RESOURCES).mkdir(parents=True, exist_ok=True)
        (self.kept / RESOURCES / SAMPLES).write_text(json.dumps({**SAMPLE, "t": now - 30}) + "\n", encoding="utf-8")
        hub = self.httpd.hub
        hub.container_board.containers = board(["running", "exited"])["containers"]
        hub.audit.append("galaxy-test", "hub", "row", {})
        write_sample(self.kept / GITHUB, {"t": now, "viewer": "alpha", "prs": [pull("alpha/one", "feature/x", "OPEN", "SUCCESS")], "issues": [], "ci": {}})
        status, _, body = self.get(citadel.ROUTE)
        self.assertEqual(status, 200, body[:300])
        found = json.loads(body)
        engine = found["engine"]
        self.assertEqual(len(engine["furnaces"]), len(SAMPLE["cores"]))
        self.assertEqual([silo["mount"] for silo in engine["silos"]], [disk["mount"] for disk in SAMPLE["disks"]])
        self.assertEqual([machine["turning"] for machine in engine["machines"]], [True, False])
        self.assertGreaterEqual(found["archive"], 1)
        self.assertEqual(found["inbox"], {"issues": 0, "requests": 1})

    def test_thirty_containers_of_the_daemon_reach_the_citadel_as_the_kept_machines_and_a_sign_naming_the_rest(self):
        rows = [json.dumps({"ID": f"{index:012x}", "Names": f"app-{index}", "Image": "img", "State": "running", "Status": "Up", "Labels": ""}) for index in range(30)]
        sent = []
        with mock.patch.object(docker_status, "read", return_value="\n".join(rows) + "\n"):
            docker_status.post("", lambda base, route, payload: sent.append((route, payload)), "docker", self.kept / "workspaces", {})
        [(route, payload)] = sent
        status, _, body = self.post_json(route, payload, self.client())
        self.assertEqual(status, 200, body)
        status, _, body = self.get(citadel.ROUTE)
        engine = json.loads(body)["engine"]
        self.assertEqual(len(engine["machines"]), CONTAINER_LIMIT)
        self.assertEqual(engine["hidden"], 30 - CONTAINER_LIMIT)
        self.assertIn(str(30 - CONTAINER_LIMIT), engine["sign"])

    def test_a_reported_count_below_the_kept_containers_is_refused(self):
        payload = {"containers": board(["running", "exited"])["containers"], "reported": 1}
        self.assertNotEqual(self.post_json(CONTAINERS_POST, payload, self.client())[0], 200)

    def test_a_post_from_the_page_answers_405_and_without_its_guard_403(self):
        status, headers, _ = self.post_json(citadel.ROUTE, {}, self.guard(self.host))
        self.assertEqual((status, headers["allow"]), (405, "GET"))
        self.assertEqual(self.post_json(citadel.ROUTE, {}, self.local())[0], 403)


if __name__ == "__main__":
    unittest.main()
