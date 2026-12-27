from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

CLIENT = Path(__file__).resolve().parents[1] / "client"


def client_module(name: str, uses: dict[str, ModuleType]) -> ModuleType:
    """Args:
        name: a module of orchestrator/client, loaded under its own
            kvb_orchestrator_<name> name.
        uses: the client modules it imports by their bare names; they are
            visible under those names only while it loads.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_orchestrator_{name}", CLIENT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    before = {key: sys.modules.get(key) for key in uses}
    sys.modules.update(uses)
    try:
        spec.loader.exec_module(module)
    finally:
        for key, old in before.items():
            if old is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old
    return module


limits = client_module("hub_limits", {})
