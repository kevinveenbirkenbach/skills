from __future__ import annotations

from .errors import ToolError
from .fields import NAME_LIMIT
from .sections import flag, section

CHANNELS = {"browser": True, "sounds": True, "aloud": True, "title": True}
AGENT_SWITCHES = ("sound", "aloud", "bubbles")
AGENTS_LIMIT = 200
POPUP_SOURCES = ("resources", "mayday", "dream")
POPUP_UNTIL = 4102444800
FEEDBACK_CHANNELS = ("call", "post", "off")
FEEDBACK_CONTENTS = ("code", "note", "full")
FEEDBACK_DEFAULTS = {"success": {"channel": "post", "content": "code"}, "failure": {"channel": "call", "content": "code"}, "cancel": {"channel": "call", "content": "code"}}


def channels_setting(raw: object) -> dict:
    entry = section(raw, "channels", tuple(CHANNELS))
    return {name: flag(entry[name], f"channels.{name}") for name in CHANNELS}


def popups_setting(raw: object) -> dict:
    data = section(raw, "popups", POPUP_SOURCES)
    popups = {}
    for source in POPUP_SOURCES:
        entry = section(data[source], f"popups.{source}", ("on", "until"))
        until = entry["until"]
        if isinstance(until, bool) or not isinstance(until, int) or not 0 <= until <= POPUP_UNTIL:
            raise ToolError(f"popups.{source}.until must be whole epoch seconds from 0 to {POPUP_UNTIL}")
        popups[source] = {"on": flag(entry["on"], f"popups.{source}.on"), "until": until}
    return popups


def agents_setting(raw: object) -> dict:
    """Returns:
        Each agent key with its sound, aloud and bubbles switches; an entry
        with all three on is dropped, since on is what an absent agent gets.
    """
    if not isinstance(raw, dict) or len(raw) > AGENTS_LIMIT:
        raise ToolError(f"agents must be an object of at most {AGENTS_LIMIT} agents")
    agents = {}
    for key, entry in raw.items():
        if not 0 < len(key) <= NAME_LIMIT:
            raise ToolError(f"agents keys must be 1 to {NAME_LIMIT} characters")
        switches = section(entry, f"agents.{key}", AGENT_SWITCHES)
        kept = {name: flag(switches[name], f"agents.{key}.{name}") for name in AGENT_SWITCHES}
        if not all(kept.values()):
            agents[key] = kept
    return agents


def feedback_setting(raw: object) -> dict:
    """Returns:
        Per outcome of FEEDBACK_DEFAULTS its channel and content (205).
    """
    data = section(raw, "feedback", tuple(FEEDBACK_DEFAULTS))
    chosen = {}
    for outcome in FEEDBACK_DEFAULTS:
        entry = section(data[outcome], f"feedback.{outcome}", ("channel", "content"))
        if entry["channel"] not in FEEDBACK_CHANNELS or entry["content"] not in FEEDBACK_CONTENTS:
            raise ToolError(f"feedback.{outcome} takes a channel of {', '.join(FEEDBACK_CHANNELS)} and a content of {', '.join(FEEDBACK_CONTENTS)}")
        chosen[outcome] = {"channel": entry["channel"], "content": entry["content"]}
    return chosen
