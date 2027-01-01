from __future__ import annotations

import json
import subprocess
from pathlib import Path

from hub_support import HUB

REVIEW = HUB / "templates" / "review"
RUNNING, WAITING, LAST, STAMPED = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
GIB = 1024**3
LENSES = [("security", "clean", 4), ("quality", "running", 5), ("secrets", "waiting", None), ("principles", "findings", 0), ("legal", "skipped", None)]
PAGE = Path(__file__).with_name("review_runs_page.js").read_text(encoding="utf-8")


def run(ident: str, state: str, **fields: object) -> dict:
    """Returns:
        A review run as the hub lists it, with fields in place of what a
        running one of Ann's says.
    """
    return {"id": ident, "job": f"review-{ident}", "agent": "Ann", "session": "s-ann", "repository": "github.com/me/demo", "target": "range x..HEAD", "base": "1" * 40, "head": RUNNING, "files": 12, "tier": "medium",
            "state": state, "place": None, "reason": "", "ram": {"booked": 12 * GIB, "peak": 2 * GIB}, "lenses": [{"name": name, "state": lens, "minutes": minutes, "reason": "nothing to read" if lens == "skipped" else ""} for name, lens, minutes in LENSES],
            "verdict": "", "stamped": "", **fields}


def runs() -> list[dict]:
    """Returns:
        A running run, two waiting ones listed out of order and a stamped
        one.
    """
    idle = [{"name": "security", "state": "waiting", "minutes": None, "reason": ""}]
    return [
        run("w9", "waiting", head=LAST, place=9, agent="Cid", session="s-cid", reason="waits for its turn", lenses=idle, ram={"booked": None, "peak": None}, files=None, tier=""),
        run("r1", "running"),
        run("w2", "waiting", head=WAITING, place=2, agent="Bob", session="s-bob", reason="waits for RAM", lenses=idle, ram={"booked": 3 * GIB, "peak": None}),
        run("s1", "stamped", head=STAMPED, repository="github.com/me/other", verdict="clean", stamped="2026-12-28T10:00:00+00:00", ram={"booked": None, "peak": None}),
    ]


def probed(scenario: str, *args: object) -> dict:
    """Args:
        scenario: JavaScript that fills `out`; it sees PAGE, fs, vm and the
            args as `given`.

    Returns:
        out.
    """
    source = f"const fs = require('fs');\nconst vm = require('vm');\n{PAGE}\nconst given = JSON.parse(process.argv[3]);\nconst out = {{}};\n{scenario}\nconsole.log(JSON.stringify(out));"
    done = subprocess.run(["node", "-e", source, str(REVIEW / "runs.js"), str(REVIEW / "page.js"), json.dumps(args)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)
