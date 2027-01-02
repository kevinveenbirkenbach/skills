"""
Args:
    data: the bytes of an SVG.

Returns:
    judged: {type, moving} of an SVG a card may draw, {reason} of one whose
        text it shows alone.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple
from xml.parsers import expat

from .signed import imageparts

PARTS = 20_000
SIGNS = 4_000_000
LETTERS = 200_000
DASHES = 100
FILTERS = 400
DEPTH = 100
CHAIN = 4
STOPS = 32
MATCHES = 20_000_000
ENCODINGS = frozenset({"utf-8", "us-ascii", "iso-8859-1"})
ENTITY = re.compile(rb"&(?!amp;|lt;|gt;|quot;|apos;)[^#\s&;]+;")
KEY = r"#([A-Za-z0-9_.:-]+)"
FRAGMENT = re.compile(KEY)
REFERENCE = re.compile(rf"""url\(\s*(["']?){KEY}\1\s*\)""", re.IGNORECASE)
WEB = re.compile(r"https?://[!-~]+", re.IGNORECASE)
FUNCTION = re.compile(r"(?<![\w-])([\w-]+)\(")
FUNCTIONS = frozenset({"rgb", "rgba", "hsl", "hsla", "matrix", "translate", "translatex", "translatey", "scale", "scalex", "scaley", "rotate", "skewx", "skewy", "cubic-bezier", "steps", "not", "is", "where", "nth-child", "nth-of-type", "local", "format"})
SHEET = re.compile(r"inherit|@import|\\|\ball\s*:", re.IGNORECASE)
STYLE = re.compile(r"/\*|[{\\]")
MOVES = re.compile(r"animation|@keyframes", re.IGNORECASE)
PRESSED = re.compile(r"[\x00-\x20]")
EDGES = "".join(map(chr, range(0x21)))
PAGES = "www.w3.org/1999/xhtml"
MOVING = frozenset({"animate", "animateColor", "animateMotion", "animateTransform", "discard", "set"})
LINKS = MOVING | {"a"}
GRADIENTS = frozenset({"linearGradient", "radialGradient"})
SHAPES = frozenset({"path", "line", "polyline", "polygon"})
EFFECTS = frozenset({"feOffset", "feGaussianBlur", "feDropShadow", "feFlood", "feBlend", "feComposite", "feColorMatrix", "feComponentTransfer", "feFuncR", "feFuncG", "feFuncB", "feFuncA", "feMerge", "feMergeNode"})
PAINTS = frozenset({"fill", "stroke"})
ENDS = frozenset({"marker-start", "marker-end"})
DRAWS = frozenset({"mask", "clip-path", "filter"}) | ENDS
DASHED = "stroke-dasharray"
ALL = "all"
STILL = DRAWS | {ALL, "href", "style", "class", DASHED}
UNSET = frozenset({"", "none"})
BROKEN = "it is no well-formed SVG in UTF-8"
DECLARES = "it declares names of its own before the drawing"
EMBEDS = "it embeds another file"
STYLED = "its style may name parts of the drawing"
NESTED = "its parts lie in or name each other over {} deep"
SLOW = "it holds a filter that may take a browser long"
BLENDED = "a gradient of it has more than the {} colours a card shows"
FILTERED = "it draws more filters than the {} a card shows"
DOTTED = "it draws more dashed lines than the {} a card shows"
MANY = "it draws more than the {} parts a card shows"
LONG = "it draws more than the {} characters a card shows"
WORDY = "it draws more than the {} letters a card shows"
MATCHED = "its style takes too long to read"
REFUSED = {"foreignObject": "it holds a page of its own (foreignObject)", "pattern": "it fills shapes with a pattern"}


class Withheld(Exception):
    pass


class Cost(NamedTuple):
    parts: int
    signs: int
    letters: int
    dashes: int
    filters: int
    chain: int

    def plus(self, other: Cost, times: int) -> Cost:
        return Cost(*(one + times * more for one, more in zip(self, other, strict=True)))._replace(chain=max(self.chain, other.chain))

    def most(self, other: Cost) -> Cost:
        return Cost(*map(max, self, other))


NOTHING = Cost(0, 0, 0, 0, 0, 0)


@dataclass(slots=True, eq=False)
class Part:
    """Args:
        own: what it draws itself, without the named parts below it.
        kids: the named parts below it.
        draws: how often it draws a part of a name; True beside the name for
            a copy whose lines are dashed.
        total: what it draws in all, None until counted.
    """

    own: Cost = NOTHING
    kids: list[Part] = field(default_factory=list)
    draws: Counter[tuple[str, bool]] = field(default_factory=Counter)
    total: Cost | None = None


class Element(NamedTuple):
    local: str
    part: Part
    dashed: bool
    at: int


def functions(value: str) -> None:
    """Raises:
        Withheld: a style calls a function that is not on the short list.
    """
    if any(name.lower() not in FUNCTIONS for name in FUNCTION.findall(value)):
        raise Withheld(STYLED)


def declared(value: str) -> list[tuple[str, str]]:
    """Returns:
        The property and the value of each part of a style attribute.
    """
    if STYLE.search(value):
        raise Withheld(STYLED)
    pairs = [part.partition(":")[::2] for part in value.split(";")]
    for name, said in pairs:
        functions(REFERENCE.sub("", said) if name.strip().lower() in PAINTS | DRAWS else said)
    return [(name.strip().lower(), said) for name, said in pairs]


def unsure(local: str, name: str, value: str) -> bool:
    """Returns:
        Whether a browser may draw a part by the value that drawn() does not
        see, or more often than once.
    """
    if name in DRAWS:
        return not REFERENCE.fullmatch(value) or (name in ENDS and local not in SHAPES)
    return name == ALL or "url(" in value.lower()


def drawn(local: str, name: str, value: str) -> list[str]:
    """Args:
        local: the element.
        name: an attribute or a property of its style.
        value: what it says.

    Returns:
        The name of the part the element draws by it.

    Raises:
        Withheld: a browser may read another name than this check, or draw
            the part more than once.
    """
    said = value.strip()
    if name in PAINTS or said.lower() in UNSET:
        return []
    if unsure(local, name, said):
        raise Withheld(STYLED)
    return [found[2] for found in REFERENCE.finditer(said)]


def linked(local: str, value: str) -> list[str]:
    said = value.strip(EDGES)
    if local in LINKS or "#" not in said or WEB.fullmatch(said):
        return []
    found = FRAGMENT.fullmatch(said)
    if not found:
        raise Withheld(STYLED)
    return [found[1]]


class Reading:
    def __init__(self) -> None:
        self.root = Part()
        self.open = [Element("", self.root, False, 0)]
        self.names: defaultdict[str, list[Part]] = defaultdict(list)
        self.largest: dict[str, Cost] = {}
        self.count = 0
        self.style: list[str] = []
        self.moving = self.typed = False

    def prolog(self, _version: str, encoding: str | None, _standalone: int) -> None:
        if encoding is not None and encoding.lower() not in ENCODINGS:
            raise Withheld(BROKEN)

    def doctype(self, _name: str, _system: str | None, _public: str | None, own: int) -> None:
        if own:
            raise Withheld(DECLARES)
        self.typed = True

    def instruction(self, target: str, _data: str) -> None:
        if target == "xml-stylesheet":
            raise Withheld(EMBEDS)

    def started(self, tag: str, given: dict[str, str]) -> None:
        local, above = tag.rpartition(":")[2], self.open[-1]
        self.count += 1
        self.fits(local)
        self.moving |= local in MOVING
        draws, dashes = [], above.dashed
        for name, value in given.items():
            for one, said in self.said(local, name, value):
                draws += linked(local, said) if one == "href" else drawn(local, one, said)
                dashes = said.strip().lower() not in UNSET if one == DASHED else dashes
        part = self.part_of(given, above.part)
        part.own = part.own.plus(NOTHING._replace(parts=1, signs=sum(map(len, given.values())), dashes=int(dashes), filters=int(local in EFFECTS)), 1)
        part.draws.update((key, dashes) for key in draws)
        self.open.append(Element(local, part, dashes, self.count))

    def fits(self, local: str) -> None:
        """Raises:
            Withheld: the element is none a card shows, or one too many.
        """
        if local in REFUSED:
            raise Withheld(REFUSED[local])
        if self.count > PARTS:
            raise Withheld(MANY.format(PARTS))
        if len(self.open) > DEPTH:
            raise Withheld(NESTED.format(DEPTH))
        if local.startswith("fe") and local not in EFFECTS:
            raise Withheld(SLOW)

    def part_of(self, given: dict[str, str], above: Part) -> Part:
        keys = {given[name] for name in ("id", "xml:id") if name in given}
        if not keys:
            return above
        part = Part()
        above.kids.append(part)
        for key in keys:
            self.names[key].append(part)
        return part

    def said(self, local: str, name: str, value: str) -> list[tuple[str, str]]:
        """Returns:
            The properties an attribute sets, one of a foreign name none.
        """
        if "data:" in PRESSED.sub("", value).lower() or PAGES in value:
            raise Withheld(EMBEDS)
        if name.rpartition(":")[2] == "href":
            return [("href", value)]
        if ":" in name:
            return []
        if local in MOVING and name == "attributeName" and value.strip().rpartition(":")[2].lower() in STILL:
            raise Withheld(STYLED)
        if name != "style":
            return [(name, value)]
        self.moving |= MOVES.search(value) is not None
        return declared(value)

    def text(self, value: str) -> None:
        local, part, *_ = self.open[-1]
        part.own = part.own.plus(NOTHING._replace(signs=len(value), letters=len(value.strip())), 1)
        if local == "style":
            self.style.append(value)

    def ended(self, _tag: str) -> None:
        local, _, _, at = self.open.pop()
        if local in GRADIENTS and self.count - at > STOPS:
            raise Withheld(BLENDED.format(STOPS))

    def styled(self) -> bool:
        """Returns:
            Whether the style sheet dashes lines.

        Raises:
            Withheld: it may name a part, or takes the browser too long.
        """
        sheet = "".join(self.style)
        if SHEET.search(sheet) or "data:" in PRESSED.sub("", sheet).lower():
            raise Withheld(STYLED)
        if len(sheet) * self.count > MATCHES:
            raise Withheld(MATCHED)
        functions(sheet)
        self.moving |= MOVES.search(sheet) is not None
        return "dasharray" in sheet.lower()

    def total(self, part: Part, chain: int) -> Cost:
        """Args:
            part: the part to count.
            chain: how many parts draw one another down to it.
        """
        if part.total is None:
            found = part.own
            for kid in part.kids:
                found = found.plus(self.total(kid, chain), 1)
            for (key, dashed), times in part.draws.items():
                found = found.plus(self.named(key, dashed, chain + 1), times)
            part.total = found
        return part.total

    def named(self, key: str, dashed: bool, chain: int) -> Cost:
        if chain > CHAIN:
            raise Withheld(NESTED.format(CHAIN))
        if key not in self.largest:
            found = NOTHING
            for part in self.names.get(key, ()):
                found = found.most(self.total(part, chain))
            self.largest[key] = found
        found = self.largest[key]
        return found._replace(chain=found.chain + 1, dashes=found.parts if dashed else found.dashes)


def read(data: bytes) -> Reading:
    """Raises:
        Withheld: a card shows the text of the SVG alone.
    """
    reading, parser = Reading(), expat.ParserCreate()
    parser.buffer_text = True
    parser.XmlDeclHandler = reading.prolog
    parser.StartDoctypeDeclHandler = reading.doctype
    parser.ProcessingInstructionHandler = reading.instruction
    parser.StartElementHandler = reading.started
    parser.EndElementHandler = reading.ended
    parser.CharacterDataHandler = reading.text
    if b"\0" in data:
        raise Withheld(BROKEN)
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, ValueError, LookupError):
        raise Withheld(BROKEN) from None
    if reading.typed and ENTITY.search(data):
        raise Withheld(DECLARES)
    return reading


def bounded(reading: Reading) -> None:
    """Raises:
        Withheld: the drawing takes more of the browser than a card may.
    """
    dashed, cost = reading.styled(), reading.total(reading.root, 0)
    for found, most, reason in ((cost.parts, PARTS, MANY), (cost.signs, SIGNS, LONG), (cost.letters, LETTERS, WORDY), (cost.parts if dashed else cost.dashes, DASHES, DOTTED), (cost.filters, FILTERS, FILTERED), (cost.chain, CHAIN, NESTED)):
        if found > most:
            raise Withheld(reason.format(most))


def judged(data: bytes) -> dict:
    try:
        reading = read(data)
        bounded(reading)
    except Withheld as error:
        return {"reason": f"{error}, so only its text shows"}
    return {"type": imageparts.SVG_TYPE, "moving": reading.moving}
