#!/usr/bin/env python3
"""Args:
    leads --repo <dir> [--base <ref>] [--json]: list the lines worth reading
        in the files of the repository that holds <dir>, new files that git
        does not ignore included; with --base only in the files whose bytes
        differ from <ref>. A lead is a place to read, never a finding.
    score --repo <dir> --report <file>: print the phase table and the autonomy
        score of a report, a JSON object with
        "phases": each of PHASES mapped to an object with answer, one of
            ANSWERS. A phase that works also has evidence and either path and
            line or, for evidence that is proven, the command that ran; any
            other phase has findings instead.
        "findings": objects with phases (a list of PHASES), severity, path,
            line, message and evidence.
        Evidence starts with "proven:" or "derived:", a path is one that git
        lists, relative to the root of the repository.

Returns:
    leads: exit 0, also without a lead. score: exit 0 at 100 %, 3 below it, 1
    with a critical finding, 4 without a number because a phase is unchecked.
    Both: exit 2 on a usage error, a refused report or a git failure.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

GIT = ("git", "-c", "core.fsmonitor=false")
OFFLINE = {"GIT_NO_LAZY_FETCH": "1"}
SECONDS = 60
HASHES = {40: "sha1", 64: "sha256"}
PHASES = ("run", "build", "test", "deploy", "operate", "update", "debug")
WORKS, DEGRADED, STOPS, UNCHECKED = "works", "degraded", "stops", "unchecked"
ANSWERS = (WORKS, DEGRADED, STOPS, UNCHECKED)
WEIGHTS = {"critical": 50, "high": 25, "medium": 10, "low": 2}
SEVERITIES = tuple(WEIGHTS)
BLOCKING = {"critical", "high"}
PROVEN = "proven:"
PROOF = re.compile(rf"(?:{PROVEN}|derived:)\W*\w")
HEAD = ("| Phase | Without agents | Evidence |", "| --- | --- | --- |")
FULL = 100
SHOWN = 160
OK, CRITICAL, USAGE, BELOW, NO_NUMBER = 0, 1, 2, 3, 4
AGENTS = r"(?:claude|codex|gemini|aider|opencode|copilot|chatgpt)"
LEADS = {
    "model call": re.compile(
        r"^\s*(?:import|from|use)\s+['\"]?(?:openai|anthropic|ollama|litellm|langchain|llama_index|claude_agent_sdk|google\.(?:generativeai|genai))\b"
        r"|^\s*from\s+google\s+import\s+genai\b"
        r"|(?:\bfrom\s*|(?:require|import)\()['\"](?:openai|@anthropic-ai/|@google/genai|ollama|@?langchain)"
        r"|api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|openrouter\.ai"
        r"|/v1/(?:chat/completions|messages)\b", re.IGNORECASE),
    "agent started": re.compile(
        rf"(?:^|[\s;&|\"'(/]){AGENTS}(?:-code)?(?:\s+--?\w\S{{0,80}}(?:\s+[^\s-]\S{{0,80}})?){{0,9}}?"
        r"\s+(?:-p|--print|exec|run|--message)\b", re.IGNORECASE),
    "agent as instruction": re.compile(rf"\b(?:ask|tell|prompt)\s+(?:(?:the|an|your)\s+)?(?:ai|agent|assistant|{AGENTS})\b", re.IGNORECASE),
    "floating input": re.compile(r"\bimage:\s*\S{1,255}:latest\b|^\s*FROM\s+\S{1,255}:latest\b|\buses:\s*\S{1,255}@(?:main|master)\b"),
}


class Refused(Exception):
    pass


class Tree(NamedTuple):
    root: Path
    files: frozenset[str]


def git(repo: Path, *args: str) -> str:
    return os.fsdecode(subprocess.run([*GIT, *args], cwd=repo, env={**os.environ, **OFFLINE}, stdout=subprocess.PIPE, check=True, timeout=SECONDS).stdout)


def tree_of(repo: Path) -> Tree:
    """Returns:
        The nearest folder above repo that holds .git, with the names of its
        files, new ones included; Refused when git works on another folder.
    """
    here = repo.resolve(strict=True)
    root = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), None)
    if root is None or Path(git(here, "rev-parse", "--show-toplevel").removesuffix("\n")) != root:
        raise Refused(f"no repository with its own files at {here}")
    names = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return Tree(root, frozenset(filter(None, names.split("\0"))))


def changed(tree: Tree, base: str) -> Tree:
    """Returns:
        The tree with only the files whose bytes differ from base. It asks
        git for no diff, which would start the filters and hooks of the
        repository.
    """
    commit = git(tree.root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
    entries = (entry.partition("\t") for entry in git(tree.root, "ls-tree", "-r", "-z", commit).split("\0") if entry)
    blobs = {name: facts.split()[-1] for facts, _, name in entries}
    return Tree(tree.root, frozenset(name for name in tree.files if name not in blobs or blob_of(content(tree, name), HASHES[len(commit)]) != blobs[name]))


def blob_of(data: bytes, kind: str) -> str:
    return hashlib.new(kind, b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def content(tree: Tree, name: str) -> bytes:
    """Returns:
        The bytes of a regular file; none for a missing file, a submodule and
        whatever a link leads to.
    """
    path = tree.root / name
    return path.read_bytes() if path.is_file() and path.resolve() == path else b""


def lines_of(tree: Tree, name: str) -> list[str]:
    return [line.rstrip("\n") for line in io.TextIOWrapper(io.BytesIO(content(tree, name)), encoding="utf-8", errors="replace")]


def leads(tree: Tree) -> list[dict]:
    return [
        {"kind": kind, "path": name, "line": number, "text": text.strip()[:SHOWN]}
        for name in sorted(tree.files)
        for number, text in enumerate(lines_of(tree, name), 1)
        for kind, pattern in LEADS.items() if pattern.search(text)
    ]


def worded(text: object) -> bool:
    return isinstance(text, str) and re.search(r"\w", text) is not None


def proved(text: object) -> bool:
    return isinstance(text, str) and PROOF.match(text) is not None


def placed(tree: Tree, entry: dict) -> bool:
    name, line = entry.get("path"), entry.get("line")
    return isinstance(name, str) and name in tree.files and type(line) is int and 1 <= line <= len(lines_of(tree, name))


def checked(tree: Tree, entry: object) -> dict:
    """Returns:
        The finding; Refused when a field is missing or unknown, or when its
        line does not exist in a file of the repository.
    """
    if not isinstance(entry, dict):
        raise Refused("a finding must be an object")
    phases = entry.get("phases")
    if not isinstance(phases, list) or not phases or not all(phase in PHASES for phase in phases):
        raise Refused(f"a finding needs a list of phases out of {', '.join(PHASES)}: {entry}")
    if entry.get("severity") not in SEVERITIES:
        raise Refused(f"a finding needs a severity of {', '.join(SEVERITIES)}: {entry}")
    if not worded(entry.get("message")) or not proved(entry.get("evidence")):
        raise Refused(f"a finding needs a message, and evidence that starts with proven: or derived: {entry}")
    if not placed(tree, entry):
        raise Refused(f"no such line in a file of the repository: {entry}")
    return entry


def backed(tree: Tree, phase: dict) -> bool:
    evidence = phase.get("evidence")
    if not proved(evidence) or ("path" in phase) == ("command" in phase):
        return False
    return placed(tree, phase) if "path" in phase else evidence.startswith(PROVEN) and worded(phase["command"])


def known(phases: object) -> bool:
    return isinstance(phases, dict) and set(phases) == set(PHASES) and all(isinstance(phase, dict) and phase.get("answer") in ANSWERS for phase in phases.values())


def answers(tree: Tree, phases: object) -> dict[str, dict]:
    """Returns:
        The phases; Refused when one is missing or unknown, when one that
        works lacks its proof or when another one claims to have some.
    """
    if not known(phases):
        raise Refused(f"phases must map each of {', '.join(PHASES)} to an object whose answer is one of {', '.join(ANSWERS)}")
    for name, phase in phases.items():
        if phase["answer"] == WORKS and not backed(tree, phase):
            raise Refused(f"{name} works, but it lacks its proof: either the command that ran with evidence that starts with proven:, or a path and line that exist with evidence")
        if phase["answer"] != WORKS and set(phase) != {"answer"}:
            raise Refused(f"{name} is answered {phase['answer']}: it holds its answer alone, a finding or the closing text says why")
    return phases


def fits(answer: str, found: set[str]) -> bool:
    """Args:
        found: the severities of the findings about the phase.
    """
    return {STOPS: bool(found & BLOCKING), DEGRADED: bool(found), WORKS: not found & BLOCKING, UNCHECKED: not found}[answer]


def agreed(phases: dict[str, dict], findings: list[dict]) -> None:
    """Raises:
        Refused: a phase and the findings about it contradict each other.
    """
    for name, phase in phases.items():
        found = {entry["severity"] for entry in findings if name in entry["phases"]}
        if not fits(phase["answer"], found):
            raise Refused(f"{name} is answered {phase['answer']}, but the severities of the findings about it are {sorted(found)}")


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len(dict(pairs)) != len(pairs):
        raise Refused(f"a key stands twice in one object: {', '.join(name for name, _ in pairs)}")
    return dict(pairs)


def report_of(tree: Tree, text: str) -> tuple[dict[str, dict], list[dict]]:
    """Returns:
        The answer per phase and the findings of a complete report without a
        contradiction; Refused for any other.
    """
    data = json.loads(text, object_pairs_hook=unique)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise Refused("the report must hold phases and findings")
    phases, findings = answers(tree, data.get("phases")), [checked(tree, entry) for entry in data["findings"]]
    agreed(phases, findings)
    return phases, findings


def plain(text: str) -> str:
    return "".join(char if char.isprintable() else " " for char in text)


def cell(text: str) -> str:
    """Returns:
        The text as code, so a quoted line of the repository can bring no
        link, picture or second cell into the table. A pipe turns into a
        broken bar: an escape before it could end the cell.
    """
    shown = plain(text).translate({ord("`"): "'", ord("|"): "\u00a6"})
    return f"`{shown}`"


def place(entry: dict) -> str:
    return f"{entry['path']}:{entry['line']}"


def table(phases: dict[str, dict], findings: list[dict]) -> list[str]:
    """Returns:
        The lines of a Markdown table: each phase with its answer and with
        its evidence or the places of its findings.
    """
    rows = []
    for name, phase in ((name, phases[name]) for name in PHASES):
        proof = [place(phase) if "path" in phase else phase["command"], phase["evidence"]] if phase["answer"] == WORKS else []
        places = [place(entry) for entry in findings if name in entry["phases"]]
        rows.append(f"| {name} | {phase['answer']} | {', '.join(map(cell, [*proof, *places]))} |")
    return [*HEAD, *rows]


def unchecked(phases: dict[str, dict]) -> list[str]:
    return [name for name in PHASES if phases[name]["answer"] == UNCHECKED]


def score(phases: dict[str, dict], findings: list[dict]) -> tuple[int, str]:
    """Returns:
        The exit code and the line to paste.
    """
    counts = Counter(entry["severity"] for entry in findings)
    shown = ", ".join(f"{name} {counts[name]}" for name in WEIGHTS)
    code = CRITICAL if counts["critical"] else OK
    if open_phases := unchecked(phases):
        return code or NO_NUMBER, f"🔌 autonomy – ({shown}; unchecked: {', '.join(open_phases)})"
    value = max(0, FULL - sum(WEIGHTS[name] * number for name, number in counts.items()))
    return code or (OK if value == FULL else BELOW), f"🔌 autonomy {value} % ({shown})"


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
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "score":
            report = report_of(tree_of(args.repo), args.report.read_text(encoding="utf-8"))
            code, line = score(*report)
            print(*table(*report), "", line, sep="\n")
            return code
        tree = tree_of(args.repo)
        found = leads(tree if args.base is None else changed(tree, args.base))
    except (Refused, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"autonomy: {error}; put that right and run autonomy.py again", file=sys.stderr)
        return USAGE
    if args.json:
        print(json.dumps(found, indent=1))
        return OK
    for lead in found:
        print(plain(f"{place(lead)}: {lead['kind']}: {lead['text']}"))
    print(f"{len(found)} leads to read; a lead is no finding")
    return OK


if __name__ == "__main__":
    sys.exit(main())
