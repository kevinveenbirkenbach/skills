#!/usr/bin/env python3
"""Args:
    --root DIR: the repository; it stands before the command.
    write --tag vX.Y.Z: write .claude-plugin/plugin.json and
        .claude-plugin/marketplace.json.
    check: compare both with the portable set.
    install --third DIR --target DIR: copy the set and the third-party
        skills of portable.json into TARGET/.agents/skills.
    Every command first runs the gates over each file of the set: the
        refusal rules of cloud/install.py, the shapes of kvb-check-leaks and
        the names of people portable.json lists.

Returns:
    Exit 1 when refused: one line per finding, or a manifest that differs
    from the set; nothing is written. Exit 2 when portable.json names a skill
    that is missing or an allowance no file needs, or the tag is no release
    tag.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path("cloud/plugin/portable.json")
RULES = ROOT / "cloud" / "install.py"
LEAKS = ROOT / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"
FOLDER = ".claude-plugin"
RELEASE = re.compile(r"v(\d+\.\d+\.\d+)")


def loaded(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_plugin_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def portable(skills: Path, patterns: list[str]) -> list[Path]:
    """Args:
        skills: the folder of the first-party skills.
        patterns: the skills portable.json names, each a name or a glob.

    Returns:
        Every skill a pattern matches, in the order of their names.

    Raises:
        LookupError: a pattern matches no skill.
    """
    held = {path.parent.name: path.parent for path in skills.glob("*/SKILL.md")}
    missing = [pattern for pattern in patterns if not fnmatch.filter(held, pattern)]
    if missing:
        raise LookupError(f"portable.json names {', '.join(missing)}, missing in {skills}")
    return [held[name] for name in sorted(held) if any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)]


def private(path: Path, people: re.Pattern[str] | None) -> list[str]:
    """Args:
        path: a file of a portable skill.
        people: the names of portable.json as one pattern, None without one.

    Returns:
        What a public text may not hold: each place kvb-check-leaks names
        and each line with the name of a person.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    named = [f"line {number}: the name of a person" for number, line in enumerate(text.split("\n"), 1) if people and people.search(line)]
    return loaded(LEAKS).leaks(text) + named


def named_people(people: list[str]) -> re.Pattern | None:
    return re.compile(r"\b(?:" + "|".join(map(re.escape, people)) + r")\b") if people else None


def exposed(skills: list[Path], plan: dict[Path, list[Path]], people: re.Pattern | None) -> list[str]:
    """Returns:
        One line per finding of private() in a file of the first-party skills.
    """
    return [f"plugin: refused {skill.name}: {finding} in {path}" for skill in skills for path in plan[skill] for finding in private(skill / path, people)]


def gated(root: Path, config: dict, third: Path | None) -> dict[Path, list[Path]]:
    """Args:
        root: the repository.
        config: portable.json.
        third: the folder of the restored third-party skills, None to leave
            them out.

    Returns:
        Each skill of the set with its files.

    Raises:
        LookupError: portable.json names a skill or an allowance that is not
            there.
        PermissionError: a file breaks a gate; one line per finding.
    """
    rules, skills = loaded(RULES), root / "skills"
    others = [third / name for name in config["third_party"]] if third else []
    if missing := [skill.name for skill in others if not (skill / "SKILL.md").is_file()]:
        raise LookupError(f"portable.json names {', '.join(missing)}, missing in {third}")
    own = portable(skills, config["skills"])
    plan = rules.planned([*own, *others], [])
    refused = [line.replace("cloud:", "plugin:", 1) for line in rules.refusals(plan, skills, config["allow"])]
    refused += exposed(own, plan, named_people(config["people"]))
    if refused:
        raise PermissionError("\n".join(refused))
    return plan


def manifests(config: dict, tag: str, names: list[str]) -> dict[str, dict]:
    """Args:
        config: portable.json.
        tag: the release the plugin is.
        names: the first-party skills of the set.

    Returns:
        Per file of FOLDER its content.

    Raises:
        LookupError: tag is no release tag vX.Y.Z, a branch for one.
    """
    release = RELEASE.fullmatch(tag)
    if release is None:
        raise LookupError(f"{tag} is no release tag vX.Y.Z; a branch can move")
    skills = [f"./skills/{name}" for name in names]
    plugin = {
        "name": config["plugin"], "description": config["description"], "version": release[1], "author": {"name": config["owner"]},
        "homepage": f"{config['repository']}/tree/{tag}", "repository": config["repository"], "license": config["license"], "skills": skills,
    }
    entry = {"name": config["plugin"], "source": "./", "description": config["description"], "version": release[1], "homepage": plugin["homepage"], "skills": skills}
    market = {"name": config["marketplace"], "owner": {"name": config["owner"]}, "metadata": {"description": config["description"], "version": release[1]}, "plugins": [entry]}
    return {"plugin.json": plugin, "marketplace.json": market}


def stale(root: Path, config: dict, names: list[str]) -> list[str]:
    """Returns:
        The manifests that differ from what write renders for the tag the
        marketplace names.

    Raises:
        LookupError: a manifest is missing or names no release tag.
    """
    try:
        held = {name: json.loads((root / FOLDER / name).read_text(encoding="utf-8")) for name in ("plugin.json", "marketplace.json")}
        tag = held["marketplace.json"]["plugins"][0]["homepage"].rsplit("/tree/", 1)[1]
    except (OSError, ValueError, LookupError, TypeError) as error:
        raise LookupError(f"{root / FOLDER}: no manifest that names its release ({error})") from error
    return [name for name, content in manifests(config, tag, names).items() if held[name] != content]


def installed(plan: dict[Path, list[Path]], sources: tuple[Path, ...], target: Path) -> None:
    """Args:
        plan: gated() with the third-party skills.
        sources: the folders the skills come from.
        target: the repository or home the set goes into.

    Raises:
        LookupError: the target holds the skills that would be installed.
    """
    place = target / ".agents" / "skills"
    if place.exists() and any(place.samefile(source) for source in sources):
        raise LookupError(f"{place} holds the skills that would be installed; name another target")
    loaded(RULES).installed(plan, place)


def served(args: argparse.Namespace) -> list[str]:
    """Returns:
        The names of the skills the command took.

    Raises:
        LookupError: portable.json, the tag or the target is wrong.
        PermissionError: a gate refuses a file, or a manifest differs.
    """
    config = json.loads((args.root / CONFIG).read_text(encoding="utf-8"))
    plan = gated(args.root, config, args.third if args.command == "install" else None)
    names = [skill.name for skill in plan]
    if args.command == "install":
        installed(plan, (args.third, args.root / "skills"), args.target)
    elif args.command == "write":
        written = manifests(config, args.tag, names)
        (args.root / FOLDER).mkdir(exist_ok=True)
        for name, content in written.items():
            (args.root / FOLDER / name).write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    elif wrong := stale(args.root, config, names):
        raise PermissionError(f"plugin: {', '.join(wrong)} differ from the portable set; run make plugin TAG=vX.Y.Z")
    return names


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Build the portable skills.")
    parser.add_argument("--root", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("write").add_argument("--tag", required=True)
    commands.add_parser("check")
    install = commands.add_parser("install")
    for flag in ("--third", "--target"):
        install.add_argument(flag, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        names = served(args)
    except PermissionError as error:
        print(error, file=sys.stderr)
        return 1
    except LookupError as error:
        print(f"plugin: {error}; correct that and run the command again", file=sys.stderr)
        return 2
    print(f"plugin: {args.command} {len(names)} skills: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
