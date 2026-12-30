"""Args:
    argv[1]: the fixture MEDUSA rules directory, as fixture_rules.rules_dir() writes it.
    argv[2:]: runner options.

Returns:
    runner.serve()'s exit code; previews are masked with the fixture rules, the account's rules root, rule cache and signing.scratch_root() stay unreachable.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import fixture_rules
import runner

fixture_rules.fence()

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        runner.signing.SCRATCH = (scratch, "scratch")
        raise SystemExit(runner.serve(runner.arguments(sys.argv[2:]), Path(sys.argv[1])))
