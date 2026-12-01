from __future__ import annotations

import re
from collections.abc import Callable

AGENT = re.compile(r"(?<![A-Za-z0-9_.@-])@([A-Za-z0-9_-]{1,128})(?![A-Za-z0-9_-])")
SAFE_NAME = re.compile(r"(?=.{1,40}\Z)[A-Za-z0-9][A-Za-z0-9._()-]*(?: [A-Za-z0-9._()-]+){0,2}")


def named(text: str, name_of: Callable[[str], str]) -> str:
    """Args:
        text: a message as the operator signed it, agents as @<session id>.
        name_of: an agent's name by session id, "" for an unknown one.

    Returns:
        text with every @<session id> whose name is a SAFE_NAME as
        @<name>, as the page's Mentions.named() reads it; others stay as
        they stand, so a name an agent chose never writes words into a
        signed text.
    """

    def name(match: re.Match[str]) -> str:
        found = name_of(match[1])
        return f"@{found}" if SAFE_NAME.fullmatch(found) else match[0]

    return AGENT.sub(name, text)
