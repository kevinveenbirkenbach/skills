#!/usr/bin/env python3
"""Args:
    store: the queue.json of the queue.
    kept: a JSON object, what a hold without a keeper keeps of its entry when it restarts with the installed code.
    hold: a JSON list, the hold that takes its place as the same process.
"""

import json
import os
import sys
import time
from pathlib import Path

store, kept, hold = Path(sys.argv[1]), json.loads(sys.argv[2]), json.loads(sys.argv[3])
data = json.loads(store.read_text(encoding="utf-8"))
data["handover"] = {str(os.getpid()): {**kept, "at": time.time()}}
written = store.with_suffix(".handed")
written.write_text(json.dumps(data), encoding="utf-8")
written.replace(store)
os.execv(hold[0], hold)
