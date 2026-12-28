from __future__ import annotations

import re
import shlex
import shutil
from pathlib import Path
from posixpath import basename

from quickcheck.staged import MARKDOWN, Finding, Staged, one_path
from quickcheck.tools import (
    PACKAGE_FILE,
    answered,
    failed,
    has_package_settings,
    run,
    there,
    twin,
)

TOOL = "markdownlint-cli2"
NO_GLOBS = "--no-globs"
OPTIONS = frozenset(f".{TOOL}.{suffix}" for suffix in ("jsonc", "yaml", "cjs", "mjs"))
FILES = OPTIONS | {f".markdownlint.{suffix}" for suffix in ("jsonc", "json", "yaml", "yml", "cjs", "mjs")}
FIX = re.compile(rb"(\bfix[\"']?\s*:\s*)true\b", re.IGNORECASE)
ROW = re.compile(r":(?P<line>\d+)(?::\d+)? (?:(?P<severity>error|warning) |(?=\S+/))(?P<message>\S+ .+)")
GLOB_SIGNS = re.compile(r"^-|[^\w./ -]+", re.ASCII)


def settings_of(staged: Staged) -> list[str]:
    """Returns:
        The settings files of the repository. Its package.json is one only
        without options of markdownlint-cli2 beside it, which come first.
    """
    own = there(staged, TOOL, [path for path in staged.tracked if basename(path) in FILES])
    return [*own, PACKAGE_FILE] if OPTIONS.isdisjoint(own) and has_package_settings(staged, TOOL) else own


def unfixed(staged: Staged, settings: list[str]) -> Path:
    """Returns:
        The staged files with `fix: true` turned off in the settings of
        markdownlint-cli2, which has no flag against it: it would repair the
        files the other checks read and name nothing.
    """
    fixing = [path for path in settings if FIX.search(staged.raw(path))]
    if not fixing:
        return staged.tree
    tree = twin(staged, "unfixed", shutil.copy2, "")
    for path in fixing:
        (tree / path).write_bytes(FIX.sub(rb"\1false", staged.raw(path)))
    return tree


def readings(line: str) -> list[tuple[str, re.Match[str]]]:
    """Returns:
        Each way to read a line as a file and the fault the tool names in it,
        the shortest file name first.
    """
    return [(line[:at], row) for at, sign in enumerate(line) if sign == ":" and (row := ROW.match(line, at))]


def named(staged: Staged, paths: list[str], rows: list[tuple[str, re.Match[str]]]) -> tuple[str, re.Match[str]]:
    """Args:
        paths: the files that are linted.
        rows: the readings of one line. A file name in it, and the text of a
            file it quotes, can look like such a line itself.

    Returns:
        The one with the longest name of a linted file, without one that with
        the longest name the repository has.
    """
    known = [pair for pair in rows if pair[0] in staged.tracked]
    if not known:
        raise failed(TOOL, "reports findings that could not be read")
    linted = [pair for pair in known if pair[0] in paths]
    return (linted or known)[-1]


def errors(staged: Staged, paths: list[str], output: str) -> list[tuple[str, re.Match[str]]]:
    found = [named(staged, paths, rows) for rows in map(readings, output.split("\n")) if rows]
    return [(path, row) for path, row in found if row["severity"] != "warning"]


def written(staged: Staged, tree: Path) -> dict[str, int]:
    return {path: (tree / path).stat().st_mtime_ns for path in staged.regular}


def lint_markdown(staged: Staged, settings: list[str], paths: list[str]) -> list[Finding]:
    """Args:
        settings: the settings files of the repository; markdownlint-cli2
            reads a package.json only where it is told to, since 0.22.
        paths: the files to lint. Each goes in as a pattern with `*` for the
            signs a pattern could read otherwise, because markdownlint-cli2
            lints a literal `:path` even where the ignores of the repository
            name it.
    """
    tree = unfixed(staged, settings)
    before = written(staged, tree)
    package = ("--config", PACKAGE_FILE, "--configPointer", f"/{TOOL}") if PACKAGE_FILE in settings else ()
    command = [TOOL, NO_GLOBS, *package, *(GLOB_SIGNS.sub("*", path) for path in paths)]
    _, err, has_findings = run(staged, command, tree, {0: False, 1: True})
    if before != written(staged, tree):
        raise failed(TOOL, "its settings make it rewrite the files it should judge")
    rows = answered(TOOL, errors(staged, paths, err), has_findings)
    return [
        Finding(path, int(row["line"]), "markdownlint", row["message"], f"{shlex.join([TOOL, NO_GLOBS, *package])} --fix -- {one_path(path, ':')}, or by hand")
        for path, row in rows if path in paths
    ]


def check(staged: Staged) -> list[Finding]:
    markdown = staged.suffixed(MARKDOWN)
    settings = settings_of(staged) if markdown else []
    paths = [path for path in markdown if staged.governed(path, settings)]
    return lint_markdown(staged, settings, paths) if paths else []
