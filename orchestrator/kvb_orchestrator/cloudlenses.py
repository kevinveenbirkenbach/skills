"""Names on a card the lenses of its review that were read in the cloud (requirement 530)."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from . import datapages
from .reviewruns import RECORDS_READ, STORE, decoded

QUERY = "SELECT key, value, at FROM records WHERE section = 'clouds' ORDER BY at DESC LIMIT ?"
NAME = re.compile(r"[a-z][a-z0-9:_-]{0,39}")
NAMES = 20


def named(lenses: object) -> list[str]:
    """Returns:
        The lens names of one stored row; what has another form is left out,
        as every agent may write the store.
    """
    return [name for name in lenses if isinstance(name, str) and NAME.fullmatch(name)][:NAMES] if isinstance(lenses, list) else []


def read(council: Path) -> dict[str, list[str]]:
    """Args:
        council: the council directory that holds the review store.

    Returns:
        Per stamped tree, and per head it was stamped at, the lenses read in
        the cloud; {} while the store cannot be read.
    """
    if not (council / STORE).is_file():
        return {}
    try:
        with closing(datapages.connect(council / STORE)) as db:
            rows = decoded(db.execute(QUERY, (RECORDS_READ,)))
    except (sqlite3.Error, OSError):
        return {}
    found = {}
    for tree, value, _ in rows:
        if isinstance(value, dict):
            for commit in (tree, str(value.get("head"))):
                found.setdefault(commit, named(value.get("lenses")))
    return found


def with_lenses(cards: list[dict], council: Path) -> list[dict]:
    """Args:
        cards: the Match cards, with the heads each would send or merge.
        council: the council directory that holds the review store.

    Returns:
        The cards, cloud_lenses on each whose commit, or the commits it
        sends or merges, had lenses read in the cloud.
    """
    clouds = {commit: lenses for commit, lenses in read(council).items() if lenses}
    if not clouds:
        return cards
    shown = []
    for card in cards:
        commits = [card["hash"]] if card["kind"] == "commit" else card.get("heads", [])
        names = sorted({name for commit in commits for name in clouds.get(commit, [])})
        shown.append({**card, "cloud_lenses": names} if names else card)
    return shown
