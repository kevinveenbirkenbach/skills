"""Returns:
    rendered(path, text): what the File mode of requirement 116 shows for a
        whole file, as data the page turns into nodes, never as markup:
        {"render": "code", "language", "lines"} for every file but Markdown
        and HTML, each line a list of [class, text] tokens, class "" for
        plain text, else one of TOKENS; {"render": "markdown", "blocks",
        "mermaid"} for a .md file, raw HTML in it kept as text, mermaid
        whether a block of it is a Mermaid diagram; {"render": "html"} for a
        .html file, which only framed() serves.
    framed(text, nonce): the .html file as the sandboxed frame serves it,
        every <style> tag carrying nonce, the one style source FRAME_CSP
        allows.
    FRAME_CSP: the policy of that frame, formatted with the nonce: sandbox
        without allow-scripts, no script source, no network source.

The highlighting is a small line lexer in place of Pygments, which the hub
image does not install (orchestrator/requirements.txt holds Jinja and PyYAML,
no highlighter).
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

CODE = "code"
MARKDOWN = "markdown"
HTML = "html"
TOKENS = ("k", "s", "c", "m", "t")
FRAME_CSP = (
    "sandbox; default-src 'none'; script-src 'none'; style-src 'nonce-{0}'; img-src data:; font-src data:; "
    "connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)
STYLE_TAG = re.compile(r"<style(?=[\s>/])", re.IGNORECASE)
HASH = ("#",)
SLASHES = ("//",)
C_BLOCK = ("/*", "*/")
MARKUP_BLOCK = ("<!--", "-->")
PYTHON_WORDS = (
    "False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda "
    "nonlocal not or pass raise return try while with yield match case self"
)
SCRIPT_WORDS = (
    "async await break case catch class const continue debugger default delete do else export extends false finally for function if import in "
    "instanceof let new null of return static super switch this throw true try typeof undefined var void while with yield"
)
SHELL_WORDS = "if then else elif fi for while until do done case esac function in return local export readonly set unset exit"
C_WORDS = (
    "auto break case char const continue default do double else enum extern float for goto if int long register return short signed sizeof static "
    "struct switch typedef union unsigned void volatile while fn let mut pub impl trait use mod match func package import type var go defer chan "
    "map range struct interface public private protected class new null true false this"
)
DATA_WORDS = "true false null yes no on off"
LANGUAGES = {
    "python": (HASH, None, PYTHON_WORDS),
    "javascript": (SLASHES, C_BLOCK, SCRIPT_WORDS),
    "shell": (HASH, None, SHELL_WORDS),
    "c": (SLASHES, C_BLOCK, C_WORDS),
    "css": ((), C_BLOCK, ""),
    "data": (HASH, None, DATA_WORDS),
    "json": ((), None, DATA_WORDS),
    "markup": ((), MARKUP_BLOCK, ""),
}
SUFFIXES = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".ts": "javascript", ".tsx": "javascript", ".jsx": "javascript",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell",
    ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".hpp": "c", ".java": "c", ".go": "c", ".rs": "c", ".kt": "c", ".swift": "c",
    ".css": "css",
    ".yml": "data", ".yaml": "data", ".toml": "data", ".ini": "data", ".cfg": "data", ".conf": "data", ".env": "data",
    ".json": "json",
    ".html": "markup", ".htm": "markup", ".xml": "markup", ".svg": "markup", ".j2": "markup", ".jinja": "markup",
}
NAMES = {"Makefile": "shell", "Dockerfile": "shell", "Containerfile": "shell", "Justfile": "shell"}
FENCE_NAMES = {"py": "python", "python": "python", "js": "javascript", "javascript": "javascript", "ts": "javascript", "sh": "shell", "bash": "shell",
               "shell": "shell", "console": "shell", "yaml": "data", "yml": "data", "toml": "data", "ini": "data", "json": "json", "css": "css",
               "html": "markup", "xml": "markup", "c": "c", "go": "c", "rust": "c", "java": "c"}
STRING = r"\"(?:[^\"\\]|\\.)*\"?|'(?:[^'\\]|\\.)*'?|`(?:[^`\\]|\\.)*`?"
NUMBER = r"\b(?:0[xX][0-9a-fA-F]+|[0-9][0-9_]*(?:\.[0-9_]+)?(?:[eE][+-]?[0-9]+)?)\b"
WORD = r"[A-Za-z_$][\w$]*"
TAG = r"</?[A-Za-z][\w:-]*|/?>"
FENCE = re.compile(r"(`{3,}|~{3,})\s*([\w+-]*)(?:\s[^`]*)?")
HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*\s*")
RULE = re.compile(r"(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,}")
ITEM = re.compile(r"\s{0,3}([-*+]|[0-9]{1,9}[.)])\s+(.*)")
QUOTE = re.compile(r"\s{0,3}>\s?(.*)")
TABLE_DELIMITER = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?")
CELL_BREAK = re.compile(r"(?<!\\)\|")
ALIGNMENTS = {(True, False): "left", (False, True): "right", (True, True): "center"}
INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|__(.+?)__|\*([^*\s][^*]*?)\*|(?<![\w])_([^_\s][^_]*?)_(?![\w])|\[([^\]]+)\]\(([^)\s]+)\)")
SAFE_LINK = re.compile(r"https?://\S+")


def kind_of(path: str) -> str:
    """Returns:
        MARKDOWN for a .md file, HTML for a .html file, CODE for any other.
    """
    suffix = PurePosixPath(path).suffix.lower()
    return MARKDOWN if suffix in (".md", ".markdown") else HTML if suffix == ".html" else CODE


def language_of(path: str) -> str:
    name = PurePosixPath(path).name
    return NAMES.get(name) or SUFFIXES.get(PurePosixPath(path).suffix.lower(), "")


def lexer(language: str) -> tuple[re.Pattern, frozenset[str], tuple[str, str] | None]:
    """Returns:
        For a key of LANGUAGES, the pattern whose named groups c, s, t, m and
        w split a line, its keywords and its block comment delimiters.
    """
    comments, block, words = LANGUAGES[language]
    parts = [f"(?P<c>{'|'.join(re.escape(mark) + '.*' for mark in comments)})"] if comments else []
    if block:
        parts.append(f"(?P<b>{re.escape(block[0])})")
    parts += [f"(?P<s>{STRING})", *([f"(?P<t>{TAG})"] if language == "markup" else []), f"(?P<m>{NUMBER})", f"(?P<w>{WORD})"]
    return re.compile("|".join(parts)), frozenset(words.split()), block


def tokens(line: str, pattern: re.Pattern, words: frozenset[str], block: tuple[str, str] | None, inside: bool) -> tuple[list[list[str]], bool]:
    """Args:
        inside: whether the line starts inside a block comment.

    Returns:
        The [class, text] tokens of line, joined runs of plain text, and
        whether it ends inside a block comment.
    """
    found: list[list[str]] = []
    at = 0

    def put(kind: str, text: str) -> None:
        if not text:
            return
        if found and found[-1][0] == kind:
            found[-1][1] += text
        else:
            found.append([kind, text])

    while at < len(line):
        if inside:
            end = line.find(block[1], at)
            stop = len(line) if end < 0 else end + len(block[1])
            put("c", line[at:stop])
            at, inside = stop, end < 0
            continue
        match = pattern.search(line, at)
        if match is None:
            put("", line[at:])
            break
        put("", line[at : match.start()])
        group = match.lastgroup
        if group == "b":
            inside, at = True, match.start()
            continue
        text = match.group()
        put("k" if group == "w" and text in words else "" if group == "w" else group, text)
        at = match.end()
    return found, inside


def highlighted(text: str, language: str) -> list[list[list[str]]]:
    if language not in LANGUAGES:
        return [[["", line]] if line else [] for line in text.split("\n")]
    pattern, words, block = lexer(language)
    lines, inside = [], False
    for line in text.split("\n"):
        found, inside = tokens(line, pattern, words, block, inside)
        lines.append(found)
    return lines


def marked(kind: str, text: str) -> list[dict]:
    """Returns:
        The runs of a strong or em text: one of kind, or, with a link in it,
        the link and what stands around it.
    """
    if "](" not in text:
        return [{"t": kind, "v": text}]
    return [{**run, "t": kind} if run["t"] == "text" else run for run in inline(text)]


def inline(text: str) -> list[dict]:
    """Returns:
        The inline runs of a Markdown text: text, code, strong, em and link,
        a link only with an http(s) target, else its words as text; every run is plain text the page never parses as markup.
    """
    found, at = [], 0
    for match in INLINE.finditer(text):
        if match.start() > at:
            found.append({"t": "text", "v": text[at : match.start()]})
        code, strong, bold, em, under, label, href = match.groups()
        if code is not None:
            found.append({"t": "code", "v": code})
        elif strong is not None or bold is not None:
            found += marked("strong", strong if strong is not None else bold)
        elif em is not None or under is not None:
            found += marked("em", em if em is not None else under)
        elif SAFE_LINK.fullmatch(href):
            found.append({"t": "link", "v": label, "href": href})
        else:
            found.append({"t": "text", "v": label})
        at = match.end()
    if at < len(text):
        found.append({"t": "text", "v": text[at:]})
    return found


def fenced(lines: list[str], at: int, fence: re.Match) -> tuple[dict, int]:
    mark, info = fence.group(1), fence.group(2).lower()
    body, at = [], at + 1
    while at < len(lines) and not lines[at].strip().startswith(mark):
        body.append(lines[at])
        at += 1
    text = "\n".join(body)
    if info == "mermaid":
        return {"type": "mermaid", "text": text}, at + 1
    language = FENCE_NAMES.get(info, "")
    return {"type": "code", "language": language, "lines": highlighted(text, language)}, at + 1


def cells(line: str) -> list[str]:
    """Returns:
        The cells of a GFM table row: split at every pipe not escaped by a
        backslash, the outer pipes dropped, each cell trimmed and an escaped
        pipe in it unescaped.
    """
    row = line.strip().removeprefix("|")
    row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
    return [cell.strip().replace("\\|", "|") for cell in CELL_BREAK.split(row)]


def table_at(lines: list[str], at: int) -> tuple[dict, int] | None:
    """Returns:
        The GFM table whose header row is lines[at], as a block with align
        (left, right, center or None per column), head and rows of inline()
        runs, rows padded or cut to the header's width, and the index after
        its last row; None when lines[at + 1] is no delimiter row of as many
        columns.
    """
    if "|" not in lines[at] or at + 1 >= len(lines) or "|" not in lines[at + 1] or not TABLE_DELIMITER.fullmatch(lines[at + 1].strip()):
        return None
    head, marks = cells(lines[at]), cells(lines[at + 1])
    if len(head) != len(marks):
        return None
    align = [ALIGNMENTS.get((mark.startswith(":"), mark.endswith(":"))) for mark in marks]
    rows, at = [], at + 2
    while at < len(lines) and "|" in lines[at] and lines[at].strip() and not FENCE.fullmatch(lines[at].strip()):
        row = cells(lines[at])
        rows.append([inline(cell) for cell in (row + [""] * len(head))[: len(head)]])
        at += 1
    return {"type": "table", "align": align, "head": [inline(cell) for cell in head], "rows": rows}, at


def markdown_blocks(text: str) -> list[dict]:
    """Returns:
        The blocks of a Markdown text: heading, rule, code, mermaid, quote,
        list, table and paragraph, their text as inline() runs; raw HTML stays
        text. A table may follow a paragraph line or sit indented under a list
        item; a list item takes the indented or lazy lines that follow it
        before a blank line.
    """
    lines, blocks, at, para = text.split("\n"), [], 0, []
    item_open = False

    def close() -> None:
        if para:
            blocks.append({"type": "paragraph", "inline": inline(" ".join(part.strip() for part in para))})
            para.clear()

    while at < len(lines):
        line = lines[at]
        fence = FENCE.fullmatch(line.strip())
        heading, item, quote = HEADING.fullmatch(line), ITEM.fullmatch(line), QUOTE.fullmatch(line)
        table = None if fence or not line.strip() else table_at(lines, at)
        continued, item_open = item_open, False
        if fence or table:
            close()
            block, at = table or fenced(lines, at, fence)
            blocks.append(block)
            continue
        if not line.strip():
            close()
        elif heading:
            close()
            blocks.append({"type": "heading", "level": len(heading.group(1)), "inline": inline(heading.group(2))})
        elif RULE.fullmatch(line.strip()):
            close()
            blocks.append({"type": "rule"})
        elif item:
            close()
            ordered = item.group(1)[0].isdigit()
            if not blocks or blocks[-1]["type"] != "list" or blocks[-1]["ordered"] != ordered:
                blocks.append({"type": "list", "ordered": ordered, "items": []})
            blocks[-1]["items"].append(item.group(2).strip())
            item_open = True
        elif quote:
            close()
            blocks.append({"type": "quote", "inline": inline(quote.group(1))})
        elif continued:
            blocks[-1]["items"][-1] += " " + line.strip()
            item_open = True
        else:
            para.append(line)
        at += 1
    close()
    for block in blocks:
        if block["type"] == "list":
            block["items"] = [inline(entry) for entry in block["items"]]
    return blocks


def rendered(path: str, text: str) -> dict:
    kind = kind_of(path)
    if kind == MARKDOWN:
        blocks = markdown_blocks(text)
        return {"render": MARKDOWN, "blocks": blocks, "mermaid": any(block["type"] == "mermaid" for block in blocks)}
    if kind == HTML:
        return {"render": HTML}
    language = language_of(path)
    return {"render": CODE, "language": language, "lines": highlighted(text, language)}


def framed(text: str, nonce: str) -> bytes:
    return STYLE_TAG.sub(f'<style nonce="{nonce}"', text).encode("utf-8")
