"""Exercise requirement 147: a person reads "Orchestrator" everywhere, while the technical ids keep their names."""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OLD = re.compile(r"Agent\s+Orchestrator")
ALLOWED_FILES = {
    "CHANGELOG.md": "release history",
    "docs/requirements/001-agent-orchestrator.md": "requirement 001 keeps the name it was written under, as history",
    "docs/requirements/147-rename-to-orchestrator.md": "the rename's own requirement quotes the old name",
    "tests/test_orchestrator_name.py": "this check",
}
ALLOWED_LINES = {"docs/requirements/README.md": ("- [001 - Agent Orchestrator](001-agent-orchestrator.md)",)}


def listed(root: Path) -> list[str]:
    done = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root, capture_output=True, check=True)
    return sorted({name for name in done.stdout.decode("utf-8").split("\0") if name})


def leftovers(root: Path, names: list[str]) -> list[str]:
    """Args:
        root: the repository root.
        names: the files to scan, relative to root.

    Returns:
        "path:line" of every "Agent Orchestrator", wrapped across lines too,
        outside ALLOWED_FILES and ALLOWED_LINES.
    """
    found = []
    for name in names:
        path = root / name
        if name in ALLOWED_FILES or not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()
        for match in OLD.finditer(text):
            number = text.count("\n", 0, match.start()) + 1
            if lines[number - 1].strip() not in ALLOWED_LINES.get(name, ()):
                found.append(f"{name}:{number}")
    return found


class TestOrchestratorName(unittest.TestCase):
    def test_no_visible_agent_orchestrator_remains_outside_the_history_allowlist(self):
        self.assertEqual(leftovers(REPO, listed(REPO)), [])

    def test_negative_control_a_planted_name_is_found_wrapped_or_not_and_the_allowlist_holds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs" / "requirements").mkdir(parents=True)
            files = {
                "page.js": 'document.title = "Agent Orchestrator";\n',
                "unit.service": "[Unit]\nDescription=the Agent\n  Orchestrator runner\n",
                "CHANGELOG.md": "- renamed the Agent Orchestrator\n",
                "docs/requirements/README.md": "- [001 - Agent Orchestrator](001-agent-orchestrator.md)\n- [999 - Agent Orchestrator](999.md)\n",
                "plain.md": "the Orchestrator\n",
            }
            for name, text in files.items():
                (root / name).write_text(text, encoding="utf-8")
            self.assertEqual(leftovers(root, sorted(files)), ["docs/requirements/README.md:2", "page.js:1", "unit.service:2"])

    def test_the_page_and_passkey_show_orchestrator_while_the_technical_ids_stay(self):
        templates = REPO / "orchestrator" / "templates"
        index = (templates / "index.html.j2").read_text(encoding="utf-8")
        self.assertIn("Orchestrator</title>", index)
        self.assertIn("<h1>Orchestrator</h1>", index)
        passkey = (templates / "page-passkey.js").read_text(encoding="utf-8")
        self.assertIn('const RP_ID = "localhost";', passkey)
        self.assertIn('rp: {id: RP_ID, name: "Orchestrator"}', passkey)
        self.assertIn('displayName: "Orchestrator Operator"', passkey)
        self.assertIn("image: kvb-orchestrator:local", (REPO / "orchestrator" / "compose.yml").read_text(encoding="utf-8"))
        self.assertTrue((REPO / "orchestrator" / "kvb_orchestrator").is_dir())
        self.assertTrue((REPO / "orchestrator" / "systemd" / "kvb-orchestrator-runner.service").is_file())
        self.assertIn("~/.local/share/kvb-orchestrator/", passkey)


if __name__ == "__main__":
    unittest.main()
