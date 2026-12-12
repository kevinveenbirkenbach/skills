from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT, signing
from kvb_orchestrator import batches, scriptpicks
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.records import digest
from kvb_orchestrator.register import REGISTER, operator_rows, read_register
from kvb_orchestrator.signed import operator_signed, opscripts
from kvb_orchestrator.skill_scripts import Scripts

SOURCE = REPO_ROOT / "operator-scripts"
SCRIPTS = opscripts.load((SOURCE / opscripts.MANIFEST).read_bytes())
EPP_VALUES = [str(value) for value in SCRIPTS["set_epp"].params["epp"]["enum"]]
TASK = "operator/epp"
PICKER = HUB / "templates" / "scriptpick.js"
PROBE = r"""
const ScriptPick = require(process.argv[1]);
const choices = JSON.parse(process.argv[2]);
const card = {id: "operator:operator/epp", sha256: "a", command: "own", params: {epp: "power"}, choices};
const other = {...card, sha256: "b"};
const out = {};
out.enums = ScriptPick.enums(card);
out.plain = ScriptPick.enums({...card, choices: []});
out.before = [ScriptPick.command(card), ScriptPick.entryOf(card)];
ScriptPick.pick(card, "epp", "performance");
out.after = [ScriptPick.command(card), ScriptPick.entryOf(card), ScriptPick.picked(card)];
out.otherRow = [ScriptPick.command(other), ScriptPick.entryOf(other)];
const shown = {kind: "operator", id: "operator/epp", command: "own", directory: "/"};
out.signed = ScriptPick.signedShown(shown, card, {kind: "operator", params: {epp: "performance"}});
out.unsigned = ScriptPick.signedShown(shown, card, {kind: "operator", params: {epp: "turbo"}});
out.own = ScriptPick.signedShown(shown, card, {kind: "operator"});
ScriptPick.pick(card, "epp", "power");
out.back = [ScriptPick.command(card), ScriptPick.entryOf(card)];
console.log(JSON.stringify(out));
"""


def shown(name: str, *values: str) -> str:
    return opscripts.shown(SCRIPTS[name], opscripts.INSTALLED, list(values))


def row(name: str, params: dict, installed: bool = True) -> dict:
    return {"task": TASK, "command": shown(name, *params.values()), "directory": "/", "why": "save power", "check": "manual", "script": name, "params": params, "script_installed": installed}


class TestScriptPicks(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(scriptpicks, "installed_scripts", return_value=SCRIPTS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_enum_param_offers_every_value_of_its_schema_with_the_command_each_runs(self):
        found = scriptpicks.choices(row("set_epp", {"epp": "power"}))
        self.assertEqual([choice["params"] for choice in found], [{"epp": value} for value in EPP_VALUES])
        self.assertEqual([choice["command"] for choice in found], [shown("set_epp", value) for value in EPP_VALUES])

    def test_a_row_without_an_enum_a_not_installed_one_and_a_plain_command_offer_nothing(self):
        self.assertEqual(scriptpicks.choices(row("swap_relief", {"headroom_mb": "1024"})), [])
        self.assertEqual(scriptpicks.choices(row("set_epp", {"epp": "power"}, installed=False)), [])
        self.assertEqual(scriptpicks.choices({"task": TASK, "command": "true", "directory": "/", "script": "", "params": {}, "script_installed": False}), [])

    def test_a_pick_inside_the_enum_gives_the_canonical_command(self):
        self.assertEqual(scriptpicks.picked_command(row("set_epp", {"epp": "power"}), {"epp": "performance"}), shown("set_epp", "performance"))

    def test_a_value_outside_the_enum_a_changed_free_param_and_a_plain_row_are_refused(self):
        epp = row("set_epp", {"epp": "power"})
        cases = ((epp, {"epp": "turbo"}), (epp, {"epp": "power", "extra": "1"}), (row("swap_relief", {"headroom_mb": "1024"}), {"headroom_mb": "2048"}),
                 (row("set_epp", {"epp": "power"}, installed=False), {"epp": "performance"}), (epp, {"epp": 1}), (epp, ["performance"]))
        for target, params in cases:
            with self.subTest(params=params), self.assertRaises(ToolError):
                scriptpicks.picked_command(target, params)

    def test_the_new_add_keeps_slug_script_directory_reason_check_gate_and_session_each_in_one_word(self):
        gate = {"not_before": 1800000000, "not_after": 1800003600, "check": "path:/tmp/ready", "after": "operator/backup"}
        args = scriptpicks.readd_args(row("set_epp", {"epp": "power"}), {"epp": "performance"}, {"sessions": {"Skills": "sess-1"}, "gate": gate}, "Skills")
        self.assertEqual(args[:2], ["add", "epp"])
        self.assertTrue(all(word.startswith("--") and "=" in word for word in args[2:]), args)
        found = dict(word.removeprefix("--").split("=", 1) for word in args[2:] if not word.startswith("--param="))
        self.assertEqual({key: found[key] for key in ("script", "dir", "reason", "check", "after-check", "after", "session", "sid")},
                         {"script": "set_epp", "dir": "/", "reason": "save power", "check": "manual", "after-check": "path:/tmp/ready", "after": "backup", "session": "Skills", "sid": "sess-1"})
        self.assertEqual([datetime.datetime.fromisoformat(found[key]).timestamp() for key in ("not-before", "not-after")], [1800000000, 1800003600])

    def test_negative_control_a_row_without_a_gate_gets_no_gate_flag(self):
        args = scriptpicks.readd_args(row("set_epp", {"epp": "power"}), {"epp": "power"}, {}, "")
        self.assertFalse([word for word in args if word.split("=", 1)[0] in {flag for _, flag in scriptpicks.GATE_FLAGS}], args)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestScriptPickPage(unittest.TestCase):
    def test_a_pick_changes_the_signed_command_only_for_its_row_and_only_to_a_listed_choice(self):
        choices = [{"params": {"epp": value}, "command": f"run {value}"} for value in ("power", "performance")]
        done = subprocess.run(["node", "-e", PROBE, str(PICKER), json.dumps(choices)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual((out["enums"], out["plain"]), ([["epp", ["power", "performance"]]], []))
        self.assertEqual(out["before"], ["own", {}])
        self.assertEqual(out["after"], ["run performance", {"params": {"epp": "performance"}}, {"epp": "performance"}])
        self.assertEqual(out["otherRow"], ["own", {}])
        self.assertEqual(out["signed"]["command"], "run performance")
        self.assertIsNone(out["unsigned"])
        self.assertEqual(out["own"]["command"], "own")
        self.assertEqual(out["back"], ["own", {}])


class TestScriptPickRelease(HubCase):
    def setUp(self):
        super().setUp()
        installed = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(SOURCE / opscripts.MANIFEST, installed / opscripts.MANIFEST)
        self.enterContext(mock.patch.dict(os.environ, {opscripts.INSTALLED_ENV: str(installed)}))
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        entry = {"title": shown("set_epp", "power"), "workdir": "/", "description": "save power", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "script": "set_epp", "params": {"epp": "power"}}
        self.write_council({"rasci.json": {TASK: entry}})

    def card(self) -> dict:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return {card["id"]: card for card in json.loads(body)["cards"]}[f"operator:{TASK}"]

    def test_the_card_lists_the_schema_values_and_the_release_signs_and_runs_only_the_picked_one(self):
        card = self.card()
        self.assertEqual([choice["params"]["epp"] for choice in card["choices"]], EPP_VALUES)
        entry = {**self.entry("operator", TASK, "", card["sha256"]), "payload": card["hash"]}
        for params in ({"epp": "turbo"}, {"epp": "power", "headroom_mb": "512"}, "performance"):
            with self.subTest(params=params):
                self.assertEqual(self.post_json("/api/sign", {"items": [{**entry, "params": params}]}, self.guard(self.host))[0], 400)
        picked = {**entry, "params": {"epp": "performance"}}
        command = shown("set_epp", "performance")
        prepared = self.prepare([picked])
        self.assertIn(signing.item_hash(signing.operator_item(TASK, command, "/")), prepared["payload"]["items"])
        self.assertNotIn(signing.item_hash(signing.operator_item(TASK, card["command"], "/")), prepared["payload"]["items"])
        signer = self.pin()
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([picked], self.signed([picked], signer))[0], 202)
            self.settle(lambda: any(job["task"] == TASK for job in self.runner_jobs()))
        jobs = [job for job in self.runner_jobs() if job["task"] == TASK]
        self.assertEqual([job["command"] for job in jobs], [command])
        rows = {one["task"]: one for one in operator_rows(read_register(self.council / REGISTER))}
        self.assertEqual((rows[TASK]["command"], rows[TASK]["params"]), (command, {"epp": "performance"}))

    def test_a_release_without_a_pick_runs_the_row_as_it_was_added(self):
        card = self.card()
        entry = {**self.entry("operator", TASK, "", card["sha256"]), "payload": card["hash"]}
        signer = self.pin()
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.settle(lambda: any(job["task"] == TASK for job in self.runner_jobs()))
        self.assertEqual([job["command"] for job in self.runner_jobs() if job["task"] == TASK], [card["command"]])

    def released_gated(self) -> tuple[int, dict]:
        """Returns:
            The end of the window of a row whose reason starts with "-", and
            its register entry once a release picked another epp for it.
        """
        window = int(time.time()) + 3600
        entry = {"title": shown("set_epp", "power"), "workdir": "/", "description": "-q keeps the fans low", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"},
                 "script": "set_epp", "params": {"epp": "power"}, "gate": {"not_after": window}}
        self.write_council({"rasci.json": {TASK: entry}})
        card = self.card()
        picked = {**self.entry("operator", TASK, "", card["sha256"]), "payload": card["hash"], "params": {"epp": "performance"}}
        signer = self.pin()
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([picked], self.signed([picked], signer))[0], 202)
            self.settle(lambda: read_register(self.council / REGISTER)[TASK].get("params") == {"epp": "performance"})
        return window, read_register(self.council / REGISTER)[TASK]

    def test_a_picked_row_keeps_its_window_and_a_reason_that_starts_with_a_dash(self):
        window, entry = self.released_gated()
        self.assertEqual((entry["title"], entry["description"], entry["gate"]["not_after"]), (shown("set_epp", "performance"), "-q keeps the fans low", window))

    def test_negative_control_a_new_add_without_the_gate_flags_drops_the_window(self):
        with mock.patch.object(scriptpicks, "GATE_FLAGS", ()):
            _, entry = self.released_gated()
        self.assertNotIn("gate", entry)

    def test_a_row_whose_command_changed_since_the_grant_is_refused_and_left_as_it_is(self):
        row = next(one for one in operator_rows(read_register(self.council / REGISTER)) if one["task"] == TASK)
        item = {"id": TASK, "signed": operator_signed({**row, "command": shown("set_epp", "performance")}), "picked": {"params": {"epp": "performance"}, "from": digest("a command the grant never saw")}}
        self.assertEqual(scriptpicks.repicked(item, self.council, self.httpd.hub.scripts), "refused: the row changed since the grant")
        self.assertEqual(read_register(self.council / REGISTER)[TASK]["title"], row["command"])

    def test_negative_control_the_row_as_granted_is_written_again_with_the_pick(self):
        row = next(one for one in operator_rows(read_register(self.council / REGISTER)) if one["task"] == TASK)
        item = {"id": TASK, "signed": operator_signed({**row, "command": shown("set_epp", "performance")}), "picked": {"params": {"epp": "performance"}, "from": digest(row["command"])}}
        self.assertEqual(scriptpicks.repicked(item, self.council, self.httpd.hub.scripts), "")
        self.assertEqual(read_register(self.council / REGISTER)[TASK]["title"], shown("set_epp", "performance"))


if __name__ == "__main__":
    unittest.main()
