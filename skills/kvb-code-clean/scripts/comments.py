#!/usr/bin/env python3
"""Report every comment and docstring a change adds, for the agent to delete or keep.

Args:
    those of changed_lines.scan_parser(), which --help prints.

Output:
    One line per hit: file:line, language, kind (comment or docstring), the
    text, and `directive` for a tool directive (noqa, nocheck, shellcheck, ...).

Exit codes:
    0 no hits but directives, 1 hits, 2 nothing was judged: usage error, git
    failure, no merge base (the message names the command that fetches it),
    or a file that cannot be read or, for Python, parsed.
"""

from __future__ import annotations

import ast
import bisect
import json
import re
import sys
import tokenize
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

import defaults
from changed_lines import ScanError, parse_python, scan_parser, sources

EXTRA = {
    ".py": ("python", defaults.DQ + "|" + defaults.SQ, defaults.HASH),
    ".rb": ("ruby", defaults.DQ + "|" + defaults.SQ, defaults.HASH),
    ".php": ("php", defaults.DQ + "|" + defaults.SQ, defaults.HASH + "|" + defaults.SLASH),
    ".css": ("css", defaults.DQ + "|" + defaults.SQ, r"/\*.*?\*/"),
    ".scss": ("css", defaults.DQ + "|" + defaults.SQ, defaults.SLASH),
    ".html": ("html", "", r"<!--.*?-->"),
    ".xml": ("html", "", r"<!--.*?-->"),
    ".lua": ("lua", defaults.DQ + "|" + defaults.SQ, r"--\[\[.*?\]\]|--[^\n]*"),
}
DIRECTIVE = re.compile(
    r"\b(?:noqa|nocheck|nosec|type:\s*ignore|pragma|pylint|mypy|ruff|pyright|isort|fmt:\s*(?:on|off)"
    r"|coding[:=]|shellcheck|yamllint|hadolint|ansible-lint|markdownlint|eslint|stylelint|prettier"
    r"|rubocop|frozen_string_literal|phpcs|phpstan|psalm|jscpd|checkov|tflint)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Hit:
    file: str
    line: int
    language: str
    kind: str
    text: str
    directive: bool


def patterns(path: str) -> list[tuple[str, str, str]]:
    found = [(lang, *defaults.LANGS[lang][:2]) for lang in defaults.languages(path) if lang != "python"]
    stem = defaults.JINJA_SUFFIX.sub("", PurePosixPath(path).name)
    extra = EXTRA.get(PurePosixPath(stem).suffix)
    return found + ([extra] if extra else [])


def python_lang(path: str) -> bool:
    return defaults.languages(path) == ["python"]


def known(path: str) -> bool:
    return python_lang(path) or bool(patterns(path))


def touched(lines: set[int], wanted: set[int] | None) -> bool:
    return wanted is None or bool(lines & wanted)


def python_comments(path: str, tokens: list[tokenize.TokenInfo], wanted: set[int] | None) -> list[Hit]:
    return [
        Hit(path, token.start[0], "python", "comment", defaults.short(token.string), bool(DIRECTIVE.search(token.string)))
        for token in tokens
        if token.type == tokenize.COMMENT
        and not (token.start[0] == 1 and token.string.startswith("#!"))
        and touched({token.start[0]}, wanted)
    ]


def python_docstrings(path: str, tree: ast.AST, wanted: set[int] | None) -> list[Hit]:
    nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    ]
    return [
        Hit(path, node.lineno, "python", "docstring", defaults.short(node.value.value), False)
        for node in nodes
        if touched(set(range(node.lineno, (node.end_lineno or node.lineno) + 1)), wanted)
    ]


def scan_python(path: str, text: str, wanted: set[int] | None) -> list[Hit]:
    tree, tokens = parse_python(path, text)
    return python_comments(path, tokens, wanted) + python_docstrings(path, tree, wanted)


def masked_pattern(langs: list[tuple[str, str, str]]) -> re.Pattern[str]:
    strings = "|".join(pattern for _, pattern, _ in langs if pattern)
    source = "(?P<comment>" + "|".join(pattern for _, _, pattern in langs) + ")"
    return re.compile(source + (f"|(?P<string>{strings})" if strings else ""), re.MULTILINE | re.DOTALL)


def scan_masked(path: str, text: str, langs: list[tuple[str, str, str]], wanted: set[int] | None) -> list[Hit]:
    _, spans = defaults.mask(text, masked_pattern(langs))
    starts = [0] + [newline.end() for newline in re.finditer("\n", text)]
    language = "+".join(lang for lang, _, _ in langs)
    hits = []
    for begin, end in spans:
        body = text[begin:end]
        if begin == 0 and body.startswith("#!"):
            continue
        first = bisect.bisect_right(starts, begin)
        lines = set(range(first, bisect.bisect_right(starts, max(begin, end - 1)) + 1))
        if touched(lines, wanted):
            hits.append(Hit(path, first, language, "comment", defaults.short(body), bool(DIRECTIVE.search(body))))
    return hits


def scan(path: str, text: str, wanted: set[int] | None) -> list[Hit]:
    if python_lang(path):
        return scan_python(path, text, wanted)
    langs = patterns(path)
    return scan_masked(path, text, langs, wanted) if langs else []


def main() -> int:
    args = scan_parser(__doc__.splitlines()[0]).parse_args()
    try:
        found = sources(args, known, "comments: {}: no comment syntax known for this file type")
        hits = [hit for path, (text, wanted) in found.items() for hit in scan(path, text, wanted)]
    except ScanError as error:
        print(f"comments: {error}", file=sys.stderr)
        return 2
    hits.sort(key=lambda hit: (hit.file, hit.line, hit.kind))
    if args.json:
        print(json.dumps([asdict(hit) for hit in hits], indent=1))
    else:
        for hit in hits:
            row = [f"{hit.file}:{hit.line}", hit.language, hit.kind, hit.text] + (["directive"] if hit.directive else [])
            print("\t".join(row))
    return 1 if any(not hit.directive for hit in hits) else 0


if __name__ == "__main__":
    sys.exit(main())
