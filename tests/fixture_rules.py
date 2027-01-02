from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HUB = Path(__file__).resolve().parents[1] / "orchestrator"
sys.path[:0] = [str(HUB), str(HUB / "client")]

import accounthome
import staged_diff

RULES = """
rules:
- id: TEST-SECRET-1
  cwe: 'CWE-798: Use of Hard-coded Credentials'
  patterns:
  - api_key\\s*=\\s*["'][^"']{8,}["']
  file_types:
  - '*.py'
- id: TEST-OTHER-1
  cwe: CWE-200
  patterns:
  - print
  file_types:
  - '*.py'
"""
UNREACHABLE = "a test reached the account's MEDUSA rules root; pass fixture rules from fixture_rules.rules_dir() instead"


def rules_dir(root: Path) -> Path:
    """Args:
        root: a scratch directory; rules/secrets/test.yaml is written under it.

    Returns:
        The fixture MEDUSA rules directory to inject where production code
        takes staged_diff.rules_root().
    """
    folder = root / "rules" / "secrets"
    folder.mkdir(parents=True)
    (folder / "test.yaml").write_text(RULES, encoding="utf-8")
    return root / "rules"


def message_roots(case: unittest.TestCase, root: Path) -> tuple[Path, Path]:
    """Args:
        case: the running test, whose cleanup ends both patches.
        root: a scratch directory both folders are made under.

    Returns:
        The folders sandbox_paths.CLAUDE_TEMP and accounthome.AGENTS_SHARED
        name for the rest of the test, the roots a commit ask's -F message
        file is read from.
    """
    roots = (root / "claude-temp", root / "agents-shared")
    for folder, (module, name) in zip(roots, ((staged_diff.sandbox_paths, "CLAUDE_TEMP"), (accounthome, "AGENTS_SHARED")), strict=True):
        folder.mkdir()
        patch = mock.patch.object(module, name, folder)
        patch.start()
        case.addCleanup(patch.stop)
    return roots


def unreachable() -> Path | None:
    raise AssertionError(UNREACHABLE)


def fence() -> None:
    staged_diff.rules_root = unreachable
    staged_diff.CACHE = Path(os.devnull) / "secret-rules.json"
