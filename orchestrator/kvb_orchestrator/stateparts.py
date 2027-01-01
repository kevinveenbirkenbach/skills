from __future__ import annotations

from collections.abc import Callable, Iterable

from .assisting import shown_output
from .engines import pitch_of, sound_of
from .messaging import message_row
from .names import Directory
from .phrasing import phrase_parts
from .receipts import read_of
from .records import epoch

JOBS_SHOWN = 20


def heard(row: dict, directory: Directory, inlined: dict[float, dict], voice_of: Callable[[str], str]) -> dict:
    """Args:
        row: a row of the radio log.
        inlined: the receipts by the time of their row, as read_of() takes
            them.
        voice_of: names the voice of a session.

    Returns:
        The row as the page shows and speaks it.
    """
    source = directory.key(row["from"], row["ts"])
    targets = [directory.key(name, row["ts"]) for name in row["to"]]
    called = [directory.at(key, row["ts"]) or name for key, name in zip(targets, row["to"], strict=True)]
    speaker = directory.at(source, row["ts"]) or row["from"]
    word, rest = phrase_parts(row["class"], speaker, called, row["text"])
    spoken = {"word": word, "rest": rest, "voice": voice_of(source), "pitch": pitch_of(source), **sound_of(source), "speaker": speaker, "called": called}
    return {**row, **directory.reached(row), "source": source, "targets": targets, "now": directory.now(source), **spoken, **read_of(inlined, row["ts"])}


def people_of(nodes: list[dict], directory: Directory) -> dict[str, dict]:
    return {node["id"]: {"name": node["label"], "now": directory.now(node["id"]) or node["label"], "names": node["names"]} for node in nodes if node["kind"] != "subagent"}


def jobs_shown(jobs: list[dict]) -> list[dict]:
    return [{**{key: value for key, value in job.items() if key != "proof"}, "output": shown_output(job["output"])} for job in jobs[-JOBS_SHOWN:]]


def made_by(end: float, rows: Iterable[dict]) -> list[dict]:
    return [row for row in rows if row["created_ts"] <= end]


def messages_shown(stored: list[dict], span: tuple[float, float], directory: Directory, inlined: dict[float, dict]) -> list[dict]:
    """Args:
        span: the first and the last moment the page looks at.
        inlined: as heard() takes it.
    """
    begin, end = span
    return [{**message_row(message), "to_now": directory.addressed(message), **read_of(inlined, epoch(message.get("relay_ts")))} for message in stored if begin <= message["created_ts"] <= end]
