"""One issue per cause and per pull request with minor comments, found by a marker (requirement 433)."""

from __future__ import annotations

from typing import NamedTuple

import merge_gate as gate
import routine_github as github
from routine_text import code, one_line, plain
from routine_verdict import TRUSTED, Case

TITLE = 120
BOT = "Bot"


class Topic(NamedTuple):
    """Args:
        marker: the first line of the issue's body, which finds it again.
        title: its title.
        intro: the body below the marker.
        lines: {key: line}; a line whose key the body does not hold yet is
            added to an issue that is open already.
    """

    marker: str
    title: str
    intro: str
    lines: dict[str, str]


def tracked(repo: str) -> list[dict]:
    """Returns:
        The open issues of this script. A marker counts only from a member of
        the repository or an app installed there, since anyone may open an
        issue that carries one.
    """
    found = github.rows(f"repos/{repo}/issues?state=open&per_page=100", github.ISSUES)
    return [item for item in found if item["who"] in TRUSTED or item["type"] == BOT]


def ensure(repo: str, known: list[dict], topic: Topic) -> tuple[str, bool]:
    """Args:
        known: tracked() of the repository; a new issue is added to it.

    Returns:
        The address of the topic's one issue and whether it was opened now.
    """
    issue = next((item for item in known if item["body"].splitlines()[0].strip() == topic.marker), None)
    if issue is None:
        body = "\n".join([topic.marker, "", topic.intro, "", *topic.lines.values()])
        url = gate.first_line(github.out("issue", "create", "--repo", repo, "--title", topic.title[:TITLE], "--body", body))
        known.append({"number": int(url.rpartition("/")[2]), "url": url, "body": body, "who": "", "type": BOT})
        return url, True
    added = [line for key, line in topic.lines.items() if key not in issue["body"]]
    if added:
        issue["body"] = "\n".join([issue["body"].rstrip(), *added])
        github.out("issue", "edit", str(int(issue["number"])), "--repo", repo, "--body", issue["body"])
    return issue["url"], False


def causes(cases: list[tuple[Case, dict]]) -> list[Topic]:
    """Args:
        cases: every pull request of one repository that was judged, with its
            fact sheet.

    Returns:
        One topic per failure of another cause, naming every pull request it
        stopped.
    """
    topics: dict[str, Topic] = {}
    for case, facts in cases:
        for red in facts["red"]:
            if red["cause"] != "other":
                continue
            marker = f"<!-- merge-routine:cause:{red['fingerprint']} -->"
            intro = f"A check failed for a cause outside the pull requests it ran on.\n\n- Job: {code(red['name'])}\n- Error: {code(red['error'])}\n\nSeen on:\n"
            topic = topics.setdefault(marker, Topic(marker, f"CI: {plain(red['error'])}", intro, {}))
            topic.lines.setdefault(f"- #{case.number}:", f"- #{case.number}: {red['url']}")
    return list(topics.values())


def minors(case: Case) -> Topic:
    lines = {talk.url: f"- [ ] {talk.url} {code(talk.text)}" for talk in case.talks}
    intro = f"Minor review comments of #{case.number}, which was merged because its change is proven. Each is fixed in a separate pull request.\n"
    return Topic(f"<!-- merge-routine:minor:{case.number} -->", f"Minor comments of #{case.number}: {one_line(plain(case.pull['title']))}", intro, lines)
