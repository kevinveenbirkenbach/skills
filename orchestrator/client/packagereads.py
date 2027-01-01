"""Args:
    What a run of openproject.py reads beside the ticked sources: the schemas
    of their work packages and the pull requests linked to these, what was
    read longest ago first, so a run that ends early or meets a limit leaves
    another part out than the one before it.

Returns:
    together(), longest_ago(), schemas() and linked().
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from halclient import ApiError, Client, links
from halrows import LIST_LIMIT, github_link, link_id, merged_schema, schema_fields

READERS = 8
SCHEMAS_LIMIT = 40
LINKS_LIMIT = 200
PULLS_LINK = "github_pull_requests"


def together(work: Callable, entries: list) -> list:
    """Returns:
        work of each entry in the order of entries, READERS at a time.
    """
    with ThreadPoolExecutor(READERS) as pool:
        return list(pool.map(work, entries))


def longest_ago(entries: list, read_at: Callable[[object], int | None]) -> list:
    """Args:
        read_at: the epoch an entry was read last, None for never.

    Returns:
        entries, those never read first, then by the time of their last
        reading; entries of one time keep their order.
    """
    return sorted(entries, key=lambda entry: (read_at(entry) is not None, read_at(entry)))


def pair_of(element: dict) -> str | None:
    """Args:
        element: a raw work package, or {"kept": item} of the last run.

    Returns:
        "<project id>-<type id>", the name of its schema in the API; None
        without one of them.
    """
    if "kept" in element:
        ids = [link["id"] if isinstance(link, dict) else None for link in (element["kept"].get("project"), element["kept"].get("type"))]
    else:
        ids = [link_id(links(element).get(name)) for name in ("project", "type")]
    return None if None in ids else "-".join(map(str, ids))


def last_reads(previous: dict) -> dict[str, dict]:
    reads = previous.get("schema_reads")
    return reads if isinstance(reads, dict) else {}


def pairs_of(elements: dict[int, dict], kept: bool) -> set[str]:
    """Returns:
        pair_of() of the elements read this run, or of those kept from the
        last one.
    """
    return {pair for raw in elements.values() if ("kept" in raw) is kept and (pair := pair_of(raw))}


def fields_of(client: Client, pair: str) -> dict | None:
    try:
        return schema_fields(client.schema(*pair.split("-")))
    except ApiError:
        return None


def held_parts(previous: dict, missing: set[str]) -> tuple[list[dict], dict]:
    """Args:
        previous: the last openproject.json.
        missing: the schemas the elements have and this run did not read.

    Returns:
        (parts, reads): the fields previous still knows of the missing
        schemas, one part per schema, and their schema_reads. The first run
        after a version without schema_reads keeps every known field.
    """
    last, known = last_reads(previous), previous.get("schema")
    if not isinstance(known, dict):
        known = {}
    if not last:
        return [known] if missing else [], {}
    held = sorted(missing & last.keys())
    return [{key: known[key] for key in last[pair]["keys"] if key in known} for pair in held], {pair: last[pair] for pair in held}


def next_schemas(fresh: set[str], kept: set[str], last: dict) -> list[str]:
    """Returns:
        The schemas this run asks, SCHEMAS_LIMIT at most: those of the
        elements it read before those of kept items alone, the longest
        unread one first.
    """
    return [pair for pairs in (fresh, kept - fresh) for pair in longest_ago(sorted(pairs), lambda pair: last[pair]["t"] if pair in last else None)][:SCHEMAS_LIMIT]


def read_schemas(client: Client, asked: list[str]) -> dict[str, dict]:
    """Returns:
        The fields of each schema of asked that answered.
    """
    return {pair: found for pair, found in zip(asked, together(lambda pair: fields_of(client, pair), asked), strict=True) if found is not None}


def schemas(client: Client, elements: dict[int, dict], previous: dict, now: float) -> tuple[dict, dict]:
    """Args:
        elements: the elements of openproject.Fetched.
        previous: the last openproject.json, whose fields a schema keeps
            that this run did not read.

    Returns:
        (schema, schema_reads) of openproject.json: the merged fields of
        every schema the elements have, and {t, keys} of each of them, the
        run that read it last and the fields it listed.
    """
    fresh, kept = pairs_of(elements, False), pairs_of(elements, True)
    asked = next_schemas(fresh, kept, last_reads(previous))
    read = read_schemas(client, asked)
    stale, held = held_parts(previous, (fresh | kept) - read.keys())
    reads = {**held, **{pair: {"t": int(now), "keys": sorted(found)} for pair, found in read.items()}}
    return merged_schema([*stale, *read.values()]), reads


def linked_before(previous: dict) -> dict[int, dict]:
    """Returns:
        The github and github_t each work package of the last
        openproject.json, previous, holds.
    """
    known = [item for item in previous.get("work_packages") or [] if isinstance(item, dict) and "id" in item]
    return {item["id"]: {key: item[key] for key in ("github", "github_t") if key in item} for item in known}


def offered_links(items: list[dict], raws: dict[int, dict], previous: dict) -> list[dict]:
    """Returns:
        The items whose element offers PULLS_LINK, each with the github and
        github_t the last openproject.json, previous, holds of it.
    """
    known = linked_before(previous)
    offered = [item for item in items if "kept" not in raws[item["id"]] and PULLS_LINK in links(raws[item["id"]])]
    for item in offered:
        if item["id"] in known:
            item.update(known[item["id"]])
    return offered


def linked(client: Client, items: list[dict], raws: dict[int, dict], previous: dict, now: float) -> None:
    """Args:
        items: the work packages of this run; those whose element offers
            PULLS_LINK get github, the pull requests OpenProject's GitHub
            integration links to them, and github_t, the run that read
            these. LINKS_LIMIT are asked per run, and an item no request
            answered keeps both of previous, the last openproject.json.
        raws: the elements of openproject.Fetched.
    """
    def pulls(item: dict) -> None:
        try:
            found = [link for element in client.github_links(item["id"]) if (link := github_link(element)) is not None]
        except ApiError:
            return
        item.update(github=found[:LIST_LIMIT], github_t=int(now))

    together(pulls, longest_ago(offered_links(items, raws, previous), lambda item: item.get("github_t"))[:LINKS_LIMIT])
