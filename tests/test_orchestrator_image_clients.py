from __future__ import annotations

import re
import unittest
from pathlib import Path

ORCHESTRATOR = Path(__file__).resolve().parent.parent / "orchestrator"
LOADED = re.compile(r"client_module\(\s*\"([a-z_]+)\"")
COPIED = re.compile(r"^COPY (.*) /app/client/$", re.MULTILINE)


def loaded_clients(root: Path) -> set[str]:
    return {name for path in root.rglob("*.py") for name in LOADED.findall(path.read_text(encoding="utf-8"))}


def copied_clients(dockerfile: str) -> set[str]:
    return {Path(source).stem for line in COPIED.findall(dockerfile) for source in line.split() if source.startswith("client/") and source.endswith(".py")}


class TestImageClients(unittest.TestCase):
    def test_every_client_module_the_hub_loads_is_copied_into_the_image(self):
        missing = loaded_clients(ORCHESTRATOR / "kvb_orchestrator") - copied_clients((ORCHESTRATOR / "Dockerfile").read_text(encoding="utf-8"))
        self.assertEqual(missing, set())

    def test_negative_control_a_dropped_copy_is_found(self):
        dockerfile = (ORCHESTRATOR / "Dockerfile").read_text(encoding="utf-8").replace(" client/checkruns.py", "")
        self.assertIn("checkruns", loaded_clients(ORCHESTRATOR / "kvb_orchestrator") - copied_clients(dockerfile))


if __name__ == "__main__":
    unittest.main()
