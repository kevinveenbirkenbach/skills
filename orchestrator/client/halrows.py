"""Args:
    One HAL document of the OpenProject API v3 at a time: a work package, a
    schema, a status, a project, a board, a version, a user principal or a
    linked GitHub pull request, as halclient.Client reads it.

Returns:
    Its row of openproject.json: status(), project(), board(), version(),
    user(), work_package(), github_link(), and merged_schema() over every
    schema; None for a document without the fields a row needs. The readers
    of single links and values stand beside them.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from halclient import embedded, links

TEXT = 300
BODY_TEXT = 2000
LIST_LIMIT = 20
LINK_ID = re.compile(r"/([0-9]{1,10})$")
GITHUB_URL = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100})/(?:pull|issues)/([0-9]{1,9})")
SKIPPED = ("_type", "_links", "_embedded", "id", "lockVersion")
VERSION_STATES = ("open", "locked", "closed")


def clipped(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def text(value: object) -> str:
    return clipped(value, TEXT)


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def number(value: object) -> int:
    """Returns:
        value when it is a whole number, 0 for anything else.
    """
    found = whole(value)
    return 0 if found is None else found


def link_id(link: object) -> int | None:
    found = LINK_ID.search(link.get("href") or "") if isinstance(link, dict) and isinstance(link.get("href"), str) else None
    return int(found[1]) if found else None


def named_link(link: object) -> dict | None:
    """Returns:
        {id, name} of a HAL link with a title; None for an empty one.
    """
    if not isinstance(link, dict) or not isinstance(link.get("title"), str):
        return None
    return {"id": link_id(link), "name": text(link["title"])}


def titled(value: dict) -> object:
    """Returns:
        What a formattable or a link shows: its raw text, else its title.
    """
    return value.get("raw") if "raw" in value else value.get("title")


def shown_value(value: object) -> list[str]:
    """Returns:
        The display strings of a field value: a scalar as text, a
        formattable by its raw text, a link or a list of links by their
        titles; [] for an empty value.
    """
    if isinstance(value, bool):
        return ["true" if value else "false"]
    if isinstance(value, int | float):
        return [str(value)]
    if isinstance(value, list):
        return [entry for item in value[:LIST_LIMIT] for entry in shown_value(item)]
    shown = text(titled(value) if isinstance(value, dict) else value)
    return [shown] if shown else []


def allowed_values(entry: dict) -> list[dict]:
    """Args:
        entry: one field of a work package schema.

    Returns:
        The values the field allows, embedded or linked; [] where the
        schema lists none.
    """
    return [*embedded(entry, "allowedValues"), *(link for link in links(entry).get("allowedValues") or [] if isinstance(link, dict))]


def value_titles(entry: dict) -> list[str]:
    """Returns:
        The distinct titles of the values a schema field allows, sorted.
    """
    return sorted({name for value in allowed_values(entry) for name in shown_value(value.get("name") if "name" in value else value.get("title") or value.get("value"))})


def schema_fields(raw: object) -> dict[str, dict]:
    """Args:
        raw: one work package schema of the API.

    Returns:
        {key: {name, type, custom, values}} of every field the schema
        names, custom fields (customFieldN) included; values the titles of
        its allowed values where the schema lists them.
    """
    if not isinstance(raw, dict):
        return {}
    fields = {}
    for key, entry in raw.items():
        if key.startswith("_") or not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        fields[key] = {"name": text(entry["name"]), "type": text(entry.get("type")), "custom": key.startswith("customField"), "values": value_titles(entry)[:LIST_LIMIT * 5]}
    return fields


def merged_schema(schemas: list[dict]) -> dict[str, dict]:
    """Returns:
        The fields of every schema under their key, the allowed values of
        one key united, in key order.
    """
    merged: dict[str, dict] = {}
    for schema in schemas:
        for key, field in schema_fields(schema).items():
            known = merged.get(key)
            merged[key] = {**field, "values": sorted({*known["values"], *field["values"]})} if known else field
    return dict(sorted(merged.items()))


def shaped(raws: list[dict], row: Callable[[dict], dict | None]) -> list[dict]:
    """Args:
        row: status(), project(), user() or another shaper of one document.

    Returns:
        The rows of raws, without the documents row refuses.
    """
    return [found for raw in raws if (found := row(raw)) is not None]


def epoch_day(value: object) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else ""


def status(raw: dict) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    return {"id": raw["id"], "name": text(raw["name"]), "closed": raw.get("isClosed") is True, "default": raw.get("isDefault") is True, "position": number(raw.get("position"))}


def project(raw: dict) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    return {"id": raw["id"], "identifier": text(raw.get("identifier")), "name": text(raw["name"])}


def board(raw: dict, owner: dict) -> dict | None:
    """Returns:
        {id, name, project, queries}: a board grid of owner's project with
        the query ids of its columns; None for anything else.
    """
    if whole(raw.get("id")) is None:
        return None
    widgets = raw.get("widgets") if isinstance(raw.get("widgets"), list) else embedded(raw, "widgets")
    queries = [query for widget in widgets if (query := query_id(widget)) is not None]
    return {"id": raw["id"], "name": text(raw.get("name")) or f"Board {raw['id']}", "project": owner["id"], "queries": queries}


def query_id(widget: object) -> int | None:
    """Returns:
        The query id a board column widget shows, which the API gives as a
        string; None for a widget without one.
    """
    options = widget.get("options") if isinstance(widget, dict) else None
    found = options.get("queryId") if isinstance(options, dict) else None
    if isinstance(found, str) and found.isdigit() and len(found) <= 10:
        return int(found)
    return whole(found)


def version(raw: dict, project_id: int, base: str) -> dict | None:
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    state = raw.get("status") if raw.get("status") in VERSION_STATES else "open"
    return {"id": raw["id"], "name": text(raw["name"]), "project": project_id, "start": epoch_day(raw.get("startDate")), "due": epoch_day(raw.get("endDate")), "status": state, "url": f"{base}/versions/{raw['id']}"}


def user(raw: dict) -> dict | None:
    """Returns:
        {id, name, login} of a user principal; never an email.
    """
    if whole(raw.get("id")) is None or not isinstance(raw.get("name"), str) or ("_type" in raw and raw["_type"] != "User"):
        return None
    return {"id": raw["id"], "name": text(raw["name"]), "login": text(raw.get("login"))}


def github_link(raw: dict) -> dict | None:
    """Returns:
        {repo, number, url} of a pull request OpenProject's GitHub
        integration linked; None for one without a GitHub url.
    """
    url = raw.get("htmlUrl") if isinstance(raw.get("htmlUrl"), str) else text(links(raw).get("htmlUrl", {}).get("href") if isinstance(links(raw).get("htmlUrl"), dict) else "")
    found = GITHUB_URL.match(url or "")
    return {"repo": found[1], "number": int(found[2]), "url": found[0]} if found else None


def description_text(raw: dict) -> object:
    """Returns:
        The raw text of a work package's description as the API holds it;
        "" for a work package without one.
    """
    description = raw.get("description")
    return description.get("raw") if isinstance(description, dict) else ""


def work_package(raw: dict, base: str, keys: list[str]) -> dict | None:
    """Args:
        raw: one work package element of the API.
        base: the instance base, for its url.
        keys: the schema field keys whose values the row carries.

    Returns:
        {id, subject, lock_version, project, type, status, assignee,
        priority, version, start, due, created, updated, url, description,
        fields, github}; a milestone's date is its start and due. None for
        an element without id or subject.
    """
    if whole(raw.get("id")) is None or not isinstance(raw.get("subject"), str):
        return None
    own = links(raw)
    date = epoch_day(raw.get("date"))
    fields = {key: values for key in keys if (values := shown_value(raw[key] if key in raw else own.get(key)))}
    return {
        "id": raw["id"], "subject": text(raw["subject"]), "lock_version": number(raw.get("lockVersion")),
        **{name: named_link(own.get(name)) for name in ("project", "type", "status", "assignee", "priority", "version")},
        "start": epoch_day(raw.get("startDate")) or date, "due": epoch_day(raw.get("dueDate")) or date,
        "created": text(raw.get("createdAt")), "updated": text(raw.get("updatedAt")), "url": f"{base}/work_packages/{raw['id']}",
        "description": clipped(description_text(raw), BODY_TEXT), "fields": fields, "github": [],
    }
