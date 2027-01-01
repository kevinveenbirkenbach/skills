"""The browser a test drives and the folder its pictures go to, both open to the environment."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

CHROMIUM = os.environ.get("CHROMIUM", "chromium")  # nocheck: clean.default-value -- the name the browser has on PATH unless a host says otherwise

needs_chromium = unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")


def firefox() -> str:
    """Returns the Firefox a test drives: FIREFOX, or the name it has on PATH."""
    if "FIREFOX" in os.environ:
        return os.environ["FIREFOX"]
    return "firefox"


def shots(name: str) -> Path:
    """Returns the folder for pictures: E2E_OUT, or one of that name in the temporary folder."""
    if "E2E_OUT" in os.environ:
        return Path(os.environ["E2E_OUT"])
    return Path(tempfile.gettempdir()) / name
