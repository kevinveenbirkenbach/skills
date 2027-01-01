"""The changes of the settings the page and the hub build alike."""

from hub_support import signing
from kvb_orchestrator import packagedesk, taskboards

BOARDS = {"on": True, "size": 8, "boards": {}, "rights": []}
PAIRS = [
    ("wip", [{"per_session": 4, "hub": 12}], signing.wip_item({"per_session": 4, "hub": 12})),
    ("boards", [BOARDS], taskboards.boards_item(BOARDS)),
    ("answers", [False], packagedesk.answers_item(False)),
    ("never", [["*.glb", "assets/é/*"]], signing.never_item(["*.glb", "assets/é/*"])),
    ("pages", [{"days": 14}], signing.pages_item({"days": 14})),
]
