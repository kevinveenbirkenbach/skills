#!/usr/bin/env python3
"""Args:
    the words of nix, of which it knows build, profile add and profile
    remove. It asks the hosts nix asks under the settings it finds, once for
    each package, and stores the programs they hand out.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PROFILE = Path.home() / ".nix-profile" / "bin"
RELEASE = re.compile(r"git\+(https://github\.com/[\w/-]+)\?ref=refs/tags/v[\d.]+&rev=([0-9a-f]{40})&shallow=1(?:#(\w+))?")
UNSET = {"experimental-features": "", "flake-registry": "https://channels.nixos.org/flake-registry.json", "substituters": "https://cache.nixos.org/", "builders": "", "store": "auto"}


def settings() -> dict[str, str]:
    """Returns:
        What the files of the machine and of its user say and, over them,
        the variable.
    """
    found = {**UNSET, **({"store": os.environ["NIX_REMOTE"]} if "NIX_REMOTE" in os.environ else {})}
    system = [Path(os.environ["NIX_CONF_DIR"], "nix.conf")] if "NIX_CONF_DIR" in os.environ else []
    files = [path.read_text(encoding="utf-8") for path in (*system, Path.home() / ".config" / "nix" / "nix.conf") if path.is_file()]
    for line in "\n".join([*files, os.environ["NIX_CONFIG"]]).splitlines():
        name, _, value = (part.strip() for part in line.partition("="))
        plain = name.removeprefix("extra-")
        found[plain] = value if plain == name else f"{found[plain]} {value}"
    return found


def loaded(address: str) -> bytes:
    kept = Path.home() / ".cache" / "nix" / address.replace("/", "_")
    if not kept.is_file():
        content = subprocess.run(["curl", "-fsS", address], capture_output=True, check=True).stdout
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(content)
    return kept.read_bytes()


def package(wanted: str, sources: str) -> bytes:
    """Args:
        sources: the caches, each of which is asked for a package of nixpkgs.
    """
    release = RELEASE.fullmatch(wanted)
    if release is None:
        answers = [loaded(source + wanted.removeprefix("nixpkgs#")) for source in sources.split()]
        return answers[0]
    repository = subprocess.run(["git", "ls-remote", "--get-url", release.group(1)], capture_output=True, text=True, check=True).stdout.strip()
    return loaded("/".join(filter(None, (repository, *release.groups()[1:]))))


def stored(wanted: str, sources: str) -> Path:
    found = json.loads(package(wanted, sources))
    folder = Path.home() / "store" / found["name"]
    for name, text in found["programs"].items():
        program = folder / "bin" / name
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text(text, encoding="utf-8")
        program.chmod(0o755)
    return folder


def removed(name: str) -> None:
    for link in PROFILE.glob("*"):
        if link.resolve().parents[1].name.split("-")[1] == name:
            link.unlink()


def added(folder: Path) -> None:
    PROFILE.mkdir(parents=True, exist_ok=True)
    for program in (folder / "bin").iterdir():
        if (PROFILE / program.name).is_symlink():
            sys.exit(f"error: An existing package already provides the following file: {PROFILE / program.name}; to remove it: nix profile remove")
        (PROFILE / program.name).symlink_to(program)


def built(words: list[str], sources: str) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("packages", nargs="+")
    parser.add_argument("--inputs-from")
    parser.add_argument("--out-link", type=Path)
    parser.add_argument("--no-link", action="store_true")
    asked = parser.parse_args(words)
    if asked.inputs_from is None and any(name.startswith("nixpkgs#") for name in asked.packages):
        sys.exit("error: cannot find flake 'flake:nixpkgs' in the flake registries; pass --inputs-from")
    folders = [stored(wanted, sources) for wanted in asked.packages]
    for number, folder in enumerate([] if asked.no_link else folders):
        link = asked.out_link.with_name(f"{asked.out_link.name}-{number}") if number else asked.out_link
        link.unlink(missing_ok=True)
        link.symlink_to(folder)


def main(words: list[str]) -> None:
    found = settings()
    if not {"nix-command", "flakes"} <= set(found["experimental-features"].split()):
        sys.exit("error: experimental Nix feature 'nix-command' is disabled; add '--extra-experimental-features nix-command' to enable it")
    for address in re.findall(r"\w+://([\w./-]+)", f"{found['flake-registry']} {found['builders']} {found['store']}"):
        loaded(f"https://{address}")
    if words[:2] == ["profile", "remove"]:
        removed(words[2])
    elif words[:2] == ["profile", "add"]:
        added(stored(words[2], found["substituters"]))
    else:
        built(words[1:], found["substituters"])


if __name__ == "__main__":
    main(sys.argv[1:])
