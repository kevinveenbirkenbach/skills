#!/usr/bin/env python3
"""
Args:
    release --list: names the repository when configured.txt beside this file holds a folder around it.
    release KIND ... MESSAGE: commits each file commits.txt names, tags the last commit and pushes branch and tag.
    release KIND --prepare --message=TEXT: writes the version of KIND with TEXT on top of CHANGELOG.md and stages it.
    release --finish --no-publish --expect-tree TREE: tags HEAD, once it has TREE, with the newest entry of
        CHANGELOG.md and pushes that tag alone.
    anything else: prints the version version.txt holds.

Exit codes:
    of git, or 1 for a folder nobody configured and for another tree.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__)
VERSIONS = {"major": "2.0.0", "minor": "1.1.0", "patch": "1.0.1"}
ENTRY = re.compile(r"^## \[([0-9.]+)\][^\n]*\n(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def listed() -> int:
    cwd = Path.cwd()
    roots = [Path(line) for line in HERE.with_name("configured.txt").read_text(encoding="utf-8").splitlines()]
    if any(cwd == root or root in cwd.parents for root in roots):
        print("  - repo")
        return 0
    words_of_pkgmgr = f"[pkgmgr] release: the current directory {cwd} matches no configured repository; nothing was released."
    print(words_of_pkgmgr, file=sys.stderr)
    return 1


def prepared(kind: str, message: str) -> int:
    changelog = Path("CHANGELOG.md")
    older = changelog.read_text(encoding="utf-8").removeprefix("# Changelog\n\n") if changelog.exists() else ""
    changelog.write_text(f"# Changelog\n\n## [{VERSIONS[kind]}] - 2026-12-27\n\n{message}\n\n{older}", encoding="utf-8")
    git("add", str(changelog))
    return 0


def finished(tree: str) -> int:
    if git("rev-parse", "HEAD^{tree}") != tree:
        words_of_pkgmgr = "refusing to release an unaudited tree"
        print(words_of_pkgmgr, file=sys.stderr)
        return 1
    version, text = ENTRY.search(Path("CHANGELOG.md").read_text(encoding="utf-8")).groups()
    git("tag", "-a", f"v{version}", "-m", text.strip())
    return subprocess.run(["git", "push", "-q", "origin", f"v{version}"], check=False).returncode


def released(kind: str, message: str) -> int:
    if sys.stdin.isatty() and input("Proceed with the actual release? [y/N]: ").strip().lower() != "y":
        return 0
    for name in HERE.with_name("commits.txt").read_text(encoding="utf-8").splitlines():
        Path(name).write_text(name, encoding="utf-8")
        git("add", name)
        git("commit", "-q", "-m", name)
    tag = f"v{VERSIONS[kind]}"
    git("tag", "-a", tag, "-m", message.replace("`", "*"))
    return subprocess.run(["git", "push", "-q", "origin", "HEAD:main", tag], check=False).returncode


def main(argv: list[str]) -> int:
    if argv == ["release", "--list"]:
        return listed()
    if argv[:1] != ["release"]:
        print("pkgmgr version info")
        print(f"Installed (Python env):  {HERE.with_name('version.txt').read_text(encoding='utf-8').strip()} (dist: kpmx)")
        print("Installed (Nix profile): <not installed>")
        return 0
    with HERE.with_name("releases.jsonl").open("a", encoding="utf-8") as releases:
        releases.write(json.dumps(argv[1:]) + "\n")
    if "--prepare" in argv:
        return prepared(argv[1], argv[-1].removeprefix("--message="))
    return finished(argv[-1]) if "--finish" in argv else released(argv[1], argv[-1])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
