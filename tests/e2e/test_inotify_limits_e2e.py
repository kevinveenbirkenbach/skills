"""Returns:
    Requirement 418 in Chromium: Resources › Machine shows the inotify watch and instance gauges with the top holders
    in the watch tooltip, Controls › Machine offers the five watch limits and its Save adds the set_inotify card, and
    that card, picked to another limit, is signed with one passkey and queued with the picked command.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_operator_scripts_e2e as scripts_e2e
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches, machine
from kvb_orchestrator.skill_scripts import Scripts

OUT = Path(tempfile.gettempdir()) / "hub-418-inotify-shots"
MANIFEST = scripts_e2e.MANIFEST
ENUM = next(entry for entry in MANIFEST["scripts"] if entry["name"] == "set_inotify")["params"]["properties"]["watches"]["enum"]
SHA = next(entry["sha256"] for entry in MANIFEST["scripts"] if entry["name"] == "set_inotify")
TASK = "operator/inotify"
COMMAND = f"sudo -n {scripts_e2e.FOLDER}/kvb-opscript set_inotify {SHA} watches=4194304"
PICKED = f"sudo -n {scripts_e2e.FOLDER}/kvb-opscript set_inotify {SHA} watches=8388608"
SAMPLE = {"epp": "balance_performance", "epp_choices": ["balance_performance"], "inotify_watches": 1004083, "inotify_watches_max": 4194304, "inotify_instances": 105, "inotify_instances_max": 8192,
          "inotify_holders": [{"name": "code-oss", "watches": 605112}, {"name": "claude", "watches": 231411}, {"name": "node", "watches": 9}]}
GAUGES = """(async () => {@HELPERS@
  const watches = () => document.querySelector('#main .mach-gauge[data-gauge="watches"]');
  if (!(await until(() => watches() && text(watches().querySelector(".mach-value")) !== "–", 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const instances = document.querySelector('#main .mach-gauge[data-gauge="instances"]');
  return {watches: text(watches().querySelector(".mach-value")), instances: text(instances.querySelector(".mach-value")), tip: watches().getAttribute("data-tip"),
    steering: all("#main select, #main input:not([type=hidden])").length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
SAVE = """(async () => {@HELPERS@
  const posts = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).startsWith("/api/machine") && init && init.method === "POST") {
      posts.push([String(path), JSON.parse(init.body).inotify]);
    }
    return send(path, init);
  };
  const select = await until(() => document.querySelector('#main [data-control="inotify"] select:not([disabled])'), 15000);
  if (!select) {
    return {error: text(document.getElementById("main"))};
  }
  const options = [...select.options].map((option) => option.value);
  const before = select.value;
  select.value = "8388608";
  select.dispatchEvent(new Event("change", {bubbles: true}));
  await sleep(200);
  const staged = !document.querySelector("#main .mach-save").hidden;
  document.querySelector("#main .mach-save").click();
  const done = await until(() => posts.length === 2 && document.querySelector("#main .mach-save").hidden, 15000);
  return {options, before, staged, done: Boolean(done), posts, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
PICK = scripts_e2e.PICK.replace('"epp"', '"watches"').replace('"performance"', '"8388608"').replace("epp=performance", "watches=8388608")


@unittest.skipUnless(shutil.which("chromium"), "no Chromium")
class TestInotifyLimits(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        installed = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (installed / "manifest.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
        self.enterContext(mock.patch.dict(os.environ, {"KVB_OPERATOR_SCRIPTS": str(installed)}))
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(json.dumps({"t": int(time.time()), **SAMPLE}) + "\n", encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, name: str, place: str, source: str) -> dict:
        return {"width": 1366, "height": 900, "url": f"{self.page_url}?{name}{place}", "wait": 1500, "probe": source.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-1366-{name}.png")}

    def test_resources_machine_shows_both_gauges_and_the_top_holders_and_steers_nothing(self):
        found = self.drive([self.step("gauges", "#resources/machine", GAUGES)], None, init=w4.GUARD)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["watches"], found["instances"]), ("1004083 / 4194304 · 24 %", "105 / 8192 · 1 %"))
        self.assertIn("top holders: code-oss 605112, claude 231411, node 9", found["tip"])
        self.assertEqual(found["steering"], 0)
        self.assertFalse(found["wide"])

    def test_controls_machine_offers_the_five_limits_and_its_save_adds_the_set_inotify_card(self):
        found = self.drive([self.step("save", "#rules/machine", SAVE)], None, init=w4.GUARD)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["options"], found["before"], found["staged"], found["done"]), ([str(value) for value in ENUM], "4194304", True, True), found)
        self.assertEqual(found["posts"], [["/api/machine/sign", 8388608], ["/api/machine", 8388608]])
        added = [args for script, args in self.scripts.calls if script == machine.OPERATOR_SCRIPT and args[:2] == ["add", machine.INOTIFY_ROW]]
        self.assertEqual(added, [["add", "machine-inotify", "--script", "set_inotify", "--param", "watches=8388608", "--reason", machine.INOTIFY_REASON, "--session", "Machine panel"]])
        self.assertFalse(found["wide"])

    def test_the_set_inotify_card_offers_the_five_limits_and_one_passkey_signs_and_queues_the_picked_one(self):
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.write_council({"rasci.json": {TASK: {**scripts_e2e.row(COMMAND, {"watches": "4194304"}), "script": "set_inotify"}}})
        step = {**self.step("pick", "#tasks/match", PICK.replace("@TASK@", TASK)), "url": f"{self.page_url}?pick#tasks/match"}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator())
            self.settle(lambda: any(job["task"] == TASK for job in self.runner_jobs()))
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["options"], [str(value) for value in ENUM], found)
        self.assertEqual((found["before"]["chosen"], found["after"]["command"]), ("4194304", PICKED), found)
        self.assertEqual(found["signs"], 1, found)
        entry = ["operator", TASK, "approve", {"watches": "8388608"}]
        self.assertEqual(found["posted"], [["/api/sign", [entry]], ["/api/inbox/approve", [entry]]], found)
        self.assertEqual([job["command"] for job in self.runner_jobs() if job["task"] == TASK], [PICKED])


if __name__ == "__main__":
    unittest.main()
