#!/usr/bin/env python3
"""Classify installed skills and delete confirmed old ones.

Args:
    --skills-repo: checkout of the skills repository, read with its git history;
        a SKILL.md that keeps SIMILARITY of its text across a move counts as
        renamed, since a renamed skill rewrites its own name throughout.
    --root: a skills directory to classify, repeatable.
    --json: print the rows as JSON instead of tab-separated lines.
    --delete: a path the scan listed as legacy or removed, repeatable; it is
        deleted when skills-repo once held each of its files under that name,
        a link without its target. Every other path is kept with the
        reason on stderr, so a skill somebody else installed under a name
        this repository gave up stays.

Output:
    one row per installed skill; with --delete, `deleted <path>` per path
    that is gone instead.

Exit codes:
    0 done, 1 a path of --delete was kept, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SIMILARITY = "40%"
OLD = ("legacy", "removed")
GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false")


def fail(message: str) -> None:
    print(f"legacy: {message}", file=sys.stderr)
    sys.exit(2)


def git(cwd: Path, *args: str) -> str | None:
    """Returns:
        The stdout of a reading git command that starts no program the
        repository names and fetches nothing; None when git fails.
    """
    try:
        result = subprocess.run(
            [*GIT, *args], cwd=cwd, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def is_skills_repo(path: Path) -> bool:
    return (path / "skills").is_dir() and (path / "skills-lock.json").is_file()


def current_names(skills_repo: Path) -> set[str]:
    names = {p.name for p in (skills_repo / "skills").iterdir() if (p / "SKILL.md").is_file()}
    lock = json.loads((skills_repo / "skills-lock.json").read_text(encoding="utf-8"))
    return names | set(lock.get("skills", {}))


def moves(skills_repo: Path) -> dict[str, str | None] | None:
    """Returns:
        Each skill name the history renamed or deleted, mapped to its newest
        name or None for a deletion; None when skills_repo has no readable
        git history.
    """
    out = git(
        skills_repo,
        "log", f"-M{SIMILARITY}", "--diff-filter=RD", "--name-status", "--no-ext-diff", "--no-textconv", "--format=", "--", "skills/*/SKILL.md",
    )
    if out is None:
        return None
    found: dict[str, str | None] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if parts[0].startswith("R") and len(parts) == 3:
            found.setdefault(Path(parts[1]).parent.name, Path(parts[2]).parent.name)
        elif parts[0] == "D" and len(parts) == 2:
            found.setdefault(Path(parts[1]).parent.name, None)
    return found


def successor(name: str, history: dict[str, str | None], current: set[str]) -> str | None:
    seen = set()
    while name not in current:
        if name in seen or history.get(name) is None:
            return None
        seen.add(name)
        name = history[name]
    return name


def project_names(root: Path) -> set[str]:
    top = git(root, "rev-parse", "--show-toplevel")
    if top is None:
        return set()
    tracked = git(Path(top.strip()), "ls-files", "*SKILL.md") or ""
    return {Path(line).parent.name for line in tracked.splitlines()}


def classify(root: Path, current: set[str], history: dict[str, str | None]) -> list[dict]:
    project = project_names(root)
    rows = []
    for entry in sorted(p for p in root.iterdir() if (p / "SKILL.md").is_file()):
        name, succ = entry.name, None
        if name in current:
            verdict = "current"
        elif name in project:
            verdict = "project"
        elif name in history:
            succ = successor(name, history, current)
            verdict = "legacy" if succ else "removed"
        else:
            verdict = "unknown"
        rows.append({"verdict": verdict, "successor": succ, "path": str(entry)})
    return rows


def held(skills_repo: Path, name: str) -> set[str]:
    """Returns:
        The blob of every file skills_repo ever held in the skill name.
    """
    out = git(skills_repo, "log", "--no-renames", "--raw", "--no-abbrev", "--format=", "--", f":(literal)skills/{name}") or ""
    return {blob for line in out.splitlines() for blob in line.split()[2:4]}


def files_of(skill: Path) -> list[Path]:
    """Returns:
        The files that go with skill, without Python's cache; of a link only
        SKILL.md, as its target stays.
    """
    if skill.is_symlink():
        return [skill / "SKILL.md"]
    return sorted(path for path in skill.rglob("*") if path.is_file() and "__pycache__" not in path.parts)


def strangers(skills_repo: Path, skill: Path) -> list[str]:
    """Returns:
        The files of skill that skills_repo never held, byte for byte, under
        the skill's name.
    """
    files = files_of(skill)
    names = [path.relative_to(skill).as_posix() for path in files]
    known = held(skills_repo, skill.name)
    mine = git(skills_repo, "hash-object", "--no-filters", "--", *(str(path.resolve()) for path in files))
    return names if mine is None else [name for name, blob in zip(names, mine.split(), strict=True) if blob not in known]


def refusal(skills_repo: Path, path: str, verdicts: dict[str, str]) -> str | None:
    """Args:
        path: one confirmed path, as the scan printed it.
        verdicts: the verdict of each path the scan found.

    Returns:
        Why path has to stay, None when it may go.
    """
    verdict = verdicts.get(path)
    if verdict not in OLD:
        return f"the scan lists it as {verdict}" if verdict else "the scan of these roots does not list it"
    strange = strangers(skills_repo, Path(path))
    if "SKILL.md" in strange:
        return f"its SKILL.md is none that {skills_repo} ever held under this name"
    return f"it holds files that {skills_repo} never held under this name: {', '.join(strange)}" if strange else None


def deleted(skill: Path) -> str | None:
    """Returns:
        None once skill is gone, else why it was kept.
    """
    try:
        if skill.is_symlink():
            skill.unlink()
        else:
            shutil.rmtree(skill)
    except OSError as error:
        return str(error)
    return None


def cleared(skills_repo: Path, paths: list[str], rows: list[dict]) -> int:
    """Args:
        paths: the confirmed paths.
        rows: classify() of every root.

    Returns:
        The exit code, each path deleted or named with why it was kept; all
        are judged first, as a link holds nothing once its target is gone.
    """
    verdicts = {row["path"]: row["verdict"] for row in rows}
    judged = {path: refusal(skills_repo, path, verdicts) for path in paths}
    reasons = {path: why or deleted(Path(path)) for path, why in judged.items()}
    for path, why in reasons.items():
        if why:
            print(f"legacy: kept {path}: {why}; check it, then run this again", file=sys.stderr)
        else:
            print(f"deleted {path}")
    return 1 if any(reasons.values()) else 0


def listed(rows: list[dict], as_json: bool) -> None:
    if as_json:
        print(json.dumps(rows, indent=1))
        return
    for row in rows:
        print(f"{row['verdict']}\t{row['successor'] or '-'}\t{row['path']}")


def successors(skills_repo: Path, names: set[str]) -> dict[str, str]:
    """Args:
        skills_repo: checkout of the skills repository.
        names: installed skill names, of one root outside any project.

    Returns:
        Each legacy name of names mapped to the current skill that renamed
        it; the git history is read only when a name is not current.

    Raises:
        OSError, ValueError: skills_repo's skills or lock file is unreadable.
    """
    current = current_names(skills_repo)
    if names <= current:
        return {}
    history = moves(skills_repo) or {}
    return {name: found for name in sorted(names - current) if (found := successor(name, history, current))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skills-repo", required=True)
    parser.add_argument("--root", action="append", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--delete", action="append", default=[])
    args = parser.parse_args()

    repo = Path(args.skills_repo)
    if not is_skills_repo(repo):
        fail(f"{repo} is not a skills repository")
    roots = [Path(r) for r in args.root]
    for root in roots:
        if not root.is_dir():
            fail(f"{root} is not a directory")
    current, history = current_names(repo), moves(repo)
    if history is None:
        fail(f"{repo} is not a git repository")
    rows = [row for root in roots for row in classify(root, current, history)]
    if args.delete:
        return cleared(repo, args.delete, rows)
    listed(rows, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
