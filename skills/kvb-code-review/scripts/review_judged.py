from __future__ import annotations

from typing import TYPE_CHECKING

import review_files
import review_lenses
import review_store

if TYPE_CHECKING:
    from collections.abc import Callable

STALE = "the change moved since the brief of this lens was printed, or none was: print review.py brief again and judge what it lists"


def due(item: dict) -> list[str]:
    """Returns:
        The store key of every part the lens still has to judge.
    """
    return [item["keys"][part] for part in item["due"]] if item["lens"].scope == "file" else [item["key"]]


def told(item: dict) -> None:
    """Args:
        item: the lens of a state() whose brief is printed now; kept()
            takes answers for these parts at this level only.
    """
    with review_store.opened() as connection:
        review_store.written(connection, "briefs", [(key, item["required"], None) for key in due(item)])


def kept(item: dict, entries: list[dict], flagged: Callable[[dict], str]) -> None:
    """Args:
        item: the lens of a state() as it is now.
        entries: the findings its judge gave.
        flagged: says of a finding the text of its line, "" for none.

    Raises:
        ValueError: a part due now stood in no brief of this level, so no
            judge read it that closely; a harness skill reads the target itself and gets no brief.
    """
    keys = due(item)
    with review_store.opened() as connection:
        printed = review_store.fetched(connection, "briefs", keys)
        if not item["lens"].name.startswith(review_lenses.HARNESS) and any(key not in printed or printed[key]["value"] != item["required"] for key in keys):
            raise ValueError(STALE)
        if item["lens"].scope == "file":
            review_store.written(connection, "files", review_files.rows(item, entries, flagged))
        else:
            review_store.written(connection, "diffs", [(item["key"], {"findings": entries}, item["required"])])
