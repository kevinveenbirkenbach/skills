from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK
from stubs import stub

assistant = importlib.import_module("assistant")
COMMAND ="git show abcdef1 --stat"
SECRET = "ghp_" + "z9Y8x7W6v5U4t3S2r1Q0"
REPLY = {"result": '{"picks": ["literal", "literal", "sha", "literal"], "reason": "A sha recurs; the rest stays fixed."}', "usage": {"input_tokens": 280, "output_tokens": 30}}


class TestRunnerAssistant(HubCase):
    def runner(self, method: str, path: str, payload: object | None = None) -> tuple[int, dict]:
        status, _, body = self.call(method, path, None if payload is None else json.dumps(payload).encode(), {**self.local(), "Content-Type": "application/json"})
        return status, json.loads(body) if body else {}

    def test_a_fake_claude_on_path_answers_json_and_the_reply_reaches_the_page_as_picks(self):
        self.claim("s1", "Skills")
        ask = self.create_ask({**ASK, "command": COMMAND})
        self.create_ask({**ASK, "command": f"git show {SECRET}"})
        draft = {"ask": ask, "harness": "claude-code", "model": "haiku", "picks": ["literal"] * 4, "message": "", "history": []}
        guard = self.guard(self.host)
        self.assertEqual(self.post_json("/api/rules/assist", draft, guard)[0], 400)
        self.assertEqual(self.runner("POST", "/api/runner/harnesses", {"installed": ["claude-code"]})[0], 200)
        self.assertEqual(self.post_json("/api/runner/harnesses", {"installed": ["codex"]}, guard)[0], 403)
        choices = json.loads(self.get("/api/rules/assist")[2])["harnesses"]
        self.assertEqual([(entry["name"], entry["installed"], entry["models"][:1]) for entry in choices], [("claude-code", True, ["haiku"]), ("codex", False, ["gpt-6.3-astra"]), ("hermes", False, []), ("openclaw", False, []), ("gemini-cli", False, [])])
        for bad in ({"harness": "codex"}, {"model": "gpt-4"}, {"picks": ["literal"]}, {"message": "x" * 501}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/rules/assist", {**draft, **bad}, guard)[0], 400)
        status, _, body = self.post_json("/api/rules/assist", draft, guard)
        self.assertEqual(status, 202, body)
        job_id = json.loads(body)["job"]
        queued = next(job for job in self.runner("GET", "/api/runner/jobs")[1]["jobs"] if job["id"] == job_id)
        self.assertEqual((queued["kind"], queued["harness"], queued["model"]), ("assistant", "claude-code", "haiku"))
        self.assertNotIn(SECRET, queued["prompt"])
        self.assertIn("git show ***", queued["prompt"])
        self.assertEqual(json.loads(self.get(f"/api/rules/assist/{job_id}")[2])["status"], "queued")
        claimed = self.runner("POST", f"/api/runner/{job_id}/claim", {})[1]
        with tempfile.TemporaryDirectory() as tmp:
            stub("hub/assistant/reply.sh", Path(tmp) / "claude")
            (Path(tmp) / "claude.reply").write_text(json.dumps(REPLY), encoding="utf-8")
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}:/usr/bin:/bin"}):
                self.assertIsNone(assistant.refusal(claimed))
                assistant.run(claimed, lambda result: self.runner("POST", f"/api/runner/{job_id}/report", result))
        found = json.loads(self.get(f"/api/rules/assist/{job_id}")[2])
        self.assertEqual(found, {"status": "done", "picks": ["literal", "literal", "sha", "literal"], "reason": "A sha recurs; the rest stays fixed.", "tokens": 310, "problem": ""})
        self.assertEqual(self.httpd.hub.rules.listed(), [])
        self.assertFalse(any("assistant" in row.get("title", "") for row in self.events("kinds=run")["events"]))


if __name__ == "__main__":
    unittest.main()
