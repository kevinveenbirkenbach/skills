from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

UNSEEN = ("Cc", "Cf", "Zl", "Zp")
DEFAULT_IGNORABLE = ((0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
IGNORABLE = frozenset(code for start, end in DEFAULT_IGNORABLE for code in range(start, end + 1))
EMOJI_TABLE = Path(__file__).with_name("emoji-variation.json")
HEX_CODE = re.compile(r"[0-9A-F]{4,6}")


def unseen(char: str) -> bool:
    """Returns:
        True for a character no prompt shows as itself: a category of UNSEEN,
        a space separator other than the space, or a code point of
        DEFAULT_IGNORABLE; page-reveal.js marks the same set.
    """
    category = unicodedata.category(char)
    return category in UNSEEN or (category == "Zs" and char != " ") or ord(char) in IGNORABLE


def emoji_base(code: int) -> bool:
    return 0x7F < code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF and not unseen(chr(code))


def variation_table(path: Path) -> frozenset[int]:
    """Args:
        path: the emoji variation table, a JSON object whose bases list the
            hex code points of emoji-variation-sequences.txt.

    Returns:
        The bases as code points.

    Raises:
        ValueError when bases is no list of hex strings, or names an ASCII
        code point, a surrogate or one unseen() names; like a missing file,
        this stops the module from loading, so no selector is ever accepted
        after an unchecked base.
    """
    bases = json.loads(path.read_text(encoding="utf-8"))["bases"]
    if not isinstance(bases, list) or not all(isinstance(code, str) and HEX_CODE.fullmatch(code) for code in bases):
        raise ValueError(f"{path}: bases must be a list of hex code points")
    codes = frozenset(int(code, 16) for code in bases)
    wrong = sorted(code for code in codes if not emoji_base(code))
    if wrong:
        raise ValueError(f"{path}: U+{wrong[0]:04X} is no visible non-ASCII emoji base")
    return codes


EMOJI_BASES = variation_table(EMOJI_TABLE)
