from __future__ import annotations

import datetime
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import hub_support

HERE = Path(__file__).resolve().parent
CLIENT = hub_support.HUB / "client"
if str(CLIENT) not in sys.path:
    sys.path.insert(0, str(CLIENT))

import account_use as use
from test_hub_accounts import ACCOUNT

NOW = datetime.datetime(2026, 12, 27, 12, 0, tzinfo=datetime.UTC).timestamp()
DAY = 86400
RESETS = NOW + 2 * DAY
ENDS = "2027-03-04T05:06:07Z"
WORD = "how much of a single project or skill was used"


def stamp(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).isoformat()


def meter(kind: str, percent: object, resets: object = None, name: str = "") -> dict:
    scope = {"scope": {"model": {"display_name": name}, "surface": None}} if name else {}
    return {"kind": kind, "group": "weekly", "percent": percent, "resets_at": stamp(RESETS) if resets is None else resets, "severity": "normal", "is_active": True, **scope}


def answered(limits: object) -> str:
    return answered_after(limits, 0, 0)


def answered_after(limits: object, turns: int, tokens: int) -> str:
    """Args:
        limits: usage_report.rate_limits as Claude Code sends it, or ... for
            an answer that holds no usage_report at all.
        turns, tokens: what the run took.

    Returns:
        The stream-json of one /usage run.
    """
    report = {} if limits is ... else {"usage_report": {"session": {"total_cost_usd": 0, "sign_in_ends": ENDS}, "rate_limits": limits}}
    rows = [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": WORD}]}, **report},
        {"type": "result", "subtype": "success", "num_turns": turns, "usage": {"input_tokens": tokens, "output_tokens": 0, "service_tier": "standard"}},
    ]
    return "".join(json.dumps(row) + "\n" for row in rows)


class UseCase(unittest.TestCase):
    """A home with a signed-in Claude Code that is a copy of _fake_claude_usage.py."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.claude = self.bin / "claude"
        shutil.copy(HERE / "_fake_claude_usage.py", self.claude)
        self.claude.chmod(0o755)
        self.out = self.home / "resources" / "account-use.json"
        self.out.parent.mkdir()
        self.profile = self.home / ".claude.json"
        self.sign_in("first")
        self.say(answered({"limits": [meter(use.ALL, 76)]}))

    def address(self, name: str) -> str:
        return ACCOUNT["email"].replace("one", name)

    def sign_in(self, name: str) -> str:
        self.profile.write_text(json.dumps({"oauthAccount": {"emailAddress": self.address(name)}}), encoding="utf-8")
        return use.key_of(self.address(name))

    def say(self, text: str) -> None:
        self.end_with(text, 0)

    def end_with(self, text: str, code: int) -> None:
        (self.bin / "answer.jsonl").write_text(text, encoding="utf-8")
        (self.bin / "code.txt").write_text(str(code), encoding="utf-8")

    def calls(self) -> list[list[str]]:
        path = self.bin / "calls.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def state(self) -> dict:
        return json.loads(self.out.read_text(encoding="utf-8"))
