"""Args:
    The edit fields of one OpenProject work package: source_items.OP_EDIT
    and its custom fields.

Returns:
    op_values(), the fields as the API gives them, and op_body(), the PATCH
    body that writes changes of them; op_href() is the link of one status,
    version or user by its id.
"""

from __future__ import annotations

import halrows
import openproject
import signing
import source_items

OP_FIELDS = {"subject": "subject", "start": "startDate", "due": "dueDate"}
OP_LINKS = {"status": "statuses", "version": "versions", "assignee": "users"}
LINK_TYPES = ("CustomOption", "User", "Version", "[]")
LONG_TEXT = "Formattable"
API = openproject.API


def op_values(raw: dict) -> dict:
    """Returns:
        The edit fields of a work package as the API gives it: plain values
        and the titles of its links, custom fields included.
    """
    own = openproject.links(raw)
    values = {"subject": raw.get("subject"), "description": halrows.description_text(raw), "start": raw.get("startDate") or "", "due": raw.get("dueDate") or ""}
    values.update({name: openproject.link_id(own.get(name)) for name in OP_LINKS})
    values.update({key: (own[key].get("title") if isinstance(own.get(key), dict) else plain(raw.get(key))) for key in {*raw, *own} if source_items.CUSTOM.fullmatch(key)})
    return values


def plain(value: object) -> object:
    """Returns:
        The raw text of a long text field, any other value as it is.
    """
    return value.get("raw") if isinstance(value, dict) else value


def op_href(kind: str, ident: int | None) -> dict:
    return {"href": None if ident is None else f"{API}/{kind}/{ident}"}


def titled_href(value: dict) -> tuple[object, object]:
    """Returns:
        (title, href) of one allowed value, linked or embedded.
    """
    href = value.get("href") or openproject.links(value).get("self", {}).get("href")
    return value.get("title") or value.get("name") or value.get("value"), href


def allowed_href(schema: dict, key: str, title: object) -> dict | None:
    """Returns:
        {"href"} of the allowed value of a link field whose title is title,
        {"href": None} to clear it with None or ""; None for a plain field the schema lists
        no allowed values for.

    Raises:
        signing.Refused for a title the field does not allow.
    """
    entry = schema.get(key) if isinstance(schema.get(key), dict) else {}
    values = halrows.allowed_values(entry)
    if not values and not str(entry.get("type", "")).startswith(LINK_TYPES):
        return None
    if title is None or title == "":
        return {"href": None}
    found = next((href for name, href in map(titled_href, values) if name == title and isinstance(href, str)), None)
    if found is None:
        raise signing.Refused(f"refused: {key} does not allow {title!r}; nothing was sent")
    return {"href": found}


def long_text(schema: dict, key: str) -> bool:
    return isinstance(schema.get(key), dict) and schema[key].get("type") == LONG_TEXT


def custom_schema(op: openproject.Client, raw: dict, changes: dict) -> dict:
    """Returns:
        The schema the work package names, read only when changes write a
        custom field; {} otherwise.
    """
    if not any(source_items.CUSTOM.fullmatch(key) for key in changes):
        return {}
    href = openproject.links(raw).get("schema", {}).get("href")
    return op.request("GET", href.removeprefix(API)) if isinstance(href, str) and href.startswith(f"{API}/") else {}


def op_body(op: openproject.Client, raw: dict, changes: dict) -> dict:
    """Returns:
        The PATCH body of a work package edit with its lockVersion: plain
        fields, the description as raw text, status, version and assignee
        by id and every custom field, a link field by the href of its
        allowed value of that title and a long text as raw text, read from
        the work package's schema.
    """
    body: dict = {"lockVersion": raw.get("lockVersion")}
    links: dict = {}
    schema = custom_schema(op, raw, changes)
    for key, value in changes.items():
        if key in OP_FIELDS:
            body[OP_FIELDS[key]] = value or None
        elif key == "description":
            body["description"] = {"raw": value}
        elif key in OP_LINKS:
            links[key] = op_href(OP_LINKS[key], value)
        elif (href := allowed_href(schema, key, value)) is None:
            body[key] = {"raw": value} if long_text(schema, key) else value
        else:
            links[key] = href
    return {**body, "_links": links} if links else body
