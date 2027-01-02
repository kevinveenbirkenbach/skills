"""Which rule files apply to which file: a rule file may name the kinds of files it is for."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import review_scope

STANDARD_FILES = ("AGENTS.md", "CONTRIBUTING.md")
STANDARD_DIRS = ("docs/contributing/",)
ROLE = re.compile(r"^roles/[^/]+/")
HEADING = re.compile(r"^#{1,6}\s+\S")
FOR = re.compile(r"^Applies to: (.+?)\.?\s*$")
PROGRAMS, TESTS, DOCUMENTS, SETTINGS, DATA = "programs", "tests", "documents", "settings", "data"
KINDS = frozenset({PROGRAMS, TESTS, DOCUMENTS, SETTINGS, DATA})
SUFFIXES = {
    PROGRAMS: (".bash", ".c", ".cc", ".cpp", ".cs", ".css", ".go", ".h", ".hpp", ".html", ".java", ".js", ".jsx", ".kt", ".lua", ".mjs", ".cjs", ".php", ".pl", ".ps1", ".py", ".rb", ".rs", ".scss", ".sh", ".sql",
               ".swift", ".ts", ".tsx", ".vue"),
    DOCUMENTS: (".adoc", ".html", ".md", ".rst"),
    SETTINGS: (".cfg", ".conf", ".ini", ".json", ".jsonc", ".toml", ".yaml", ".yml"),
    DATA: (".csv", ".geojson", ".json", ".jsonl", ".lock", ".map", ".ndjson", ".po", ".pot", ".svg", ".tsv", ".xml", ".yaml", ".yml"),
}
TEST = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e)/|(^|/)(test_[^/]*|conftest\.py|[^/]*(_test|\.test|_spec|\.spec|Tests?)\.[^/]+)$")
PAGE_FILE = re.compile(r"(?!(?i:.*\.(?:test|spec|d)\.[cm]?[jt]sx?)$)(?!(?:.*/)?(?:tests?|__tests__|fixtures|vendor|node_modules|dist|build)/)(?:(?i:.*\.(?:html?|php|erb|hbs|twig|vue|svelte|css|scss|sass|less|[cm]?[jt]s|[jt]sx)(?:\.(?:j2|jinja2?))?)|(?:.*/)?kvb-check-design/limits\.json)", re.DOTALL)
ABSENT = "absent"


@dataclass(frozen=True)
class Rule:
    """Args:
        root: the folder name is told from.
        kinds: the kinds of files it is for.
        below: the folder whose files alone it is for, "" for all.
        text: its content, "" without the file.
        mark: the digest of its bytes, ABSENT without the file.
    """

    root: Path
    name: str
    kinds: frozenset[str]
    below: str
    text: str
    mark: str


def kinds(path: str) -> frozenset[str]:
    """Returns:
        What the file is by its name; every kind for a name that tells
        nothing, as a rule too many is read rather than one too few.
    """
    suffix = PurePosixPath(path).suffix.lower()
    found = {kind for kind, suffixes in SUFFIXES.items() if suffix in suffixes}
    return frozenset(found | ({TESTS} if TEST.search(path) else set())) if found else KINDS


def pages(paths: list[str]) -> list[str]:
    """Returns:
        The pages, styles and scripts among paths, and the limits their marks
        are held against; nothing of a test or of somebody else.
    """
    return sorted(path for path in paths if PAGE_FILE.fullmatch(path))


def meant(text: str) -> frozenset[str]:
    """Returns:
        The kinds a rule file names in its line `Applies to: <kind>, <kind>`
        before its second heading; every kind without that line or with a
        word in it that is no kind.
    """
    headings = 0
    for line in text.splitlines():
        headings += bool(HEADING.match(line))
        if headings > 1:
            break
        named = FOR.match(line)
        if named:
            words = frozenset(word.strip() for word in named[1].split(","))
            return KINDS if words - KINDS else words
    return KINDS


def read(root: Path, names: Iterable[str]) -> list[Rule]:
    """Returns:
        The rule files, one without its file for every kind; the AGENTS.md of
        a role is for the files of that role.
    """
    rules = []
    for name in names:
        path, role = root / name, ROLE.match(name)
        held = path.read_bytes() if path.is_file() else None
        text = "" if held is None else held.decode("utf-8", "replace")
        rules.append(Rule(root, name, meant(text), role[0] if role else "", text, ABSENT if held is None else hashlib.sha256(held).hexdigest()))
    return rules


def standards(repo: Path, paths: list[str]) -> list[Rule]:
    """Returns:
        The standards files of the repository that apply to one of paths.
    """
    tracked = set(review_scope.git(repo, "ls-files", "-z").split("\0"))
    picked = {name for name in tracked if name in STANDARD_FILES or name.startswith(STANDARD_DIRS)}
    picked |= {f"{match[0]}AGENTS.md" for path in paths if (match := ROLE.match(path))} & tracked
    return applying(read(repo, sorted(picked)), paths)


def applies(rule: Rule, path: str) -> bool:
    return path.startswith(rule.below) and not rule.kinds.isdisjoint(kinds(path))


def applying(rules: list[Rule], paths: Iterable[str]) -> list[Rule]:
    wanted = list(paths)
    return [rule for rule in rules if any(applies(rule, path) for path in wanted)]


def names(rules: list[Rule]) -> list[str]:
    return [rule.name for rule in rules]


def digest(rules: list[Rule]) -> str:
    """Returns:
        A digest of the names and texts of the rules, "" for none.
    """
    return hashlib.sha256("\0".join(f"{rule.name}\0{rule.mark}" for rule in rules).encode()).hexdigest() if rules else ""


def index(rules: list[Rule], paths: list[str]) -> str:
    """Args:
        paths: the files of the brief.

    Returns:
        A line per heading of every rule file, and before those of one that
        is not for all of paths what it is for.
    """
    rows = []
    for rule in rules:
        if not all(applies(rule, path) for path in paths):
            wanted = [*(sorted(rule.kinds) if rule.kinds != KINDS else []), *([f"files below {rule.below}"] if rule.below else [])]
            rows.append(f"{rule.name} is only for {', '.join(wanted)}")
        rows += [f"{rule.name}:{number} {line.strip()}" for number, line in enumerate(rule.text.splitlines(), 1) if HEADING.match(line)]
    return "\n".join(rows)
