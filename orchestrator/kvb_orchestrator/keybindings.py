from __future__ import annotations

import re

from .errors import ToolError

ACTION_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
CHORD = re.compile(r"(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:[A-Z][A-Za-z0-9]{1,15}|[^\sA-Z\x00-\x1f\x7f])")
PAD_BUTTON = re.compile(r"pad:[A-Za-z0-9-]{1,16}")
PROFILE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
ACTIONS_LIMIT = 512
BINDINGS_LIMIT = 8
SEQUENCE_LIMIT = 2
TEMPLATES_LIMIT = 16
LABEL_LIMIT = 60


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


def template_keys(value: object, name: str) -> dict[str, list[str]]:
    """Args:
        value: the keys of one profile template: action ids to the bindings
            the profile adds, key chords and gamepad buttons alike.
        name: where the value sits, for the error.

    Returns:
        The map.

    Raises:
        ToolError: more than ACTIONS_LIMIT actions, a malformed action id, a
            list of more than BINDINGS_LIMIT bindings, a repeated or a
            malformed binding.
    """
    if not isinstance(value, dict) or len(value) > ACTIONS_LIMIT or not all(isinstance(key, str) and ACTION_ID.fullmatch(key) for key in value):
        raise ToolError(f"{name} must map at most {ACTIONS_LIMIT} action ids of a-z, 0-9 and - to their bindings")
    found = {}
    for action, keys in value.items():
        if not isinstance(keys, list) or len(keys) > BINDINGS_LIMIT or not all(binding(key) or (isinstance(key, str) and PAD_BUTTON.fullmatch(key)) for key in keys) or len(set(keys)) != len(keys):
            raise ToolError(f"{name}.{action} must list at most {BINDINGS_LIMIT} distinct key chords or pad buttons such as Shift+d or pad:A")
        found[action] = list(keys)
    return found


def key_templates(value: object) -> dict[str, dict]:
    """Args:
        value: keys.templates of the view document (requirement 344): profile
            ids to {label, keys}, the profiles saved on the server so every
            browser lists them.

    Returns:
        The map.

    Raises:
        ToolError: more than TEMPLATES_LIMIT templates, a malformed profile
            id, a template other than exactly {label, keys}, a label that is
            blank or longer than LABEL_LIMIT, or malformed keys.
    """
    if not isinstance(value, dict) or len(value) > TEMPLATES_LIMIT or not all(isinstance(key, str) and PROFILE_ID.fullmatch(key) for key in value):
        raise ToolError(f"keys.templates must map at most {TEMPLATES_LIMIT} profile ids of a-z, 0-9 and - to their templates")
    found = {}
    for profile, template in value.items():
        name = f"keys.templates.{profile}"
        if not isinstance(template, dict) or set(template) != {"label", "keys"}:
            raise ToolError(f"{name} must hold exactly label and keys")
        label = template["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > LABEL_LIMIT:
            raise ToolError(f"{name}.label must be 1 to {LABEL_LIMIT} characters")
        found[profile] = {"label": label.strip(), "keys": template_keys(template["keys"], f"{name}.keys")}
    return found
