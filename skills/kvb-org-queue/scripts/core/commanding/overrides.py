from __future__ import annotations

from kvbq_common import (
    OVERRIDES,
    REVIEW_KIND,
    REVIEW_SLOTS,
    SHARE_FIELDS,
    cores,
    corespan,
    history,
)
from kvbq_settings import caps
from kvbq_signatures import aliases_of


def entry_repository(entry: dict) -> str:
    """Returns:
        The repository the entry's hold named, else the prefix of its first
        alias (`<repository>: <command>`), "" without one.
    """
    return entry.get(history.REPOSITORY) or next(iter(aliases_of(entry)), "").partition(": ")[0]


def layer_of(entry: dict, kinds: dict[str, dict]) -> dict | None:
    """Returns:
        history.layer_for() of the entry over the LAYERS of its kind: the
        most specific of repository + branch + subkind, repository +
        subkind, subkind and kind with enough runs; None without one.
    """
    layers = kinds.get(entry["kind"], {}).get(history.LAYERS, [])
    return history.layer_for(layers, entry["kind"], entry.get(history.SUBKIND), entry_repository(entry), entry.get(history.BRANCH))


def live_overrides(records: object, now: float, ids: set[str]) -> list[dict]:
    """Args:
        records: the OVERRIDES of the store.
        now: epoch seconds.
        ids: the ids of the queue's entries.

    Returns:
        The records still in force: not expired (expires None is
        permanent), and a job-only one only while its job is in the queue,
        so it ends with the job.
    """
    if not isinstance(records, list):
        return []
    return [r for r in records if isinstance(r, dict) and (r.get("expires") is None or r["expires"] > now) and (r.get("job") is None or r["job"] in ids)]


def kept_overrides(data: dict, now: float) -> list[dict]:
    """Returns:
        live_overrides() of the store data, written back under the store
        lock, so an expired one or one of a job that left is gone at the
        next poll.
    """
    records = live_overrides(data.get(OVERRIDES), now, {e["id"] for e in data["entries"]})
    if OVERRIDES in data:
        data[OVERRIDES] = records
    return records


def override_for(records: list[dict], entry: dict, field: str) -> dict | None:
    """Returns:
        The record of field that applies to entry, the most specific first:
        this job only, its subkind in its repository, its subkind, its kind
        in its repository, its kind; None when none does.
    """
    sub, repo = entry.get(history.SUBKIND), entry_repository(entry)
    for scope, repository, job in ((None, None, entry["id"]), (sub, repo, None), (sub, None, None), (entry["kind"], repo, None), (entry["kind"], None, None)):
        found = next((r for r in records if r["field"] == field and (
            r.get("job") == job if job else r.get("job") is None and scope is not None and r["scope"] == scope and r.get("repository") == repository)), None)
        if found is not None:
            return found
    return None


def ridden(share: dict[str, float] | None, entry: dict, kinds: dict[str, dict]) -> dict[str, float] | None:
    """Returns:
        share with each RAM and CPU override that applies to entry
        (override_for() over the OVERRIDES steered() put on its kind) in
        place of the learned value; without a share, the overrides alone
        once both are set, else None.
    """
    records = kinds.get(entry["kind"], {}).get(OVERRIDES, [])
    found = {field: override_for(records, entry, field) for field in SHARE_FIELDS}
    if share is None:
        return None if None in found.values() else {field: record["value"] for field, record in found.items()}
    return {**share, **{field: record["value"] for field, record in found.items() if record is not None}}


def steered(kinds: dict[str, dict], records: list[dict], limits: dict) -> dict[str, dict]:
    """Args:
        kinds: the kind map of history.learn(); left unchanged.
        records: live_overrides().
        limits: load_limits of the config.

    Returns:
        kinds with OVERRIDES on each kind a record names, by itself or by
        one of its subkinds; a kind kinds lacks gets the stats of no run.
    """
    found = dict(kinds)
    for base, group in history.grouped(records, lambda r: r["scope"].partition("/")[0]).items():
        stats = kinds.get(base) or {**history.kind_stats([], limits), "light": False, "ram_cap": None, history.LAYERS: []}
        found[base] = {**stats, OVERRIDES: group}
    return found


def core_span(records: list[dict], entry: dict, size: int) -> tuple[int, int]:
    """Args:
        records: live overrides, or the OVERRIDES steered() put on the
            entry's kind.
        entry: a queue entry.
        size: the budget's core count (cores.capped()).

    Returns:
        corespan.span() of entry under the cores_min and cores_max
        overrides that apply to it (override_for()).
    """
    found = [override_for(records, entry, field) for field in corespan.FIELDS]
    values = tuple(None if record is None else int(record["value"]) for record in found)
    return corespan.span(entry["kind"], entry.get(cores.CPUS), values, size)


def slot_caps(cfg: dict, kinds: dict[str, dict]) -> dict[str, int]:
    """Returns:
        slot_limits of the config with every slot override of a kind or
        subkind in place of its cap: parallel slots always override the
        kind or subkind (requirement 270, decision 8); the review kind
        defaults to REVIEW_SLOTS slots (requirement 337, decision 3).
    """
    ridden_caps = {r["scope"]: r["value"] for stats in kinds.values() for r in stats.get(OVERRIDES, []) if r["field"] == "slots"}
    return {REVIEW_KIND: REVIEW_SLOTS, **caps(cfg), **ridden_caps}


def disk_need(entry: dict, kinds: dict[str, dict]) -> float:
    """Returns:
        The disk override that applies to a waiting entry, else its need_gb.
    """
    found = override_for(kinds.get(entry["kind"], {}).get(OVERRIDES, []), entry, "disk") if entry["status"] == "waiting" else None
    return entry["need_gb"] if found is None else found["value"]
