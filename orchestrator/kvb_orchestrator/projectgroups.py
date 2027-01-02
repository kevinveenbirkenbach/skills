"""The groups of OpenProject a circle can mirror, as client/openproject.py wrote them last (373)."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from .records import read_json

GROUPS_FILE = "openproject.json"
AWAY = "OpenProject was not read ({}); the laptop tries again every few minutes"
REFUSED = "OpenProject lists no groups for the user of the API token ({}); let that user see them there, or stop mirroring"
UNSURE = "the laptop cannot read which groups the circles mirror ({}), so no newly mirrored group gets members; it tries again every few minutes"
GONE = "OpenProject shows no group {} any more: it was deleted or the user of the API token may not see it; let that user see it, or stop mirroring"
PROBLEMS = {"error": AWAY, "groups_error": REFUSED, "mirror_error": UNSURE}


def grouped(rows: object) -> list[dict]:
    """Returns:
        The rows of a list that have a number, as the host client writes a
        group and a member of one.
    """
    return [row for row in rows if isinstance(row, dict) and isinstance(row.get("id"), int)] if isinstance(rows, list) else []


class ProjectGroups(NamedTuple):
    """Args:
        groups: per group, by its number as text, {"name", "members"}; the
            host client writes the members of mirrored groups only.
        problem: why the last look did not list the groups or which ones are
            mirrored, "" when it did.
        listed: whether the host client ever wrote a list.
    """

    groups: dict[str, dict]
    problem: str
    listed: bool

    def members(self, group: str) -> list[dict]:
        """Returns:
            {"member", "name"} of each who was in the group at the last look.
        """
        return self.groups[group]["members"] if group in self.groups else []

    def problem_of(self, group: str) -> str:
        """Returns:
            Why nobody knows who is in the group now and what ends that, ""
            for one that was read or waits for its first look.
        """
        return self.problem or (GONE.format(group) if self.listed and group not in self.groups else "")


def project_groups(folder: Path) -> ProjectGroups:
    """Args:
        folder: where the host client writes the default instance.
    """
    raw = read_json(folder / GROUPS_FILE)
    found = raw if isinstance(raw, dict) else {}
    problem = next((words.format(found[key]) for key, words in PROBLEMS.items() if found.get(key)), "")
    groups = {str(row["id"]): {"name": str(row.get("name", "")), "members": [{"member": str(one["id"]), "name": str(one.get("name", ""))} for one in grouped(row.get("members"))]} for row in grouped(found.get("groups"))}
    return ProjectGroups(groups, problem, isinstance(found.get("groups"), list))
