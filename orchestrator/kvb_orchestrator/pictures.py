from __future__ import annotations

import hashlib
from pathlib import Path

from .errors import Missing, ToolError
from .fields import bounded, expect, visible
from .picturebytes import cleaned
from .records import write_atomic
from .sharedfiles import shared_bytes

BYTES_LIMIT = 2 * 1024 * 1024
PIXEL_LIMIT = 50_000_000
PICTURE_CAP = 12
WORDS_LIMIT = 300
PATH_LIMIT = 4096
PICTURE_FIELDS = ("path", "text")
SUFFIX = ".decision-picture-{}"
SUFFIXES = tuple(SUFFIX.format(number) for number in range(1, PICTURE_CAP + 1))


def picture_of(folder: Path, raw: object, option: str) -> tuple[dict, bytes]:
    """Args:
        folder: the one folder agents share files with the hub in.
        raw: {"path", "text"} of one picture, text saying what it shows.
        option: the label of the option it belongs to, "" for the card.

    Returns:
        What the card keeps of it (option, text, type, width, height, bytes
        and sha256 of the copy) and the copy itself, cleaned().
    """
    if not isinstance(raw, dict):
        raise ToolError("every picture must be an object with path and text")
    expect(raw, PICTURE_FIELDS)
    name = bounded(raw, "path", PATH_LIMIT)
    text = " ".join(bounded(raw, "text", WORDS_LIMIT).split())
    visible({"path": name, "text": text})
    if not text:
        raise ToolError(f"picture {name} needs a text that says what it shows")
    found = cleaned(shared_bytes(folder, name, "picture", BYTES_LIMIT), f"picture {name}")
    if found.width * found.height > PIXEL_LIMIT:
        raise ToolError(f"picture {name} has {found.width} x {found.height} pixels, the limit is {PIXEL_LIMIT} in all")
    entry = {"option": option, "text": text, "type": found.type, "width": found.width, "height": found.height, "bytes": len(found.data), "sha256": hashlib.sha256(found.data).hexdigest()}
    return entry, found.data


def without_pictures(holder: object) -> object:
    return {key: value for key, value in holder.items() if key != "pictures"} if isinstance(holder, dict) else holder


def asked_pictures(arguments: dict) -> list[tuple[str, object]]:
    """Args:
        arguments: as taken() takes them.

    Returns:
        (option label, one raw picture) of each picture in the order of
        taken(), "" as the label of those of the card.
    """
    options = arguments["options"] if isinstance(arguments.get("options"), list) else []
    holders = [("", arguments), *((str(option.get("label", "")).strip(), option) for option in options if isinstance(option, dict))]
    listed = [(label, holder["pictures"]) for label, holder in holders if "pictures" in holder]
    if not all(isinstance(raw, list) for _, raw in listed):
        raise ToolError("pictures must be a list of objects with path and text")
    return [(label, one) for label, raw in listed for one in raw]


def taken(folder: Path, arguments: dict) -> tuple[dict, list[tuple[dict, bytes]]]:
    """Args:
        folder: as picture_of() takes it.
        arguments: of a decision_request; the card and each option may hold
            pictures, a list of {"path", "text"}.

    Returns:
        The arguments without any pictures and every picture as picture_of()
        reads it, numbered from 1 as n: those of the card first, then those
        of each option in its order.
    """
    asked = asked_pictures(arguments)
    if len(asked) > PICTURE_CAP:
        raise ToolError(f"a card holds at most {PICTURE_CAP} pictures, this one has {len(asked)}")
    found = [picture_of(folder, raw, label) for label, raw in asked]
    bare = without_pictures(arguments)
    if isinstance(bare.get("options"), list):
        bare["options"] = [without_pictures(option) for option in bare["options"]]
    return bare, [({"n": number, **entry}, data) for number, (entry, data) in enumerate(found, 1)]


def shown_on(decision: dict) -> dict:
    """Args:
        decision: a decision as the hub stores it.

    Returns:
        {"pictures"} for its card, each entry with the src the hub serves its
        copy under (Pictures.picture()); {} for a decision without any.
    """
    entries = decision.get("pictures", [])
    return {"pictures": [{**entry, "src": f"/api/pictures/{decision['id']}/{entry['n']}"} for entry in entries]} if entries else {}


def store(folder: Path, decision_id: str, found: list[tuple[dict, bytes]]) -> None:
    for entry, data in found:
        write_atomic(folder / f"{decision_id}{SUFFIX.format(entry['n'])}", data)


class Pictures:
    def picture(self, decision_id: str, number: int) -> tuple[str, bytes]:
        """Args:
            decision_id: the decision whose card shows it.
            number: its n.

        Returns:
            (content type, bytes) of the copy the hub made when the card was
            sent.

        Raises:
            Missing for an unknown one, for one that left the store and for a
            copy whose sha256 is no longer the one the card was sent with.
        """
        record = self.decisions.get(decision_id)
        entry = next((entry for entry in (record or {}).get("pictures", []) if entry["n"] == number), None)
        try:
            data = (self.reviews.pages / f"{decision_id}{SUFFIX.format(number)}").read_bytes() if entry else b""
        except OSError:
            entry = None
        if entry is None or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise Missing(decision_id)
        return entry["type"], data
