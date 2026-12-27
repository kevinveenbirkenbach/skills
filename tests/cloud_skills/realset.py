from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CLOUD = REPO_ROOT / "cloud"


def install(home: Path) -> Path:
    """Args:
        home: the home of a cloud session, which may not exist yet.

    Returns:
        The folder of the skills the cloud's own installer put there, from
        this repository and with its cloud.json, the third-party ones left
        out, since they come over the network.
    """
    config = json.loads((CLOUD / "cloud.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as folder:
        own = Path(folder) / "cloud.json"
        own.write_text(json.dumps({**config, "third_party": []}), encoding="utf-8")
        argv = [sys.executable, "-I", CLOUD / "install.py", "--skills", REPO_ROOT / "skills", "--third", folder, "--config", own, "--contract", CLOUD / "CLAUDE.md", "--home", home]
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return home / ".claude" / "skills"
