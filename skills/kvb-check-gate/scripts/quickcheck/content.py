from __future__ import annotations

import importlib.util
import json
import re
import shlex
import sys
import tomllib
from collections.abc import Callable
from pathlib import PurePosixPath
from posixpath import basename, dirname
from types import ModuleType

from quickcheck.staged import (
    IGNORE_FILE,
    MARKDOWN,
    NOCHECK_FILE,
    Finding,
    NotChecked,
    Staged,
    changed_lines,
    names,
    one_path,
)

MARKER = re.compile(r"(?:(?:<{7}|\|{7}|>{7})(?: .*)?|={7})\r?$")
SHORT_TITLE = re.compile(r"[A-Z][\w -]{0,6}|v?\d+(?:\.\d+)+")
PLAIN_TEXT = frozenset({".rst", ".txt"})
TITLED = MARKDOWN | PLAIN_TEXT | {"", ".adoc", ".py"}
RST = ".rst"
RULE = "=" * 7
STRING = r'"(?:\\.|[^"\\\n])*"'
JSON_COMMENT = re.compile(rf"({STRING})|//[^\n]*|/\*.*?\*/", re.DOTALL)
JSON_COMMA = re.compile(rf"({STRING})|,(?=\s*[}}\]])")
COMMENTED_JSON = re.compile(r"(?:^|/)(?:[^/]+\.jsonc|\.markdownlint[^/]*\.json|[jt]sconfig[^/]*\.json|\.?devcontainer\.json|\.eslintrc\.json|\.vscode/[^/]+\.json)$")
TEMPLATED = re.compile(r"\{\{|\{%")
TOML_LINE = re.compile(r"\(at line (\d+), column \d+\)")
SCRIPT = re.compile(rb"\A#!|^# /// script\s*$", re.MULTILINE)
PACKAGE_RULE = "coding.implicit-namespace"
PACKAGE_NAMES = frozenset({PACKAGE_RULE, "coding"})
FOLDER_WAIVER = re.compile(r"^\s*#\s*nocheck:\s*coding(?:\.implicit-namespace)?\s+--\s+\S", re.MULTILINE)
YAML_INSTALL = f"{sys.executable} -m venv ~/.venvs/quickcheck && ~/.venvs/quickcheck/bin/pip install PyYAML, then run quickcheck.py with ~/.venvs/quickcheck/bin/python"


class Unreadable(Exception):
    def __init__(self, line: int, reason: str) -> None:
        super().__init__(line, reason)
        self.line, self.reason = line, reason


def yaml_reader(reason: str) -> ModuleType:
    if importlib.util.find_spec("yaml") is None:
        raise NotChecked("PyYAML", reason, YAML_INSTALL)
    return importlib.import_module("yaml")


def is_template(path: str, text: str) -> bool:
    return ("templates" in PurePosixPath(path).parts or "{{" in path) and bool(TEMPLATED.search(text))


def is_title(text: str, suffix: str) -> bool:
    return 0 < len(text) <= len(RULE) if suffix == RST else SHORT_TITLE.fullmatch(text.strip("\"'")) is not None


def is_underline(lines: list[str], line: int, suffix: str) -> bool:
    """Args:
        lines: the lines of the file, the first one at 1.
        line: the number of one that holds seven equal signs.
        suffix: the suffix of the file. In .rst a heading is no longer than
            its line and stands alone; there and in .txt it may have a line
            above it as well. Outside of TITLED nothing is a heading.
    """
    if suffix not in TITLED:
        return False
    before, title, _, below, after = (lines[number].strip() if 0 <= number < len(lines) else "" for number in range(line - 2, line + 3))
    if suffix in MARKDOWN:
        return bool(title)
    if suffix in PLAIN_TEXT and is_title(below, suffix) and after == RULE:
        return True
    return is_title(title, suffix) and (suffix != RST or before in ("", RULE))


def markers(path: str, text: str, added: set[int]) -> list[int]:
    lines = ["", *text.split("\n")]
    marks = [line for line in sorted(added) if line < len(lines) and MARKER.match(lines[line])]
    first = next((line for line in marks if not lines[line].startswith("=")), len(lines))
    suffix = PurePosixPath(path).suffix.lower()
    return [line for line in marks if line >= first or not is_underline(lines, line, suffix)]


def conflicts(staged: Staged) -> list[Finding]:
    found = [
        Finding(path, 1, "conflict", "the merge of this file is not resolved", f"resolve it, then git add -- {one_path(path, ':(literal)')}")
        for path in staged.unmerged
    ]
    for path in staged.readable():
        marks = markers(path, staged.text(path), staged.added.get(path, set()))
        if marks:
            shown = ", ".join(map(str, marks))
            found.append(Finding(path, marks[0], "conflict", f"merge conflict markers left on line {shown}", "decide which lines are right, then delete the marker lines"))
    return found


def broken(staged: Staged, check: str, paths: list[str], parse: Callable[[bytes], None]) -> list[Finding]:
    found = []
    for path in paths:
        raw = staged.raw(path)
        if is_template(path, raw.decode("utf-8", "replace")):
            continue
        try:
            parse(raw)
        except UnicodeDecodeError as error:
            found.append(Finding(path, raw.count(b"\n", 0, error.start) + 1, check, f"no {error.encoding} text: {error.reason}", "save the file as UTF-8"))
        except Unreadable as error:
            line = min(error.line, max(1, len(raw.splitlines())))
            found.append(Finding(path, line, check, f"cannot be read as {check}: {error.reason}", "repair the syntax on this line or the one above it"))
    return found


def keep_strings(match: re.Match[str]) -> str:
    return match[1] or re.sub(r"[^\n]", " ", match[0])


def load_json(text: str) -> None:
    try:
        json.loads(text, parse_int=str, parse_float=str)
    except json.JSONDecodeError as error:
        raise Unreadable(error.lineno, error.msg) from error


def parse_json(raw: bytes) -> None:
    load_json(raw.decode(json.detect_encoding(raw)))


def parse_commented_json(raw: bytes) -> None:
    text = raw.decode(json.detect_encoding(raw))
    load_json(JSON_COMMA.sub(keep_strings, JSON_COMMENT.sub(keep_strings, text)))


def json_syntax(staged: Staged) -> list[Finding]:
    paths = staged.suffixed({".json", ".jsonc"})
    commented = [path for path in paths if COMMENTED_JSON.search(path)]
    plain = [path for path in paths if path not in commented]
    return broken(staged, "json", plain, parse_json) + broken(staged, "json", commented, parse_commented_json)


def toml_syntax(staged: Staged) -> list[Finding]:
    paths = staged.suffixed({".toml"})
    if not paths:
        return []

    def parse(raw: bytes) -> None:
        text = raw.decode("utf-8")
        try:
            tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            place = TOML_LINE.search(str(error))
            raise Unreadable(int(place[1]) if place else text.count("\n") + 1, str(error)) from error

    return broken(staged, "toml", paths, parse)


def yaml_syntax(staged: Staged) -> list[Finding]:
    paths = staged.suffixed({".yml", ".yaml"})
    if not paths:
        return []
    yaml = yaml_reader("not installed, so no staged YAML file was read")
    loader = yaml.CSafeLoader if yaml.__with_libyaml__ else yaml.SafeLoader

    def parse(raw: bytes) -> None:
        try:
            for _ in yaml.compose_all(raw, Loader=loader):
                pass
        except yaml.MarkedYAMLError as error:
            ended = error.problem_mark is None or error.problem_mark.line >= len(raw.splitlines())
            mark = error.context_mark if ended and error.context_mark else error.problem_mark
            raise Unreadable(mark.line + 1 if mark else 1, str(error.problem)) from error
        except yaml.reader.ReaderError as error:
            text = raw.decode("utf-8" if error.encoding == "unicode" else "latin-1")
            raise Unreadable(text.count("\n", 0, error.position) + 1, " ".join(str(error).split())) from error

    return broken(staged, "yaml", paths, parse)


def package_waivers(staged: Staged) -> list[list[str]]:
    """Returns:
        The path patterns of each entry of .qualityignore.yml that waives
        PACKAGE_RULE or its group; an entry without paths covers all.
    """
    if IGNORE_FILE not in staged.regular:
        return []
    yaml = yaml_reader(f"not installed, so the exceptions of {IGNORE_FILE} were not read")
    try:
        entries = yaml.safe_load(staged.raw(IGNORE_FILE)) or []
        waivers = [entry["paths"] if entry.get("paths") else ["*"] for entry in entries if entry["rule"] in PACKAGE_NAMES]
        if not all(isinstance(pattern, str) for waiver in waivers for pattern in waiver):
            raise TypeError("a path is no text")
    except (yaml.YAMLError, KeyError, TypeError) as error:
        raise NotChecked("package", f"{IGNORE_FILE} is unreadable: {error!r}", f"repair {IGNORE_FILE}") from error
    return waivers


def excepted(staged: Staged) -> set[str]:
    """Returns:
        The paths of the index the repository excepts from PACKAGE_RULE. Its
        .qualityignore.yml holds patterns as in a .gitignore, so git reads
        them, and a .nocheck covers its folder and all below.
    """
    folders = {PurePosixPath(path).parent for path in staged.regular if basename(path) == NOCHECK_FILE and FOLDER_WAIVER.search(staged.text(path))}
    found = {path for path in staged.tracked if not folders.isdisjoint(PurePosixPath(path).parents)}
    patterns = staged.scratch / "package-waivers"
    for waiver in package_waivers(staged):
        patterns.write_text("".join(f"{pattern}\n" for pattern in waiver), encoding="utf-8")
        found.update(names(changed_lines.git(staged.root, "ls-files", "--cached", "--ignored", f"--exclude-from={patterns}", "-z")))
    return found


def modules(staged: Staged) -> list[str]:
    """Returns:
        The Python files the change adds and those of a folder whose
        __init__.py it takes away; a file with a #! line or a header with its
        requirements is a script and one in the top folder no package, as in
        Quality's PACKAGE_RULE.
    """
    opened = {dirname(path) for path in staged.gone() if basename(path) == "__init__.py"}
    paths = {*staged.new(), *(path for path in staged.regular if dirname(path) in opened)}
    return sorted(path for path in paths if path.endswith(".py") and dirname(path) and not SCRIPT.search(staged.raw(path)))


def packages(staged: Staged) -> list[Finding]:
    bare = [path for path in modules(staged) if f"{dirname(path)}/__init__.py" not in staged.tracked]
    if not bare:
        return []
    exceptions = excepted(staged)
    first: dict[str, str] = {}
    for path in bare:
        if path not in exceptions:
            first.setdefault(dirname(path), path)
    return [
        Finding(path, 1, "package", f"{folder} holds Python files and no __init__.py", f"add an empty {shlex.quote(folder)}/__init__.py and stage it")
        for folder, path in first.items()
    ]
