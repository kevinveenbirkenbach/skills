"""What in the text of a file points to foreign rights or a foreign host."""

from __future__ import annotations

import hashlib
import ipaddress
import posixpath
import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from pathlib import PurePosixPath
from typing import NamedTuple
from urllib.parse import unquote

CODE_ENDS = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".go", ".rs", ".rb", ".php", ".java", ".c", ".h", ".cpp", ".cs", ".css", ".vue", ".json", ".yml", ".yaml", ".toml"}
LICENCE_FILE = re.compile(
    r"(?i)(?:.*[-_.])?(?:un)?licen[cs]es?(?:[-._ ].*)?|copying(?:[-._ ].*)?|copyright(?:[-._ ].*)?|notices?(?:[-._ ].*)?|patents|ofl(?:[-._ ].*)?"
    r"|third[-_ ]?party[-_ ]?(?:notices?|licen[cs]es?).*|(?:third[-_ ]?party|credits?|authors|attributions?|acknowledge?ments?)(?:\.(?:md|markdown|rst|txt))?"
)
OWN_LICENCE = re.compile(r"(?i)(?:licen[cs]e|copying|notice)(?:-(?:mit|apache|bsd|gpl)[\w.-]*)?(?:\.(?:md|txt|rst))?")
VENDORED = {"vendor", "vendored", "vendors", "third_party", "third-party", "thirdparty", "3rdparty", "node_modules", "bower_components"}
PROSE = {".md", ".markdown", ".rst", ".txt", ".adoc", ".org"}
CODE_NAMES = {"cmakelists.txt"}
MEDIA = {
    "font": {".woff", ".woff2", ".ttf", ".otf", ".eot", ".ttc", ".pfb"},
    "picture": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".icns", ".bmp", ".tif", ".tiff", ".svg", ".svgz", ".psd", ".ai", ".eps", ".xcf", ".heic"},
}
SNIFFED = 8000

LEADER = re.compile(r"\n[ \t]*(?:(?:/?\*!?|<!--|#|//|;|--|%|\"|')+[ \t]*)?")
COPYRIGHT = re.compile(
    r"(?i)(?:SPDX-FileCopyrightText:|(?:copyright|\(c\)|©|&copy;)(?:[\s:,]*(?:copyright|\(c\)|©|&copy;))*)"
    r"[ \t:,]*(?P<years>\d{4}(?:[ \t]*(?:[-–,]|to)[ \t]*(?:\d{2,4}|present|now))*)?[ \t,.:-]*(?:by[ \t]+)?(?=(?P<holder>[^\n]{0,200}))"
)
BARE = re.compile(r"(?m)(?:^[ \t]*(?:@[cC]opyright|Copyright)|[|–-][ \t]*(?:Copyright|\([cC]\)))[ \t]+(?=(?P<holder>[A-Z][^\n]{0,200}))")
SIGNED = re.compile(r"(?i)SPDX-FileCopyrightText|copyright[\s:,]*(?:\(c\)|©|&copy;|by\b)|(?:\(c\)|©|&copy;)[\s:,]*copyright|©|&copy;")
HOLDER_END = re.compile(r"(?i)all rights reserved|licen[cs]ed\b|\\n|\*/|-->|\"\"\"|'''|[\"`<{|]|(?<!\w)'|'(?!\w)|\((?=[^)\n]*(?:@|://))|https?://|[\w.+-]+@[\w-]+\.")
HEAD_LINE = r"(?m:^[ \t]*(?:@licen[cs]e[ \t]*:?|(?i:licen[cs]e)[ \t]*:|__license__[ \t]*=[ \t]*[\"'])[ \t]*(?P<head>[A-Z0-9][^\n\"'`<>{}()*]{0,60}))"
RELEASED = r"\b(?:released|distributed)\s+under\s+(?:[\w.,-]+\s+){0,5}?(?:(?<!the\s)licen[cs]es?|\w*GPL|MIT|BSD|ISC|MPL|Apache)\b"
LICENCES = re.compile(
    HEAD_LINE + r"|SPDX-License-Identifier:[ \t]*(?P<spdx>[\w.+-]+(?:[ \t]+(?:OR|AND|WITH)[ \t]+[\w.+-]+)*)"
    r"|(?i:(?P<phrase>GNU\s+(?:(?:Affero|Lesser|Library)\s+)?General\s+Public\s+Licen[cs]e|\b[AL]?GPL[-, ]{0,2}(?:v|version)?[ .]?[23](?:\.[01])?\b|Mozilla\s+Public\s+Licen[cs]e|Apache\s+Licen[cs]e"
    r"|Eclipse\s+Public\s+Licen[cs]e|\bMIT\s+Licen[cs]e|\bBSD(?:\s+[\w-]+)?\s+Licen[cs]e|Business\s+Source\s+Licen[cs]e|Server\s+Side\s+Public\s+Licen[cs]e|Commons\s+Clause|Creative\s+Commons|\bCC[- ]BY(?:-[A-Z]{2})*\b"
    r"|Permission\s+is\s+hereby\s+granted,\s+free\s+of\s+charge|Redistribution\s+and\s+use\s+in\s+source\s+and\s+binary\s+forms|all\s+rights\s+reserved"
    r"|licen[cs]ed\s+under\s+(?:the\s+)?[\w.-]+|" + RELEASED + "))"
)
REMARK = re.compile(r"[#*/;%@_]|--")
KNOWN = re.compile(r"(?i)\b(?:MIT|ISC|BSD|Apache|[AL]?GPL(?:v?\d[\w.]*)?|MPL|EPL|EUPL|CDDL|SSPL|BUSL|CC0|CC[- ]BY|OFL|PSF|zlib|unlicen[cs]e|WTFPL|artistic|boost|public|proprietary)\b")
DECLARED = re.compile(r"(?m)(?:^|[{,])[ \t]*\"?licen[cs]es?\"?[ \t]*[=:][ \t]*(\"[^\"\n]*\"|'[^'\n]*'|\[[^\]\n]*\]?|\{[^}\n]*\}?|[^,\n]*)|(License :: [^\"'\n]*)")
GRANTS = re.compile(
    r"SPDX-License-Identifier:[ \t]*(?P<spdx>[\w.+-]+)|(?i:(?P<phrase>Permission\s+is\s+hereby\s+granted,\s+free\s+of\s+charge"
    r"|Redistribution\s+and\s+use\s+in\s+source\s+and\s+binary\s+forms|all\s+rights\s+reserved|licen[cs]ed\s+under\s+(?:the\s+)?[\w.-]+(?:[ \t]+[\w.-]+){0,3}"
    r"|\bCC[- ]BY(?:-[A-Z]{2})*\b|Creative\s+Commons|" + RELEASED + "))"
)
TAKEN = re.compile(
    r"(?i)\b(?:copied|adapted|ported|borrowed|lifted|stolen|vendored|forked)\s+(?:(?:directly|verbatim|partly|mostly|largely|over)\s+)?from\s+[^\n]{2,80}"
    r"|@generated\b[^\n]{0,60}|\bDO NOT EDIT\b"
)
TAKEN_WITH_ADDRESS = re.compile(
    r"(?i)\b(?:(?:copied|adapted|ported|borrowed|lifted|stolen|vendored|forked|taken|derived|translated)\s+(?:\w+\s+){0,3}?from|based\s+on|inspired\s+by|source:|credits?:?)"
    r"[^\n]{0,80}?https?://[^\s)\"'<>]+"
)

ADDRESS = re.compile(r"(?i)(?:\b(?:https?|wss?|ftp):|(?<=[\"'`(=])|(?<=\d[xw],[ ]))//(?P<rest>[^\s\"'`<>\\,;]+)")
HOST = re.compile(r"(?i)(?:[\w-]+\.)+[^\W\d_][\w-]+|(?:\d{1,3}\.){3}\d{1,3}|\[[0-9a-f:]+\]")
RESERVED = re.compile(r"(?i)\W*all rights reserved\W*")
NO_HOST = re.compile(r"(?i)(?:.*\.)?(?:example|test|invalid|localhost|local|internal|localdomain|home\.arpa|example\.(?:com|org|net))|www\.w3\.org")
CODE_HOSTS = {
    "github.com", "raw.githubusercontent.com", "gist.github.com", "gist.githubusercontent.com", "gitlab.com", "bitbucket.org", "codeberg.org", "sourceforge.net", "sr.ht",
    "git.sr.ht", "stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com", "askubuntu.com", "codepen.io", "jsfiddle.net", "pastebin.com",
}
LOADS = re.compile(r"(?i)(?:\b(?:src|srcset|poster|action|data|href|xlink:href)\s*=\s*[\"']?|url\(\s*[\"']?|@import\s+[\"']?|!\[[^\]\n]*\]\()$")
DEFINED = re.compile(r"[ ]{0,3}\[([^\]\n]+)\]:[ \t]*<?")
SHOWN = re.compile(r"!\[([^\[\]\n]*)\](?:\[([^\[\]\n]*)\])?")
LINKS = re.compile(r"(?i)<a\s[^<>]*href\s*=\s*[\"']?$")
NAMESPACE = re.compile(r"(?i)\bxmlns(?::[\w-]+)?\s*=\s*[\"']$")
COMMENT = re.compile(r"\s*(?:#|//|/?\*|<!--|--|;|%)")
BEFORE = 200
LINE = 4000
EMBEDDED = re.compile(r"(?i)(?:(?P<quote>[\"'])|\b)data:(?P<mime>font/[\w+.-]+|application/(?:x-)?font[\w.-]*|image/[\w+.-]+)[;,](?P<data>(?(quote)(?:(?!(?P=quote))[^\n])*|[^)\"'\s]*))")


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
    return suffix(path) not in CODE_ENDS and (bool(LICENCE_FILE.fullmatch(place.name)) or place.parent.name.lower() in ("licenses", "licences"))


def own_licence(path: str) -> bool:
    return "/" not in path and bool(OWN_LICENCE.fullmatch(path))


def declared(text: str) -> str:
    """Returns:
        The licence fields of a manifest, "" when it has none.
    """
    return " ".join((field or classifier).strip(" \t\r,") for field, classifier in DECLARED.findall(text))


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
    return b"\0" in data[:SNIFFED] or data.startswith(b"%PDF-")


def holder(text: str) -> str:
    name = " ".join(HOLDER_END.split(text)[0].split()).strip(" .,;:-–*#/©")
    return name if any(char.isalnum() for char in name) else ""


def holders(text: str) -> list[tuple[int, str]]:
    """Returns:
        Offset and holder of every copyright line; a bare `(c)` or the word
        alone counts only with a year or a second sign beside it, or with a
        name behind it where such a line stands.
    """
    signed = {found.start(): found["holder"] for found in COPYRIGHT.finditer(text) if found["years"] or SIGNED.match(found[0])}
    bare = {found.end() - len(found[0].lstrip(" \t|–-")): found["holder"] for found in BARE.finditer(text)}
    return [(at, holder(named)) for at, named in sorted((bare | signed).items())]


def own_holders(licence: str) -> set[str]:
    """Args:
        licence: the project's own licence file. Only its first run of
            copyright lines names the project: what stands below other words
            belongs to others. The Free Software Foundation holds the text
            of the GNU licences, not the project.
    """
    names: set[str] = set()
    for line in filter(str.strip, licence.splitlines()):
        found = {name.casefold() for _, name in holders(line) if name and "free software foundation" not in name.casefold()}
        if names and not found and not RESERVED.fullmatch(line):
            break
        names |= found
    return names


def host_of(rest: str) -> str:
    """Args:
        rest: an address behind its `//`, perhaps with a placeholder in it.

    Returns:
        The host, `*.` before the fixed end of one with a placeholder, "" for
        none and for one no stranger answers on.
    """
    front = unquote(re.split(r"[/?#]", re.sub(r"\$?\{[^{}]*\}+|%s|%\(\w+\)s|<\w+>", "\0", rest))[0].rsplit("@", 1)[-1])
    known = [part.strip(".") for part in (front.rsplit("\0", 1)[-1], front.split("\0", 1)[0])]
    found = next(filter(None, map(HOST.match, known)), None)
    if not found or NO_HOST.fullmatch(found[0]):
        return ""
    try:
        if not ipaddress.ip_address(found[0].strip("[]")).is_global:
            return ""
    except ValueError:
        pass
    return ("*." if "\0" in front and found.string == known[0] else "") + found[0].lower()


def way(line: str, before: str, pictures: set[str]) -> str:
    """Args:
        line: the start of the line the address stands in.
        before: what stands right before the address.
        pictures: the names under which a document shows pictures.

    Returns:
        How the text uses the address, no more than its form tells: whether
        code calls the host has to be read in the line.
    """
    if LINKS.search(before):
        return "links to"
    defined = DEFINED.fullmatch(before)
    if LOADS.search(before) or (defined and defined[1].casefold() in pictures):
        return "loads"
    return "a comment names" if COMMENT.match(line) else "the code holds"


def pictured(document: str) -> set[str]:
    """Returns:
        The names in small letters under which it shows pictures whose address
        stands elsewhere.
    """
    return {(name or words).casefold() for words, name in SHOWN.findall(document)}


def addresses(text: str, prose: bool, places: set[str]) -> Iterator[tuple[int, str, str, str]]:
    """Args:
        prose: a document, where only what a page loads counts.
        places: host/owner/name of the project itself, which is not foreign.

    Yields:
        Offset, kind, key and detail of each address, the detail without a
        login or a query, which may hold a key. A code host counts as a
        source only with the path of a project behind it.
    """
    pictures = pictured(text) if prose else set()
    for found in ADDRESS.finditer(text):
        start = text.rfind("\n", max(0, found.start() - LINE), found.start()) + 1
        before = text[max(start, found.start() - BEFORE):found.start()]
        line = text[start:start + BEFORE] if found.start() - start < LINE else ""
        host, used = host_of(found["rest"][:BEFORE]), way(line, before, pictures)
        if not host or NAMESPACE.search(before) or (prose and used != "loads"):
            continue
        rest = found["rest"].rstrip(".,:)]}'\"")
        path = posixpath.normpath(re.split(r"[?#]", rest)[0].partition("/")[2]).lstrip("./")
        project = project_of(host.removeprefix("www."), path)
        if project not in places:
            yield (found.start(), "source", rest, f"{used} {host}/{path}") if project else (found.start(), "address", rest, f"{used} {host}")


def project_of(host: str, path: str) -> str:
    """Returns:
        host/owner/name on a host that holds code, "" for any other address.
    """
    named = re.match(r"[\w.-]+/[\w.-]+", path)
    coded = host in CODE_HOSTS or host.endswith(".stackexchange.com")
    return f"{host}/{named[0].removesuffix('.git').lower()}" if named and coded else ""


def stated(hit: re.Match[str], raw: str) -> bool:
    """Returns:
        Whether the words name a licence. A field of that name in code does
        so only with a known one; a remark can name any.
    """
    head = hit.groupdict().get("head")
    return not head or bool(REMARK.search(raw[hit.start():hit.start("head")]) or KNOWN.search(head))


def rights(text: str, raw: str, own: set[str], shape: re.Pattern[str]) -> Iterator[tuple[int, str, str, str]]:
    """Args:
        text: raw with blanks in place of the signs that begin a remark.

    Yields:
        Offset, kind, key and detail of each foreign copyright line and each
        licence phrase, also of one a comment breaks over two lines.
    """
    for at, name in holders(text):
        if name.casefold() not in own:
            yield at, "copyright", name.casefold(), name or "a holder without a name"
    for hit in (hit for hit in shape.finditer(text) if stated(hit, raw)):
        named = " ".join(next(filter(None, hit.groupdict().values())).split())
        yield hit.start(), "licence text", named.casefold(), named


def taken(text: str, prose: bool) -> Iterator[tuple[int, int, str]]:
    """Yields:
        Start, end and words of each note that says where something comes
        from; a document tells much of that sort, so there it needs an
        address.
    """
    over = 0
    hits = [(hit.start(), hit.end(), " ".join(hit[0].split())) for shape in ((TAKEN_WITH_ADDRESS,) if prose else (TAKEN_WITH_ADDRESS, TAKEN)) for hit in shape.finditer(text)]
    for start, end, words in sorted(hits, key=lambda hit: (hit[0], -hit[1])):
        if start >= over:
            yield start, end, words
            over = end


def noted(notes: list[tuple[int, int, str]], named: Iterable[tuple[int, str, str, str]]) -> Iterator[tuple[int, str, str, str]]:
    """Yields:
        The notes of an origin as marks, and the addresses outside of them.
    """
    yield from ((start, "source", words, words) for start, _, words in notes)
    starts = [start for start, _, _ in notes]
    for address in named:
        note = bisect_right(starts, address[0]) - 1
        if note < 0 or address[0] >= notes[note][1]:
            yield address


def embedded(text: str) -> Iterator[tuple[int, str, str, str]]:
    """Yields:
        Offset, kind, key and detail of each font and picture in the text
        itself; the detail ends with a sign that another one does not have.
    """
    for hit in EMBEDDED.finditer(text):
        about = f"embedded {hit['mime']} {hashlib.sha256(hit['data'].encode()).hexdigest()[:8]}"
        yield hit.start(), "font" if "font" in hit["mime"].lower() else "picture", about, about


def marks(path: str, text: str, own: set[str], places: set[str]) -> list[Mark]:
    """Args:
        own: the holders whose copyright lines are the project's own.
        places: host/owner/name of the project itself.

    Returns:
        The marks by line, each once per line; an address inside a note of
        its origin is part of that note.
    """
    name = PurePosixPath(path).name.lower()
    prose = suffix(path) in PROSE and name not in CODE_NAMES
    text = text.replace("\\/", "/")
    flat = LEADER.sub(lambda found: "\n" + " " * (len(found[0]) - 1), f"\n{text}")[1:]
    found = list(rights(flat, text, own, GRANTS if prose and not name.startswith("readme") else LICENCES))
    found += noted(list(taken(flat, prose)), addresses(text, prose, places))
    found += embedded(text)
    breaks = [at for at, char in enumerate(text) if char == "\n"]
    placed = {(kind, bisect_right(breaks, at) + 1, key): detail for at, kind, key, detail in sorted(found)}
    return [Mark(kind, line, key, detail) for (kind, line, key), detail in placed.items()]
