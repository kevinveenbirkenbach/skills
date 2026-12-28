from __future__ import annotations

from pathlib import Path

from .assisting import masked
from .clientload import client_module
from .galaxy.ships import checks
from .joblogs import open_log, plainlog
from .needsyou import prompts
from .records import read_json

waits = client_module("github_waits", {"checkruns": checks, "plainlog": plainlog, "prompts": prompts})


def awaited(words: dict, places: dict[str, dict]) -> dict:
    """Args:
        words: github_waits.said() of a row.
        places: github_waits.stored() of the host's sync.

    Returns:
        {text, since, url, jobs}: the row's own words with every credential
        masked, when it began to wait, the run or pull request on github.com
        it names or None, and {t, green, running, red} of that place, None
        until the sync counted it.
    """
    url = None if words["spot"] is None else words["spot"]["url"]
    return {"text": masked(words["text"]), "since": words["since"], "url": url, "jobs": places.get(url)}


def with_waits(jobs: list[dict] | None, council: Path, folder: Path) -> list[dict] | None:
    """Args:
        jobs: queue_order.queue_jobs(), or None.
        council: the council root, whose job logs tell what a row waits for.
        folder: the host sync's directory; the hub only reads it, so no
            page asks GitHub for anything.

    Returns:
        jobs, each running row that waits for something outside (requirement
        474) with awaited() under `awaits`.
    """
    if not jobs:
        return jobs
    found = waits.waiting(read_json(council / "queue.json"), lambda name: open_log(council, name))
    if not found:
        return jobs
    places = waits.stored(read_json(folder / waits.OUTPUT))
    return [{**job, "awaits": awaited(found[job["id"]], places)} if job["id"] in found else job for job in jobs]
