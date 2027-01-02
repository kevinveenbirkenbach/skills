from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "cloud_skills"))

import realset
from stubs import stub
from test_cloud_round import CONFIG, DOOR, TOKEN
from test_route_cloud import (
    FORK,
    GIT_ENV,
    READS_ENV,
    REPO,
    REPO_ROOT,
    ROW,
    SECRETS,
    CloudCase,
)

TOPICS = ("fix-a", "fix-b")
SCORE = ("--fix", "96", "--break", "2", "--efficiency", "100", "--speed", "100", "--security", "100", "--critical", "0")

MOUNTED = "\n\ndef changeable(path: str) -> bool:\n    return os.access(path, os.W_OK)\n"


@unittest.skipIf(os.geteuid() == 0, "root may change every script, so a row that runs one without its pin is refused")
class TestWholeRound(CloudCase):
    def setUp(self):
        super().setUp()
        self.skills = self.base / "skills"
        shutil.copytree(REPO_ROOT / "skills", self.skills, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        with (self.skills / "kvb-org-operator" / "scripts" / "pins.py").open("a", encoding="utf-8") as pins:
            pins.write(MOUNTED)
        self.addCleanup(self.writable, True)
        self.writable(False)
        self.folder = self.council / "rows" / "cloud-r1"
        self.folder.mkdir(parents=True)
        self.calls = self.base / "calls.jsonl"
        stub("cloud/claude.py", self.base / "bin" / "claude")
        stub("cloud/git.py", self.base / "bin" / "git")
        config = self.base / ".claude.json"
        config.write_text(json.dumps(CONFIG), encoding="utf-8")
        config.chmod(0o600)
        step = self.base / DOOR / "cloud-step.json"
        step.parent.mkdir(parents=True)
        step.write_text(json.dumps({"v": 1, "step": "all"}), encoding="utf-8")
        step.with_name("cloud-agents.json").write_text(json.dumps({"version": 1, "checked": time.time(), "lanes": [], "over": {}}), encoding="utf-8")
        self.routing(ROW, SECRETS)

    def writable(self, yes: bool) -> None:
        for path in (self.skills, *self.skills.rglob("*")):
            if not path.is_symlink():
                path.chmod(path.stat().st_mode | 0o200 if yes else path.stat().st_mode & ~0o222)

    def run_skill(self, script: str, *args: str) -> str:
        skill, name = script.split("/")
        env = {**self.env(), **GIT_ENV, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-I", str(self.skills / skill / "scripts" / name), *args], capture_output=True, text=True, env=env, cwd=self.work, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def briefed(self, topic: str, commit: str, files: list[str]) -> dict[str, str]:
        self.run_skill("kvb-org-rasci/rasci.py", "set", topic, "--objective", f"Repair {topic}", "--branch", f"feature/{topic}", "--base", "main", "--workdir", str(self.work))
        self.run_skill("kvb-org-rasci/rasci.py", "kr", topic, "add", "tests green")
        text = self.run_skill("kvb-org-parallel/brief.py", topic, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", commit, "--ci-jobs", "2",
                              "--files", *files, "--claims", "it is broken", "--work", "change", "--memory", str(self.folder))
        (self.folder / f"{topic}.txt").write_text(text, encoding="utf-8")
        return {"topic": topic, "branch": f"feature/{topic}", "repository": REPO, "base": "main", "model": "opus", "effort": "high", "sha256": hashlib.sha256(text.encode()).hexdigest()}

    def test_the_row_of_a_round_gives_each_lane_its_brief_with_its_place_and_each_lane_prints_its_score(self):
        self.ready("a.py", READS_ENV)
        self.git("remote", "set-url", "origin", FORK)
        commit = self.git("rev-parse", "HEAD").strip()
        lanes = [self.briefed(topic, commit, ["a.py"]) for topic in TOPICS]
        (self.folder / "round.json").write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": lanes}), encoding="utf-8")
        found = self.run_skill("kvb-org-route/route.py", "resolve", "judgement", "--harness", "claude-code", "--files", "a.py", "--package", TOPICS[0], "--round", "r1", "--branch", f"feature/{TOPICS[0]}", "--ci-jobs", "2")
        self.assertIn("start: operator-row cloud-round-r1", found.splitlines())
        row = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))["operator/cloud-round-r1"]
        env = {"PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.base), "FAKE_CLOUD_CALLS": str(self.calls), "FAKE_TOKEN": TOKEN}
        done = subprocess.run(["bash", "-c", row["title"]], capture_output=True, text=True, env=env, cwd=self.work, stdin=subprocess.DEVNULL, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()]
        briefs = [call["options"]["--cloud"] for call in calls if call["program"] == "claude"]
        self.assertEqual(briefs, [(self.folder / f"{topic}.txt").read_text(encoding="utf-8").rstrip("\n") for topic in TOPICS])
        for topic, brief in zip(TOPICS, briefs, strict=True):
            with self.subTest(topic=topic), tempfile.TemporaryDirectory() as home:
                self.assertIn("where: cloud", brief.splitlines())
                score = realset.install(Path(home)) / "kvb-check-score" / "scripts" / "score.py"
                scored = subprocess.run([sys.executable, "-I", str(score), *SCORE], capture_output=True, text=True, env={"PATH": os.environ["PATH"], "HOME": home, "CLAUDE_CODE_REMOTE": "true"}, cwd=home, check=False)
                self.assertEqual(scored.returncode, 0, scored.stderr)
                self.assertRegex(scored.stdout, r"score 9\d\n✅ gate: ")


if __name__ == "__main__":
    unittest.main()
