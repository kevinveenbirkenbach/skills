"""Args:
    root: the MEDUSA rules directory, None when MEDUSA is not installed.

Returns:
    rules_root: that directory of the account's pipx install.
    rules_digest: what the review digest binds of the rules.
    cached_rules, fresh_rules: the rules that name hard-coded credentials.
    rule_patterns: the patterns of them for one file name.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path

from accounthome import ACCOUNT_HOME
from diffmask import Patterns

SECRET_CWE = re.compile(r"CWE-(?:259|321|540|798)\b")
RULES_HOME = ACCOUNT_HOME / ".local" / "pipx" / "venvs" / "medusa-security" / "lib"
RULES_TAIL = "python3*/site-packages/medusa/rules"
CACHE = ACCOUNT_HOME / ".cache" / "kvb-orchestrator" / "secret-rules.json"
Rules = list[tuple[tuple[str, ...], Patterns]]


def rules_digest(root: Path | None) -> str:
    """Returns:
        The sha256 hex of the canonical [path, sha256 of its bytes] of every
        rule file under root, sorted: what the review digest binds of the
        rules its diff was masked with, and the key cached_rules() keeps
        the parsed rules under; "" without a rules directory.
    """
    if root is None or not root.is_dir():
        return ""
    found = [[str(file.relative_to(root)), hashlib.sha256(file.read_bytes()).hexdigest()] for file in sorted(root.rglob("*.yaml"))]
    return hashlib.sha256(json.dumps(found, separators=(",", ":")).encode()).hexdigest()


def cached_rules(root: Path | None, cache: Path, parse: Callable[[list[Path]], list[list] | None]) -> Rules | None:
    """Args:
        cache: the file the parsed rules are kept in, CACHE outside tests.
        parse: reads the rule files the cache does not hold, parsed_rules()
            outside tests.

    Returns:
        Per MEDUSA rule whose cwe names hard-coded credentials, its file
        globs and compiled patterns (flags as MEDUSA compiles them); cached
        in cache under the rules_digest() of the rule files' content. None
        without rules or PyYAML, or when a rule file cannot be read or
        parsed.
    """
    if root is None or not root.is_dir():
        return None
    files = sorted(root.rglob("*.yaml"))
    try:
        signature = rules_digest(root)
    except OSError:
        return None
    try:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("signature") == signature:
            return loaded(cached["rules"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    raw = parse(files)
    if raw is None:
        return None
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"signature": signature, "rules": raw}), encoding="utf-8")
    except OSError:
        pass
    return loaded(raw)


def fresh_rules(root: Path | None) -> Rules | None:
    """Returns:
        cached_rules() parsed from the rule files themselves, never read
        from or written to a cache.
    """
    raw = None if root is None or not root.is_dir() else parsed_rules(sorted(root.rglob("*.yaml")))
    return None if raw is None else loaded(raw)


def loaded(raw: list) -> Rules:
    return [(tuple(map(str, globs)), compiled(list(map(str, patterns)))) for globs, patterns in raw]


def parsed_rules(files: list[Path]) -> list[list] | None:
    try:
        import yaml
    except ImportError:
        return None
    found = []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
            data = (yaml.safe_load(text) or {}) if SECRET_CWE.search(text) else {}
        except (OSError, RecursionError, yaml.YAMLError):
            return None
        if not isinstance(data, list | dict):
            return None
        found += [globs_and_patterns(rule) for rule in listed_rules(data) if names_secrets(rule)]
    return found


def listed_rules(data: list | dict) -> list:
    return data if isinstance(data, list) else data.get("rules") or []


def names_secrets(rule: object) -> bool:
    return isinstance(rule, dict) and SECRET_CWE.match(str(rule.get("cwe") or "")) is not None and bool(rule.get("patterns"))


def globs_and_patterns(rule: dict) -> list[list[str]]:
    kinds = rule.get("file_types")
    globs = [str(kind) if "*" in str(kind) else f"*.{str(kind).lstrip('.')}" for kind in kinds] if kinds else ["*"]
    return [globs, [str(pattern) for pattern in rule["patterns"]]]


def compiled(patterns: list[str]) -> Patterns:
    found = []
    for pattern in patterns:
        try:
            found.append(re.compile(pattern, re.IGNORECASE | re.MULTILINE))
        except re.error:
            continue
    return found


def rules_root() -> Path | None:
    found = sorted(RULES_HOME.glob(RULES_TAIL))
    return found[-1] if found else None


def rule_patterns(path: str, rules: Rules) -> Patterns:
    name = Path(path).name.lower()
    return [pattern for globs, found in rules if any(fnmatch.fnmatchcase(name, glob.lower()) for glob in globs) for pattern in found]


def any_pattern(rules: Rules | None) -> bool:
    return bool(rules) and any(patterns for _, patterns in rules)
