"""Returns:
    The runner's look at a draft that a line on this laptop takes over from
    its cloud agent (requirement 458): after() before the message goes out,
    so only a commit the draft holds is taken over, and told() behind it.
"""

from __future__ import annotations

import github_actions
import signing

KIND = "takeover"
UNHEARD = {KIND: "nobody can take this draft over", "answer": "no answer reaches it"}
HELD = ("ahead", "identical")
SHOWN = 10
NOBODY_KNOWS = "it is taken over, but GitHub did not say whether a commit came after it: look at the draft"


def unheard(message: dict, pull: dict, cloud: str) -> str:
    """Args:
        message: {kind} of what goes there.
        pull: the pull request as GitHub describes it, of a cloud agent.
        cloud: the login of the cloud agents in small letters.

    Returns:
        Why its agent would go on in spite of a message of UNHEARD: under
        the operator's own login it hears nothing but a stop (requirement
        435); "" for any other message or agent.
    """
    if message["kind"] not in UNHEARD or str(pull["user"]["login"]).lower() == cloud:
        return ""
    return f"its agent writes under the operator's login and hears nothing but a stop, so {UNHEARD[message['kind']]}"


def after(gh: github_actions.Gh, message: dict) -> dict:
    """Args:
        message: {repo, number, answers} of a take-over; answers is the last
            commit the line took.

    Returns:
        GitHub's comparison: total_commits and commits, what the draft shows
        after that one, oldest first.

    Raises:
        signing.Refused: the draft does not hold the commit, or GitHub gave
            no answer.
    """
    commit, (_, head, _) = message["answers"], github_actions.head_of(gh, message)
    found = github_actions.read(gh, f"repos/{message['repo']}/compare/{commit}...{head}")
    if found.get("status") not in HELD:
        raise signing.Refused(f"refused: the draft shows {str(head)[:10]}, which does not hold {commit[:10]}: fetch it and name the last commit you took from it")
    return found


def told(gh: github_actions.Gh, message: dict) -> str:
    """Returns:
        What the line hears once its message stands on the draft: every
        commit pushed after the one it took, so none of them is lost.
    """
    try:
        found = after(gh, message)
    except signing.Refused:
        return NOBODY_KNOWS
    late, more = [row["sha"][:10] for row in found["commits"][:SHOWN]], found["total_commits"] - SHOWN
    if not late:
        return f"nothing was pushed after {message['answers'][:10]}"
    return f"pushed after {message['answers'][:10]}, look at them: {', '.join(late)}{f' and {more} more' if more > 0 else ''}"
