"""What the operator set for the package of an order, as the host reads it (requirement 464)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import cloudshelf

if TYPE_CHECKING:
    from cloudparts import Turn

SCRIPT = Path("kvb-org-parallel") / "scripts" / "package_settings.py"


def of(turn: Turn, repository: str | None, topic: str) -> dict:
    """Args:
        repository: that of the order, None for one that names none.

    Returns:
        The value of each field for this order.

    Raises:
        ValueError: an entry means nothing, its place is named; or the skill
            that knows the entries is not installed.
    """
    script = cloudshelf.script(turn.scripts.parents[1], SCRIPT)
    if script is None:
        raise ValueError(f"{SCRIPT} is not installed")
    return {name: found["value"] for name, found in script.valued(script.held(turn.council), repository, topic).items()}
