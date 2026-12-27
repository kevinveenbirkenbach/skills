from __future__ import annotations

import datetime
from pathlib import Path

from .errors import ToolError
from .fields import visible
from .records import digest, shown
from .register import (
    OPERATOR,
    REGISTER,
    adder,
    installed_scripts,
    operator_rows,
    read_register,
)
from .signed import operator_signed, opscripts, signing
from .skill_scripts import OPERATOR_SCRIPT

CHOICE_LIMIT = 64
GATE_FLAGS = (("not_before", "--not-before"), ("not_after", "--not-after"), ("check", "--after-check"), ("after", "--after"))


def script_of(row: dict) -> object | None:
    """Returns:
        The installed manifest entry of an installed operator script row
        (307), None for any other row.
    """
    if not row.get("script") or not row.get("script_installed"):
        return None
    return installed_scripts().get(row["script"])


def choices(row: dict) -> list[dict]:
    """Args:
        row: an open operator row (register.operator_rows()).

    Returns:
        For an installed script row whose installed schema lists the values
        of a param (enum), one {"params", "command"} per combination of
        those values, every other param kept at the row's: the command a
        release signs and the runner runs once the operator picks those
        values on the card. [] for any other row, and for more than
        CHOICE_LIMIT combinations.
    """
    script = script_of(row)
    if script is None:
        return []
    enums = [(key, [str(value) for value in rule["enum"]]) for key, rule in script.params.items() if "enum" in rule]
    combos = [{}]
    for key, values in enums:
        combos = [{**combo, key: value} for combo in combos for value in values]
        if len(combos) > CHOICE_LIMIT:
            return []
    found = []
    for combo in combos if enums else []:
        params = {**row["params"], **combo}
        try:
            values = opscripts.checked(script, params)
        except opscripts.Refused:
            continue
        found.append({"params": params, "command": opscripts.shown(script, opscripts.INSTALLED, values)})
    return found


def picked_command(row: dict, params: object) -> str:
    """Args:
        row: the open operator row a release approves.
        params: the params the operator picked on its card.

    Returns:
        The command the approval signs and the runner runs for them.

    Raises:
        ToolError unless row is an installed script row and params an object
        of text values that differs from the row's params only where the
        installed schema lists the values, each one of them
        (opscripts.checked()); the page's dropdown is never trusted alone.
    """
    script = script_of(row)
    if script is None or not isinstance(params, dict) or not all(isinstance(value, str) for value in params.values()):
        raise ToolError("params are picked only on an installed operator script row, as text values by name")
    changed = [key for key in params if params[key] != row["params"].get(key)]
    if any("enum" not in script.params.get(key, {}) for key in changed):
        raise ToolError(f"{script.name}: only a param whose schema lists its values is picked on the card")
    try:
        values = opscripts.checked(script, params)
    except opscripts.Refused as refusal:
        raise ToolError(str(refusal)) from None
    return opscripts.shown(script, opscripts.INSTALLED, values)


def gate_value(name: str, value: object) -> str:
    """Args:
        name: a key of a row's gate, one of GATE_FLAGS.
        value: its stored value: epoch seconds for not_before and not_after,
            a check for check, an operator task for after.

    Returns:
        The value as operator.py add takes it again: an ISO time with its
        zone, the check, the slug of the task.
    """
    if name in ("not_before", "not_after"):
        return datetime.datetime.fromtimestamp(value, datetime.UTC).isoformat()
    return str(value).removeprefix(OPERATOR)


def readd_args(row: dict, params: dict, entry: dict, adder: str) -> list[str]:
    """Args:
        row: the open operator row whose release picked params.
        params: the picked params, which picked_command() accepted.
        entry: the row's register entry, whose sessions keep the session id
            its outcome goes to and whose gate its window.
        adder: the agent the row belongs to, who keeps it.

    Returns:
        The operator.py arguments that write the row again under its slug
        with the picked params and every gate it holds (GATE_FLAGS), so the
        runner finds the command the approval signed and runs it inside the
        same window, or operator.py refuses once that window closed; each
        value rides in its option's one-word form, so a reason that starts
        with "-" stays a value. operator.py checks them against the manifest
        once more.
    """
    sessions = entry.get("sessions") if isinstance(entry.get("sessions"), dict) else {}
    sid = sessions.get(adder) if isinstance(sessions.get(adder), str) else ""
    gate = entry.get("gate") if isinstance(entry.get("gate"), dict) else {}
    pairs = [f"--param={key}={value}" for key, value in params.items()]
    gates = [f"{flag}={gate_value(name, gate[name])}" for name, flag in GATE_FLAGS if name in gate]
    who = [f"--session={adder}", *([f"--sid={sid}"] if sid else [])] if adder else []
    return ["add", row["task"].removeprefix(OPERATOR), f"--script={row['script']}", *pairs, f"--dir={row['directory']}", f"--reason={row['why']}", f"--check={row['check']}", *gates, *who]


def picked_entry(raw: dict, row: dict, item: dict) -> dict:
    """Args:
        raw: a checked inbox entry of kind operator.
        row: the open operator row it names.
        item: its signed item over the row's own command.

    Returns:
        item itself for an entry without picked params; for one with them
        (307) the item that signs the command of that pick instead, carrying
        the params and the digest of the row they were picked on.
    """
    if "params" not in raw:
        return item
    command = picked_command(row, raw["params"])
    visible({"command": command})
    signed = signing.operator_item(row["task"], command, row["directory"])
    return {**item, "title": shown(command)[:200], "sha256": digest(command), "signed": signed, "picked": {"params": dict(raw["params"]), "from": raw["sha256"]}}


def repicked(item: dict, council: Path, scripts: object) -> str:
    """Args:
        item: a granted operator item about to run.
        council: the council directory that holds the register.
        scripts: the hub's Scripts, which runs operator.py.

    Returns:
        "" for an item without picked params, and once the row of a release
        that picked params (307) holds the command its approval signed:
        operator.py add wrote it again with them, unless it already does;
        else why nothing runs: the row is gone or changed since the grant,
        operator.py refused, or it left the row without the picked command
        (it joined a twin row that already holds it, and says so on stdout).
    """
    if not item.get("picked"):
        return ""
    tasks = read_register(council / REGISTER)
    row = next((row for row in operator_rows(tasks) if row["task"] == item["id"]), None)
    if row is None:
        return "refused: the row is gone"
    if operator_signed(row) == item["signed"]:
        return ""
    if digest(row["command"]) != item["picked"]["from"]:
        return "refused: the row changed since the grant"
    try:
        picked_command(row, item["picked"]["params"])
    except ToolError as error:
        return f"refused: {error}"
    done = scripts.run(OPERATOR_SCRIPT, readd_args(row, item["picked"]["params"], tasks[row["task"]], adder(tasks[row["task"]])))
    if done["code"] != 0:
        return f"failed: operator.py add: {done['stderr'].strip()[-300:]}"
    rewritten = next((one for one in operator_rows(read_register(council / REGISTER)) if one["task"] == item["id"]), None)
    if rewritten is None or operator_signed(rewritten) != item["signed"]:
        return f"refused: operator.py left the row without the picked command: {done['stdout'].strip()[-300:]}"
    return ""
