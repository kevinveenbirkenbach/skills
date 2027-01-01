#!/usr/bin/env python3
"""Args:
    way: `take` starts the hold as review.py does, `held` is the command of that hold.
    scripts: the folder of the skill's review_run.py.
    folder: `held` writes there as `own` whether it runs inside the hold review.py took.
    hold: only for `take`, a JSON list, the hold up to its command.
"""

import json
import sys
from pathlib import Path

way, scripts, folder = sys.argv[1:4]
sys.path.insert(0, scripts)
import review_lenses
import review_run

if way == "take":
    sys.exit(review_lenses.taken([*json.loads(sys.argv[4]), sys.executable, __file__, "held", scripts, folder], Path(folder)))
Path(folder, "own").write_text(str(review_run.own_hold()), encoding="utf-8")
