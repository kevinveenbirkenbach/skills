from __future__ import annotations

import hashlib
import json
import time

from _board_case import BoardCase
from _signoff_case import HEIR, LEAVER, OTHER, SESSIONS, SignOffCase, write_json
from hub_case import HubCase

CHAIR = OTHER
QUIET = 1_798_000_000.0
CALL = "window_request"


class WindowCase(SignOffCase):
    """A hub with a chair the operator signed for, and an agent that signed off."""

    order = BoardCase.order
    carry_out = BoardCase.carry_out
    appoint = BoardCase.appoint

    def setUp(self):
        super().setUp()
        self.council.chmod(0o700)
        self.running({LEAVER: "idle", HEIR: "busy", CHAIR: "busy"})
        HubCase.claim(self, SESSIONS[CHAIR], f"{CHAIR} session")
        self.snapshot()
        self.appoint("appoint", "", SESSIONS[CHAIR])
        self.look_sha256 = ""

    def ordered(self) -> None:
        """Returns:
            Nothing. The operator signed the order the leaver asked for.
        """
        SignOffCase.answered(self, self.asked(self.done("propose", "--successor", HEIR)), "Sign off")

    def running(self, states: dict[str, str]) -> None:
        """Args:
            states: per agent whose session runs, whether it is idle or busy.
        """
        found = {SESSIONS[name]: {"name": f"{name} session", "status": state, "statusUpdatedAt": int(QUIET * 1000), "running": True} for name, state in states.items()}
        write_json(self.httpd.hub.agent_sessions, {"written": time.time(), "sessions": found})

    def looked(self, **changes: object) -> None:
        """Args:
            changes: what differs from the look of an agent that finished now
                and holds nothing any more.
        """
        page = f"# {LEAVER} signed off\n\n- {HEIR}: `task:work/a` a task\n"
        orders = [record["message"] for record in self.httpd.hub.decisions.rows() if record["choice"] == "Sign off"]
        look = {"agent": LEAVER, "session": SESSIONS[LEAVER], "order": orders[-1] if orders else "", "at": time.time(), "finished": time.time(), "went": {HEIR: 4, CHAIR: 1}, "open": [], "read": {}, "page": hashlib.sha256(page.encode()).hexdigest()}
        place = self.council / "signoff" / "tools.look.json"
        write_json(place, {**look, **changes})
        place.with_name("tools.md").write_text(page, encoding="utf-8")
        self.look_sha256 = hashlib.sha256(place.read_bytes()).hexdigest()

    def asked_for(self, name: str) -> dict:
        """Returns:
            What the hub answers the chair's call for the window of name.
        """
        return self.tool(CALL, {"agent": name, "look": self.look_sha256}, CHAIR)

    def card(self) -> str:
        answer = self.asked_for(LEAVER)
        self.assertFalse(answer["isError"], answer)
        return answer["structuredContent"]["id"]

    def refusal(self) -> str:
        answer = self.asked_for(LEAVER)
        self.assertTrue(answer["isError"], answer)
        return answer["content"][0]["text"]

    def waiting(self) -> list[dict]:
        """Returns:
            The cards of a window that wait on the operator now, as the
            operator's page reads them.
        """
        shown = {card["ref"] for card in json.loads(self.get("/api/match")[2])["cards"]}
        return [record for record in self.httpd.hub.decisions.pending() if record.get("window") and record["id"] in shown]

    def bound(self) -> list[str]:
        return sorted(row["agent"] for row in self.httpd.hub.caller_desk.listed(time.time(), True))
