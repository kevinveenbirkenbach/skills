"""Args:
    argv[1]: the fixture MEDUSA rules directory, as fixture_rules.rules_dir() writes it.
    argv[2:]: permission_hook options; the hook event comes on stdin.
    HOOK_ONCE_CLAUDE_TEMP: in the environment, the folder the hook takes as sandbox_paths.CLAUDE_TEMP; unset, the account's own.

Returns:
    permission_hook.serve()'s exit code; a commit ask's diff is masked with the fixture rules, the account's rules root and rule cache stay unreachable.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import fixture_rules
import permission_hook
import sandbox_paths

fixture_rules.fence()
if "HOOK_ONCE_CLAUDE_TEMP" in os.environ:
    sandbox_paths.CLAUDE_TEMP = Path(os.environ["HOOK_ONCE_CLAUDE_TEMP"])

if __name__ == "__main__":
    raise SystemExit(permission_hook.serve(permission_hook.arguments(sys.argv[2:]), lambda: Path(sys.argv[1])))
