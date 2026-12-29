from __future__ import annotations

import hashlib
import importlib
import shlex
import tempfile
import unittest
from pathlib import Path

from test_hub_match import MatchCase

sudoflag = importlib.import_module("kvb_orchestrator.sudoflag")
runs_sudo = sudoflag.runs_sudo

PINS = "/usr/bin/python3.14 -I /opt/skills/pins.py run"


def pinned(path: Path, digest: str) -> str:
    return f"{PINS} --pin {shlex.quote(str(path))} {digest} -- bash {shlex.quote(str(path))}"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class TestSudoFlag(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)

    def script(self, text: str) -> Path:
        path = self.dir / "run.sh"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_plain_command_is_no_sudo(self):
        self.assertFalse(runs_sudo("make ship"))

    def test_a_command_with_sudo_is_sudo(self):
        self.assertTrue(runs_sudo("sudo systemctl restart nginx"))
        self.assertTrue(runs_sudo("cd /x && sudo -n true"))

    def test_an_answer_that_hands_over_a_sudo_row_flags_its_card(self):
        plain, root = ({"label": "Go", "handover": {"command": command}} for command in ("make a", "sudo make a"))
        none = {"label": "No", "handover": None}
        self.assertEqual([sudoflag.hands_sudo(options) for options in ([], [none, {"label": "x"}], [plain], [none, root])], [False, False, False, True])

    def test_pseudo_is_no_sudo(self):
        self.assertFalse(runs_sudo("echo pseudo sudoers visudo"))

    def test_a_pinned_file_with_sudo_is_sudo(self):
        text = "#!/bin/bash\nsudo rm -rf /tmp/x\n"
        self.assertTrue(runs_sudo(pinned(self.script(text), sha(text))))

    def test_a_pinned_file_without_sudo_is_no_sudo(self):
        text = "#!/bin/bash\necho pseudo\n"
        self.assertFalse(runs_sudo(pinned(self.script(text), sha(text))))

    def test_a_missing_pinned_file_is_sudo(self):
        self.assertTrue(runs_sudo(pinned(self.dir / "gone.sh", sha("x"))))

    def test_a_pinned_file_whose_hash_changed_is_sudo(self):
        path = self.script("echo hi\n")
        self.assertTrue(runs_sudo(pinned(path, sha("echo other\n"))))

    def test_a_pin_after_the_separator_is_not_read(self):
        self.assertFalse(runs_sudo(f"make -- --pin {self.dir / 'gone.sh'} {sha('x')}"))


class TestSudoCard(MatchCase):
    def cards_by_task(self) -> dict:
        return {card["id"].removeprefix("operator:"): card for card in self.cards() if card["kind"] == "command"}

    def test_the_match_feed_carries_sudo_on_command_cards_of_operator_rows(self):
        text = "sudo true\n"
        script = self.work / "root.sh"
        script.write_text(text, encoding="utf-8")
        row = {"title": "", "workdir": str(self.work), "description": "why", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        commands = {"operator/plain": "make ship", "operator/direct": "sudo make ship", "operator/pinned": pinned(script, sha(text)), "operator/pseudo": "echo pseudo"}
        self.write_council({"rasci.json": {task: {**row, "title": command} for task, command in commands.items()}})
        found = {task: card["root"] for task, card in self.cards_by_task().items()}
        self.assertEqual(found, {"operator/plain": False, "operator/direct": True, "operator/pinned": True, "operator/pseudo": False})


if __name__ == "__main__":
    unittest.main()
