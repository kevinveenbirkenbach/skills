from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT, signing, verifier
from kvb_orchestrator.skill_scripts import RASCI, Scripts

SPEC = importlib.util.spec_from_file_location("kvb_orchestrator_board_offices", HUB / "client" / "offices.py")
office_host = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(office_host)
COUNCIL_SCRIPT = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "council.py"
CHAIR, FORMER, OTHER = "Main 3.0", "Main 2.0", "Skills"
SESSIONS = {"s1": FORMER, "s2": CHAIR, "s3": OTHER}
TASKS = {
    "work/plain": {"title": "Plain", "status": "queued", "worker": "Stage", "roles": {"Stage": "RA"}},
    "work/pinned": {"title": "Pinned", "status": "running", "worker": "Stage", "roles": {"Stage": "RA"}, "prio": 2},
}


class BoardCase(HubCase):
    """A hub whose register, office runner and council.py are the real ones."""

    def setUp(self):
        super().setUp()
        self.home = self.state.parent / "home"
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        for session, name in SESSIONS.items():
            (sessions / f"{session}.json").write_text(json.dumps({"sessionId": session, "name": name}), encoding="utf-8")
        self.real = Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.home)
        self.scripts.run = self.run_script
        self.council.mkdir(mode=0o700, exist_ok=True)
        self.council.chmod(0o700)
        self.write_council({"rasci.json": TASKS})
        for session, name in SESSIONS.items():
            self.claim(session, name)
        found = {session: {"name": name, "status": "busy", "statusUpdatedAt": int(time.time() * 1000), "running": True} for session, name in SESSIONS.items()}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": time.time(), "sessions": found}), encoding="utf-8")
        self.snapshot()
        self.signer = self.pin()

    def run_script(self, script: str, args: list[str]) -> dict:
        self.scripts.calls.append((script, args))
        return self.real.run(script, args) if script == RASCI else {"command": script, "code": 0, "stdout": "", "stderr": ""}

    def order(self, action: str, holder: str, session: str) -> None:
        """Signs one order for the chair as the operator in the hub, without the host's runner."""
        item = signing.office_item(action, "chair", holder, session, "" if action == "recall" else "allocate")
        status, _, body = self.post_json("/api/offices", {"items": [item], "proof": self.signed([item], self.signer)}, self.guard(self.host))
        self.assertEqual(status, 202, body)

    def carry_out(self, script: Path) -> str:
        """Returns:
            The status the office runner of the host gives the one order that waits.
        """
        trust = verifier.Trust(approvers=self.approvers, replay=self.replay / "offices.json", origin=self.origin)
        job = next((self.offices / "jobs").iterdir()).name
        runner = office_host.Offices(trust, self.council, script, self.home)
        self.assertEqual(office_host.cycle(self.offices / "jobs", self.offices / "results", runner), 1)
        return json.loads((self.offices / "results" / job).read_text(encoding="utf-8"))["items"][0]["status"]

    def appoint(self, action: str, holder: str, session: str) -> None:
        self.order(action, holder, session)
        self.assertEqual(self.carry_out(COUNCIL_SCRIPT), "done")

    def claim_chair(self, session: str, name: str) -> None:
        """Writes the claim as any program of this machine could, without a signature."""
        self.write_council({"chair/claim.json": {"office": "chair", "session": session, "runtime": "claude-code", "name": name, "since": "2026-12-25T08:00:00+00:00", "beat": time.time(), "work": "x"}})

    def board(self) -> dict:
        status, _, body = self.get("/api/board")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def set_limit(self, column: str, old: int | None, new: int | None) -> dict:
        wanted = {"column": column, "old": old, "new": new}
        status, asked = self.route("/api/board/limit/sign", wanted)
        self.assertEqual(status, 200, asked)
        status, after = self.route("/api/board/limit", {**wanted, "proof": self.signer.proof(asked["payload"], self.origin)})
        self.assertEqual(status, 200, after)
        return after

    def back(self, change_id: str) -> tuple[int, dict]:
        status, asked = self.route("/api/board/back/sign", {"id": change_id})
        self.assertEqual(status, 200, asked)
        return self.route("/api/board/back", {"id": change_id, "proof": self.signer.proof(asked["payload"], self.origin)})

    def steer(self, caller: str, arguments: dict) -> dict:
        """Returns:
            The board after a board_steer call signed with the key bound to
            caller, {"error": why} for a refused one.
        """
        result = self.tool("board_steer", arguments, caller)
        return {"error": result["content"][0]["text"]} if result["isError"] else result["structuredContent"]

    def pin_of(self, task: str) -> int | None:
        return json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))[task].get("prio")

    def rows(self) -> list[tuple]:
        return [(row["by"], row["what"], row["old"], row["new"]) for row in self.board()["history"]]

    def untouched(self) -> None:
        self.assertEqual((self.rows(), self.board()["limits"]["remote"], self.pin_of("work/plain"), self.pin_of("work/pinned")), ([], 25, None, 2))
