#!/usr/bin/env python3
"""Args:
    the folder of the tool cloud-agent, whose settings it prints.
"""

import json
import sys

sys.path.insert(0, sys.argv[1])

import memory

print(json.dumps(memory.settings()))
