#!/usr/bin/env python3
"""Param: cdp.mjs, the browser. Takes the pictures of DESIGN_PAGES in a real browser."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SIZES = {"wide": (1280, 800), "narrow": (390, 844)}

driver, browser = sys.argv[1:]
steps = [
    {"width": width, "height": height, "url": Path(page).resolve().as_uri(), "media": [{"name": "prefers-color-scheme", "value": scheme}], "shot": f"{os.environ['DESIGN_OUT']}/{page}/{size}-{scheme}.png"}
    for page in os.environ["DESIGN_PAGES"].split("\n") for size, (width, height) in SIZES.items() for scheme in ("light", "dark")
]
with tempfile.NamedTemporaryFile("w", suffix=".json") as plan:
    json.dump({"steps": steps}, plan)
    plan.flush()
    sys.exit(subprocess.run(["node", driver, browser, plan.name], stdout=subprocess.DEVNULL, check=False).returncode)
