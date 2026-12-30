"""Returns:
    leaks(text): what a text may not hold before it goes where strangers
    read it, keys and personal data, each by its place and never by its
    value. The sender on the laptop and the tool of a cloud agent both load
    this file, so both refuse the same.
"""

from __future__ import annotations

import importlib.util
import ipaddress
import re
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

PLACES = 5
SHAPES = {"token-prefix": "a token", "aws-key-id": "an access key", "private-key": "a private key", "jwt": "a token", "url-login": "a login in an address"}
VALUE = r"[\"'`]?\s*[:=]\s*[\"'`]?([^\s\"'`$<{*\[%]"
# Exception: MEDUSA-MM-SCAN-060 takes the third ending, written out, for the name of an attack.
PASSWORD = re.compile(rf"(?i)(?<![a-z])(?:pass(?:word|wd|phr.se|wort)?|kennwort|pwd|pw)s?{VALUE}[^\s\"'`]{{3,}})")
SECRET = re.compile(rf"(?i)(?<![a-z])(?:secret|token|api[_-]?key|credential)s?{VALUE}[^\s\"'`]{{5,}})")
PIN = re.compile(r"(?i)(?<![a-z])pin\s*[:=]\s*(\d{4,})")
NO_VALUE = frozenset({"required", "missing", "needed", "none", "null", "empty", "unset", "wrong", "expired", "rotated", "changed", "false", "true", "fehlt", "leer", "falsch", "n\u00f6tig"})
PLAIN = "-._/:,;()[]{}<>"
MAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]+@(?:[\w-]+\.)+[^\W\d_]{2,}")
NOBODY = re.compile(r"(?i)(?:git|no-?reply)@.*|.*@users\.noreply\.github\.com")
IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\w|\.\d)")
IPV6 = re.compile(r"(?<![0-9A-Za-z.:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![0-9A-Za-z:])")
HOME = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7", "fe80::/10")))
HOME_NAME = re.compile(r"(?i)\b[a-z0-9-]{1,63}\.(?:local|localdomain|lan|internal|intranet|home|home\.arpa|fritz\.box)\b(?![\w(-]|\.\w)")
SESSION = re.compile(r"https://claude\.ai/code/session_01[A-Za-z0-9]{22}(?![\w-])")
COMMIT = re.compile(r"(https?://[^\s\"'<>]{1,500}?[?&]rev=)([0-9a-f]{40})(?![\w-])")

Place = tuple[int, int, str]


def shapes() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_leak_shapes", Path(__file__).with_name("leaks.py"))
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def mixed(word: str) -> bool:
    return len({"letter" if char.isalpha() else "digit" if char.isdigit() else "sign" for char in word if char not in PLAIN}) > 1


def reachable(word: str) -> str:
    """Returns:
        What an address tells strangers, "" for one that is none, for this
        machine itself and for the ones reserved for examples.
    """
    try:
        address = ipaddress.ip_address(word)
    except ValueError:
        return ""
    if any(address in network for network in HOME if network.version == address.version):
        return "a private network address"
    return "an address on the internet" if address.is_global else ""


def valued(line: str) -> Iterator[Place]:
    yield from ((*found.span(1), "a password") for found in PASSWORD.finditer(line) if found[1].strip(PLAIN).lower() not in NO_VALUE)
    yield from ((*found.span(1), "a password") for found in SECRET.finditer(line) if mixed(found[1]))
    yield from ((*found.span(1), "a PIN") for found in PIN.finditer(line))


def keys(line: str, known: ModuleType) -> Iterator[Place]:
    for name, shape in known.SHAPES.items():
        yield from ((*found.span(), SHAPES[name]) for found in shape.finditer(line))
    yield from ((*found.span(), "what looks like a key") for found in known.WORD.finditer(line) if known.random_word(found[0]))
    yield from valued(line)


def personal(line: str) -> Iterator[Place]:
    yield from ((*found.span(), "a mail address") for found in MAIL.finditer(line) if not NOBODY.fullmatch(found[0]))
    yield from ((*found.span(), kind) for shape in (IPV4, IPV6) for found in shape.finditer(line) if (kind := reachable(found[0])))
    yield from ((*found.span(), "a name of the home network") for found in HOME_NAME.finditer(line))


def blank(found: re.Match) -> str:
    return " " * len(found[0])


def places(line: str, known: ModuleType) -> list[Place]:
    """Returns:
        Start, end and kind of everything in the line no public text may
        hold, each once and in its order. A session is private until its
        owner shares it, so the id in its link is no key; nor is the commit
        an http address pins.
    """
    open_part = COMMIT.sub(lambda found: found[1] + " " * len(found[2]), SESSION.sub(blank, line))
    return sorted({*keys(open_part, known), *personal(open_part)})


def leaks(text: str) -> list[str]:
    """Returns:
        The first PLACES of a secret or personal data in text, as "line 3,
        characters 14 to 52: a mail address", never with the value.
    """
    known = shapes()
    found = [f"line {number}, characters {start + 1} to {end}: {kind}" for number, line in enumerate(text.split("\n"), 1) for start, end, kind in places(line, known)]
    return found[:PLACES]
