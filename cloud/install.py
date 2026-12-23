#!/usr/bin/env python3
"""
Args:
    --skills DIR: the first-party skills; one joins when its SKILL.md
        frontmatter carries metadata cloud: true.
    --third DIR: the third-party skills skills-lock.json restored; the ones
        cloud.json names join.
    --config FILE: cloud.json, {"third_party": [skill names], "exclude":
        [skill/relative/path, ...], "network": [skill/relative/path, ...]}.
        Only the files of first-party skills that network names may use it.
    --contract FILE: the cloud lane contract, written byte for byte to
        HOME/.claude/CLAUDE.md.
    --home DIR: the home whose .claude/skills receives the set.

Exit codes:
    1 refused: one line per finding names the skill, the rule and the file;
        nothing is installed.
    2 a skill cloud.json names is missing, an exclusion matches no file of
        the set, or network names no file a first-party skill installs.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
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


def online(plan: dict[Path, list[Path]], skills: Path, names: object) -> set[Path]:
    """Args:
        names: network of cloud.json, None without the key.

    Returns:
        The files that may use the network.

    Raises:
        LookupError: names is no list of names, or one is no file a
            first-party skill holds itself; behind a link lies other code.
    """
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise LookupError("cloud.json needs network, a list of skill/relative/path names")
    ours = {f"{skill.name}/{path.as_posix()}": skill / path for skill, paths in plan.items() if skill.parent == skills for path in paths
            if (skill / path).resolve() == skills.resolve() / skill.name / path}
    strange = sorted(set(names) - ours.keys())
    if strange:
        raise LookupError(f"cloud.json lets {', '.join(strange)} use the network, which no first-party cloud skill installs")
    return {ours[name] for name in names}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Install the cloud skill set and the cloud lane contract.")
    for flag in ("--skills", "--third", "--config", "--contract", "--home"):
        parser.add_argument(flag, required=True, type=Path)
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    try:
        plan = planned(chosen(args.skills, args.third, config["third_party"]), config["exclude"])
        allowed = online(plan, args.skills, config.get("network"))
    except LookupError as error:
        print(f"cloud: {error}", file=sys.stderr)
        return 2
    refused = [f"cloud: refused {skill.name}: {rule} in {relative}" for skill, paths in plan.items() for relative in paths
               for rule in findings(skill, relative, skill.parent == args.skills) if rule != "network" or skill / relative not in allowed]
    if refused:
        print("\n".join(refused), file=sys.stderr)
        return 1
    claude = args.home / ".claude"
    installed(plan, claude / "skills")
    contract = claude / "CLAUDE.md"
    contract.unlink(missing_ok=True)
    shutil.copyfile(args.contract, contract)
    print(f"cloud: installed {len(plan)} skills into {claude / 'skills'}: {', '.join(skill.name for skill in plan)}")
    print(f"cloud: wrote the contract to {contract}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
