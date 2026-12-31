from __future__ import annotations

import json
import subprocess
from pathlib import Path

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", TEMPLATES / "review" / "runs.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json", HARBOUR / "review" / "plan.js", HARBOUR / "review" / "page.js", HARBOUR / "ui" / "overlay.js", HARBOUR / "motion" / "brush.js"]
YARD = LAYOUT + Path(__file__).with_name("harbour_review_yard.js").read_text(encoding="utf-8")


def probed(scenario: str, *args: object) -> dict:
    """Args:
        scenario: JavaScript that fills `out`; it sees YARD, with
            yard(state, harbour) as the page builds the scene, and the args
            as `args`.

    Returns:
        out.
    """
    source = f"{YARD}\nconst args = JSON.parse(given);\nconst out = {{}};\n{scenario}\nprocess.stdout.write(JSON.stringify(out));"
    done = subprocess.run(["node", "-e", source, *map(str, SOURCES), json.dumps(args)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)
