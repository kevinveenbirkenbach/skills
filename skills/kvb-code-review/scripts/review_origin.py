"""Which lenses of a review were read in the cloud (requirement 530).

Attributes:
    ORIGINS: the store section that says where a lens result came from: under
        the key the result has in files or diffs, {"place": CLOUD, "sender",
        "receipt"}, written after the result by whoever takes a receipt in.
        A result judged here later is newer and counts as read here.
    CLOUDS: the section that names, under the tree a stamp is for, its head
        and the lenses read in the cloud; the hub shows them on the card.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import review_store

if TYPE_CHECKING:
    import sqlite3

ORIGINS, CLOUDS = "origins", "clouds"
CLOUD = "cloud"


def from_cloud(connection: sqlite3.Connection, item: dict) -> bool:
    """Args:
        item: the lens of a review.state().

    Returns:
        Whether a result this review counts came from the cloud.
    """
    whole = item["lens"].scope != "file"
    keys = [item["key"]] if whole else [key for part, key in item["keys"].items() if part not in item["due"]]
    origins = review_store.fetched(connection, ORIGINS, keys)
    results = review_store.fetched(connection, "diffs" if whole else "files", origins)
    return any(origins[key]["value"]["place"] == CLOUD and origins[key]["at"] >= result["at"] for key, result in results.items())


def noted(found: dict, tree: str) -> None:
    """Args:
        found: the review.state() the tree was stamped for.
        tree: the stamped tree.
    """
    with review_store.opened() as connection:
        names = [item["lens"].name for item in found["lenses"] if from_cloud(connection, item)]
        review_store.written(connection, CLOUDS, [(tree, {"head": found["scope"].head, "lenses": names}, None)])
