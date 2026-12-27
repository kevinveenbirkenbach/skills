from __future__ import annotations

import json
import shutil
import time
import unittest

import queue_fake
from hub_case import HubCase
from kvb_orchestrator import machine
from test_hub_machine_controls import (
    BALANCED,
    CHANGE,
    CHOICES,
    EPP,
    HELD,
    MACHINE,
    PATH,
    PROFILES,
    page,
)
from test_hub_queue_controls import LEARNED


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLeavesReachTheHub(HubCase):
    def setUp(self):
        super().setUp()
        script = queue_fake.install(self, time.time())
        gate = {**MACHINE["thermal"], "reading": {"package": 72.0, "min": 50.0, "median": 55.0, "max": 80.0}}
        (script.parent / "learned.json").write_text(json.dumps({**LEARNED, "load_limits": {**LEARNED["load_limits"], "held_nice": 1}, "thermal_gate": gate}), encoding="utf-8")
        self.httpd.hub.queue_order.stale()
        self.write_council({"limits.json": BALANCED})
        folder = self.kept / "resources"
        folder.mkdir()
        row = {"t": int(time.time()), "temp_c": 72.0, "epp": "balance_performance", "epp_script": {"installed": True, "choices": CHOICES}}
        (folder / "samples.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    def view(self, path: str) -> dict:
        status, _, body = self.get(path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def stored(self) -> dict:
        return json.loads((self.council / "limits.json").read_text(encoding="utf-8"))

    def send(self, path: str, body: dict) -> tuple[int, bytes]:
        status, _, answer = self.post_json(path, body, self.guard(self.host))
        return status, answer

    def epp_rows(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == machine.OPERATOR_SCRIPT and args[:2] == ["add", "machine-epp"]]

    def signed_saves(self) -> dict:
        """Returns:
            {band, profile}: the page's Controls › Machine save and Limits leaf profile save, each built on the
            limits in force and signed before either is sent, as (sign request, save path, body with its proof).
        """
        done = page(self.view("/api/machine"), self.view("/api/limits"), False)
        signer = self.pin()
        saves = {}
        for name, entry in (("band", done["save"]), ("profile", done["limits"]["picked"])):
            [asked], [sent] = entry["signed"], entry["sent"]
            status, body = self.send(asked["path"], asked["payload"])
            self.assertEqual(status, 200, body)
            saves[name] = (asked, sent["path"], {**sent["body"], "proof": signer.proof(json.loads(body)["payload"], self.origin)})
        return saves

    def test_one_signed_save_from_controls_machine_reaches_limits_json_the_queue_config_and_the_set_epp_row(self):
        done = page(self.view("/api/machine"), self.view("/api/limits"), False)["save"]
        [asked], [sent] = done["signed"], done["sent"]
        signer = self.pin()
        self.assertEqual(self.send(sent["path"], {**sent["body"], "proof": None})[0], 400)
        self.assertEqual((self.stored(), queue_fake.queue_jobs(self), self.epp_rows()), (BALANCED, [], []))
        status, body = self.send(asked["path"], asked["payload"])
        self.assertEqual(status, 200, body)
        status, body = self.send(sent["path"], {**sent["body"], "proof": signer.proof(json.loads(body)["payload"], self.origin)})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stored(), CHANGE["limits"])
        self.assertEqual([job["argv"] for job in queue_fake.queue_jobs(self)], [["config", "set", f"load_limits.thermal.{PATH}", str(HELD)]])
        self.assertEqual(self.epp_rows(), [["add", "machine-epp", "--script", "set_epp", "--param", f"epp={EPP}", "--reason", machine.EPP_REASON, "--session", "Machine panel"]])

    def test_a_band_save_signed_before_a_profile_save_is_refused_and_the_profile_stays_in_force(self):
        saves = self.signed_saves()
        self.assertEqual(self.send(*saves["profile"][1:])[0], 200)
        band_asked, *band_sent = saves["band"]
        self.assertEqual(self.send(band_asked["path"], band_asked["payload"])[0], 409)
        self.assertEqual(self.send(*band_sent)[0], 409)
        self.assertEqual((self.stored(), queue_fake.queue_jobs(self), self.epp_rows()), (PROFILES["max"], [], []))

    def test_a_profile_save_signed_before_a_band_save_is_refused_and_the_band_stays_in_force(self):
        saves = self.signed_saves()
        self.assertEqual(self.send(*saves["band"][1:])[0], 200)
        profile_asked, *profile_sent = saves["profile"]
        self.assertEqual(self.send(profile_asked["path"], profile_asked["payload"])[0], 409)
        self.assertEqual(self.send(*profile_sent)[0], 409)
        self.assertEqual(self.stored(), CHANGE["limits"])

    def test_a_profile_chosen_on_the_limits_leaf_reaches_limits_json_under_one_passkey(self):
        done = page(self.view("/api/machine"), self.view("/api/limits"), False)["limits"]["picked"]
        [asked], [sent] = done["signed"], done["sent"]
        signer = self.pin()
        self.assertEqual(self.send(sent["path"], {**sent["body"], "proof": None})[0], 400)
        self.assertEqual(self.stored(), BALANCED)
        status, body = self.send(asked["path"], asked["payload"])
        self.assertEqual(status, 200, body)
        status, body = self.send(sent["path"], {**sent["body"], "proof": signer.proof(json.loads(body)["payload"], self.origin)})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stored(), PROFILES["max"])
