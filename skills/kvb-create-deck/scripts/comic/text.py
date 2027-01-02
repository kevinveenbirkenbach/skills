"""The words of a slide in one language: marks, links, glossary and coloured code."""

from __future__ import annotations

import html
import re
from collections.abc import Callable

from comic.content import Stop
from comic.diff import Line

VALUE = re.compile(r"%([a-z_]+)%")
CODE = re.compile(r"`([^`]+)`")
STRONG = re.compile(r"\*\*([^*]+)\*\*")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
WORD = re.compile(r"\{\{([^}|]+)\|?([^}]*)\}\}")
TAG = re.compile(r"<[^>]+>")
UNSEEN = "\ufffd"
PERCENT = re.compile(r"(?<=\d) %")
KEYWORDS = ("as|async|await|break|case|catch|class|const|continue|def|del|do|done|elif|else|esac|except|export|false|False|fi|finally|for|from|function|if|import|in|is|lambda|let|local|new|None|not|null|or|pass|raise|"
            "return|self|set|then|this|throw|true|True|try|type|undefined|while|with|yield")
TOKENS = re.compile(rf"(?P<string>'[^'\n]*'|\"[^\"\n]*\"|`[^`\n]*`)|(?P<word>\b(?:{KEYWORDS})\b)|(?P<number>\b\d+[A-Za-z]?\b)")
SCHEMES = ("http", "ftp", "file", "data", "mailto", "javascript")
OUTSIDE = ' target="_blank" rel="noopener"'


def anchor(url: str, label: str) -> str:
    """Returns:
        A link to a slide or to a page behind https; Stop for any other
        address, as a deck runs nothing it was given as text. It names one
        of SCHEMES and nothing else of the address, which may hold sign-in
        data.
    """
    if not url.startswith(("#", "https://")):
        scheme = url.partition(":")[0].lower()
        raise Stop(f"a link goes to https://, code: or a slide, not to {f'{scheme}:' if scheme in SCHEMES else 'an address that begins another way'}")
    return f'<a href="{html.escape(url)}"{"" if url.startswith("#") else OUTSIDE}>{label}</a>'


def plain(shown: str) -> str:
    return TAG.sub("", shown)


def visible(text: str) -> str:
    """Returns:
        The line with a sign for each character that shows nothing but
        changes what a reader sees, such as a line end inside a line.
    """
    return "".join(char if char.isprintable() or char == "\t" else UNSEEN for char in text.removesuffix("\r"))


def measured(value: str) -> str:
    """Returns:
        A value from a commit or from GitHub as HTML; it is text from outside
        and stays text.
    """
    return PERCENT.sub("\u00a0%", html.escape(value))


def coloured(text: str) -> str:
    out, position = [], 0
    for match in TOKENS.finditer(text):
        out += [html.escape(text[position:match.start()]), f'<span class="{match.lastgroup}">{html.escape(match[0])}</span>']
        position = match.end()
    return "".join(out) + html.escape(text[position:])


def table(head: list[str], rows: list[list[str]]) -> str:
    """Args:
        head: the cells of the first row, each finished HTML.
        rows: the cells of the others, each finished HTML.
    """
    heads = "".join(f'<th scope="col">{cell}</th>' for cell in head)
    lines = "".join(f'<tr>{"".join(f"<td>{cell}</td>" for cell in row)}</tr>' for row in rows)
    return f'<div class="scroll" tabindex="0"><table><thead><tr>{heads}</tr></thead><tbody>{lines}</tbody></table></div>'


def excerpt(parts: list[list[Line]], marked: list[str]) -> str:
    """Args:
        parts: the lines of each part; what lies between two is a gap.
        marked: the texts whose lines stand out.
    """
    indent = min((len(line.text) - len(line.text.lstrip()) for part in parts for line in part if line.text.strip()), default=0)
    rows = []
    for number, part in enumerate(parts):
        rows += ['<span class="line gap"><i></i>⋯</span>'] if number else []
        rows += [f'<span class="line{" hit" if any(text in line.text for text in marked) else ""}"><i>{line.number}</i>{coloured(visible(line.text[indent:]))}</span>' for line in part]
    return "".join(rows)


class Words:
    """Args:
        language: the language the words are in.
        glossary: its entries, each a word and its meaning.
        values: what `%name%` stands for.
        target: turns the address of a link into the one to open.
    """

    def __init__(self, language: str, glossary: list[dict], values: dict[str, str], target: Callable[[str], str]):
        self.language, self.glossary, self.values, self.target = language, glossary, values, target

    def value(self, match: re.Match) -> str:
        if not self.values:
            raise Stop(f"{match[0]}: only a deck of a pull request has values")
        if match[1] not in self.values:
            raise Stop(f"{match[0]}: no such value; known: {', '.join(sorted(self.values))}")
        return self.values[match[1]]

    def card(self, match: re.Match) -> str:
        names = [html.escape(str(entry["word"]), quote=False) for entry in self.glossary]
        if match[1] not in names:
            raise Stop(f"{match[0]}: the glossary has no such word in {self.language}")
        return f'<button class="word" popovertarget="word-{self.language}-{names.index(match[1])}">{match[2] or match[1]}</button>'

    def link(self, match: re.Match) -> str:
        if "{{" in match[2] or "}}" in match[2]:
            raise Stop("an address holds no word of the glossary; put the word into the text of the link")
        return anchor(self.target(html.unescape(match[2])), match[1])

    def text(self, raw: object) -> str:
        """Returns:
            The HTML of a text with `code`, **strong**, [links](address),
            {{words|shown}} of the glossary and %values%.
        """
        out = PERCENT.sub("\u00a0%", html.escape(VALUE.sub(self.value, str(raw)), quote=False))
        out = CODE.sub(r"<code>\1</code>", out)
        out = STRONG.sub(r"<strong>\1</strong>", out)
        out = LINK.sub(self.link, out)
        return WORD.sub(self.card, out)

    def items(self, entries: list, tag: str) -> str:
        return f'<{tag} class="points">{"".join(f"<li>{self.text(entry)}</li>" for entry in entries)}</{tag}>'

    def table(self, head: list, rows: list[list]) -> str:
        return table([self.text(cell) for cell in head], [[self.text(cell) for cell in row] for row in rows])

    def pairs(self, entries: list[dict], kind: str) -> str:
        """Args:
            entries: each a title and a text.
            kind: cards or steps.
        """
        frame, entry, title = {"cards": ("div", "div", "h3"), "steps": ("ol", "li", "b")}[kind]
        rows = "".join(f"<{entry}><{title}>{self.text(one['title'])}</{title}><p>{self.text(one['text'])}</p></{entry}>" for one in entries)
        return f'<{frame} class="{kind}">{rows}</{frame}>'
