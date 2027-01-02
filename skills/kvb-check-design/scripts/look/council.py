"""The folder of the council where marks and the sums of pictures are kept, outside every repository."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from types import ModuleType

SOURCE = Path(__file__).resolve().parents[3] / "kvb-org-organize" / "scripts" / "councilroot.py"


@cache
def councilroot() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_design_councilroot", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def place(name: str) -> Path:
    return Path(councilroot().directory(councilroot().root(), "design")) / f"{name}.json"


@contextmanager
def alone(name: str) -> Iterator[None]:
    """Lets no other session change what is kept under the name meanwhile."""
    with place(name).with_suffix(".lock").open("a", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


def kept(name: str) -> list | dict | None:
    """Returns:
        What keep() stored under the name, None for nothing.
    """
    try:
        return json.loads(place(name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def keep(name: str, value: list | dict) -> None:
    """Stores the value, readable by its owner alone, in one step."""
    target = place(name)
    temp = target.with_name(f".{target.name}.{os.getpid()}")
    temp.touch(mode=0o600)
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, target)
