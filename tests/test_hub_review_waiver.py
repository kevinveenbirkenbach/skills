from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase, mcp_proxy
from kvb_orchestrator import batches
from review_support import door_of, fixture, install, review, session_home


class TestHubReviewWaiver(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s2", "Stage")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = session_home(self.root, install(self.root, with_quality=False))
        self.repo = fixture(self.root)

    def review(self, *args: str) -> subprocess.CompletedProcess:
        return review(self.root, self.env, *args)

    def signed_choice(self, label: str) -> dict:
        card = json.loads(self.review("question", "--repo", str(self.repo)).stdout)
        result = self.tool("decision_request", {"question": card["question"], "options": card["options"], "agent": "Stage", "recommended": card["recommended"]})
        self.assertFalse(result["isError"], result)
        decision_id = result["structuredContent"]["id"]
        entry = self.entry("decision", decision_id, label, "")
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.settle(lambda: self.choice(decision_id) == label)
        return self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]

    def waive(self, state: dict, agent: str) -> subprocess.CompletedProcess:
        """Returns:
            review.py waive of the answer the agent's own signed MCP call
            operator_message (purpose waive) got from the hub.
        """
        spent = self.tool("operator_message", {"id": state["message"], "text": state["answer"], "purpose": "waive"}, agent)
        hub = self.root / f"waive-{agent}.json"
        hub.write_text(json.dumps(spent.get("structuredContent", spent)), encoding="utf-8")
        return self.review("waive", "--repo", str(self.repo), "--message", state["message"], "--answer", state["answer"], "--agent", agent, "--hub", str(hub))

    def status(self) -> str:
        return self.review("status", "--repo", str(self.repo)).stdout.strip()

    def hook(self) -> subprocess.CompletedProcess:
        command = f"operator.py add skills-push --dir {self.repo} --command gipsn --reason push --check pushed:{self.repo}"
        script = self.root / "skills" / "kvb-code-review" / "scripts" / "review.py"
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        return subprocess.run(["/usr/bin/python3", "-I", str(script), "hook"], input=event, env=self.env, capture_output=True, text=True, timeout=60, check=False)

    def hook_in(self, bound: str | None) -> subprocess.CompletedProcess:
        """Returns:
            The push row's hook while the door of a session proxy bound to
            bound (None: issued, never bound) serves this test as its runtime.
        """
        with door_of(self.root, self.session_proxy(bound)):
            return self.hook()

    def test_a_waiver_the_operator_signed_lets_only_the_waiving_sessions_push_row_through(self):
        state = self.signed_choice("Waive")
        self.assertTrue(state["answer"].endswith("): Waive"), state)
        self.assertEqual(self.waive(state, "Skills").returncode, 2)
        done = self.waive(state, "Stage")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.status(), "review: waived")
        self.assertEqual(self.hook_in("Stage").returncode, 0)
        for bound, reason in (("Skills", "bound to 'Skills'"), (None, "bound to no agent name yet")):
            with self.subTest(bound=bound):
                refused = self.hook_in(bound)
                self.assertEqual(refused.returncode, 2)
                self.assertIn(reason, refused.stderr)
        outside = self.hook()
        self.assertEqual(outside.returncode, 2)
        self.assertIn("no agent session's MCP proxy", outside.stderr)

    def test_the_door_relays_no_spend_and_no_other_tool(self):
        state = self.signed_choice("Waive")
        proxy = self.session_proxy("Stage")
        for request in ({"tool": "operator_message", "arguments": {"id": state["message"], "text": state["answer"], "to": "Stage", "purpose": "waive"}},
                        {"tool": "review_list", "arguments": {"purpose": "waived"}}, {"tool": "operator_message", "arguments": {"id": state["message"], "text": state["answer"], "to": "Stage"}}):
            with self.subTest(request=request["tool"]):
                answer = mcp_proxy.door_reply(proxy, os.getpid(), (os.getpid(), os.getuid()), json.dumps(request).encode())
                self.assertEqual(answer["error"]["message"], mcp_proxy.OUT_OF_DOOR)
        self.assertEqual(self.waive(state, "Stage").returncode, 0)

    def test_a_signed_keep_blocked_answer_waives_nothing_and_the_push_row_stays_refused(self):
        done = self.waive(self.signed_choice("Keep blocked"), "Stage")
        self.assertEqual(done.returncode, 2)
        self.assertIn("does not waive tree", done.stderr)
        self.assertEqual(self.status(), "review: missing")
        refused = self.hook_in("Stage")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no clean review for tree", refused.stderr)


if __name__ == "__main__":
    unittest.main()
