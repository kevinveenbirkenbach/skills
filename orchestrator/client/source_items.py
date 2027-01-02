"""Args:
    The signed source writes of requirements 151 to 153: one passkey signs
    one item {kind, action, source, target, base, changes, not_before} that
    the hub relays and the host runner runs through source_edits.py.
    action: edit, create, comment, status (a board drop), link, unlink or
        delete (a work package only).
    source: github or openproject.
    target: {repo, number, type} of a GitHub PR or issue (number 0 and type
        issue to create one), {id, project} of a work package (id 0 to
        create one in project; that one may name the instance it goes to,
        a further one of openproject_instances.py).
    base: the version the popup showed: GitHub's updatedAt, a work
        package's lockVersion as text; a Save whose source moved since then
        shows both versions instead of writing.
    changes: the fields an edit or a create writes, {body} of a comment,
        the status a drop writes, {other} of a link.
    not_before: the epoch the runner holds the job back to, the hub's undo
        window of a drop; None for at once.

Returns:
    source_item(), problem() (the hub and the runner check every item the
    same way), checked(), needs_allow() and the text references of a link:
    reference(), insert_ref() and remove_ref(), which leave every other byte
    of a text as it was.
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple

import openproject_instances as instances
import signing

KIND = "source"
KEYS = ("kind", "action", "source", "target", "base", "changes", "not_before")
SOURCES = ("github", "openproject")
ACTIONS = {"github": ("edit", "create", "comment", "status", "link", "unlink"), "openproject": ("edit", "create", "comment", "status", "delete")}
TYPES = ("pr", "issue")
STATES = ("open", "closed")
LIMIT = 10**9
EPOCH_LIMIT = 10**11
BASE_LIMIT = 64
TITLE_LIMIT = 256
BODY_LIMIT = 65536
LIST_LIMIT = 20
REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/(?!\.\.?\Z)[A-Za-z0-9._-]{1,100}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
CUSTOM = signing.CUSTOM
LABEL = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,50}")
GITHUB_EDIT = ("title", "body", "state", "labels", "assignees", "milestone")
GITHUB_CREATE = ("title", "body", "labels", "assignees")
OP_EDIT = ("subject", "description", "status", "start", "due", "version", "assignee")
OP_CREATE = ("subject", "description", "assignee")
INSTANCE = "instance"
FIELDS = {("github", "edit"): (GITHUB_EDIT, ()), ("github", "create"): (GITHUB_CREATE, ("title",)), ("openproject", "edit"): (OP_EDIT, ()), ("openproject", "create"): (OP_CREATE, ("subject",))}
CLOSES = "Closes"


def instance_of(target: dict) -> str:
    """Returns:
        The OpenProject instance target lies on.
    """
    return target.get(INSTANCE) or instances.DEFAULT


class SourceWrite(NamedTuple):
    action: str
    source: str
    target: dict
    base: str
    changes: dict
    not_before: int | None


def source_item(write: SourceWrite) -> dict:
    return {"kind": KIND, **write._asdict()}


def whole(value: object, low: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= LIMIT


def text(value: object, low: int, high: int) -> bool:
    return isinstance(value, str) and low <= len(value) <= high and (low == 0 or bool(value.strip()))


def github_target(target: object, creating: bool) -> bool:
    if not isinstance(target, dict) or set(target) != {"repo", "number", "type"}:
        return False
    repo, number = target["repo"], target["number"]
    named = (number, target["type"]) == (0, "issue") if creating else target["type"] in TYPES
    return named and whole(number, 0 if creating else 1) and isinstance(repo, str) and REPO.fullmatch(repo) is not None


def work_package_target(target: object, creating: bool) -> bool:
    if not isinstance(target, dict) or set(target) - {INSTANCE} != {"id", "project"} or INSTANCE in target and not (creating and instances.further(target[INSTANCE])):
        return False
    return whole(target["id"], 0) and (target["id"] == 0) == creating and whole(target["project"], 1)


def target_problem(source: str, target: object, creating: bool) -> str | None:
    """Returns:
        Why target names no PR, issue or work package of source; a create
        names number or id 0, every other action an existing one.
    """
    if source == "github":
        return None if github_target(target, creating) else "a GitHub target is {repo, number, type}: owner/name, the PR or issue number and pr or issue; a create names number 0 and type issue"
    return None if work_package_target(target, creating) else "a work package target is {id, project}: its id, 0 to create one, and its project id; a create may name a further instance"


def scalar(value: object) -> bool:
    if isinstance(value, str):
        return len(value) <= BODY_LIMIT
    return value is None or isinstance(value, bool | int) or isinstance(value, float) and math.isfinite(value)


def names(value: object, pattern: re.Pattern) -> bool:
    if not isinstance(value, list) or len(value) > LIST_LIMIT or len(set(map(str, value))) != len(value):
        return False
    return all(isinstance(entry, str) and pattern.fullmatch(entry) for entry in value)


def github_field_problem(key: str, value: object) -> str | None:
    checks = {
        "title": lambda: text(value, 1, TITLE_LIMIT), "body": lambda: text(value, 0, BODY_LIMIT), "state": lambda: value in STATES,
        "labels": lambda: names(value, LABEL), "assignees": lambda: names(value, LOGIN), "milestone": lambda: value is None or text(value, 1, TITLE_LIMIT),
    }
    return None if checks[key]() else f"{key} holds no value GitHub takes"


def op_field_problem(key: str, value: object) -> str | None:
    checks = {
        "subject": lambda: text(value, 1, TITLE_LIMIT), "description": lambda: text(value, 0, BODY_LIMIT), "status": lambda: whole(value, 1),
        "start": lambda: value == "" or isinstance(value, str) and bool(DAY.fullmatch(value)), "due": lambda: value == "" or isinstance(value, str) and bool(DAY.fullmatch(value)),
        "version": lambda: value is None or whole(value, 1), "assignee": lambda: value is None or whole(value, 1),
    }
    if key in checks:
        return None if checks[key]() else f"{key} holds no value OpenProject takes"
    return None if scalar(value) else f"{key} holds no plain value of at most {BODY_LIMIT} characters"


def takes_custom(item: dict) -> bool:
    return item["source"] == "openproject" and item["action"] == "edit"


def fields_wanted(item: dict) -> str:
    allowed, required = FIELDS[item["source"], item["action"]]
    custom = " and custom fields" if takes_custom(item) else ""
    return f"{item['action']} writes {', '.join(allowed)}{custom}, at least one{', with ' + ', '.join(required) if required else ''}"


def fields_problem(item: dict) -> str | None:
    """Returns:
        Why the changes of an edit or a create are none of the fields its
        source takes there, FIELDS and the custom fields of a work package,
        or hold a value the source refuses.
    """
    changes = item["changes"]
    allowed, required = FIELDS[item["source"], item["action"]]
    foreign = [key for key in changes if key not in allowed and not (takes_custom(item) and CUSTOM.fullmatch(key))]
    if foreign or not changes or not set(required) <= set(changes):
        return fields_wanted(item)
    check = github_field_problem if item["source"] == "github" else op_field_problem
    return next(filter(None, (check(key, value) for key, value in changes.items())), None)


def link_problem(item: dict) -> str | None:
    """Returns:
        Why a link is none of the two the sources keep: a PR or issue and a
        work package, written as OP#<id> into the GitHub text and
        owner/name#<n> into the work package's description, or a PR and an
        issue, written as Closes into the PR body.
    """
    changes, target = item["changes"], item["target"]
    other = changes.get("other") if isinstance(changes, dict) and set(changes) == {"other"} else None
    if isinstance(other, dict) and "id" in other:
        return target_problem("openproject", other, False)
    if isinstance(other, dict) and target["type"] == "pr" and target_problem("github", other, False) is None and other["type"] == "issue":
        return None
    return "a link names {other}: a work package {id, project}, or an issue {repo, number, type} when the target is a PR"


def comment_problem(item: dict) -> str | None:
    changes = item["changes"]
    return None if set(changes) == {"body"} and text(changes["body"], 1, BODY_LIMIT) else "a comment holds {body}, text of 1 to 65536 characters"


DROPS = {"pr": ("draft", lambda value: isinstance(value, bool)), "issue": ("state", lambda value: value in STATES), "work package": ("status", lambda value: whole(value, 1))}


def drop_problem(item: dict) -> str | None:
    """Returns:
        Why a board drop writes anything but the one field its target
        takes: draft of a PR, state of an issue, status of a work package.
    """
    dropped = item["target"]["type"] if item["source"] == "github" else "work package"
    field, takes = DROPS[dropped]
    return None if set(item["changes"]) == {field} and takes(item["changes"][field]) else f"a drop on a {dropped} writes {field}"


def delete_problem(item: dict) -> str | None:
    return None if item["changes"] == {} else "a delete takes no changes"


CHANGES = {"edit": fields_problem, "create": fields_problem, "comment": comment_problem, "status": drop_problem, "link": link_problem, "unlink": link_problem, "delete": delete_problem}


def changes_problem(item: dict) -> str | None:
    return CHANGES[item["action"]](item) if isinstance(item["changes"], dict) else "changes must be an object"


def action_problem(item: dict) -> str | None:
    source, action = item["source"], item["action"]
    if source not in SOURCES or not isinstance(action, str) or action not in ACTIONS[source]:
        return f"source is github or openproject, action one of {', '.join(ACTIONS.get(source, ACTIONS['github']))}"
    return None


def base_problem(item: dict) -> str | None:
    base = item["base"]
    if not isinstance(base, str) or len(base) > BASE_LIMIT or (item["action"] == "edit" and not base):
        return f"base is the version the popup showed, at most {BASE_LIMIT} characters, required for an edit"
    return None


def hold_problem(item: dict) -> str | None:
    held = item["not_before"]
    if held is None or (isinstance(held, int) and not isinstance(held, bool) and 0 < held < EPOCH_LIMIT):
        return None
    return "not_before is null or an epoch in whole seconds"


def problem(item: object) -> str | None:
    """Args:
        item: a source_item() as the page or the hub relayed it.

    Returns:
        Why the item is malformed, or None.
    """
    if not isinstance(item, dict) or set(item) != set(KEYS) or item.get("kind") != KIND:
        return f"a source write holds exactly {', '.join(KEYS)} with kind {KIND}"
    return (
        action_problem(item) or target_problem(item["source"], item["target"], item["action"] == "create") or base_problem(item) or hold_problem(item)
        or changes_problem(item) or signing.encoding_problem(item, "source") or signing.hidden_problem(item, "source")
    )


def checked(item: object) -> dict:
    """Raises:
        signing.Refused with problem() for a malformed item.
    """
    found = problem(item)
    if found:
        raise signing.Refused(found)
    return item


def closing(item: dict) -> bool:
    changes = item["changes"]
    return item["source"] == "github" and item["action"] in ("edit", "status") and changes.get("state") == "closed"


def needs_allow(item: dict) -> bool:
    """Returns:
        Whether the host asks for Allow on the desktop first: a close of a
        PR or issue, a delete and an unlink; every other write runs on the
        signature alone.
    """
    return item["action"] in ("delete", "unlink") or closing(item)


def key_of(source: str, target: dict) -> str:
    return f"github:{target['repo']}#{target['number']}" if source == "github" else f"openproject:{target['id']}"


def reference(item: dict) -> list[tuple[str, dict, str]]:
    """Returns:
        The texts a link or an unlink writes, each (source, target, token):
        OP#<id> into the PR or issue and owner/name#<n> into the work
        package's description, or Closes #<n> (Closes owner/name#<n> across
        repositories) into the PR body.
    """
    target, other = item["target"], item["changes"]["other"]
    if "id" in other:
        return [("github", target, f"OP#{other['id']}"), ("openproject", other, f"{target['repo']}#{target['number']}")]
    shown = f"#{other['number']}" if other["repo"].lower() == target["repo"].lower() else f"{other['repo']}#{other['number']}"
    return [("github", target, f"{CLOSES} {shown}")]


def holds(text_value: str, token: str) -> bool:
    return re.search(rf"(?<![\w/.-]){re.escape(token)}(?!\w)", text_value) is not None


def insert_ref(text_value: str, token: str) -> str:
    """Returns:
        text_value with token as a paragraph of its own at the end, a blank
        line before it; text_value itself when it already holds the token.
    """
    if holds(text_value, token):
        return text_value
    return token if text_value == "" else f"{text_value}\n\n{token}"


def remove_ref(text_value: str, token: str) -> str:
    """Returns:
        text_value without what insert_ref() added: the trailing paragraph
        with its blank line, else a line that holds only the token with its
        line break; text_value itself when neither is there, so a reference
        the author wrote inside a sentence stays.
    """
    if text_value == token:
        return ""
    for tail in (f"\n\n{token}", f"\r\n\r\n{token}"):
        if text_value.endswith(tail):
            return text_value[: -len(tail)]
    lines = text_value.splitlines(keepends=True)
    kept = [line for line in lines if line.rstrip("\r\n") != token]
    return "".join(kept) if len(kept) != len(lines) else text_value


def details_target(key: object) -> dict | None:
    """Returns:
        A comment item standing for the sampled target key names, which
        source_samples() and the scope check take; None for a malformed key.
    """
    if not isinstance(key, str):
        return None
    source, _, rest = key.partition(":")
    if source == "github" and "#" in rest:
        repo, number = rest.rsplit("#", 1)
        target = {"repo": repo, "number": int(number) if number.isdigit() else 0, "type": "issue"}
    elif source == "openproject" and rest.isdigit():
        target = {"id": int(rest), "project": 1}
    else:
        return None
    item = source_item(SourceWrite(action="comment", source=source, target=target, base="", changes={"body": "read"}, not_before=None))
    return item if problem(item) is None else None
