#!/usr/bin/env python3
"""
Args:
    --skills DIR: the first-party skills; one joins when its SKILL.md
        frontmatter carries metadata cloud: true.
    --third DIR: the third-party skills skills-lock.json restored; the ones
        cloud.json names join. Without it none does.
    --config FILE: cloud.json, {"third_party": [skill names], "exclude":
        [skill/relative/path, ...], "carry": [files of laptop-only skills a
        cloud skill loads], "allow": {skill/relative/path: [rules that file
        may break]}}.
    --contract FILE: the cloud lane contract, written byte for byte to
        HOME/.claude/CLAUDE.md.
    --home DIR: the home whose .claude/skills receives the set.

Exit codes:
    1 refused: one line per finding names the skill, the rule and the file;
        nothing is installed.
    2 a skill or file cloud.json names is missing, an exclusion matches no
        file of the set, or an allowance names a rule its file does not
        break.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
TOP_KEY = re.compile(r"([A-Za-z][\w-]*):")
CLOUD_BLOCK = re.compile(r"\s+cloud:\s*(?i:true)\s*")
CLOUD_FLOW = re.compile(r"\{(?:.*,)?\s*cloud:\s*(?i:true)\s*(?:,.*)?\}")
SCRIPTS = {".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts"}
EVERY_FILE = {
    "queue.py": re.compile(r"\bqueue\.py\b"),
    "radio.py": re.compile(r"\bradio\.py\b"),
    "operator.py": re.compile(r"\boperator\.py\b"),
    "approval.py": re.compile(r"\bapproval\.py\b"),
    "hub MCP server": re.compile(r"kvb-orchestrator"),
    "MCP server": re.compile(r"mcpServers"),
    "host path": re.compile(r"/home/|\.local/state|agents-shared"),
}
MARKDOWN = {"! line": re.compile(r"!`[^`\n]+`")}
SCRIPT = {"network": re.compile(r"\b(?:curl|wget|httpx|aiohttp)\b|urllib\.request|http\.client|\brequests\.|\bsocket\.|\bfetch\(")}
NAMED = {"hooks.json": "hook", "settings.json": "hook", "settings.local.json": "hook", ".mcp.json": "MCP server"}


def frontmatter(text: str) -> list[str]:
    """Returns:
        The lines between a SKILL.md's opening and closing `---`, [] without
        a frontmatter.
    """
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return []
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return lines[1:index]
    return []


def tagged(lines: list[str]) -> bool:
    """Returns:
        Whether the frontmatter's metadata carries cloud: true, in block or
        flow form.
    """
    inside = False
    for line in lines:
        key = TOP_KEY.match(line)
        if key:
            inside = key.group(1) == "metadata"
            rest = line[key.end():].strip()
            if inside and rest:
                return bool(CLOUD_FLOW.fullmatch(rest))
        elif inside and CLOUD_BLOCK.fullmatch(line):
            return True
    return False


def files(skill: Path) -> list[Path]:
    """Returns:
        Every file of the skill relative to it, bytecode left out.
    """
    return sorted(path.relative_to(skill) for path in skill.rglob("*")
                  if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"})


def findings(skill: Path, relative: Path, ours: bool) -> list[str]:
    """Args:
        skill: the skill folder.
        relative: one of its files.
        ours: a first-party skill, whose SKILL.md keys must stay inside the
            upload-safe set; a third-party one enters by cloud.json instead.

    Returns:
        The refusal rules the file breaks.
    """
    text = (skill / relative).read_text(encoding="utf-8", errors="replace")
    rules = named_rules(relative) + [rule for rule, pattern in checks_of(relative).items() if pattern.search(text)]
    if ours and relative == Path("SKILL.md"):
        rules += [f"frontmatter key {key.group(1)}" for line in frontmatter(text) if (key := TOP_KEY.match(line)) and key.group(1) not in KEYS]
    return rules


def named_rules(relative: Path) -> list[str]:
    """Returns:
        The rules the file's name or folder breaks: a hook or MCP file.
    """
    rules = [NAMED[relative.name]] if relative.name in NAMED else []
    return rules + (["hook"] if "hooks" in relative.parts[:-1] else [])


def checks_of(relative: Path) -> dict[str, re.Pattern[str]]:
    """Returns:
        The content patterns that apply to the file's kind.
    """
    checks = dict(EVERY_FILE)
    checks.update(MARKDOWN if relative.suffix == ".md" else {})
    checks.update(SCRIPT if relative.suffix in SCRIPTS else {})
    return checks


def chosen(skills: Path, third: Path, names: list[str]) -> list[Path]:
    """Returns:
        The tagged first-party skills, then the named third-party ones.

    Raises:
        LookupError: a named third-party skill has no SKILL.md.
    """
    first = [path.parent for path in sorted(skills.glob("*/SKILL.md")) if tagged(frontmatter(path.read_text(encoding="utf-8")))]
    missing = [name for name in names if not (third / name / "SKILL.md").is_file()]
    if missing:
        raise LookupError(f"cloud.json names {', '.join(missing)}, missing in {third}")
    return first + [third / name for name in names]


def planned(skills: list[Path], exclude: list[str]) -> dict[Path, list[Path]]:
    """Returns:
        Each skill with the files it installs.

    Raises:
        LookupError: an exclusion matches no file of the set.
    """
    plan = {skill: [path for path in files(skill) if f"{skill.name}/{path.as_posix()}" not in exclude] for skill in skills}
    held = {f"{skill.name}/{path.as_posix()}" for skill in skills for path in files(skill)}
    stale = sorted(set(exclude) - held)
    if stale:
        raise LookupError(f"cloud.json excludes {', '.join(stale)}, which no cloud skill holds")
    return plan


def carried(skills: Path, names: list[str], plan: dict[Path, list[Path]]) -> dict[Path, list[Path]]:
    """Returns:
        Per laptop-only skill the files of it that come along. It stays no
        skill in the cloud, for its SKILL.md is not among them.

    Raises:
        LookupError: a file is missing or comes with its skill already.
    """
    paths = [Path(name) for name in names]
    wrong = [path.as_posix() for path in paths if not (skills / path).is_file() or skills / path.parts[0] in plan or path.name == "SKILL.md"]
    if wrong:
        raise LookupError(f"cloud.json carries {', '.join(wrong)}: missing, a SKILL.md or part of a cloud skill")
    found = defaultdict(list)
    for path in paths:
        found[skills / path.parts[0]].append(path.relative_to(path.parts[0]))
    return dict(found)


def refusals(plan: dict[Path, list[Path]], ours: Path, allow: dict[str, list[str]]) -> list[str]:
    """Args:
        plan: each skill with the files it installs.
        ours: the folder of the first-party skills.
        allow: per skill/relative/path the rules cloud.json lets it break.

    Returns:
        One line per rule a file breaks without an allowance.

    Raises:
        LookupError: an allowance names a rule its file does not break.
    """
    broken = [(skill.name, relative.as_posix(), rule) for skill, paths in plan.items() for relative in paths for rule in findings(skill, relative, skill.parent == ours)]
    allowed = {(*name.split("/", 1), rule) for name, rules in allow.items() for rule in rules}
    stale = sorted(allowed - set(broken))
    if stale:
        raise LookupError("cloud.json allows " + ", ".join(f"{rule} in {name}/{relative}" for name, relative, rule in stale) + ", which that file does not break")
    return [f"cloud: refused {name}: {rule} in {relative}" for name, relative, rule in broken if (name, relative, rule) not in allowed]


def installed(plan: dict[Path, list[Path]], target: Path) -> None:
    for skill, paths in plan.items():
        destination = target / skill.name
        if destination.is_symlink() or destination.is_file():
            destination.unlink()
        elif destination.exists():
            shutil.rmtree(destination)
        for relative in paths:
            (destination / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(skill / relative, destination / relative)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Install the cloud skill set and the cloud lane contract.")
    for flag in ("--skills", "--config", "--contract", "--home"):
        parser.add_argument(flag, required=True, type=Path)
    parser.add_argument("--third", type=Path)
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    try:
        plan = planned(chosen(args.skills, args.third, config["third_party"] if args.third else []), config["exclude"])
        extra = carried(args.skills, config["carry"], plan)
        refused = refusals({**plan, **extra}, args.skills, config["allow"])
    except LookupError as error:
        print(f"cloud: {error}", file=sys.stderr)
        return 2
    if refused:
        print("\n".join(refused), file=sys.stderr)
        return 1
    claude = args.home / ".claude"
    installed({**plan, **extra}, claude / "skills")
    contract = claude / "CLAUDE.md"
    contract.unlink(missing_ok=True)
    shutil.copyfile(args.contract, contract)
    print(f"cloud: installed {len(plan)} skills into {claude / 'skills'}: {', '.join(skill.name for skill in plan)}")
    print(f"cloud: wrote the contract to {contract}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
