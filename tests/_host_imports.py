from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

HUB = "kvb_orchestrator"
IMPORTS_HUB = re.compile(rf"^\s*(?:from|import) {HUB}\b", re.MULTILINE)

if __name__ == "__main__":
    clients = Path(sys.argv[1])
    sys.path[:0] = [str(clients.parent), str(clients)]
    for file in sorted(clients.glob("*.py")):
        if IMPORTS_HUB.search(file.read_text(encoding="utf-8")):
            importlib.import_module(file.stem)
    for name, module in sorted(sys.modules.items()):
        if name.startswith(f"{HUB}."):
            print(module.__file__)
