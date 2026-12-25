"""Run by medusa's own interpreter.

Args:
    1: the folder of the copied files; their names come as a JSON list on stdin.

Returns:
    A JSON object, the scanners medusa has by file name, or null for a medusa without a list of its scanners.
"""

import json
import sys
from pathlib import Path

HEAD = 8192

try:
    from medusa.scanners import registry
except ImportError:
    sys.exit(print("null"))

found = {}
for name in json.load(sys.stdin):
    path = Path(sys.argv[1], name)
    with path.open(encoding="utf-8", errors="replace") as text:
        head = text.read(HEAD)
    found[name] = [scanner.name for scanner in registry.get_scanners_for_file(path, content_head=head)]
print(json.dumps(found))
