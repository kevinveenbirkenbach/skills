"""The pictures of a deck, named by their role and proved by their sum."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from comic.content import Stop

KINDS = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".avif": "image/avif", ".gif": "image/gif"}
WEBP_MOVES = 2
MADE_BY_AI = "https://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"


def found(folder: Path, digest: str) -> Path | None:
    """Returns:
        The file `<digest>.<kind>` of the folder, None without one; Stop when
        it holds something else than its name says.
    """
    path = next((path for kind in KINDS if (path := folder / f"{digest}{kind}").is_file()), None)
    if path is not None and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise Stop(f"{path.name}: the picture does not have the sum its name gives")
    return path


def moves(path: Path) -> bool:
    """Returns:
        Whether the picture moves, as the head of its file says; every GIF
        counts as one that does.
    """
    data = path.read_bytes()
    found = {
        ".gif": True,
        ".webp": data[12:16] == b"VP8X" and bool(int.from_bytes(data[20:21], "big") & WEBP_MOVES),
        ".png": b"acTL" in data.partition(b"IDAT")[0],
        ".avif": b"avis" in data[8:int.from_bytes(data[:4], "big")],
    }
    return path.suffix in found and found[path.suffix]


def source(path: Path) -> str:
    return f'url("data:{KINDS[path.suffix]};base64,{base64.b64encode(path.read_bytes()).decode()}")'


def rule(role: str, entry: dict, folder: Path | None) -> str | None:
    """Args:
        entry: the picture of the role: its sum, None while nobody named it,
            and for a moving one the sum of its still.

    Returns:
        The style that draws it, None when there is no such picture. Who asked
        for less motion gets the still one, and so does the print.
    """
    path = found(folder, entry["sum"]) if folder is not None and entry["sum"] else None
    if path is None:
        return None
    drawn = f".picture-{role} {{ background-image: {source(path)}; }}"
    if not moves(path):
        return drawn
    still = found(folder, entry["still"]) if entry.get("still") else None
    if still is None or moves(still):
        raise Stop(f"picture {role}: it moves, so it needs a still one for everybody who switched motion off")
    return f"{drawn}\n@media print, (prefers-reduced-motion: reduce) {{ .picture-{role} {{ background-image: {source(still)}; }} }}"


def styles(pictures: dict, roles: list[str], folder: Path | None) -> dict[str, str]:
    """Args:
        pictures: per role its entry.
        roles: the roles the deck uses.
        folder: the folder of the pictures, None without one.

    Returns:
        Per role whose picture is there its rule(), each picture once however
        many slides show it.
    """
    if folder is not None and not folder.is_dir():
        raise Stop(f"{folder}: no folder of pictures")
    rules = {role: rule(role, pictures[role], folder) for role in roles if role in pictures}
    return {role: text for role, text in rules.items() if text is not None}
