from __future__ import annotations

from typing import Protocol

MAIL = ("post", "newsletter")


class Keys(Protocol):
    def key(self, name: str, ts: float) -> str: ...


def mail_rows(rows: list[dict], readers: dict[float, dict], directory: Keys) -> list[dict] | None:
    """Args:
        rows: message_rows() of the hub's own radio window, whatever window
            the page asked for.
        readers: inline() of the same window, empty when it failed.
        directory: the state's session directory, which keys a name at a
            time.

    Returns:
        The posts and newsletters among the rows, each {ts, class, from, to,
        source, targets, readers}, readers None for a row the readers lack;
        None while the rows hold mail but the readers are empty, which means
        they could not be read, so no mailbox flag rises on a guess.
    """
    mail = [row for row in rows if row.get("class") in MAIL]
    if mail and not readers:
        return None
    return [{"ts": row["ts"], "class": row["class"], "from": row["from"], "to": row["to"], "source": directory.key(row["from"], row["ts"]),
             "targets": [directory.key(name, row["ts"]) for name in row["to"]], "readers": readers[row["ts"]]["readers"] if row["ts"] in readers else None} for row in mail]
