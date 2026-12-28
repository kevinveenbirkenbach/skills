from __future__ import annotations

import hub_support

HUB = hub_support.HUB
REPO = hub_support.REPO_ROOT
ACCOUNT = {
    "provider": "Anthropic", "email": "one@example.org", "reset": {"day": 4, "time": "18:30"},
    "resubscribe": "2026-12-01", "autorenew": True, "limit": 1000, "note": "team seat",
}
STATE = HUB / "templates" / "accountstate.js"
