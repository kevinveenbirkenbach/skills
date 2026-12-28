from __future__ import annotations

from hub_support import HUB

LEARNED = {
    "kinds": {"test": {"runs": 7, "ram_share": 12.5, "cpu_share": 30.0, "limit": 2, "light": False, "ram_cap": None, "slot_limit": 2, "slot_source": "learned"}},
    "signatures": [{"kind": "test", "signature": "make test", "runs": 7, "minutes": 4.0, "longest": 6.0, "disk_gb": 1.0, "ram_share": 12.5, "cpu_share": 30.0, "need_gb": 2}],
    "budget_percent": {"ram": 75, "cpu": 100}, "ram_cap_percent": {}, "load_limits": {"cpu_percent": 90, "mem_percent": 85, "sample_seconds": 5}, "slot_limits": {},
    "history": [{"id": "r1", "kind": "test", "signature": "make test", "end": 1.0, "minutes": 4.0, "exit": 0, "override": True}],
}
QUEUE_TAB = HUB / "templates" / "queuetab.js"
