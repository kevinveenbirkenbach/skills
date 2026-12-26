#!/usr/bin/env python3
"""Args:
    hold --kind=<kind> --task=<task> --session=<session> -- <command>...: the
        hold client/runner.py runs a hub row through.

Environment:
    STUB_QUEUE_LOG: a JSON lines file; each call appends {argv, row}, its
        arguments and whether KVB_ROW_COMMAND reached it.

Returns:
    The command's exit code: a queue that grants every row at once.
"""

import json
import os
import subprocess
import sys

argv = sys.argv[1:]
row = "KVB_ROW_COMMAND" in os.environ
with open(os.environ["STUB_QUEUE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": argv, "row": row}) + "\n")
sys.exit(subprocess.run(argv[argv.index("--") + 1 :], check=False).returncode)
