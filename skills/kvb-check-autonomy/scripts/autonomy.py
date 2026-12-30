#!/usr/bin/env python3
"""Args:
    leads --repo <dir> [--base <ref>] [--json]: list the lines worth reading
        in the tracked files, with --base only in the files that differ from
        <ref> in the working tree. A lead is a place to read, never a finding.
    score --repo <dir> --report <file>: print the autonomy score of a report,
        a JSON object with "phases" (each of PHASES mapped to one of ANSWERS)
        and "findings" (objects with phase, severity, path, line, message and
        evidence).

Returns:
    leads: exit 0, also without a lead. score: exit 0 at 100 %, 3 below it, 1
    with a critical finding, 4 without a number because a phase is unchecked.
    Both: exit 2 on a usage error, a refused report or a git failure.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

PHASES = ("run", "build", "test", "deploy", "operate", "update", "debug")
WORKS, DEGRADED, STOPS, UNCHECKED = "works", "degraded", "stops", "unchecked"
ANSWERS = (WORKS, DEGRADED, STOPS, UNCHECKED)
WEIGHTS = {"critical": 50, "high": 25, "medium": 10, "low": 2}
BLOCKING = ("critical", "high")
WORDS = ("path", "message", "evidence")
FULL = 100
SHOWN = 160
OK, CRITICAL, USAGE, BELOW, NO_NUMBER = 0, 1, 2, 3, 4
AGENTS = r"(?:claude|codex|gemini|aider|opencode|copilot|chatgpt)"
LEADS = {
    "model call": re.compile(
        r"^\s*(?:import|from|use)\s+['\"]?(?:openai|anthropic|ollama|litellm|langchain|llama_index|google\.generativeai)\b"
        r"|(?:require|import)\(['\"](?:openai|@anthropic-ai/|ollama|langchain)"
        r"|api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|openrouter\.ai"
        r"|/v1/(?:chat/completions|messages)\b", re.IGNORECASE),
    "agent started": re.compile(rf"(?:^|[\s;&|\"'(]){AGENTS}\s+(?:-p|--print|exec|run|--message)\b", re.IGNORECASE),
    "agent as instruction": re.compile(rf"\b(?:ask|tell|prompt)\s+(?:(?:the|an|your)\s+)?(?:ai|agent|assistant|{AGENTS})\b", re.IGNORECASE),
    "floating input": re.compile(r"\bimage:\s*\S+:latest\b|^\s*FROM\s+\S+:latest\b|\buses:\s*\S+@(?:main|master)\b"),
}


class Refused(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=repo, stderr=subprocess.PIPE, text=True)
    except subprocess.CalledProcessError as error:
        raise Refused(error.stderr.strip()) from error


def listed(repo: Path, base: str | None) -> list[str]:
    if base is None:
        return sorted(filter(None, git(repo, "ls-files", "-z").split("\0")))
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
    return sorted(filter(None, git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=d", "-z", commit, "--").split("\0")))


def lines_of(path: Path) -> list[str]:
    """Returns:
        The lines of a regular text file; none for a link, a submodule, a
        missing or a binary file.
    """
    if path.is_symlink() or not path.is_file():
        return []
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return []


def leads(repo: Path, base: str | None) -> list[dict]:
    root = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    return [
        {"kind": kind, "path": name, "line": number, "text": text.strip()[:SHOWN]}
        for name in listed(root, base)
        for number, text in enumerate(lines_of(root / name), 1)
        for kind, pattern in LEADS.items() if pattern.search(text)
    ]


def checked(repo: Path, entry: object) -> dict:
    """Returns:
        The finding; Refused when a field is missing or unknown, or when its
        line does not exist in a file of the repository.
    """
    if not isinstance(entry, dict):
        raise Refused("a finding must be an object")
    if entry.get("phase") not in PHASES or entry.get("severity") not in WEIGHTS:
        raise Refused(f"a finding needs a phase of {', '.join(PHASES)} and a severity of {', '.join(WEIGHTS)}: {entry}")
    if not all(isinstance(entry.get(key), str) and entry[key].strip() for key in WORDS):
        raise Refused(f"a finding needs {', '.join(WORDS)}: {entry}")
    path, line = (repo / entry["path"]).resolve(), entry.get("line")
    if not path.is_relative_to(repo.resolve()) or type(line) is not int or not 1 <= line <= len(lines_of(path)):
        raise Refused(f"no such line in the repository: {entry['path']}:{line}")
    return entry


def answers(phases: object) -> dict[str, str]:
    if not isinstance(phases, dict) or set(phases) != set(PHASES) or not all(answer in ANSWERS for answer in phases.values()):
        raise Refused(f"phases must map each of {', '.join(PHASES)} to one of {', '.join(ANSWERS)}")
    return phases


def agreed(phases: dict[str, str], findings: list[dict]) -> None:
    """Raises:
        Refused: a phase and the findings about it contradict each other.
    """
    blocked = {entry["phase"] for entry in findings if entry["severity"] in BLOCKING}
    for phase, answer in phases.items():
        if answer == STOPS and phase not in blocked:
            raise Refused(f"{phase} stops, but no critical or high finding says why")
        if answer == WORKS and phase in blocked:
            raise Refused(f"{phase} works, but a critical or high finding says otherwise")


def report_of(repo: Path, text: str) -> tuple[dict[str, str], list[dict]]:
    """Returns:
        The answer per phase and the findings of a complete report without a
        contradiction; Refused for any other.
    """
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise Refused("the report must hold phases and findings")
    phases, findings = answers(data.get("phases")), [checked(repo, entry) for entry in data["findings"]]
    agreed(phases, findings)
    return phases, findings


def score_status(counts: Counter, fallback: int) -> int:
    return CRITICAL if counts["critical"] else fallback


def score(phases: dict[str, str], findings: list[dict]) -> tuple[int, str]:
    """Returns:
        The exit code and the line to paste.
    """
    counts = Counter(entry["severity"] for entry in findings)
    shown = ", ".join(f"{name} {counts[name]}" for name in WEIGHTS)
    if open_phases := [phase for phase in PHASES if phases[phase] == UNCHECKED]:
        return score_status(counts, NO_NUMBER), f"🔌 autonomy – ({shown}; unchecked: {', '.join(open_phases)})"
    value = max(0, FULL - sum(WEIGHTS[name] * number for name, number in counts.items()))
    return score_status(counts, OK if value == FULL else BELOW), f"🔌 autonomy {value} % ({shown})"


def parsed() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    finder = commands.add_parser("leads")
    finder.add_argument("--base")
    finder.add_argument("--json", action="store_true")
    scorer = commands.add_parser("score")
    scorer.add_argument("--report", type=Path, required=True)
    for command in (finder, scorer):
        command.add_argument("--repo", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parsed()
    try:
        if args.command == "score":
            code, line = score(*report_of(args.repo, args.report.read_text(encoding="utf-8")))
            print(line)
            return code
        found = leads(args.repo, args.base)
    except (Refused, OSError, ValueError) as error:
        print(f"autonomy: {error}", file=sys.stderr)
        return USAGE
    if args.json:
        print(json.dumps(found, indent=1))
        return OK
    for lead in found:
        print(f"{lead['path']}:{lead['line']}: {lead['kind']}: {lead['text']}")
    print(f"{len(found)} leads to read; a lead is no finding")
    return OK


if __name__ == "__main__":
    sys.exit(main())
