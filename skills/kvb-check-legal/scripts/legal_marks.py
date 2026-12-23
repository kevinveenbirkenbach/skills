"""What in the text of a file points to foreign rights or a foreign host."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import NamedTuple

CODE_ENDS = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".go", ".rs", ".rb", ".php", ".java", ".c", ".h", ".cpp", ".cs", ".css", ".vue", ".json", ".yml", ".yaml", ".toml"}
LICENCE_FILE = re.compile(r"(?i)(?:un)?licen[cs]es?(?:[-._ ].*)?|copying(?:[-._ ].*)?|copyright(?:[-._ ].*)?|notices?(?:[-._ ].*)?|patents|third[-_ ]?party[-_ ]?(?:notices?|licen[cs]es?).*")
VENDORED = {"vendor", "vendored", "vendors", "third_party", "third-party", "thirdparty", "3rdparty", "node_modules", "bower_components"}
PROSE = {".md", ".markdown", ".rst", ".txt", ".adoc", ".org"}
MEDIA = {
    "font": {".woff", ".woff2", ".ttf", ".otf", ".eot", ".ttc", ".pfb"},
    "picture": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".icns", ".bmp", ".tif", ".tiff", ".svg", ".svgz", ".psd", ".ai", ".xcf", ".heic"},
}
SNIFFED = 8000

LEADER = re.compile(r"\n[ \t]*(?:(?:\*|#|//|;|--|%|\"|')+[ \t]*)?")
COPYRIGHT = re.compile(
    r"(?i)(?:SPDX-FileCopyrightText:|(?:copyright|\(c\)|©|&copy;)(?:[\s:,]*(?:copyright|\(c\)|©|&copy;))*)"
    r"[ \t:,]*(?P<years>\d{4}(?:[ \t]*(?:[-–,]|to)[ \t]*(?:\d{2,4}|present|now))*)?[ \t,.:-]*(?:by[ \t]+)?(?=(?P<holder>[^\n]{0,200}))"
)
SIGNED = re.compile(r"(?i)SPDX-FileCopyrightText|copyright[\s:,]*(?:\(c\)|©|&copy;|by\b)|(?:\(c\)|©|&copy;)[\s:,]*copyright|©|&copy;")
HOLDER_END = re.compile(r"(?i)all rights reserved|licen[cs]ed\b|\\n|\*/|-->|\"\"\"|'''|[\"'`<({|]|https?://|[\w.+-]+@[\w-]+\.")
LICENCES = re.compile(
    r"SPDX-License-Identifier:[ \t]*(?P<spdx>[\w.+-]+(?:[ \t]+(?:OR|AND|WITH)[ \t]+[\w.+-]+)*)"
    r"|(?i:(?P<phrase>GNU\s+(?:(?:Affero|Lesser|Library)\s+)?General\s+Public\s+Licen[cs]e|\b[AL]?GPL-?v?[23](?:\.[01])?\b|Mozilla\s+Public\s+Licen[cs]e|Apache\s+Licen[cs]e"
    r"|Eclipse\s+Public\s+Licen[cs]e|\bMIT\s+Licen[cs]e|\bBSD(?:\s+[\w-]+)?\s+Licen[cs]e|Business\s+Source\s+Licen[cs]e|Server\s+Side\s+Public\s+Licen[cs]e|Commons\s+Clause|Creative\s+Commons|\bCC[- ]BY(?:-[A-Z]{2})*\b"
    r"|Permission\s+is\s+hereby\s+granted,\s+free\s+of\s+charge|Redistribution\s+and\s+use\s+in\s+source\s+and\s+binary\s+forms|all\s+rights\s+reserved"
    r"|licen[cs]ed\s+under\s+(?:the\s+)?[\w.-]+))"
)
DECLARED = re.compile(r"(?m)^\s*\"?licen[cs]es?\"?\s*[=:]\s*(.+?),?\s*$")
TAKEN = re.compile(r"(?i)\b(?:copied|adapted|ported|borrowed|lifted|stolen|vendored|forked)\s+(?:\w+\s+){0,2}?from\s+[^\n]{2,80}|@generated\b[^\n]{0,60}|\bDO NOT EDIT\b")
TAKEN_WITH_ADDRESS = re.compile(
    r"(?i)\b(?:(?:copied|adapted|ported|borrowed|lifted|stolen|vendored|forked|taken|derived|translated)\s+(?:\w+\s+){0,3}?from|based\s+on|inspired\s+by|source:|credits?:?)"
    r"[^\n]{0,80}?https?://[^\s)\"'<>]+"
)

ADDRESS = re.compile(r"(?i)(?:\b(?:https?|wss?|ftp):|(?<=[\"'(=]))//(?P<rest>[^\s\"'`<>\\,;]+)")
HOST = re.compile(r"(?i)(?:[a-z0-9_-]+\.)+[a-z][a-z0-9-]+|(?:\d{1,3}\.){3}\d{1,3}|\[[0-9a-f:]+\]")
NO_HOST = re.compile(r"(?i)(?:.*\.)?(?:example|test|invalid|localhost|local|internal|localdomain|home\.arpa|example\.(?:com|org|net))|www\.w3\.org")
CODE_HOSTS = {
    "github.com", "raw.githubusercontent.com", "gist.github.com", "gist.githubusercontent.com", "gitlab.com", "bitbucket.org", "codeberg.org", "sourceforge.net", "sr.ht",
    "git.sr.ht", "stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com", "askubuntu.com", "codepen.io", "jsfiddle.net", "pastebin.com",
}
LOADS = re.compile(r"(?i)(?:\b(?:src|srcset|poster|action|data|href|xlink:href)\s*=\s*[\"']?|url\(\s*[\"']?|@import\s+[\"']?|!\[[^\]\n]*\]\()$")
LINKS = re.compile(r"(?i)<a\s[^<>]*href\s*=\s*[\"']?$")
NAMESPACE = re.compile(r"(?i)\bxmlns(?::[\w-]+)?\s*=\s*[\"']$")
BEFORE = 200
EMBEDDED = re.compile(r"(?i)\bdata:(?P<mime>font/[\w+.-]+|application/(?:x-)?font[\w.-]*|image/[\w+.-]+)[;,]")


class Mark(NamedTuple):
    """One mark in a text; key is what stays the same when the line around it
    is only reworded.
    """

    kind: str
    line: int
    key: str
    detail: str


def suffix(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


def licence_file(path: str) -> bool:
    place = PurePosixPath(path)
    return suffix(path) not in CODE_ENDS and (bool(LICENCE_FILE.fullmatch(place.name)) or place.parent.name == "LICENSES")


def vendored(path: str) -> str:
    """Returns:
        The folder of foreign code the file lies in, with the package below
        it, the file itself for a minified one, "" for any other.
    """
    parts = PurePosixPath(path).parts
    at = next((index for index, part in enumerate(parts[:-1]) if part.lower() in VENDORED), None)
    if at is None:
        return path if re.search(r"(?i)[.-]min\.(?:js|css|mjs)$", path) else ""
    return "/".join(parts[:min(at + 2, len(parts))])


def media(path: str, data: bytes) -> str:
    """Returns:
        font, picture or binary, "" for a text.
    """
    named = next((kind for kind, ends in MEDIA.items() if suffix(path) in ends), "")
    return named or ("binary" if binary(data) else "")


def binary(data: bytes) -> bool:
    return b"\0" in data[:SNIFFED]


def holder(text: str) -> str:
    return " ".join(HOLDER_END.split(text)[0].split()).strip(" .,;:-–*#/©")


def holders(text: str) -> list[tuple[int, str]]:
    """Returns:
        Offset and holder of every copyright line; a bare `(c)` or the word
        alone counts only with a year or a second sign beside it.
    """
    return [(found.start(), holder(found["holder"])) for found in COPYRIGHT.finditer(text) if found["years"] or SIGNED.match(found[0])]


def own_holders(licence: str) -> set[str]:
    """Args:
        licence: the project's own licence file. The Free Software Foundation
            holds the text of the GNU licences, not the project.
    """
    return {name.casefold() for _, name in holders(licence) if name and "free software foundation" not in name.casefold()}


def host_of(rest: str) -> str:
    """Args:
        rest: an address behind its `//`, perhaps with a placeholder in it.

    Returns:
        The host, `*.` before the fixed end of one with a placeholder, "" for
        none and for one no stranger answers on.
    """
    front = re.split(r"[/?#]", re.sub(r"\$?\{[^}]*\}+|%s|%\(\w+\)s|<\w+>", "\0", rest))[0].rsplit("@", 1)[-1]
    tail = front.rsplit("\0", 1)[-1]
    found = HOST.match(tail.lstrip("."))
    if not found or NO_HOST.fullmatch(found[0]):
        return ""
    try:
        if not ipaddress.ip_address(found[0].strip("[]")).is_global:
            return ""
    except ValueError:
        pass
    return ("*." if "\0" in front else "") + found[0].lower()


def way(before: str) -> str:
    """Args:
        before: the line up to the address.

    Returns:
        How the text uses the address: `loads` it, only `links` to it, or
        `names` it.
    """
    if LINKS.search(before):
        return "links"
    return "loads" if LOADS.search(before) else "names"


def addresses(text: str, prose: bool, slug: str) -> Iterator[tuple[int, str, str, str]]:
    """Args:
        prose: a document, where only what a page loads counts.
        slug: owner/name of the project itself, whose address is not foreign.

    Yields:
        Offset, kind, key and detail of each address, the detail without a
        login or a query, which may hold a key.
    """
    for found in ADDRESS.finditer(text):
        before = text[max(text.rfind("\n", 0, found.start()) + 1, found.start() - BEFORE):found.start()]
        host, used = host_of(found["rest"]), way(before)
        if not host or NAMESPACE.search(before) or (prose and used != "loads"):
            continue
        rest = found["rest"].rstrip(".,:)]}'\"")
        path = re.split(r"[?#]", rest)[0].partition("/")[2]
        if not coded(host):
            yield found.start(), "address", rest, f"{used} {host}"
        elif not slug or "/".join(path.split("/")[:2]).removesuffix(".git").lower() != slug:
            yield found.start(), "source", rest, f"{used} {host}/{path}"


def coded(host: str) -> bool:
    return host.removeprefix("www.") in CODE_HOSTS or host.endswith(".stackexchange.com")


def rights(text: str, own: set[str]) -> Iterator[tuple[int, str, str, str]]:
    """Yields:
        Offset, kind, key and detail of each foreign copyright line and each
        licence phrase, also of one a comment breaks over two lines.
    """
    for at, name in holders(text):
        if name.casefold() not in own:
            yield at, "copyright", name.casefold(), name or "a holder without a name"
    for hit in LICENCES.finditer(text):
        named = " ".join((hit["spdx"] or hit["phrase"]).split())
        yield hit.start(), "licence text", named.casefold(), named


def marks(path: str, text: str, own: set[str], slug: str) -> list[Mark]:
    """Args:
        own: the holders whose copyright lines are the project's own.
        slug: owner/name of the project itself.

    Returns:
        The marks by line, each once per line.
    """
    prose = suffix(path) in PROSE
    flat = LEADER.sub(lambda found: "\n" + " " * (len(found[0]) - 1), text)
    found = [*rights(flat, own), *addresses(text, prose, slug)]
    for shape in (TAKEN_WITH_ADDRESS,) if prose else (TAKEN_WITH_ADDRESS, TAKEN):
        found += [(hit.start(), "source", " ".join(hit[0].split()), re.split(r"[?#]", " ".join(hit[0].split()))[0]) for hit in shape.finditer(flat)]
    found += [(hit.start(), "font" if "font" in hit["mime"].lower() else "picture", hit["mime"], f"embedded {hit['mime']}") for hit in EMBEDDED.finditer(text)]
    placed = {(kind, text.count("\n", 0, at) + 1, key): detail for at, kind, key, detail in sorted(found)}
    return [Mark(kind, line, key, detail) for (kind, line, key), detail in placed.items()]
