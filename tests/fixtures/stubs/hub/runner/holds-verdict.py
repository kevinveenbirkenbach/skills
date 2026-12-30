#!/usr/bin/env python3
"""Args:
    client: the folder of the client modules.
    scratch: the folder signing.scratch_root() answers here.
"""

import signal
import sys

client, scratch = sys.argv[1:]
sys.path.insert(0, client)

import rowverdict
import signing

signing.scratch_root = lambda: scratch
with rowverdict.Verdict() as verdict:
    print(verdict.folder, flush=True)
    signal.pause()
