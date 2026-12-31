"""What a target of a Makefile does, as far as reading shows it; nothing of it runs."""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from pathlib import Path

NAMES = ("GNUmakefile", "makefile", "Makefile")
CONDITIONS = {"ifeq", "ifneq", "ifdef", "ifndef", "else", "endif"}
WORDS = r"\s*(?:(?:export|override|private)\s+)*"
ASSIGNED = re.compile(WORDS + r"([^\s:=#?+!]+)\s*(?:::?:?|[?+!])?=.*")
RULE = re.compile(r"([^\s:=#][^:=#]*?)\s*::?(?![:=])(.*)")
INCLUDE = re.compile(r"\s*[-s]?include\s+(.+)")
USED = re.compile(r"\$[({]([\w.-]+)[)}]")
AGAIN = re.compile(r"\$[({]MAKE[)}]")


class Makefile:
    """Args:
        repo: the checkout whose Makefile is read, with the files it includes
            from inside the checkout. What make alone can work out is missing.
    """

    def __init__(self, repo: Path) -> None:
        self.repo = repo.resolve()
        self.rules: dict[str, tuple[list[str], list[str]]] = {}
        self.variables: dict[str, list[str]] = {}
        self.open_now: list[str] = []
        self.seen: set[Path] = set()
        first = next((self.repo / name for name in NAMES if (self.repo / name).is_file()), None)
        if first:
            self.read(first)

    def read(self, path: Path) -> None:
        self.seen.add(path)
        for line in path.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ").split("\n"):
            if line.startswith("\t"):
                self.attached(line)
            elif line.strip() and not line.lstrip().startswith("#"):
                self.entered(line)

    def attached(self, line: str) -> None:
        for name in self.open_now:
            self.rules[name][1].append(line)

    def entered(self, line: str) -> None:
        """Args:
            line: one that belongs to no recipe.
        """
        if re.split(r"[\s(]", line.strip(), maxsplit=1)[0] in CONDITIONS:
            self.attached(line)
        elif found := INCLUDE.fullmatch(line):
            self.included(found.group(1).partition("#")[0].split())
        elif found := ASSIGNED.fullmatch(line):
            self.open_now = []
            self.variables.setdefault(found.group(1), []).append(line)
        elif found := RULE.fullmatch(line):
            self.ruled(line, found.group(1), found.group(2))

    def included(self, names: list[str]) -> None:
        paths = {path.resolve() for name in names if not Path(name).is_absolute() for path in self.repo.glob(name) if path.is_file()}
        for path in sorted(paths - self.seen):
            if path.is_relative_to(self.repo):
                self.read(path)

    def ruled(self, line: str, targets: str, rest: str) -> None:
        """Args:
            targets: what stands before the colon of the line.
            rest: what stands behind it.
        """
        before = rest.partition(";")[0].partition("#")[0]
        self.open_now = targets.split()
        for name in self.open_now:
            needs, lines = self.rules.setdefault(name, ([], []))
            lines.append(line)
            if not ASSIGNED.fullmatch(before):
                needs += before.replace("|", " ").split()

    def recipe(self, target: str, seen: set[str]) -> list[str]:
        """Args:
            seen: the targets that were shown already; this one joins them.

        Returns:
            The lines of what the target needs, its own, then those of the
            targets it calls make for.
        """
        if target in seen:
            return []
        seen.add(target)
        needs, lines = self.rules[target]
        called = [word for line in lines if AGAIN.search(line) for word in line.split() if word in self.rules]
        return [line for name in needs for line in self.needed(name, seen)] + lines + [line for name in called for line in self.recipe(name, seen)]

    def needed(self, name: str, seen: set[str]) -> list[str]:
        makers = [name] if name in self.rules else [rule for rule in self.rules if "%" in rule and fnmatch.fnmatch(name, rule.replace("%", "*"))]
        return [line for maker in makers for line in self.recipe(maker, seen)]

    def values(self, lines: Iterable[str]) -> list[str]:
        """Returns:
            The lines that give the variables in lines their value.
        """
        names, found = [name for line in lines for name in USED.findall(line)], {}
        while names:
            name = names.pop()
            if name in self.variables and name not in found:
                found[name] = self.variables[name]
                names += [more for line in found[name] for more in USED.findall(line)]
        return [line for given in found.values() for line in given]
