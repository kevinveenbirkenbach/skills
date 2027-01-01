"""The words every reader of a lens gets, and the keys their findings are kept under."""

from __future__ import annotations

import hashlib

ORDER = "Lens {lens} of kvb-code-review on {spec}; read-only: never edit, stage, commit or push."
CITE = "Sections you may cite (read only those a hunk touches, by file:line under {source}):"
ANSWER = ('Answer one JSON array and nothing else: per finding {"rule": "<file:line of the cited rule>", "severity": "critical|high|medium|low", '
          '"path": "<file>", "line": <number>, "message": "<one line>", "evidence": "<quote or command>"}; [] when nothing holds.')
LARGE = ("Large files, named and not quoted: read the lines you need with git cat-file blob <checksum> and what changed there with git diff {range} -- <file>. "
         "Their first lines:")
# Exception: until 2026-12-23 the key was the digest of SKILL.md, which no reader gets; readers of both these texts of it got the words of today.
EARLIER = {"35cf6caab9d68d0e": ("221fa9928397f785", "0ee8d33af7cad73c")}


def keys(rules: str) -> tuple[str, ...]:
    """Args:
        rules: the digest of the rules beside the words, empty for none.

    Returns:
        The key new findings get, then the earlier ones of readers who got
        the same words, so an edit of the skill text costs no reader.
    """
    words = hashlib.sha256(f"{ORDER}\n{CITE}\n{ANSWER}".encode()).hexdigest()[:16]
    return tuple(key + rules for key in (words, *EARLIER.get(words, ())))


def first(found: dict[str, dict], wanted: list[str]) -> dict | None:
    return next((found[key] for key in wanted if key in found), None)
