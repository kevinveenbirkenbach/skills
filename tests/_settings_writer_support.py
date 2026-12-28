from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from hub_support import HUB, ORIGIN, key, signing, verifier

WRITER = HUB / "client" / "settings_writer.py"
WRITER_SPEC = importlib.util.spec_from_file_location("kvb_orchestrator_settings_writer", WRITER)
host = importlib.util.module_from_spec(WRITER_SPEC)
WRITER_SPEC.loader.exec_module(host)
ORIGINAL = {
    "model": "x",
    "env": {"EXAMPLE_FLAG": "fixture-value-not-a-secret"},
    "hooks": {"Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "true"}]}]},
    "permissions": {"allow": ["Bash(make test:*)", "Bash(git status:*)"], "deny": ["Read(~/.ssh/**)"]},
    "sandbox": {"enabled": True, "filesystem": {"allowWrite": ["/tmp"]}},
}
ADD_LINT = {"list": "permissions.allow", "op": "add", "entry": "Bash(make lint:*)"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class WriterCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.settings = self.home / ".claude" / "settings.json"
        self.project = self.base / "repo"
        self.project_settings = self.project / ".claude" / "settings.json"
        self.elsewhere = self.base / "elsewhere" / ".claude" / "settings.json"
        for path in (self.settings, self.elsewhere):
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(ORIGINAL, indent=2) + "\n", encoding="utf-8")
            path.chmod(0o640)
        self.project_settings.parent.mkdir(parents=True)
        self.tree = self.base / "tree" / "branch-tree.json"
        self.tree.parent.mkdir()
        self.tree.write_text(json.dumps({"repos": [{"path": str(self.project), "known": True, "default": "main"}, {"path": str(self.elsewhere.parent.parent), "known": False}]}), encoding="utf-8")
        self.jobs, self.results = self.base / "jobs", self.base / "results"
        self.jobs.mkdir(mode=0o700)
        self.results.mkdir(mode=0o700)
        self.approvers = self.base / "config" / "approvers.json"
        self.trust = verifier.Trust(approvers=self.approvers, replay=self.base / "replay" / "firewall.json", origin=ORIGIN)
        self.signer = key(-7, "main")
        self.signer.pin(self.approvers, ORIGIN)
        self.writer = host.Writer(self.trust, self.home, self.tree)

    def item(self, path: Path, changes: list[dict]) -> dict:
        return {"file": str(path), "base": sha(path.read_bytes()) if path.exists() else "", "changes": changes}

    def proof(self, items: list[dict], signer) -> dict:
        hashes = [signing.item_hash(signing.settings_item(**item)) for item in items]
        return signer.proof(signing.approval_payload(hashes, secrets.token_hex(16), int(time.time()) + 600), ORIGIN)

    def write_job(self, job_id: str, items: list[dict], proof: object) -> None:
        (self.jobs / f"{job_id}.json").write_text(json.dumps({"v": 1, "id": job_id, "created": "x", "items": items, "proof": proof}), encoding="utf-8")

    def result(self, job_id: str) -> dict:
        return json.loads((self.results / f"{job_id}.json").read_text(encoding="utf-8"))

    def run_job(self, items: list[dict], proof: object) -> dict:
        job_id = secrets.token_hex(8)
        self.write_job(job_id, items, proof)
        self.assertEqual(host.cycle(self.jobs, self.results, self.writer), 1)
        self.assertEqual(list(self.jobs.iterdir()), [])
        return self.result(job_id)

    def unit(self, view: Path, marker: dict[str, str]) -> subprocess.CompletedProcess:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.trust.replay)]
        command = [sys.executable, str(WRITER), "--port", ORIGIN.rsplit(":", 1)[1], "--jobs", str(self.jobs), "--results", str(self.results), "--view", str(view), *trust, "--tree", str(self.tree)]
        return subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), **marker})

    def signed(self, item: dict) -> dict:
        return self.run_job([item], self.proof([item], self.signer))["items"][0]

    def files(self) -> dict[str, tuple[int, str]]:
        found = {}
        for root in (self.home, self.project, self.elsewhere.parent.parent):
            for path in sorted(root.rglob("*")):
                if path.is_file() or path.is_symlink():
                    found[str(path)] = (path.lstat().st_mode, sha(path.read_bytes()) if path.is_file() else os.readlink(path))
        return found
