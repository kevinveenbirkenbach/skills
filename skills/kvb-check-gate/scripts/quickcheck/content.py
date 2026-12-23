from __future__ import annotations

import importlib.util
import json
import re
import sys
import tomllib
from collections.abc import Callable
from pathlib import PurePosixPath
from posixpath import basename, dirname

from quickcheck.staged import Finding, NotChecked, Staged

MARKER = re.compile(r"(?:<{7}|={7}|>{7})(?: .*)?\r?$")
MARKER_WIDTH = 7
PROSE = frozenset({".md", ".markdown", ".rst", ".txt", ".adoc"})
STRING = r'"(?:\\.|[^"\\\n])*"'
JSON_COMMENT = re.compile(rf"({STRING})|//[^\n]*|/\*.*?\*/", re.DOTALL)
JSON_COMMA = re.compile(rf"({STRING})|,(?=\s*[}}\]])")
COMMENTED_JSON = re.compile(r"(?:^|/)(?:[^/]+\.jsonc|[jt]sconfig[^/]*\.json|devcontainer\.json|\.eslintrc\.json|\.vscode/[^/]+\.json)$")
TEMPLATED = re.compile(r"\{\{|\{%")
TOML_LINE = re.compile(r"\(at line (\d+), column \d+\)")
PACKAGE_RULE = "coding.implicit-namespace"
IGNORE_FILE = ".qualityignore.yml"
YAML_INSTALL = f"{sys.executable} -m pip install PyYAML"


class Unreadable(Exception):
    def __init__(self, line: int, reason: str) -> None:
        super().__init__(line, reason)
        self.line, self.reason = line, reason


def yaml_reader(reason: str):
    if importlib.util.find_spec("yaml") is None:
        raise NotChecked("PyYAML", reason, YAML_INSTALL)
    import yaml

    return yaml


def is_underline(above: str, path: str) -> bool:
    title = above.strip().strip("\"'")
    return bool(title) and (PurePosixPath(path).suffix.lower() in PROSE or len(title) <= MARKER_WIDTH)


def markers(path: str, text: str, added: set[int]) -> list[int]:
    lines = ["", *text.split("\n")]
    marks = [line for line in sorted(added) if line < len(lines) and MARKER.match(lines[line])]
    if all(lines[line].startswith("=") for line in marks):
        return [line for line in marks if not is_underline(lines[line - 1], path)]
    return marks


def conflicts(staged: Staged) -> list[Finding]:
    found = [
        Finding(path, 1, "conflict", "the merge of this file is not resolved", f"resolve it, then git add {path}")
        for path in staged.unmerged
    ]
    for path in staged.readable():
        marks = markers(path, staged.text(path), staged.added.get(path, set()))
        if marks:
            shown = ", ".join(map(str, marks))
            found.append(Finding(path, marks[0], "conflict", f"merge conflict markers left on line {shown}", "keep the right side and delete the marker lines"))
    return found


def broken(staged: Staged, check: str, paths: list[str], parse: Callable[[bytes], None]) -> list[Finding]:
    found = []
    for path in paths:
        raw = staged.raw(path)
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
        json.loads(text)
    except json.JSONDecodeError as error:
        raise Unreadable(error.lineno, error.msg) from error


def parse_json(raw: bytes) -> None:
    load_json(raw.decode(json.detect_encoding(raw)))


def parse_commented_json(raw: bytes) -> None:
    text = raw.decode(json.detect_encoding(raw))
    load_json(JSON_COMMA.sub(keep_strings, JSON_COMMENT.sub(keep_strings, text)))


def parse_toml(raw: bytes) -> None:
    text = raw.decode("utf-8")
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        place = TOML_LINE.search(str(error))
        raise Unreadable(int(place[1]) if place else text.count("\n") + 1, str(error)) from error


def json_syntax(staged: Staged) -> list[Finding]:
    paths = staged.suffixed({".json", ".jsonc"})
    commented = [path for path in paths if COMMENTED_JSON.search(path)]
    plain = [path for path in paths if path not in commented]
    return broken(staged, "json", plain, parse_json) + broken(staged, "json", commented, parse_commented_json)


def toml_syntax(staged: Staged) -> list[Finding]:
    return broken(staged, "toml", staged.suffixed({".toml"}), parse_toml)


def yaml_syntax(staged: Staged) -> list[Finding]:
    paths = [
        path for path in staged.suffixed({".yml", ".yaml"})
        if "templates" not in PurePosixPath(path).parts or not TEMPLATED.search(staged.text(path))
    ]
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
        except yaml.YAMLError as error:
            raise Unreadable(1, " ".join(str(error).split())) from error

    return broken(staged, "yaml", paths, parse)


def glob_regex(pattern: str) -> str:
    parts = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return "".join(parts[token] if token in parts else re.escape(token) for token in re.findall(r"\*\*/|\*\*|\*|\?|[^*?]+", pattern))


def package_exceptions(staged: Staged) -> list[re.Pattern[str]]:
    """Returns:
        One pattern per path the .qualityignore.yml of the repository
        excepts from PACKAGE_RULE; a pattern naming a folder covers its files.
    """
    if IGNORE_FILE not in staged.regular:
        return []
    yaml = yaml_reader(f"not installed, so the exceptions of {IGNORE_FILE} were not read")
    try:
        entries = yaml.safe_load(staged.raw(IGNORE_FILE))
        patterns = [path for entry in entries or [] if entry["rule"] == PACKAGE_RULE for path in entry["paths"]]
    except (yaml.YAMLError, KeyError, TypeError) as error:
        raise NotChecked("package", f"{IGNORE_FILE} is unreadable: {error!r}", f"repair {IGNORE_FILE}") from error
    return [re.compile(rf"{glob_regex(pattern.removesuffix('/'))}(?:/[^/]*)?$") for pattern in patterns]


def modules(staged: Staged) -> list[str]:
    """Returns:
        The Python files the change adds and those of a folder whose
        __init__.py it takes away; a file with a #! line is a script and a
        file in the top folder no package, as in Quality's PACKAGE_RULE.
    """
    opened = {dirname(path) for path in staged.gone() if basename(path) == "__init__.py"}
    paths = {*staged.new(), *(path for path in staged.regular if dirname(path) in opened)}
    return sorted(path for path in paths if path.endswith(".py") and dirname(path) and not staged.raw(path).startswith(b"#!"))


def packages(staged: Staged) -> list[Finding]:
    bare = [path for path in modules(staged) if f"{dirname(path)}/__init__.py" not in staged.tracked]
    if not bare:
        return []
    exceptions = package_exceptions(staged)
    first: dict[str, str] = {}
    for path in bare:
        if not any(pattern.match(path) for pattern in exceptions):
            first.setdefault(dirname(path), path)
    return [
        Finding(path, 1, "package", f"{folder} holds Python files and no __init__.py", f"add an empty {folder}/__init__.py and stage it")
        for folder, path in first.items()
    ]
