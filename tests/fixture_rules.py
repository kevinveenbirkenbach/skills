from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator" / "client"))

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


def unreachable() -> Path | None:
    raise AssertionError(UNREACHABLE)


def fence() -> None:
    staged_diff.rules_root = unreachable
    staged_diff.CACHE = Path(os.devnull) / "secret-rules.json"
