"""What the text of a page file says: whether a browser gets markup of it, and which files it names."""

from __future__ import annotations

import html
import re
from urllib.parse import unquote

MARKUP = ("html", "htm", "php", "erb", "hbs", "twig", "vue", "svelte")
CODED = ("php", "erb", "hbs", "twig")
STYLE = ("css", "scss", "sass", "less")
SCRIPT = ("js", "mjs", "cjs", "ts", "mts", "cts", "tsx", "jsx")
MEDIA = ("png", "jpg", "jpeg", "gif", "webp", "avif", "svg", "ico", "woff", "woff2", "ttf", "otf", "eot")
KNOWN = {*MARKUP, *STYLE, *SCRIPT, *MEDIA}
ALONE = {*MARKUP, *STYLE, "tsx", "jsx"}
SURE = {"html", "htm", "blade", *STYLE}
TEMPLATE = re.compile(r"\.(?:j2|jinja2?)$", re.IGNORECASE)
DOCUMENT = re.compile(r"<!doctype html|<html[\s>]", re.IGNORECASE)
PROGRAM = re.compile(r"<([?%]).*?(?:\1>|\Z)", re.DOTALL)
SHOWN = re.compile(
    r"<(?:!doctype html|html|head|body|main|header|footer|nav|section|article|aside|div|span|p|h[1-6]|ul|ol|li|dl|table|t[drh]|form|input|button|select|textarea|label|"
    r"fieldset|dialog|details|figure|img|picture|video|canvas|svg|iframe|strong|em|pre|br|hr|a|style|script|template|slot|x-[\w.-]+)(?=[\s/>])",
    re.IGNORECASE,
)
EMBEDDED = re.compile(r"data:[\w.+-]+/[\w.+-]+(?:;[\w=.+-]+)*,[^\s\"'`)<>]*", re.IGNORECASE)
WORD = re.compile(r"(?:[\w@.+~/-]|%[0-9A-Fa-f]{2})+")
EDGE = re.compile(r"""["'`\n}>?#]|%(?=/)""")
ENDED = re.compile(rf"\.(?:{'|'.join((*MARKUP, *STYLE, *SCRIPT, *MEDIA))})(?:\.(?:j2|jinja2?))?(?!\w)", re.IGNORECASE)
NEAR = re.compile(r"""["'`]((?:\.{1,2}|[@~])/[^"'`\n?#]+)""")
SASS = re.compile(r"@(?:import|use|forward)\b([^;{}]*)")
QUOTED = re.compile(r"""["']([^"'\n]+)["']""")
INCLUDED = re.compile(r"""\b(?:from|import|include|include_once|require|require_once|extends|embed|render)\b[\s(]*["']([^"'\n?#]+)""")
LINK = re.compile(r"""\b(?:href|(?:form)?action)\s*=\s*(\\?"[^"]*"|\\?'[^']*'|[^\s"'>]+)""", re.IGNORECASE)


def plain(path: str) -> str:
    """Returns:
        The path as a browser asks for it, without the ending of a template.
    """
    return TEMPLATE.sub("", path)


def kind(path: str) -> str:
    return plain(path).rsplit(".", 1)[-1].lower()


def shows(path: str, text: str | None) -> bool:
    """Args:
        text: of the file, None for one too large to read.

    Returns:
        Whether a browser shows something of the file by itself. A file of
        CODED may be a program or a setting, so it needs markup outside of its
        code, or a name that says what comes out.
    """
    if kind(path) not in ALONE:
        return False
    if text is None or kind(path) not in CODED or SURE.intersection(plain(path).lower().split(".")[-2:-1]):
        return True
    return SHOWN.search(PROGRAM.sub("", text)) is not None


def opens(path: str, text: str, parts: set[str]) -> bool:
    """Returns:
        Whether a browser may open the file: markup that is a whole document
        or takes parts in.
    """
    return kind(path) in MARKUP and bool(parts or DOCUMENT.search(text))


def addressed(text: str) -> list[str]:
    """Returns:
        Each word of the text that names a page file, up to the last such
        ending in it.
    """
    found = (word[:ends[-1]] for word in WORD.findall(text) if "." in word and (ends := [match.end() for match in ENDED.finditer(word)]))
    return list(found)


def unescaped(text: str) -> str:
    """Returns:
        The text with each sign written as a code of HTML, or as it stands
        when it holds a number too long for any sign.
    """
    try:
        return html.unescape(text)
    except ValueError:
        return text


def whole(text: str) -> list[str]:
    """Returns:
        Each address of a page file that holds a sign no WORD has, such as a
        blank, without its query.
    """
    parts = (part.strip(" \t\r\\") for part in EDGE.split(unescaped(text)))
    return [part for part in parts if kind(part) in KNOWN and not WORD.fullmatch(part)]


def decoded(found: list[str]) -> list[str]:
    """Returns:
        The names, and behind them what the ones with a sign written as a
        code of an address mean.
    """
    return [*found, *(unquote(name) for name in found if "%" in name)]


def included(text: str) -> list[str]:
    return decoded(INCLUDED.findall(text))


def called(text: str) -> list[str]:
    parts = [name for line in SASS.findall(text) for name in QUOTED.findall(line)]
    return decoded([*addressed(text), *whole(text), *NEAR.findall(text), *INCLUDED.findall(text), *parts])


def names(text: str) -> tuple[list[str], list[str]]:
    """Returns:
        What the text loads or includes, and where its links lead.
    """
    return called(LINK.sub(" ", text)), called("\n".join(LINK.findall(text)))
