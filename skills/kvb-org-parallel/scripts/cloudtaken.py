"""Who holds the draft of a cloud agent, and what it shows since (requirement 458)."""

from __future__ import annotations

from cloudtalk import SHARED, TAKEOVER

SHORT = 10


def taken_of(talk: dict) -> dict | None:
    """Args:
        talk: what cloudstat.py reads of the comments of one pull request.

    Returns:
        {by, commit, since} of the newest take-over, also before the agent
        read it; what its status says once that message left the list; None
        while the draft is the agent's own. Nobody can tell who wrote below
        a draft of a SHARED account, so nothing there takes it over.
    """
    told = [one for one in talk["messages"] if one["kind"] == TAKEOVER and one["answers"] and one["from"] != SHARED]
    if told:
        return {"by": told[-1]["from"], "commit": told[-1]["answers"], "since": told[-1]["at"]}
    return (talk["status"] or {}).get("taken")


def later_of(entries: list[dict]) -> list[str]:
    """Args:
        entries: the agents as cloudstat.py lists them; one of a list from
            before this requirement has neither key.

    Returns:
        A line for each draft that shows another commit than the one it was
        taken over at, with the address that lists what lies between.
    """
    moved = [(entry, entry["taken"]) for entry in entries if entry.get("taken") and entry.get("head") and entry["head"] != entry["taken"]["commit"]]
    return [
        f"{entry['topic']}: {taken['by']} took it over at {taken['commit'][:SHORT]}, now it shows {entry['head'][:SHORT]}: https://github.com/{entry['repository']}/compare/{taken['commit']}...{entry['head']}"
        for entry, taken in moved
    ]
