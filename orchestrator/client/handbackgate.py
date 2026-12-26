from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

from signing import Refused

PREFIX = "cloud/"
SCRIPT = Path("skills") / "kvb-org-parallel" / "scripts" / "handback.py"


def place(module: Path, home: Path) -> Path:
    """Args:
        module: this file, in the repository or where make install put it.
        home: the home whose .agents/skills holds the installed skills.

    Returns:
        handback.py beside a client in the repository, else the installed one.
    """
    beside = module.parents[2] / SCRIPT
    return beside if beside.is_file() else home / ".agents" / SCRIPT


HANDBACK = place(Path(__file__).resolve(), Path.home())


def parser(path: Path) -> ModuleType:
    """Raises:
        Refused: handback.py cannot be loaded from path, so a cloud lane's
            card cannot be checked and is not prepared.
    """
    try:
        spec = importlib.util.spec_from_file_location("kvb_handback", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except (OSError, ImportError, AttributeError, SyntaxError) as error:
        raise Refused(f"the hand-back of a cloud/* branch cannot be checked: {path} does not load ({error})") from error
    return module


def required(branch: str, message: str) -> str:
    """Args:
        branch: the branch the commit card is for.
        message: the commit message of the card.

    Returns:
        message unchanged: for any branch outside cloud/* at once, for a
        cloud/* branch once handback.py accepts the hand-back block in it.

    Raises:
        Refused: a cloud/* branch whose message holds no valid hand-back
            block, naming what handback.py found missing.
    """
    if not branch.startswith(PREFIX):
        return message
    module = parser(HANDBACK)
    try:
        module.checked(message)
    except module.Refused as error:
        raise Refused(f"the commit card for {branch} needs the lane's hand-back block in its message: {error}") from error
    return message
