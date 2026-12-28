from __future__ import annotations

import json
from unittest import mock
from urllib.parse import urlsplit

from hub_case import HubCase
from hub_support import server
from kvb_orchestrator import boardlimits, cloudagents, github

PROBLEM = "A limit is a whole number from 0 to 999, or empty for none."
LIMITS = {"laptop": 100, "remote": 25}


def limited(case: HubCase, limits: dict[str, int | None]) -> None:
    """Args:
        case: a hub test after its setUp.
        limits: what the hub's own file holds from now on.
    """
    (case.state / boardlimits.BOARD_FILE).write_text(json.dumps({"limits": limits, "lanes": {}, "history": []}), encoding="utf-8")


def listed_at_each_read(case: HubCase, listed: dict) -> None:
    """Args:
        case: a hub test before its setUp.
        listed: with cloud, the list of cloud agents every read of that route
            finds.
    """

    class Listed(server.Handler):
        def do_GET(self) -> None:
            if urlsplit(self.path).path == cloudagents.CLOUD_ROUTE and "cloud" in listed:
                (case.kept / github.GITHUB / cloudagents.CLOUD_FILE).write_text(json.dumps(listed["cloud"]), encoding="utf-8")
            super().do_GET()

    patch = mock.patch.object(server, "Handler", Listed)
    patch.start()
    case.addCleanup(patch.stop)
