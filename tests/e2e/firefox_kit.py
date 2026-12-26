from __future__ import annotations

import functools
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
START_S = 120
REASON_CHARS = 400


@functools.cache
def firefox_fault(binary: str) -> str:
    """Args:
        binary: the Firefox binary bidi.mjs launches.

    Returns:
        "" when bidi.mjs starts the browser, opens a session and closes it
        again on an empty plan, else the skip reason naming why it does not
        start; the launch runs once per binary and process.
    """
    if not shutil.which(binary):
        return f"no Firefox: {binary} is not on PATH"
    with tempfile.TemporaryDirectory() as folder:
        plan = Path(folder) / "plan.json"
        plan.write_text(json.dumps({"steps": []}), encoding="utf-8")
        try:
            done = subprocess.run(["node", str(HERE / "bidi.mjs"), binary, str(plan)], capture_output=True, text=True, timeout=START_S, check=False)
        except subprocess.TimeoutExpired:
            return f"Firefox does not start: no BiDi session within {START_S} s"
    if done.returncode == 0:
        return ""
    error = re.search(r"Error: (.+?)(?:\n\s+at |\Z)", done.stderr, re.DOTALL)
    detail = error.group(1) if error else done.stderr or f"bidi.mjs exited with {done.returncode}"
    return "Firefox does not start: " + " ".join(detail.split())[:REASON_CHARS]
