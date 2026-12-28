"""Returns:
    ACCOUNT_HOME: the account's own home folder from the password database,
        whatever HOME says; AGENTS_SHARED: the council root under it.
    council_root: the council root in force.
"""

from __future__ import annotations

import os
import pwd
from pathlib import Path

ACCOUNT_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
AGENTS_SHARED = ACCOUNT_HOME / ".local" / "state" / "agents-shared"


def council_root() -> Path:
    """Returns:
        The council root as councilroot.py root() resolves it: an absolute
        AGENTS_COUNCIL_ROOT, else agents-shared under an absolute
        XDG_STATE_HOME, else AGENTS_SHARED.
    """
    explicit, state = os.environ.get("AGENTS_COUNCIL_ROOT", ""), os.environ.get("XDG_STATE_HOME", "")
    return Path(explicit) if os.path.isabs(explicit) else Path(state) / AGENTS_SHARED.name if os.path.isabs(state) else AGENTS_SHARED
