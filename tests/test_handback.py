from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HANDBACK_PY = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "handback.py"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
GROUPS = (
    ("Verdict", ["Verdict: ready, 90/5 reached"]),
    ("Score", ["Score: 🎯 fix 95 % · 💥 break 3 % · 💸 tokens – · ⏱️ velocity – · 🛡️ security 100 % · 🏆 score 92",
               "✅ gate: 90/5, tokens and velocity <= 100, security 100 %"]),
    ("Evidence", ["Evidence: proven: tests/test_brief.py 9 passed", "derived: no other caller reads the brief"]),
    ("Residuals", ["Residuals: no real cloud lane yet"]),
    ("CI runs", ["CI runs: none"]),
    ("Commands", ["Commands: python3 -m pytest -q tests/test_brief.py"]),
)


def loaded(path: Path):
    spec = importlib.util.spec_from_file_location(f"kvb_test_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HANDBACK = loaded(HANDBACK_PY)


def block(without: str | None) -> list[str]:
    return [HANDBACK.HEADER, *(line for label, lines in GROUPS if label != without for line in lines)]


class HandbackCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def handback(self, cwd: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(HANDBACK_PY), *args], capture_output=True, text=True, encoding="utf-8",
                              env={"PATH": os.environ["PATH"], **GIT_ENV}, cwd=cwd, check=False)

    def message(self, *lines: str) -> subprocess.CompletedProcess:
        path = self.base / "final-message.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.handback(self.base, "--message", str(path))

    def git(self, cwd: Path, *args: str) -> None:
        done = subprocess.run(["git", *args], capture_output=True, text=True, env={"PATH": os.environ["PATH"], **GIT_ENV}, cwd=cwd, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)

    def lane(self) -> Path:
        repo = self.base / "lane"
        self.git(self.base, "init", "-q", "-b", "main", str(repo))
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "base")
        return repo


class TestSources(HandbackCase):
    def test_the_block_in_the_last_commit_body_of_a_branch_is_printed(self):
        repo = self.lane()
        self.git(repo, "switch", "-q", "-c", "cloud/topic")
        older = [line.replace("ready, 90/5 reached", "proposal") for line in block(None)]
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "\n".join(["feat: first try", "", *older]))
        body = ["feat: brief and hand-back", "", "Adds both scripts.", "", *block(None), "", "🎯 Fix: 95 %", "🚦 Gate: ✅ 90/5", "",
                "Co-Authored-By: Lane <lane@example.invalid>"]
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "\n".join(body))
        done = self.handback(repo, "cloud/topic")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), block(None))

    def test_the_last_block_of_a_final_message_is_printed_after_a_quoted_template(self):
        done = self.message("Done, see below.", "", *HANDBACK.template(), "", "Filled in:", "", *block(None))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), block(None))


class TestRefusals(HandbackCase):
    def test_each_missing_field_is_refused_by_name(self):
        for label, _ in HANDBACK.FIELDS:
            with self.subTest(label=label):
                done = self.message("Done.", "", *block(label))
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn(f"the hand-back lacks {label}\n", done.stderr)

    def test_an_empty_field_an_unfilled_template_and_a_message_without_a_block_are_refused(self):
        cases = {
            "the hand-back lacks Residuals": [line if not line.startswith("Residuals:") else "Residuals:" for line in block(None)],
            f"the hand-back lacks {', '.join(label for label, _ in HANDBACK.FIELDS)}": HANDBACK.template(),
            "no hand-back block": ["Done, nothing to hand back."],
        }
        for reason, lines in cases.items():
            with self.subTest(reason=reason):
                done = self.message(*lines)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn(reason, done.stderr)

    def test_a_block_over_the_line_cap_is_refused_with_its_length_and_one_at_the_cap_passes(self):
        filler = HANDBACK.LINES - len(block(None))
        at_cap = self.message(*block(None), *(f"python3 step {number}" for number in range(filler)))
        self.assertEqual(at_cap.returncode, 0, at_cap.stderr)
        self.assertEqual(len(at_cap.stdout.splitlines()), HANDBACK.LINES)
        over = self.message(*block(None), *(f"python3 step {number}" for number in range(filler + 1)))
        self.assertEqual((over.returncode, over.stdout), (1, ""))
        self.assertIn(f"the hand-back holds {HANDBACK.LINES + 1} lines, at most {HANDBACK.LINES}", over.stderr)

    def test_the_cloud_contract_names_the_header_and_every_label_the_parser_reads(self):
        contract = (REPO_ROOT / "cloud" / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
        self.assertIn(HANDBACK.HEADER, contract)
        for label, _ in HANDBACK.FIELDS:
            self.assertTrue(any(line.startswith(f"{label}: <") for line in contract), label)

    def test_a_branch_git_cannot_read_is_a_usage_error(self):
        done = self.handback(self.lane(), "cloud/missing")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("git cannot read the last commit of cloud/missing", done.stderr)


if __name__ == "__main__":
    unittest.main()
