"""
Args:
    SCRIPTS: the folder of signoff.py.
    WHAT: a name in CHANGES.
    STEP ...: what signoff.py takes.

Returns:
    What that step gives on a system without /proc (no-proc), or where no
    step waits for another one (no-wait).
"""

import sys
from pathlib import Path

CHANGES = {"no-proc": ("deciding", "PROCESSES", Path("/no-such-file")), "no-wait": ("record", "LOCK_SECONDS", 0)}


def main() -> int:
    scripts, what = sys.argv.pop(1), sys.argv.pop(1)
    sys.path.insert(0, scripts)
    module, name, value = CHANGES[what]
    setattr(__import__(module), name, value)
    return __import__("signoff").main()


if __name__ == "__main__":
    sys.exit(main())
