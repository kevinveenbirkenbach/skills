#!/usr/bin/env python3
"""Args:
    hold --kind=<kind> --task=<task> --session=<session> -- <command>...: the
        hold client/runner.py runs a hub row through.

Environment:
    STUB_QUEUE_MEANWHILE: the JSON argv of a program that runs while the row
        waits, with the row's environment.
    STUB_QUEUE_FULL_DISK: set, the row and what it starts can write no file.

Returns:
    The command's exit code: a queue that grants every row at once.
"""

import json
import os
import resource
import subprocess
import sys

argv = sys.argv[1:]
subprocess.run(json.loads(os.environ["STUB_QUEUE_MEANWHILE"]), check=True)
full = "STUB_QUEUE_FULL_DISK" in os.environ
if full:
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
sys.exit(subprocess.run(argv[argv.index("--") + 1 :], check=False, restore_signals=not full).returncode)
