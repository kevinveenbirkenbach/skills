from __future__ import annotations

import re

from .errors import ToolError

ACTION_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
CHORD = re.compile(r"(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:[A-Z][A-Za-z0-9]{1,15}|[^\sA-Z\x00-\x1f\x7f])")
ACTIONS_LIMIT = 512
BINDINGS_LIMIT = 8
SEQUENCE_LIMIT = 2


def binding(value: object) -> bool:
    """Args:
        value: one key binding as Shortcuts.chordOf() writes it: a chord such
            as "d", "Shift+d", "Ctrl+k" or "Ctrl+(", or a sequence of two
            chords such as "g m".

    Returns:
        Whether it is one; a gamepad button ("pad:A") is no key binding, it
        stays in the browser that recorded it.
    """
    if not isinstance(value, str):
        return False
    chords = value.split(" ")
    return 1 <= len(chords) <= SEQUENCE_LIMIT and all(CHORD.fullmatch(chord) for chord in chords)


def key_bindings(value: object) -> dict[str, list[str]]:
    """Args:
        value: keys.bindings of the view document (requirement 254): action
            ids of the shortcut table, a tab or a sub-view, each mapped to
            the whole list of its key bindings, which replaces the table's
            default keys; an empty list unbinds the action.

    Returns:
        The map; more than ACTIONS_LIMIT actions, a malformed action id, a
        list of more than BINDINGS_LIMIT bindings, a repeated binding or a
        malformed one raises ToolError.
    """
    if not isinstance(value, dict) or len(value) > ACTIONS_LIMIT or not all(isinstance(key, str) and ACTION_ID.fullmatch(key) for key in value):
        raise ToolError(f"keys.bindings must map at most {ACTIONS_LIMIT} action ids of a-z, 0-9 and - to their key bindings")
    found = {}
    for action, keys in value.items():
        name = f"keys.bindings.{action}"
        if not isinstance(keys, list) or len(keys) > BINDINGS_LIMIT or not all(binding(key) for key in keys):
            raise ToolError(f"{name} must list at most {BINDINGS_LIMIT} key chords such as Ctrl+k, Shift+d or a sequence g m")
        if len(set(keys)) != len(keys):
            raise ToolError(f"{name} must not repeat a binding")
        found[action] = list(keys)
    return found
