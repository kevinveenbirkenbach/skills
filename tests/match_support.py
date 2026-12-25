from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_case import HubCase
from hub_support import GIT_ENV, HUB, OPTIONS, REPO_ROOT, listed_with_diff

staged_diff = importlib.import_module("staged_diff")
approval = importlib.import_module("approval")
MATCH = REPO_ROOT / "skills" / "kvb-match" / "scripts" / "match.py"
CLIENT = HUB / "client"
MATCH_SPEC = importlib.util.spec_from_file_location("kvb_match_script", MATCH)
match_script = importlib.util.module_from_spec(MATCH_SPEC)
MATCH_SPEC.loader.exec_module(match_script)
MODULES = {name: importlib.import_module(name) for name in ("hub_api", "staged_diff", "approval")}
FEEDBACK = "app.py:2: name it after what it holds\nnotes.md:3: say why"
PICK = {"title": "Merge the hub now?", "workdir": "/repo", "description": "the gate is green", "check": "decision", "options": OPTIONS, "recommended": "Merge now", "roles": {"Skills": "A", "Operator": "R"}}
TOLD = "app.py:2: name it after what it holds notes.md:3: say why"


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
    return done.stdout


def staged_repo(root: Path) -> Path:
    repo = root / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature/match")
    (repo / "app.py").write_text("keep = 1\nold = 2\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "app.py").write_text("keep = 1\nnew = 3\nmore = 4\n", encoding="utf-8")
    (repo / "notes.md").write_text("# Notes\n\nfresh\n", encoding="utf-8")
    git(repo, "add", "-A")
    return repo


class MatchCase(HubCase):
    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.rules = rules_dir(self.work)
        self.message = self.work / "message.txt"
        self.message.write_text("feat: match\n\nThe staged match change.\n", encoding="utf-8")
        self.sandbox_view([])

    def sandbox_view(self, denied: list[str]) -> None:
        folder = self.state / "firewall"
        folder.mkdir(parents=True, exist_ok=True)
        settings = {"sandbox": {"filesystem": {"denyRead": denied}}}
        files = [{"path": "/home/op/.claude/settings.json", "exists": True, "sha256": "", "settings": settings}]
        (folder / "view.json").write_text(json.dumps({"written": "2026-11-14T12:00:00+00:00", "files": files}), encoding="utf-8")

    def match(self, cwd: Path, *args: str) -> subprocess.CompletedProcess:
        command = [sys.executable, str(MATCH), *args, "--port", str(self.port), "--client", str(CLIENT)]
        return subprocess.run(command, cwd=cwd, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, timeout=60, check=False)

    def in_repo(self, repo: Path, call) -> subprocess.CompletedProcess:
        """Args:
            call: a match.py or approval.py step bound to its arguments and
                the fixture rules, run in this process in repo.

        Returns:
            Its exit code, stdout and stderr as the script's main() ends.
        """
        here = os.getcwd()
        try:
            with mock.patch.dict(os.environ, GIT_ENV), mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
                os.chdir(repo)
                return subprocess.CompletedProcess([], 0, call(), "")
        except (approval.Refused, match_script.Refused) as error:
            return subprocess.CompletedProcess([], 1, "", f"refused: {error}")
        finally:
            os.chdir(here)

    def add(self, repo: Path) -> str:
        args = argparse.Namespace(repo=repo, title="feat: match", score="🎯 95 💥 3", gate="pass", agent="Skills", pages=self.pages, port=self.port, message=self.message, client=CLIENT, upstream=None)
        done = self.in_repo(repo, lambda: match_script.add_commit(args, MODULES, self.rules))
        self.assertEqual(done.returncode, 0, done.stderr)
        sent = self.prepared(done.stdout)[0]
        self.assertFalse(sent["isError"], sent)
        return sent["structuredContent"]["id"]

    def cards(self) -> list[dict]:
        return listed_with_diff(self)

    def card(self, card_id: str) -> dict:
        return next(card for card in self.cards() if card["id"] == card_id)

    def operator_row(self, task: str, command: str, directory: str) -> None:
        register = {task: {"title": command, "workdir": directory, "description": "ship the release notes", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}}
        self.write_council({"rasci.json": register})


class ReleaseCase(MatchCase):
    def stack(self) -> tuple[Path, str]:
        self.claim("s1", "Skills session")
        repo = staged_repo(self.work)
        review = self.add(repo)
        self.operator_row("operator/ship", "make ship", str(self.work))
        return repo, review

    def decisions(self, review: str, verdict: str) -> list[dict]:
        """Args:
            review: the review id of the commit card.
            verdict: accept or reject for the commit card; the command card
                is always rejected with FEEDBACK.

        Returns:
            The entries the Match page releases, built as matchEntry builds
            them from the cards.
        """
        commit, command = self.card(f"review:{review}"), self.card("operator:operator/ship")
        rejected = {"verb": "reject", "channel": "call", "reason": FEEDBACK}
        first = {"kind": "review", "id": commit["ref"], "verb": "approve", "label": "", "sha256": ""}
        second = {"kind": "operator", "id": command["ref"], "label": "", "sha256": command["sha256"], **rejected, "to": command["to"]}
        return [first if verdict == "accept" else {**first, **rejected, "to": commit["to"]}, second]

    def verify(self, repo: Path, review: str) -> subprocess.CompletedProcess:
        return self.verify_with(repo, review, self.rules)

    def verify_with(self, repo: Path, review: str, rules: Path) -> subprocess.CompletedProcess:
        args = argparse.Namespace(port=self.port, approvers=self.approvers, replay=self.replay / "commit.json", review=review, gate="pass", record=None)
        return self.in_repo(repo, lambda: approval.verify_commit(args, rules, self.replay / "commits.json"))
