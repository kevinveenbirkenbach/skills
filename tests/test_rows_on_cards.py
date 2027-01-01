from __future__ import annotations

import hashlib
import json
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB, bare_proof, runner
from kvb_orchestrator import previewing
from test_hub_grant_mode import MODULES, PROBE, TEMPLATES

ROW = {"workdir": "/", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}}
ON_CARD = "Its command names files that only its Match card shows"
STEPS = (HUB.parent / "tests" / "rows_on_cards.js").read_text(encoding="utf-8")


class TestOnCard(HubCase):
    def items(self) -> dict[str, str]:
        return {item["id"]: item["on_card"] for item in json.loads(self.get("/api/state")[2])["inbox"]}

    def test_the_inbox_names_every_row_the_runner_refuses_without_its_card_and_no_other(self):
        script = self.council / "row.sh"
        script.write_text("echo row\n", encoding="utf-8")
        digest, oid = hashlib.sha256(script.read_bytes()).hexdigest(), "a" * 40
        commands = {"free": "echo done", "file": f"bash {script}", "marked": f"bash {script} {digest}", "built": f"bash \"$HOME\"/{script.name}", "merge": f"git merge --no-edit {oid}",
                    "tree": f"git commit-tree -p {oid} {oid}", "inner": f"bash -c 'git merge --no-edit {oid}'", "veiled": f"env GIT_EDITOR=true git merge {oid}"}
        self.write_council({"rasci.json": {f"operator/{name}": {**ROW, "title": command, "description": name} for name, command in commands.items()}})
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.council)
        refused = {f"operator/{name}": runner.changed_since({"task": f"operator/{name}", "command": command, "directory": "/", "shown": None, "proof": bare_proof(f"operator/{name}")}, host) for name, command in commands.items()}
        items = self.items()
        self.assertEqual({task: bool(why) for task, why in items.items()}, {task: why is not None for task, why in refused.items()})
        self.assertEqual({name for name in commands if items[f"operator/{name}"]}, {"file", "built", "merge", "tree", "inner", "veiled"})
        self.assertEqual((items["operator/file"], items["operator/merge"], items["operator/tree"]), (ON_CARD, previewing.MERGE_ON_CARD, previewing.MERGE_ON_CARD))

    def test_a_docker_row_needs_no_card_as_its_own_runner_compares_its_files(self):
        script = self.council / "row.sh"
        script.touch()
        self.assertTrue(runner.needs_card(f"bash {script}", "/"))
        self.assertFalse(runner.needs_card(f"{runner.signing.DOCKER_JOB} {script}", "/"))

    def test_a_list_of_an_older_runner_opens_the_card_and_no_other_word_than_yes_or_no_is_taken(self):
        self.write_council({"rasci.json": {"operator/older": {**ROW, "title": "bash /older.sh", "description": "r"}}})
        told = {"task": "operator/older", "command": "bash /older.sh", "directory": "/", "kind": runner.FILES_KIND, "files": []}
        for payload, status in ((told, 200), ({**told, "needs_card": "yes"}, 400), ({**told, "needs_card": 1}, 400), ({**told, "needs_card": True}, 200)):
            with self.subTest(payload=payload):
                self.assertEqual(self.post_json(runner.PREVIEWS, payload, self.client())[0], status)
                self.assertEqual(self.items(), {"operator/older": ON_CARD if payload.get("needs_card") is True else ""})

    def test_a_list_stored_before_the_update_is_asked_for_again_until_the_runner_said_whether_it_needs_its_card(self):
        script = self.council / "row.sh"
        script.write_text("echo row\n", encoding="utf-8")
        self.write_council({"rasci.json": {"operator/kept": {**ROW, "title": f"bash {script}", "description": "r"}}})
        hub, card = self.httpd.hub, previewing.card_id("operator/kept")
        stored = hub.merge_previews.get(card)
        self.assertEqual([one["files"] for one in hub.preview_rows()["rows"]], [stored["hash"]])
        hub.merge_previews.remove(card)
        hub.merge_previews.insert(card, {key: value for key, value in stored.items() if key != "needs_card"})
        [row] = hub.preview_rows()["rows"]
        self.assertEqual((row["files"], self.items()), (None, {"operator/kept": ""}))
        older = {key: value for key, value in runner.files_shown(row).items() if key != "needs_card"}
        self.assertEqual(self.post_json(runner.PREVIEWS, older, self.client())[0], 200)
        [row] = hub.preview_rows()["rows"]
        self.assertEqual((row["files"], self.items()), (None, {"operator/kept": ""}))
        self.assertEqual(self.post_json(runner.PREVIEWS, runner.files_shown(row), self.client())[0], 200)
        self.assertEqual(self.items(), {"operator/kept": ON_CARD})


class TestPlacesWithoutFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = PROBE.replace("const probe = `", f"const probe = {json.dumps(STEPS)};\nconst unused = `", 1)
        done = subprocess.run(["node", "-e", probe, str(TEMPLATES), json.dumps(MODULES)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout.splitlines()[0])

    def test_the_button_of_such_a_row_brings_its_card_and_the_other_row_keeps_run(self):
        self.assertEqual((self.data["buttons"], self.data["opens"]), ({"run": "Run", "held": "Run"}, [False, True]))
        self.assertEqual(self.data["pressed"], {"front": ["operator:operator/held"], "went": [["match", None]], "proofs": 0})

    def test_the_grant_key_and_new_pier_say_why_and_ask_no_passkey(self):
        self.assertEqual(self.data["approved"], {"front": ["operator:operator/held"], "went": [["match", None]], "proofs": 0})
        self.assertIn(ON_CARD, self.data["said"])

    def test_a_selection_grants_the_others_and_lists_it_with_the_way_to_its_card(self):
        self.assertEqual(self.data["selectable"], [True, False])
        self.assertEqual(self.data["sheet"], ["Grant 1", "Approve on its card"])
        self.assertEqual(self.data["alone"], {"front": ["operator:operator/held"], "went": [["match", None]], "proofs": 0})

    def test_a_row_whose_files_were_read_after_the_page_drew_it_is_stopped_before_the_passkey(self):
        self.assertEqual(self.data["late"], {"proofs": 0, "said": f"{ON_CARD}: approve it there."})
        self.assertEqual(self.data["signed"], 1)

    def test_a_row_whose_card_is_gone_says_so_and_the_page_stays(self):
        self.assertEqual(self.data["gone"], {"front": [], "went": [], "proofs": 1, "said": "Run: bash /tmp/held.sh: already done or removed elsewhere", "listed": False})


if __name__ == "__main__":
    unittest.main()
