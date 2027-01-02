"""One page in the browser: a file without a hub behind it."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_e2e_browser import CHROMIUM

HERE = Path(__file__).resolve().parent


def probe(name: str) -> str:
    """Returns:
        The function in probes/<name>.js, called in the page.
    """
    return f"({(HERE / 'probes' / name).with_suffix('.js').read_text(encoding='utf-8').strip()})()"


class PageCase(unittest.TestCase):
    def walk(self, steps: list[dict]) -> list:
        """Args:
            steps: what cdp.mjs does one after the other.

        Returns:
            What the probe of each step found; a script of the page that fails
            fails the test.
        """
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"steps": steps}, handle)
        self.addCleanup(os.unlink, handle.name)
        done = subprocess.run(["node", str(HERE / "cdp.mjs"), CHROMIUM, handle.name], capture_output=True, text=True, timeout=300, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        data = json.loads(done.stdout)
        self.assertEqual(data["errors"], [])
        return data["results"]
