"""What the text of a cloud task must say by its model and its repository (requirement 482).

Args:
    text: the pinned text of the task.
    model: the model it starts with.
    lane: the task with topic, repository and text.
    topic: its topic.
    raw: a lane as the round names it, and fields, all it needs.
    repository: owner/name.
    public: asks GitHub whether a repository is public: True, False or None
        for no answer.

Returns:
    lined: the lane with the model and effort it leaves out from the signed
        line of the cloud agents (requirement 501), agent-settings.json of
        the host-only root; one that names both, or lacks more, as it is.
    unfit: why a text may not start: it reads like an option, or unchecked().
    unchecked: why a task on Sonnet may not start: it names no agent on Opus
        that checked it, in one line `Checked by: <name> on <model>`.
    misplaced: why a task may not start in the cloud: an audit or a review of
        a repository that is not public. One line `Work: change`,
        `Work: audit` or `Work: review` says what a task is; without it only
        a public repository is let through.
    Each "" when the task may start.
    below: a text that goes below a checked one, as it is.

Raises:
    Refused: by lined, neither the lane nor the line names a value; by
        stays_here, the lane may not leave this machine by misplaced();
        by below, a line of the text begins with `Checked by:` or `Work:`,
        signs before it aside, which only the checked one may say.
    Unfit: by the round, an approved text breaks one of these rules.
"""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import cloud_door as door

CHECKED = re.compile(r"^checked by:[ \t]*(.*)$", re.IGNORECASE | re.MULTILINE)
CHECKER = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,59} on (?:claude-)?opus(?:[ -]?[\d.-]+)?", re.IGNORECASE)
WORK = re.compile(r"^work:[ \t]*(.*)$", re.IGNORECASE | re.MULTILINE)
SAYS = re.compile(r"[\W_]*(?:checked by|work)[\W_]*:", re.IGNORECASE)
CHANGE, READS = "change", ("audit", "review")
PLANNED = "sonnet"
VISIBILITY = Path(__file__).resolve().parents[2] / "kvb-org-route" / "scripts" / "visibility.py"
LINES = "agent-settings.json"
LINED = ("model", "effort")


class Refused(Exception):
    pass


class Unfit(Refused):
    pass


def unfit(text: str, model: str) -> str:
    if text.startswith("-"):
        return "starts with -, so claude would read it as an option"
    fault = unchecked(text, model)
    return f"does not fit: {fault}" if fault else ""


def unchecked(text: str, model: str) -> str:
    if PLANNED not in model:
        return ""
    said = CHECKED.findall(text)
    if len(said) == 1 and CHECKER.fullmatch(said[0].strip()):
        return ""
    return "a task on Sonnet has one line `Checked by: <agent> on opus`, the agent that planned and checked it" + (f"; its lines say {said}" if said else "")


def misplaced(text: str, repository: str, public: Callable[[str], bool | None]) -> str:
    said = [word.strip().lower() for word in WORK.findall(text)]
    if len(said) > 1 or (said and said[0] not in (CHANGE, *READS)):
        return f"a task has one line `Work:` with {CHANGE}, {' or '.join(READS)}; its lines say {said}"
    if said == [CHANGE]:
        return ""
    seen = public(repository)
    if seen:
        return ""
    doubt = f"{repository} is private" if seen is False else f"GitHub did not say whether {repository} is public"
    if said:
        return f"{doubt}, and any {said[0]} of it stays on this machine"
    return f"{doubt}, so the task says what it is: one line `Work: {CHANGE}`; an audit or a review of it stays on this machine"


def below(topic: str, text: str) -> str:
    if any(SAYS.match(line) for line in text.splitlines()):
        raise Refused(f"the text below the brief of {topic} has a line `Checked by:` or `Work:`; only the pinned brief says these")
    return text


def visibility() -> ModuleType:
    """Returns:
        The module of kvb-org-route that asks GitHub; the answer its cache
        keeps lies where every agent can write, so no start reads it.
    """
    spec = importlib.util.spec_from_file_location("kvb_cloud_round_visibility", VISIBILITY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cloud_line() -> dict[str, str]:
    """Returns:
        What the signed line of the cloud agents says for LINED, {} without
        one; Refused for a file that cannot be read.
    """
    lines = Path(door.helper("councilroot").durable()) / LINES
    try:
        line = json.loads(lines.read_text(encoding="utf-8"))["cloud"].get("all", {})
        return {name: line[name] for name in LINED if name in line}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refused(f"{lines} cannot be read ({type(error).__name__}); put it right or name model and effort in the lane") from error


def lined(raw: object, fields: tuple[str, ...]) -> object:
    left = [name for name in fields if name not in raw] if isinstance(raw, dict) else []
    if not left or not set(left) <= set(LINED):
        return raw
    line = cloud_line()
    lacking = [name for name in left if name not in line]
    if lacking:
        raise Refused(f"a lane names no {' and no '.join(lacking)}, and neither does the line of the cloud agents: name it in the lane or sign the line on Controls › Agents")
    return {**{name: line[name] for name in left}, **raw}


def stays_here(lane: dict[str, str]) -> None:
    if fault := misplaced(lane["text"], lane["repository"], visibility().asked):
        raise Refused(f"lane {lane['topic']}: {fault}")
