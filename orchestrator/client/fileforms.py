"""Args:
    path: the path of a changed file.
    side: its mode and object id before or after the change.

Returns:
    opaque: whether a side ships as a binary note instead of a patch;
        binary_note: that note; never_globs: the never-diff list in force.
    escaped: the text every other side reads as.
    external: whether a checkout writes or runs something else than the side
        records.
"""

from __future__ import annotations

import codecs
import json
import os
import re
import stat

import hub_limits
from accounthome import council_root
from plumbing import Contents, Side

NEVER_BYTES = 64 << 10
LFS_POINTER = b"version https://git-lfs"
EXTERNAL_ATTRIBUTE = re.compile(r"(?<![\w-])(?:filter|working-tree-encoding)\b")
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f⟨⟩\udc80-\udcff]")


def binary_note(size: int, digest: str, status: str) -> str:
    return f"binary {hub_limits.BINARY_CHANGES[status]}, {size} bytes, sha256 {digest}"


def escaped(data: bytes) -> str:
    """Returns:
        data as UTF-8 text, every control character but tab and newline
        written as <U+XXXX> and every byte that is no UTF-8 as <0xXX>, in
        angle brackets U+27E8 and U+27E9, so no byte hides in a shown patch.
    """
    return CONTROL.sub(lambda hit: f"⟨U+{ord(hit[0]):04X}⟩" if ord(hit[0]) < 0xDC00 else f"⟨0x{ord(hit[0]) - 0xDC00:02X}⟩", data.decode("utf-8", "surrogateescape"))


def opaque(path: str, side: tuple[str, str], head: bytes, never: tuple[str, ...]) -> bool:
    """Args:
        path: the path as the diff shows it.
        never: the never-diff list in force (never_globs()).

    Returns:
        Whether the side ships opaque: mode OPAQUE_MODE, no "#!" prefix,
        a head that is not textual(), a path never lists and, for a kind of
        hub_limits.OPAQUE, its magic bytes.
    """
    kinds = hub_limits.OPAQUE.get(hub_limits.extension(path))
    magic = kinds is None or any(all(head[at : at + len(magic)] == magic for at, magic in kind) for kind in kinds)
    return side[0] == hub_limits.OPAQUE_MODE and not head.startswith(b"#!") and magic and not textual(head) and hub_limits.never_listed(path, never)


def never_globs() -> tuple[str, ...]:
    """Returns:
        The never-diff list the hub mirrors into hub_limits.NEVER_FILE of
        council_root(); hub_limits.NEVER_DIFF while that file is missing, a
        link, no regular file, over NEVER_BYTES or no never-diff list
        (hub_limits.never_problem()). Peers can write the council, so the
        hub checks every opaque entry against its own list and approval.py
        recomputes the diff under the list it reads then: a planted list
        only fails a request or a grant, it never hides a patch.
    """
    try:
        handle = os.open(council_root() / hub_limits.NEVER_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return hub_limits.NEVER_DIFF
    with os.fdopen(handle, "rb") as file:
        raw = file.read(NEVER_BYTES + 1) if stat.S_ISREG(os.fstat(handle).st_mode) else b""
    try:
        found = json.loads(raw) if 0 < len(raw) <= NEVER_BYTES else None
    except ValueError:
        return hub_limits.NEVER_DIFF
    return tuple(found) if hub_limits.never_problem(found) is None else hub_limits.NEVER_DIFF


def textual(head: bytes) -> bool:
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)
    except UnicodeDecodeError:
        return False
    return b"\0" not in head


def external(path: str, side: Side, contents: Contents, lines: list[str]) -> bool:
    """Args:
        side: the path's new side, None when the commit deletes it.
        lines: its patch lines as path_entry() shows them.

    Returns:
        Whether what the commit records for path is not what a checkout
        writes or runs: a Git LFS pointer, a .lfsconfig, or a
        .gitattributes whose patch adds a filter= or working-tree-encoding
        line.
    """
    name = path.rsplit("/", 1)[-1]
    pointer = side is not None and (contents.get(side[1]) or b"").startswith(LFS_POINTER)
    attributes = name == ".gitattributes" and any(line.startswith("+") and EXTERNAL_ATTRIBUTE.search(line) for line in lines)
    return pointer or name == ".lfsconfig" or attributes
