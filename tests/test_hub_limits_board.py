"""Exercise requirements 084 and 091: the order check, the pixel-to-value mapping and the staged-change classification of the page, and the hub's limits endpoint taking a batch of staged values under one passkey proof."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import subprocess
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT, key, signing
from kvb_orchestrator import limiting

MODULE = HUB / "templates" / "limits.js"
LIMITS_PY = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "limits.py"
CALM = {metric: dict(zip(("lower", "upper", "stop", "mayday"), values, strict=True)) for metric, values in limiting.PROFILE_TABLE["calm"].items()}
BALANCED = {metric: dict(zip(("lower", "upper", "stop", "mayday"), values, strict=True)) for metric, values in limiting.PROFILE_TABLE["balanced"].items()}


def load_limits():
    spec = importlib.util.spec_from_file_location("kvb_test_limits_board", LIMITS_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def changed(base: dict, metric: str, level: str, value: object) -> dict:
    data = copy.deepcopy(base)
    data[metric][level] = value
    return data


BROKEN = {
    "upper below lower": changed(BALANCED, "cpu", "upper", 60),
    "stop equals upper": changed(BALANCED, "ram", "stop", 90),
    "mayday below stop": changed(BALANCED, "psi", "mayday", 20),
    "above 100": changed(BALANCED, "disk", "mayday", 101),
    "negative": changed(BALANCED, "swap", "lower", -1),
    "text value": changed(BALANCED, "cpu", "lower", "70"),
    "bool value": changed(BALANCED, "cpu", "lower", True),
    "missing level": {**copy.deepcopy(BALANCED), "cpu": {"lower": 70, "upper": 90, "stop": 95}},
    "extra level": changed(BALANCED, "cpu", "panic", 99),
    "missing metric": {metric: levels for metric, levels in BALANCED.items() if metric != "psi"},
    "extra metric": {**copy.deepcopy(BALANCED), "gpu": {"lower": 1, "upper": 2, "stop": 3, "mayday": 4}},
    "no object": [1, 2, 3],
    "above 2^53": changed(BALANCED, "disk", "stop", {"value": 1e16, "unit": "GB"}),
}
PROBE = """
const L = require(process.argv[1]);
const [calm, balanced, broken] = JSON.parse(process.argv[2]);
const profiles = {calm, balanced};
console.log(JSON.stringify({
  valid: [L.problem(calm), L.problem(balanced)],
  broken: Object.fromEntries(Object.entries(broken).map(([name, value]) => [name, L.problem(value)])),
  tighter: L.loosened(calm, balanced),
  looser: L.loosened(balanced, calm).map((change) => `${change.metric}.${change.level}`),
  one: L.loosened(L.withValue(calm, "cpu", "upper", 71), calm),
  lower: L.loosened(L.withValue(calm, "cpu", "lower", 49), calm),
  equal: L.loosened(calm, calm),
  unset: L.loosened(calm, null).length,
  said: L.loosened(L.withValue(calm, "ram", "mayday", 96), calm).map(L.said),
  profile: [L.profileOf(calm, profiles), L.profileOf(L.withValue(calm, "cpu", "lower", 49), profiles), L.profileOf(null, profiles)],
  untouched: calm.cpu.upper,
  round: Array.from({length: 101}, (_, value) => value).filter((value) => L.valueAt(L.pixelOf(value, 6, 114), 6, 114) !== value),
  pixels: [L.pixelOf(100, 6, 114), L.pixelOf(0, 6, 114), L.pixelOf(50, 6, 114), L.pixelOf(90, 6, 114)],
  edges: [L.valueAt(-40, 6, 114), L.valueAt(500, 6, 114), L.valueAt(6, 6, 114), L.valueAt(114, 6, 114), L.valueAt(L.pixelOf(85, 6, 114) + 0.4, 6, 114), L.valueAt(L.pixelOf(85, 6, 114) - 0.6, 6, 114)],
  staged: {
    tighter: L.review(balanced, balanced, {"cpu.upper": 85, "ram.lower": 60}),
    mixed: L.review(balanced, balanced, {"cpu.upper": 85, "ram.stop": 96, "disk.mayday": 99}),
    same: L.review(balanced, balanced, {"cpu.upper": 90}),
    above: L.review(balanced, balanced, {"cpu.upper": 96}),
    below: L.review(balanced, balanced, {"cpu.stop": 89}),
    neither: L.review(L.withValue(balanced, "swap", "upper", 10), balanced, {"cpu.lower": 60}),
    nan: L.review(balanced, balanced, {"psi.lower": NaN}).broken,
    first: L.review(balanced, null, {"cpu.upper": 85}).loose.length,
    untouched: balanced.cpu.upper,
  },
  shown: L.SHOWN,
  meanings: L.SHOWN.map(L.meaning),
  metrics: L.METRICS,
  measures: L.METRICS.map(L.measures),
  measured: Object.keys(L.MEASURES),
  applied: L.applied(calm, {"cpu.upper": 65, "psi.mayday": 39}),
}));
"""


TOTALS = {"cpu": 16, "ram": 64.0, "swap": 8.0, "disk": 1000.0}
GB_STOP = {"value": 50, "unit": "GB"}
UNIT_CASES = {
    "mixed": changed(changed(BALANCED, "disk", "stop", GB_STOP), "cpu", "upper", {"value": 14.4, "unit": "cores"}),
    "flipped": changed(BALANCED, "disk", "stop", {"value": 160, "unit": "GB"}),
    "psi in GB": changed(BALANCED, "psi", "stop", {"value": 30, "unit": "GB"}),
    "beyond the total": changed(BALANCED, "ram", "lower", {"value": 65, "unit": "GB"}),
}
UNIT_PROBE = """
const L = require(process.argv[1]);
const [balanced, totals, cases] = JSON.parse(process.argv[2]);
const stop = {value: 50, unit: "GB"};
console.log(JSON.stringify({
  toGb: L.converted("disk", 95, "GB", totals),
  back: L.converted("disk", stop, "percent", totals),
  cores: L.converted("cpu", 90, "cores", totals),
  ramGb: L.converted("ram", 90, "GB", totals),
  same: L.converted("disk", stop, "GB", totals),
  unknown: L.converted("disk", 95, "GB", {...totals, disk: null}),
  drag: L.inUnit("disk", 97, "GB", totals),
  dragPercent: L.inUnit("disk", 97, "percent", totals),
  share: [L.share("disk", stop, totals), L.share("cpu", {value: 4, unit: "cores"}, totals), L.share("psi", 30, totals)],
  problems: Object.fromEntries(Object.entries(cases).map(([name, value]) => [name, L.problem(value, totals)])),
  diskless: Object.fromEntries(Object.entries(cases).map(([name, value]) => [name, L.problem(value, {...totals, disk: null})])),
  loose: L.loosened(L.withValue(balanced, "disk", "stop", {value: 40, unit: "GB"}), balanced).map((change) => `${change.metric}.${change.level}`),
  equal: L.loosened(L.withValue(balanced, "disk", "stop", stop), balanced).map((change) => `${change.metric}.${change.level}`),
  sameUnit: [60, 40].map((value) => L.loosened(L.withValue(L.withValue(balanced, "disk", "stop", stop), "disk", "stop", {value, unit: "GB"}), L.withValue(balanced, "disk", "stop", stop)).map((change) => `${change.metric}.${change.level}`)),
  kinds: [L.review(balanced, balanced, {"disk.stop": {value: 40, unit: "GB"}}, totals), L.review(balanced, balanced, {"disk.stop": {value: 60, unit: "GB"}}, totals)].map((review) => review.changes.map((change) => change.kind)),
  broken: L.review(balanced, balanced, {"disk.stop": {value: 160, unit: "GB"}}, totals).broken,
  said: [L.said({metric: "disk", level: "stop", from: 95, to: stop}), L.said({metric: "disk", level: "stop", from: stop, to: {value: 40, unit: "GB"}})],
  profile: L.profileOf(L.withValue(balanced, "disk", "stop", stop), {balanced}),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLimitUnitsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = json.dumps([BALANCED, TOTALS, UNIT_CASES])
        done = subprocess.run(["node", "-e", UNIT_PROBE, str(MODULE), args], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)
        cls.limits = load_limits()

    def test_a_unit_switch_converts_the_value_at_the_current_total_and_back(self):
        self.assertEqual(self.data["toGb"], GB_STOP)
        self.assertEqual(self.data["back"], 95)
        self.assertEqual(self.data["cores"], {"value": 14.4, "unit": "cores"})
        self.assertEqual(self.data["ramGb"], {"value": 6.4, "unit": "GB"})
        self.assertEqual(self.data["same"], GB_STOP)
        self.assertIsNone(self.data["unknown"])
        self.assertEqual(self.data["share"], [95, 25, 30])

    def test_a_dragged_line_keeps_the_unit_of_its_level(self):
        self.assertEqual(self.data["drag"], {"value": 30, "unit": "GB"})
        self.assertEqual(self.data["dragPercent"], 97)

    def test_the_page_and_limits_py_judge_mixed_units_alike(self):
        for name, value in UNIT_CASES.items():
            with self.subTest(name=name):
                self.assertEqual(self.data["problems"][name] is None, self.limits.problem(value, TOTALS) is None)
        self.assertIsNone(self.data["problems"]["mixed"])
        self.assertIn("breaks lower < upper < STOP < MAYDAY", self.data["problems"]["flipped"])
        self.assertEqual(self.data["problems"]["psi in GB"], "PSI holds a level whose unit is not one of percent")
        self.assertEqual(self.data["problems"]["beyond the total"], "RAM holds a level beyond its current total")

    def test_without_the_disk_total_the_page_and_limits_py_refuse_every_gb_disk_level_alike(self):
        diskless = {**TOTALS, "disk": None}
        cases = {**UNIT_CASES, "all GB": changed(changed(changed(changed(BALANCED, "disk", "lower", {"value": 300, "unit": "GB"}), "disk", "upper", {"value": 150, "unit": "GB"}), "disk", "stop", GB_STOP), "disk", "mayday", {"value": 5, "unit": "GB"})}
        done = subprocess.run(["node", "-e", UNIT_PROBE, str(MODULE), json.dumps([BALANCED, TOTALS, cases])], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)["diskless"]
        for name, value in cases.items():
            with self.subTest(name=name):
                self.assertEqual(found[name] is None, self.limits.problem(value, diskless) is None)
        self.assertEqual(found["all GB"], "Disk holds a level in GB while its current total is unknown")
        self.assertIsNone(self.limits.problem(cases["all GB"], TOTALS))

    def test_fewer_gb_free_is_looser_and_any_change_of_unit_needs_the_passkey(self):
        self.assertEqual(self.data["loose"], ["disk.stop"])
        self.assertEqual(self.data["equal"], ["disk.stop"])
        self.assertEqual(self.data["sameUnit"], [[], ["disk.stop"]])
        self.assertEqual(self.data["kinds"], [["looser"], ["tighter"]])
        self.assertEqual(self.data["broken"]["level"], "stop")
        self.assertIn("Disk STOP 160 GB free breaks", self.data["broken"]["words"])
        self.assertEqual(self.data["said"], ["Disk STOP 95 % → 50 GB free", "Disk STOP 50 → 40 GB free"])
        self.assertIsNone(self.data["profile"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLimitsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = json.dumps([CALM, BALANCED, BROKEN])
        done = subprocess.run(["node", "-e", PROBE, str(MODULE), args], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)
        cls.limits = load_limits()

    def test_the_profiles_pass_and_every_broken_object_is_named(self):
        self.assertEqual(self.data["valid"], [None, None])
        for name, why in self.data["broken"].items():
            with self.subTest(name=name):
                self.assertIsInstance(why, str)
        self.assertIn("breaks lower < upper < STOP < MAYDAY", self.data["broken"]["upper below lower"])

    def test_the_page_and_limits_py_refuse_the_same_objects(self):
        for name, value in BROKEN.items():
            with self.subTest(name=name):
                self.assertIsNotNone(self.limits.problem(value))
                self.assertIsNotNone(self.data["broken"][name])
        self.assertIsNone(self.limits.problem(CALM))

    def test_a_lower_or_equal_value_is_tighter_and_a_higher_one_looser(self):
        self.assertEqual(self.data["tighter"], [])
        self.assertEqual(self.data["equal"], [])
        self.assertEqual(self.data["lower"], [])
        self.assertEqual(self.data["one"], [{"metric": "cpu", "level": "upper", "from": 70, "to": 71}])
        higher = [f"{metric}.{level}" for metric, levels in BALANCED.items() for level, value in levels.items() if value > CALM[metric][level]]
        self.assertEqual(self.data["looser"], higher)
        self.assertNotIn("psi.lower", higher)
        self.assertEqual(self.data["unset"], 20)
        self.assertEqual(self.data["said"], ["RAM MAYDAY 95 → 96 %"])

    def test_a_profile_is_named_only_while_every_value_matches_and_with_value_copies(self):
        self.assertEqual(self.data["profile"], ["calm", None, None])
        self.assertEqual(self.data["untouched"], 70)

    def test_a_pixel_maps_to_its_whole_percent_and_back_and_clamps_at_the_edges(self):
        self.assertEqual(self.data["round"], [])
        top, bottom, middle, ninety = self.data["pixels"]
        self.assertEqual((top, bottom, middle), (6, 114, 60))
        self.assertAlmostEqual(ninety, 16.8)
        self.assertEqual(self.data["edges"], [100, 0, 100, 0, 85, 86])

    def test_staged_changes_are_classified_tighter_or_looser_and_only_looser_ones_need_the_passkey(self):
        staged = self.data["staged"]
        tighter = staged["tighter"]
        self.assertEqual(tighter["changes"], [{"metric": "cpu", "level": "upper", "from": 90, "to": 85, "kind": "tighter"}, {"metric": "ram", "level": "lower", "from": 70, "to": 60, "kind": "tighter"}])
        self.assertEqual((tighter["loose"], tighter["broken"]), ([], None))
        self.assertEqual((tighter["next"]["cpu"]["upper"], tighter["next"]["ram"]["lower"], tighter["next"]["disk"]), (85, 60, BALANCED["disk"]))
        mixed = staged["mixed"]
        self.assertEqual([change["kind"] for change in mixed["changes"]], ["tighter", "looser", "looser"])
        self.assertEqual(mixed["loose"], [{"metric": "ram", "level": "stop", "from": 94, "to": 96}, {"metric": "disk", "level": "mayday", "from": 98, "to": 99}])
        self.assertIsNone(mixed["broken"])
        self.assertEqual((staged["same"]["changes"], staged["same"]["loose"]), ([], []))
        self.assertEqual(staged["first"], 20)
        self.assertEqual(staged["untouched"], 90)
        self.assertEqual(self.data["applied"], changed(changed(CALM, "cpu", "upper", 65), "psi", "mayday", 39))

    def test_an_order_break_blocks_the_batch_and_names_the_moved_line(self):
        staged = self.data["staged"]
        order = "breaks lower < upper < STOP < MAYDAY"
        self.assertEqual(staged["above"]["broken"], {"metric": "cpu", "level": "upper", "words": f"CPU upper 96 % {order}: it must stay below STOP 95 %"})
        self.assertEqual(staged["above"]["loose"], [])
        self.assertEqual(staged["below"]["broken"], {"metric": "cpu", "level": "stop", "words": f"CPU STOP 89 % {order}: it must stay above upper 90 %"})
        self.assertEqual(staged["neither"]["broken"], {"metric": "swap", "level": "upper", "words": f"Swap upper 10 % {order}: it must stay above lower 20 %"})
        self.assertEqual(staged["nan"], {"metric": "psi", "level": "lower", "words": "PSI lower is no percent from 0 to 100"})

    def test_every_level_and_the_target_has_a_meaning_led_by_its_name(self):
        self.assertEqual(self.data["shown"], ["lower", "upper", "stop", "mayday", "target"])
        names = ["lower", "upper", "STOP", "MAYDAY", "target"]
        for name, words in zip(names, self.data["meanings"], strict=True):
            with self.subTest(level=name):
                self.assertTrue(words.startswith(f"{name}: "), words)
                self.assertNotIn(chr(0x2014), words)
        self.assertIn("upper: the queue starts no job whose footprint would lift the load above it", self.data["meanings"][1])

    def test_every_metric_has_a_meaning_led_by_its_name(self):
        self.assertEqual(self.data["metrics"], list(self.limits.METRICS))
        self.assertEqual(sorted(self.data["measured"]), sorted(self.limits.METRICS))
        for name, words in zip(["CPU", "RAM", "Swap", "Disk", "PSI"], self.data["measures"], strict=True):
            with self.subTest(metric=name):
                self.assertTrue(words.startswith(f"{name}: "), words)
                self.assertGreater(len(words), len(name) + 12, words)
                self.assertNotIn("undefined", words)
                self.assertNotIn(chr(0x2014), words)
        self.assertIn("MemAvailable", self.data["measures"][1])
        self.assertIn("avg10", self.data["measures"][4])


class TestHubLimits(HubCase):
    def setUp(self):
        super().setUp()
        self.limits = load_limits()

    def stored(self) -> object:
        file = self.council / "limits.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None

    def view(self) -> dict:
        status, _, body = self.get("/api/limits")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def request(self, limits: object) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/limits/sign", {"limits": limits, "base": self.view()["base"]}, self.guard(self.host))
        return status, body

    def save(self, limits: object, proof: object) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/limits", {"limits": limits, "base": self.view()["base"], "proof": proof}, self.guard(self.host))
        return status, body

    def test_the_view_names_the_profiles_the_levels_and_no_limits_without_a_file(self):
        found = self.view()
        self.assertEqual((found["limits"], found["why"], found["target"]), (None, None, None))
        self.assertEqual((found["metrics"], found["levels"]), (list(self.limits.METRICS), list(self.limits.LEVELS)))
        self.assertEqual(sorted(found["profiles"]), ["balanced", "calm", "max"])
        for name, values in found["profiles"].items():
            with self.subTest(profile=name):
                self.assertIsNone(self.limits.problem(values))
        self.assertEqual((found["profiles"]["calm"]["cpu"]["lower"], found["profiles"]["calm"]["cpu"]["upper"]), (50, 70))
        self.assertEqual((found["profiles"]["balanced"]["ram"]["lower"], found["profiles"]["balanced"]["ram"]["upper"]), (70, 90))
        self.assertEqual((found["profiles"]["max"]["cpu"]["lower"], found["profiles"]["max"]["cpu"]["upper"]), (80, 95))

    def test_every_profile_value_grows_from_calm_over_balanced_to_max(self):
        table = limiting.PROFILE_TABLE
        for metric in self.limits.METRICS:
            for index in range(len(self.limits.LEVELS)):
                with self.subTest(metric=metric, level=self.limits.LEVELS[index]):
                    self.assertLessEqual(table["calm"][metric][index], table["balanced"][metric][index])
                    self.assertLessEqual(table["balanced"][metric][index], table["max"][metric][index])

    def test_the_view_carries_the_live_target_of_cpu_and_ram(self):
        self.write_council({"limits.json": BALANCED, "limits-target.json": {"ram": 80.5, "cpu": 84, "psi": 0.2, "stepped": 1, "samples": []}})
        found = self.view()
        self.assertEqual((found["limits"], found["target"]), (BALANCED, {"ram": 80.5, "cpu": 84}))

    def test_a_tighter_value_saves_without_a_signature(self):
        self.write_council({"limits.json": BALANCED})
        status, body = self.request(CALM)
        self.assertEqual((status, json.loads(body)["payload"]), (200, None), body)
        status, body = self.save(CALM, None)
        self.assertEqual(status, 200, body)
        self.assertEqual((self.stored(), json.loads(body)["limits"]), (CALM, CALM))
        self.assertFalse((self.council / self.limits.LAST).exists())
        self.assertEqual(self.limits.read(self.council, None, True), (CALM, None))

    def test_a_looser_value_is_refused_without_a_proof_and_saved_with_one(self):
        self.write_council({"limits.json": CALM})
        looser = changed(CALM, "cpu", "upper", 75)
        self.assertEqual(self.save(looser, None), (400, b"not signed: no signature\n"))
        self.assertEqual(self.stored(), CALM)
        signer = self.pin()
        status, body = self.request(looser)
        self.assertEqual(status, 200, body)
        payload = json.loads(body)["payload"]
        self.assertEqual(payload["items"], [signing.item_hash(signing.limits_item(looser))])
        self.assertEqual(self.save(looser, key(-7, "stranger").proof(payload, self.origin)), (400, b"not signed: the signing key is not pinned\n"))
        other = changed(CALM, "cpu", "upper", 80)
        self.assertEqual(self.save(other, signer.proof(payload, self.origin)), (400, b"not signed: the signature does not list this item\n"))
        self.assertEqual(self.stored(), CALM)
        proof = signer.proof(payload, self.origin)
        status, body = self.save(looser, proof)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stored(), looser)
        self.save(CALM, None)
        status, body = self.save(looser, proof)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.stored(), CALM)

    def test_a_batch_of_tighter_staged_values_saves_in_one_request_without_a_signature(self):
        self.write_council({"limits.json": BALANCED})
        batch = changed(changed(changed(BALANCED, "cpu", "upper", 85), "ram", "lower", 60), "psi", "stop", 25)
        status, body = self.request(batch)
        self.assertEqual((status, json.loads(body)["payload"]), (200, None), body)
        status, body = self.save(batch, None)
        self.assertEqual((status, self.stored(), json.loads(body)["limits"]), (200, batch, batch), body)

    def test_a_mixed_batch_needs_one_proof_over_the_whole_batch_and_is_refused_without_it(self):
        self.write_council({"limits.json": BALANCED})
        batch = changed(changed(changed(BALANCED, "cpu", "upper", 85), "ram", "stop", 96), "disk", "mayday", 99)
        self.assertEqual(self.save(batch, None), (400, b"not signed: no signature\n"))
        self.assertEqual(self.stored(), BALANCED)
        signer = self.pin()
        status, body = self.request(batch)
        self.assertEqual(status, 200, body)
        payload = json.loads(body)["payload"]
        self.assertEqual(payload["items"], [signing.item_hash(signing.limits_item(batch))])
        proof = signer.proof(payload, self.origin)
        wider = changed(batch, "swap", "upper", 61)
        self.assertEqual(self.save(wider, proof), (400, b"not signed: the signature does not list this item\n"))
        self.assertEqual(self.stored(), BALANCED)
        status, body = self.save(batch, proof)
        self.assertEqual((status, self.stored()), (200, batch), body)
        self.assertEqual(self.limits.read(self.council, None, False), (batch, None))

    def test_a_batch_breaking_the_order_is_refused_whole_and_writes_nothing(self):
        self.write_council({"limits.json": BALANCED})
        batch = changed(changed(BALANCED, "cpu", "lower", 60), "cpu", "upper", 96)
        why = self.limits.problem(batch)
        self.assertIsNotNone(why)
        self.assertEqual(self.request(batch), (400, f"{why}\n".encode()))
        self.assertEqual(self.save(batch, None), (400, f"{why}\n".encode()))
        self.assertEqual(self.stored(), BALANCED)

    def test_a_first_save_without_a_file_needs_the_passkey_even_for_calm(self):
        self.assertEqual(self.save(CALM, None), (400, b"not signed: no signature\n"))
        self.assertIsNone(self.stored())
        signer = self.pin()
        status, body = self.request(CALM)
        self.assertEqual(status, 200, body)
        status, body = self.save(CALM, signer.proof(json.loads(body)["payload"], self.origin))
        self.assertEqual((status, self.stored()), (200, CALM), body)

    def test_the_hub_refuses_exactly_what_limits_py_refuses_and_writes_nothing(self):
        self.write_council({"limits.json": BALANCED})
        for name, value in BROKEN.items():
            with self.subTest(name=name):
                why = self.limits.problem(value)
                self.assertEqual(self.request(value), (400, f"{why}\n".encode()))
                self.assertEqual(self.save(value, None), (400, f"{why}\n".encode()))
                self.assertEqual(self.stored(), BALANCED)

    def test_a_level_switched_to_gb_and_back_round_trips_through_the_api(self):
        self.write_council({"limits.json": BALANCED})
        with mock.patch.object(limiting.Limiting, "limit_totals", return_value=TOTALS):
            self.assertEqual((self.view()["totals"], self.view()["units"]["psi"]), (TOTALS, ["percent"]))
            switched = changed(BALANCED, "disk", "stop", GB_STOP)
            self.assertEqual(self.save(switched, None), (400, b"not signed: no signature\n"))
            signer = self.pin()
            status, body = self.request(switched)
            status, body = self.save(switched, signer.proof(json.loads(body)["payload"], self.origin))
            self.assertEqual((status, self.stored(), json.loads(body)["limits"]["disk"]["stop"]), (200, switched, GB_STOP), body)
            self.assertEqual(self.view()["limits"], switched)
            fewer = changed(BALANCED, "disk", "stop", {"value": 40, "unit": "GB"})
            self.assertEqual(self.save(fewer, None), (400, b"not signed: no signature\n"))
            self.assertEqual(self.stored(), switched)
            more = changed(BALANCED, "disk", "stop", {"value": 60, "unit": "GB"})
            status, body = self.save(more, None)
            self.assertEqual((status, self.stored()), (200, more), body)
            self.assertEqual(self.save(BALANCED, None), (400, b"not signed: no signature\n"))
            psi = changed(BALANCED, "psi", "stop", {"value": 30, "unit": "GB"})
            self.assertEqual(self.save(psi, None), (400, b"psi holds a level whose unit is not one of percent\n"))

    def test_a_forged_disk_total_never_turns_a_loosening_into_a_save_without_the_passkey(self):
        held_gb = {**BALANCED, "disk": {level: {"value": value, "unit": "GB"} for level, value in zip(self.limits.LEVELS, (150, 100, 50, 25), strict=True)}}
        loose = {**BALANCED, "disk": {"lower": 70, "upper": 80, "stop": 92, "mayday": 99}}
        same_unit = {**BALANCED, "disk": {level: {"value": value, "unit": "GB"} for level, value in zip(self.limits.LEVELS, (160, 110, 60, 30), strict=True)}}
        self.write_council({"limits.json": held_gb})
        for disk in (500.0, 10000.0):
            with self.subTest(disk=disk):
                self.limits.publish(self.council, {**TOTALS, "disk": disk})
                self.assertEqual(self.view()["totals"]["disk"], disk)
                self.assertIsInstance(self.view()["totals_age"], float)
                status, body = self.request(loose)
                self.assertEqual(status, 200, body)
                self.assertIsNotNone(json.loads(body)["payload"])
                self.assertEqual(self.save(loose, None), (400, b"not signed: no signature\n"))
                self.assertEqual(self.stored(), held_gb)
        self.assertFalse(self.limits.looser("disk", 92, {"value": 50, "unit": "GB"}, {**TOTALS, "disk": 10000.0}))
        status, body = self.save(same_unit, None)
        self.assertEqual((status, self.stored()), (200, same_unit), body)

    def test_without_the_watch_totals_gb_disk_levels_show_unverifiable_and_the_hub_writes_no_last_copy(self):
        huge = {**BALANCED, "disk": {level: {"value": value, "unit": "GB"} for level, value in zip(self.limits.LEVELS, (5000, 4000, 3000, 2000), strict=True)}}
        self.write_council({"limits.json": huge})
        found = self.view()
        self.assertEqual((found["limits"], found["why"], found["unverified"], found["totals"]["disk"]), (huge, None, ["disk"], None))
        self.assertFalse((self.council / self.limits.LAST).exists())
        self.assertFalse((self.council / self.limits.FACTS).exists())
        why = "disk holds a level in GB while its current total is unknown"
        self.assertEqual(self.request(huge), (400, f"{why}\n".encode()))
        self.write_council({"limits.json": BALANCED})
        self.assertEqual((self.view()["limits"], self.view()["unverified"]), (BALANCED, []))
        self.assertFalse((self.council / self.limits.LAST).exists())

    def test_over_the_totals_the_watch_kept_the_hub_gives_the_watch_verdict(self):
        huge = {**BALANCED, "disk": {level: {"value": value, "unit": "GB"} for level, value in zip(self.limits.LEVELS, (5000, 4000, 3000, 2000), strict=True)}}
        mixed = {**BALANCED, "disk": {"lower": 70, "upper": {"value": 100, "unit": "GB"}, "stop": 95, "mayday": {"value": 10, "unit": "GB"}}}
        self.write_council({"limits.json": BALANCED})
        self.limits.publish(self.council, TOTALS)
        self.assertEqual(self.view()["totals"], TOTALS)
        for value in (huge, mixed):
            with self.subTest(disk=value["disk"]):
                why = self.limits.problem(value, TOTALS)
                status, body = self.request(value)
                self.assertEqual(status == 200, why is None, body)
                if why is not None:
                    self.assertEqual(body, f"{why}\n".encode())
        self.assertIsNotNone(self.limits.problem(huge, TOTALS))
        self.assertIsNone(self.limits.problem(mixed, TOTALS))
        signer = self.pin()
        status, body = self.request(mixed)
        status, body = self.save(mixed, signer.proof(json.loads(body)["payload"], self.origin))
        self.assertEqual((status, self.stored()), (200, mixed), body)
        found = self.view()
        self.assertEqual((found["limits"], found["why"], found["unverified"]), (mixed, None, []))

    def test_the_routes_take_only_their_fields_and_the_page_guard(self):
        self.assertEqual(self.post_json("/api/limits", {"limits": CALM, "proof": None}, {"Host": self.host})[0], 403)
        self.assertEqual(self.save(CALM, None)[0], 400)
        status, _, body = self.post_json("/api/limits", {"limits": CALM, "base": None}, self.guard(self.host))
        self.assertEqual((status, body), (400, b"missing argument proof\n"))
        self.write_council({"limits.json": CALM})
        unbased = self.post_json("/api/limits", {"limits": CALM, "proof": None}, self.guard(self.host))[0]
        self.assertEqual((unbased, self.save(CALM, None)[0]), (400, 200))
        status, _, body = self.post_json("/api/limits/sign", {"limits": CALM, "base": None, "extra": 1}, self.guard(self.host))
        self.assertEqual((status, body), (400, b"unknown argument extra\n"))


if __name__ == "__main__":
    unittest.main()
