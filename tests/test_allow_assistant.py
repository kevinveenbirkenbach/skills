from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

importlib.import_module("hub_support")
from kvb_orchestrator import assisting
from stubs import stub

assistant = importlib.import_module("assistant")
WORDS =[{"text": "git", "classes": ["literal"], "directory": ""}, {"text": "show", "classes": ["literal", "word"], "directory": ""},
         {"text": "abcdef1", "classes": ["literal", "sha", "word"], "directory": ""}, {"text": "/repo/a.py", "classes": ["literal", "word", "path"], "directory": "/repo"}]
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"


class TestRunnerSide(unittest.TestCase):
    def test_each_harness_runs_its_fixed_argv_with_the_model_and_no_tools_or_writes(self):
        self.assertEqual(assistant.ARGV["claude-code"][1]("haiku"), ["claude", "-p", "--model", "haiku", "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "project", "--output-format", "json"])

    def test_every_harness_runs_with_its_tools_off_so_an_injected_prompt_reads_no_file(self):
        for name, (_, argv) in assistant.ARGV.items():
            with self.subTest(harness=name):
                command = argv("m")
                self.assertIn("--tools", command)
                self.assertEqual(command[command.index("--tools") + 1], "")

    def test_an_unknown_or_missing_harness_a_flag_shaped_model_and_a_bad_prompt_are_refused(self):
        good = {"harness": "claude-code", "model": "haiku", "prompt": "p"}
        with mock.patch.object(assistant, "installed", return_value=["claude-code"]):
            self.assertIsNone(assistant.refusal(good))
            for bad, words in (({"harness": "bash"}, "runs only"), ({"harness": "codex"}, "runs only"), ({"harness": "gemini-cli"}, "runs only"), ({"model": "--dangerously-skip-permissions"}, "plain model"),
                               ({"model": "haiku; rm"}, "plain model"), ({"prompt": ""}, "prompt"), ({"prompt": "x" * (assistant.PROMPT_LIMIT + 1)}, "prompt")):
                with self.subTest(bad=bad):
                    self.assertIn(words, assistant.refusal({**good, **bad}))

    def test_the_prompt_goes_on_stdin_and_a_run_past_the_limit_is_killed(self):
        reports = []
        with tempfile.TemporaryDirectory() as answers, tempfile.TemporaryDirectory() as hangs:
            stub("hub/assistant/cat.sh", Path(answers) / "claude")
            stub("hub/assistant/sleep.sh", Path(hangs) / "claude")
            stub("hub/assistant/cat.sh", Path(answers) / "codex")
            with mock.patch.dict(os.environ, {"PATH": f"{answers}:/usr/bin:/bin"}):
                self.assertEqual(assistant.run({"harness": "claude-code", "model": "haiku", "prompt": "hello"}, reports.append), 0)
                self.assertEqual(assistant.installed(), ["claude-code"])
            with mock.patch.dict(os.environ, {"PATH": f"{hangs}:/usr/bin:/bin"}):
                self.assertEqual(assistant.run({"harness": "claude-code", "model": "m", "prompt": "x"}, reports.append, 0.5), -9)
        self.assertEqual(reports[0], {"output": "hello", "code": 0, "refused": False})
        self.assertEqual(reports[1]["output"], "timed out: killed after 0.5 s")


class TestPrompt(unittest.TestCase):
    def test_credential_shaped_parts_are_masked_and_plain_words_stay(self):
        self.assertEqual(assisting.masked(f"curl -H 'Authorization: Bearer {SECRET}' --token=abc123 https://x/y"), "curl -H 'Authorization: Bearer ***' --token=*** https://x/y")
        for plain in ("make test 12", "gh auth status", "cd /repo && pwd", "git log --format=%H"):
            with self.subTest(plain=plain):
                self.assertEqual(assisting.masked(plain), plain)
        self.assertEqual(assisting.masked("tool --password hunter2 --api-key=k1"), "tool --password *** --api-key=***")
        self.assertNotIn(SECRET, assisting.masked(f"git push https://{SECRET}@github.com/o/r"))

    def test_the_prompt_caps_recent_asks_and_history_and_masks_every_command(self):
        asks = [{"command": f"git show {index:07x} {'x' * 200}"} for index in range(12)] + [{"command": f"git show {SECRET}"}, {"command": "ls -la"}, {"command": "git show abcdef1 /repo/a.py"}]
        recent = assisting.recent_commands("git show abcdef1 /repo/a.py", asks)
        self.assertEqual(len(recent), assisting.RECENT_LIMIT)
        self.assertTrue(all(len(item) <= assisting.RECENT_CHARS and item.startswith("git show") for item in recent))
        self.assertEqual(recent[0], "git show ***")
        history = [{"message": f"m{index}", "reply": f"r{index}"} for index in range(5)]
        prompt = assisting.assist_prompt(WORDS, ["literal"] * 4, {"tool": "Bash", "cwd": "/repo", "recent": recent, "rules": 2, "readonly": []}, "why?", history)
        shown = json.loads(prompt.splitlines()[1])
        self.assertEqual([entry["message"] for entry in shown["history"]], ["m2", "m3", "m4"])
        self.assertNotIn(SECRET, prompt)
        self.assertLess(len(assisting.INSTRUCTION.split()), 120)

    def test_negative_control_without_masking_the_secret_reaches_the_prompt(self):
        with mock.patch.object(assisting, "masked", side_effect=lambda text: text):
            self.assertIn(SECRET, json.dumps(assisting.recent_commands("git show x", [{"command": f"git show {SECRET}"}])))


class TestReply(unittest.TestCase):
    def test_a_claude_envelope_gives_picks_reason_and_tokens(self):
        envelope = {"result": 'Sure: {"picks": ["literal", "literal", "sha", "path"], "reason": "Shas recur."}', "usage": {"input_tokens": 300, "output_tokens": 25}}
        self.assertEqual(assisting.reply_of(json.dumps(envelope), WORDS, []), {"picks": ["literal", "literal", "sha", "path:/repo"], "reason": "Shas recur.", "tokens": 325, "problem": ""})

    def test_a_plain_reply_works_without_tokens_and_bad_answers_name_their_problem(self):
        self.assertEqual(assisting.reply_of('{"picks": ["literal", "word", "literal", "literal"], "reason": "ok"}', WORDS, [])["tokens"], None)
        for output, words in (("no json", "no {picks, reason}"), ('{"picks": ["literal"], "reason": "x"}', "1 picks for 4 words"),
                              ('{"picks": ["number", "literal", "sha", "path"], "reason": "x"}', "picked number for git"), ('{"picks": "all", "reason": "x"}', "no safe form"), ('{"picks": 3, "reason": "x"}', "no {picks, reason}")):
            with self.subTest(output=output):
                found = assisting.reply_of(output, WORDS, [])
                self.assertIsNone(found["picks"])
                self.assertIn(words, found["problem"])


if __name__ == "__main__":
    unittest.main()
