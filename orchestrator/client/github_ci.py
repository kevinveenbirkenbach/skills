"""Args:
    The default branch's facts of each member repository the GitHub
    sampler's scope pass lists (requirement 317): its CI and its release
    facts, asked as fields of the scope query's repository nodes, so they
    cost no request of their own.

Returns:
    FIELDS, the fields a repository node adds; of(), one node's facts;
    stored(), the sampler's ci map checked again before it is written.
"""

from __future__ import annotations

import datetime
import re

from hub_limits import EPOCH_LIMIT

TAGS_ASKED = 10
TAGS_KEPT = 3
MERGES_ASKED = 5
TAG = re.compile(r"v?[0-9]{1,6}(?:\.[0-9]{1,6}){0,3}(?:-[0-9A-Za-z]{1,12}(?:\.[0-9A-Za-z]{1,12}){0,2})?")
FIELDS = (
    f"defaultBranchRef {{ target {{ ... on Commit {{ committedDate statusCheckRollup {{ state }} history(first: {MERGES_ASKED}) {{ nodes {{ committedDate }} }} }} }} }} "
    f'refs(refPrefix: "refs/tags/", first: {TAGS_ASKED}, orderBy: {{field: TAG_COMMIT_DATE, direction: DESC}}) '
    "{ nodes { name target { ... on Commit { committedDate } ... on Tag { tagger { date } } } } }"
)
STATES = {"SUCCESS": "green", "FAILURE": "red", "ERROR": "red", "PENDING": "pending", "EXPECTED": "pending"}
FACTS = ("state", "ts", "tags", "merged")


def moment(value: object) -> int | None:
    try:
        stamp = int(datetime.datetime.fromisoformat(value).timestamp()) if isinstance(value, str) else None
    except ValueError:
        return None
    return stamp if stamp is not None and 0 <= stamp < EPOCH_LIMIT else None


def second(value: object) -> bool:
    return type(value) is int and 0 <= value < EPOCH_LIMIT


def listed(value: object) -> list[dict]:
    found = value.get("nodes") if isinstance(value, dict) else None
    return [node for node in found if isinstance(node, dict)] if isinstance(found, list) else []


def tags_of(refs: object) -> list[list]:
    """Args:
        refs: the refs connection of a repository node, asked with FIELDS.

    Returns:
        [[seconds, version]] of the TAGS_KEPT newest tags whose name TAG
        takes, by time: each the tagger date of an annotated tag or the
        commit date of a lightweight one, its name without a leading v.
    """
    found = []
    for ref in listed(refs):
        name, target = ref.get("name"), ref.get("target")
        tagger = target.get("tagger") if isinstance(target, dict) else None
        ts = moment(tagger.get("date")) if isinstance(tagger, dict) else moment(target.get("committedDate")) if isinstance(target, dict) else None
        if isinstance(name, str) and TAG.fullmatch(name) and ts is not None:
            found.append((ts, name.removeprefix("v")))
    return [list(tag) for tag in sorted(sorted(found, reverse=True)[:TAGS_KEPT])]


def of(node: object) -> dict | None:
    """Args:
        node: a repository node of the scope query, asked with FIELDS.

    Returns:
        {state, ts, tags, merged}: state green, red or pending from the
        default branch head's statusCheckRollup, None without a rollup or a
        state STATES knows; ts the head commit's committedDate in epoch
        seconds; tags tags_of(); merged the commit times of the MERGES_ASKED
        newest commits of the default branch, by time. None without a
        default branch or a head commit.
    """
    branch = node.get("defaultBranchRef") if isinstance(node, dict) else None
    target = branch.get("target") if isinstance(branch, dict) else None
    ts = moment(target.get("committedDate")) if isinstance(target, dict) else None
    if ts is None:
        return None
    rollup = target.get("statusCheckRollup")
    state = STATES.get(str(rollup.get("state"))) if isinstance(rollup, dict) else None
    merged = sorted(when for commit in listed(target.get("history")) if (when := moment(commit.get("committedDate"))) is not None)
    return {"state": state, "ts": ts, "tags": tags_of(node.get("refs")), "merged": merged}


def valid(row: object) -> bool:
    if not isinstance(row, dict) or set(row) != set(FACTS):
        return False
    tags, merged = row["tags"], row["merged"]
    return (row["state"] in (*STATES.values(), None) and second(row["ts"]) and isinstance(tags, list) and len(tags) <= TAGS_KEPT
            and all(isinstance(tag, list) and len(tag) == 2 and second(tag[0]) and isinstance(tag[1], str) and TAG.fullmatch(tag[1]) for tag in tags)
            and isinstance(merged, list) and len(merged) <= MERGES_ASKED and all(second(when) for when in merged))


def stored(raw: object, names: re.Pattern) -> dict[str, dict]:
    """Args:
        raw: the ci map of a sample or of the last github.json.
        names: the pattern a repository's owner/name matches.

    Returns:
        The entries whose name matches names and whose value of() could
        have made, every other one dropped.
    """
    rows = raw.items() if isinstance(raw, dict) else []
    return {name: {key: row[key] for key in FACTS} for name, row in rows if isinstance(name, str) and names.fullmatch(name) and valid(row)}
