from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase, preparedcalls
from hub_support import REPO_ROOT, key
from kvb_orchestrator import batches, callers
from kvb_orchestrator.leaks import (
    CLOSE_ROUTE,
    CLOSE_SIGN_ROUTE,
    LEAKS_FILE,
    NOT_NEEDED_LABEL,
)

CLI = REPO_ROOT / "skills" / "kvb-check-leaks" / "scripts" / "leaks.py"
GH = {"name": "GitHub OAuth token of the gh CLI", "class": "general", "owner": "PKGMGR", "where": "transcript of session s-1", "when": "2026-12-07T08:35"}
ROTATION = "rotate-gh.sh"
CLAIMS = ("**YES.** rotated by hand", "**NO.** not yet", "Unknown.", "Not needed. public example")


def register(rows: int) -> str:
    """Returns:
        A rotation register shaped like the seed: a Table A of rows data
        rows, each with a different rotated claim, then a Table B that is
        never read.
    """
    head = "# Credential rotation register (fixture)\n\nIntro.\n\n## Table A: known leaked or flagged credentials\n\n"
    table = ["| Credential (name) | Class | Owner agent | Where it leaked | When | Rotated? (evidence) |", "|---|---|---|---|---|---|"]
    for number in range(1, rows + 1):
        kind = "general (harness)" if number % 2 else "project (local)"
        owner = "PKGMGR (rotate = restart)" if number % 2 else "Stage 2.0"
        table.append(f"| `credential {number}` of the fixture | {kind} | {owner} | log {number} of the hub | **2026-12-{number:02d} ~08:35** | {CLAIMS[number % len(CLAIMS)]} |")
    return head + "\n".join(table) + "\n\n## Table B: classes\n\n| a | b |\n|---|---|\n| x | y |\n"


class LeakCase(HubCase):
    def setUp(self):
        super().setUp()
        self.calls = self.state.parent / "calls"
        self.calls.mkdir()
        self.env = {**os.environ, "HOME": str(self.state.parent / "home"), "TMPDIR": str(self.calls)}

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, timeout=60, check=False, env=self.env)

    def sent(self, *args: str) -> list[dict]:
        """Returns:
            The hub's results of every call leaks.py prepared, sent through
            the session proxy of Skills as the agent sends them.
        """
        done = self.cli(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.prepared(done.stdout)

    def report(self, fields: dict) -> dict:
        return self.tool("credential_leak_report", fields)

    def rows(self) -> list[dict]:
        return self.snapshot()["leaks"]["rows"]

    def ran(self, command: str, code: int, checked: bool) -> str:
        """Returns:
            The id of a hub job that ran command and ended with code, its
            check passed or not, reported through the runner routes as the
            hub runner does.
        """
        fields = {"task": "operator/rotate-gh", "command": command, "directory": "/r", "sha256": "", "status": "queued", "proof": None, "head": ""}
        job_id = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": False})["id"]
        for path, payload in ((f"/api/runner/{job_id}/claim", {}), (f"/api/runner/{job_id}/report", {"output": "", "code": code, "refused": False, "checked": checked})):
            status, _, body = self.call("POST", path, json.dumps(payload).encode(), {**self.client(), "Content-Type": "application/json"})
            self.assertEqual(status, 200, body)
        return job_id

    def rotated(self, leak_id: str, closer: dict) -> dict:
        return self.tool("credential_rotated", {"id": leak_id, **closer})


class TestStore(LeakCase):
    def test_mcp_and_leaks_py_land_in_one_store_and_show_in_the_hub_state(self):
        first = self.report({**GH, "script": ROTATION})["structuredContent"]
        posted = self.cli("report", "--name", "OpenBao root token", "--class", "project", "--owner", "Main 2.0", "--where", "deploy log of web-app-openbao", "--when", "2026-11-13")
        self.assertEqual((posted.returncode, self.snapshot()["leaks"]["open"]), (0, 1), posted.stderr)
        second = self.prepared(posted.stdout)[0]["structuredContent"]
        self.assertTrue(second["added"])
        again = self.sent("report", *[part for name in ("name", "class", "owner", "where", "when") for part in (f"--{name}", GH[name])])
        self.assertEqual(again[0]["structuredContent"], {"id": first["id"], "added": False})
        self.assertEqual(self.report(GH)["structuredContent"], {"id": first["id"], "added": False})
        state = self.snapshot()["leaks"]
        self.assertEqual(state["open"], 2)
        found = {row["id"]: row for row in state["rows"]}
        self.assertEqual({key: found[first["id"]][key] for key in (*GH, "script", "status", "job", "decision")}, {**GH, "script": ROTATION, "status": "open", "job": None, "decision": None})
        self.assertEqual((found[second["id"]]["owner"], found[second["id"]]["class"]), ("Main 2.0", "project"))
        for listing in (("list",), ("list", "--json")):
            with self.subTest(listing=listing):
                self.assertEqual(self.sent(*listing)[0]["structuredContent"], self.tool("credential_leak_list", {})["structuredContent"])

    def test_leaks_py_calls_reach_the_hub_only_signed_by_a_bound_session_and_only_its_tools(self):
        posted = self.cli("report", *[part for name in ("name", "class", "owner", "where", "when") for part in (f"--{name}", GH[name])])
        descriptor = json.loads(posted.stdout)
        status, _, answer = self.call("POST", "/mcp", Path(descriptor["path"]).read_bytes(), {"Host": self.host, "Content-Type": "application/json"})
        self.assertEqual((status, json.loads(answer)["error"]["message"]), (200, callers.UNSIGNED_CALL))
        self.assertTrue(self.prepared(posted.stdout, None)[0]["isError"])
        self.assertEqual(self.rows(), [])
        foreign = Path(descriptor["path"]).with_name("foreign.json")
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "decision_request", "arguments": {}}}).encode()
        foreign.write_bytes(body)
        refused = self.prepared(json.dumps({"call": "call_prepared", "path": str(foreign), "sha256": hashlib.sha256(body).hexdigest()}))[0]
        self.assertEqual((refused["isError"], refused["content"][0]["text"]), (True, preparedcalls.OUT_OF_SCOPE))
        self.assertFalse(self.prepared(posted.stdout)[0]["isError"])
        self.assertEqual(len(self.rows()), 1)

    def test_a_where_holding_a_gho_token_is_refused_naming_the_field_and_prints_no_part_of_it(self):
        token = "gh" + "o_" + "Q7" * 12
        done = self.cli("report", "--name", GH["name"], "--class", "general", "--owner", "PKGMGR", "--where", f"pasted {token} in chat", "--when", GH["when"])
        self.assertEqual(done.returncode, 0, done.stderr)
        answer = self.prepared(done.stdout)[0]
        self.assertTrue(answer["isError"])
        self.assertIn("where looks like a credential value", answer["content"][0]["text"])
        printed = done.stdout + done.stderr + json.dumps(answer)
        self.assertFalse([part for part in (token, token[4:12], "Q7Q7") if part in printed])
        refused = self.report({**GH, "where": token})
        self.assertTrue(refused["isError"])
        self.assertNotIn("Q7", refused["content"][0]["text"])
        self.assertEqual(self.rows(), [])
        ledger = self.state / LEAKS_FILE
        self.assertFalse(ledger.exists() and "Q7Q7" in ledger.read_text(encoding="utf-8"))

    def test_the_seed_import_yields_seventeen_open_rows_once(self):
        seed = self.state.parent / "register.md"
        seed.write_text(register(17), encoding="utf-8")
        self.assertEqual([result["structuredContent"]["added"] for result in self.sent("seed", "--register", str(seed))], [True] * 17)
        rows = self.rows()
        self.assertEqual(len(rows), 17)
        self.assertEqual({row["status"] for row in rows}, {"open"})
        first = next(row for row in rows if row["name"] == "credential 1 of the fixture")
        self.assertEqual({key: first[key] for key in ("class", "owner", "where", "when")}, {"class": "general", "owner": "PKGMGR", "where": "log 1 of the hub", "when": "2026-12-01 ~08:35"})
        second = next(row for row in rows if row["name"] == "credential 2 of the fixture")
        self.assertEqual((second["class"], second["owner"]), ("project", "Stage 2.0"))
        self.assertEqual([result["structuredContent"]["added"] for result in self.sent("seed", "--register", str(seed))], [False] * 17)
        self.assertEqual(len(self.rows()), 17)
        empty = self.state.parent / "empty.md"
        empty.write_text("# no table\n", encoding="utf-8")
        self.assertEqual(self.cli("seed", "--register", str(empty)).returncode, 2)


class TestRotated(LeakCase):
    def setUp(self):
        super().setUp()
        self.leak = self.report({**GH, "script": ROTATION})["structuredContent"]["id"]

    def test_only_a_passed_job_that_ran_the_rotation_script_closes_the_row(self):
        for case, closer in (
            ("no job id", {}),
            ("missing job", {"job": "f" * 16}),
            ("failed job", {"job": self.ran(f"bash /opt/{ROTATION}", 1, False)}),
            ("verify check failed", {"job": self.ran(f"bash /opt/{ROTATION}", 0, False)}),
            ("another script", {"job": self.ran("bash /opt/other.sh", 0, True)}),
        ):
            with self.subTest(case):
                self.assertTrue(self.rotated(self.leak, closer)["isError"])
                self.assertEqual(self.rows()[0]["status"], "open")
        passed = self.ran(f"bash /opt/{ROTATION} --verify", 0, True)
        closed = self.rotated(self.leak, {"job": passed})
        self.assertFalse(closed["isError"], closed)
        row = self.rows()[0]
        self.assertEqual((row["status"], row["job"]), ("rotated", passed))
        self.assertEqual(self.snapshot()["leaks"]["open"], 0)
        self.assertIn("already rotated", self.rotated(self.leak, {"job": passed})["content"][0]["text"])

    def test_a_not_needed_card_closes_the_row_once_the_operator_answered_it_with_the_passkey(self):
        options = [{"label": NOT_NEEDED_LABEL, "description": "public example value"}, {"label": "Keep open", "description": ""}]
        asked = self.tool("decision_request", {"question": f"Close leak {self.leak} as not needed?", "options": options, "agent": "Skills", "recommended": NOT_NEEDED_LABEL})
        card = asked["structuredContent"]["id"]
        self.assertTrue(self.rotated(self.leak, {"decision": card})["isError"])
        signer = self.pin()
        entry = [self.entry("decision", card, NOT_NEEDED_LABEL, "")]
        proof = signer.proof(self.prepare(entry)["payload"], self.origin)
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, proof)[0], 202)
            self.settle(lambda: self.choice(card) == NOT_NEEDED_LABEL)
        closed = self.sent("rotated", "--id", self.leak, "--decision", card)[0]
        self.assertFalse(closed["isError"], closed)
        row = self.rows()[0]
        self.assertEqual((row["status"], row["decision"]), ("not-needed", card))


class TestSignedClose(LeakCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.leak = self.report({**GH, "script": ROTATION})["structuredContent"]["id"]

    def proof(self, job_id: str, signer) -> dict:
        status, _, body = self.post_json(CLOSE_SIGN_ROUTE, {"id": self.leak, "job": job_id}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return signer.proof(json.loads(body)["payload"], self.origin)

    def close(self, job_id: str, signed: dict) -> int:
        return self.post_json(CLOSE_ROUTE, {"id": self.leak, "job": job_id, **signed}, self.guard(self.host))[0]

    def test_the_tab_closes_a_row_only_signed_and_only_by_a_passed_job(self):
        failed = self.ran(f"bash /opt/{ROTATION}", 1, False)
        passed = self.ran(f"bash /opt/{ROTATION}", 0, True)
        for case, job_id, signed, status in (
            ("no proof", passed, {}, 403),
            ("unpinned key", passed, {"proof": self.proof(passed, key(-7, "stranger"))}, 403),
            ("signed for another job", passed, {"proof": self.proof(failed, self.signer)}, 403),
            ("signed, but the job failed", failed, {"proof": self.proof(failed, self.signer)}, 400),
        ):
            with self.subTest(case):
                self.assertEqual(self.close(job_id, signed), status)
                self.assertEqual(self.rows()[0]["status"], "open")
        self.assertEqual(self.close(passed, {"proof": self.proof(passed, self.signer)}), 200)
        self.assertEqual(self.rows()[0]["status"], "rotated")


if __name__ == "__main__":
    unittest.main()
