from __future__ import annotations

import hashlib
import importlib.util
import re
import shlex
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
STARTER = SKILLS / "kvb-org-parallel" / "scripts" / "cloud_round.py"
LEAKS = SKILLS / "kvb-check-leaks" / "scripts" / "leaks.py"
PINS = SKILLS / "kvb-org-operator" / "scripts" / "pins.py"
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def changeable(script: Path) -> bool:
    """Returns:
        Whether no row may run script without its pin, as this process can
        change it.
    """
    spec = importlib.util.spec_from_file_location("kvb_route_pins", PINS)
    pins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pins)
    return bool(pins.changeable_scripts(shlex.quote(str(script)), "/"))


def awaited(file: Path) -> str:
    """Args:
        file: the round file.

    Returns:
        What the operator's row for it still waits for, "" for nothing. The
        row names STARTER without a pin, as a pinned copy of it runs without
        the modules beside it and LEAKS, so nobody but the operator may
        change them.
    """
    if not file.is_file():
        return f"once {file} holds the round"
    for script in (STARTER, LEAKS, PINS):
        if not script.is_file():
            return f"once {script.parents[1].name} is installed"
    open_to_all = next((script for script in (STARTER, LEAKS) if changeable(script)), None)
    return "" if open_to_all is None else f"once the operator installed {open_to_all.parents[1].name} where this agent cannot write"


def round_of(rows: Path, name: str) -> tuple[str, Path, str, str]:
    """Args:
        rows: the folder agents write the files of a row into.
        name: the swarm round, or the task that is one by itself.

    Returns:
        The slug of the round's operator row, its round file, that file's
        sha256, "" while the row waits, and what it is awaited() for.

    Raises:
        LookupError: the round file cannot be read.
    """
    safe = UNSAFE.sub("-", name)[:80]
    slug, file = f"cloud-round-{safe}", rows / f"cloud-{safe}" / "round.json"
    waits = awaited(file)
    if waits:
        return slug, file, "", waits
    try:
        return slug, file, hashlib.sha256(file.read_bytes()).hexdigest(), ""
    except OSError as error:
        raise LookupError(f"the round file cannot be read: {error}") from error
