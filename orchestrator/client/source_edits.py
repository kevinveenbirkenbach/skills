"""Args:
    The host actor of the signed source writes of requirements 151 to 153,
    which client/runner.py runs as the operator: GitHub through the
    operator's own gh login (allow-listed `gh api` argv lists without a
    shell, every text as JSON on stdin, and `gh pr ready` for draft and
    ready), OpenProject through openproject.Client.request() with the token
    of the operator's keyring. The hub holds neither.

Returns:
    act() (the host Allow of a close, a delete or an unlink, then the
    writes of one source_items item, an edit only while the source still
    holds the version the popup showed, else the conflict with both
    versions and nothing written), scope_problem() (the item and its link
    partner lie in the host samples), details() (body, version and comment
    thread of one sampled item for the popup) and the argv allow-list.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

import github_actions
import openproject
import signing
import source_items

CONFLICT = "conflict: "
OUTPUT_LIMIT = 4000
COMMENTS_LIMIT = 50
COMMENT_TEXT = 4000
REPO = source_items.REPO.pattern
NUMBER = r"[1-9][0-9]{0,9}"
ENDPOINTS = (
    ("GET", re.compile(rf"repos/{REPO}/issues/{NUMBER}")),
    ("GET", re.compile(rf"repos/{REPO}/pulls/{NUMBER}")),
    ("GET", re.compile(rf"repos/{REPO}/issues/{NUMBER}/comments\?per_page=100")),
    ("GET", re.compile(rf"repos/{REPO}/milestones\?state=all&per_page=100")),
    ("PATCH", re.compile(rf"repos/{REPO}/issues/{NUMBER}")),
    ("POST", re.compile(rf"repos/{REPO}/issues")),
    ("POST", re.compile(rf"repos/{REPO}/issues/{NUMBER}/comments")),
)
OP_FIELDS = {"subject": "subject", "start": "startDate", "due": "dueDate"}
OP_LINKS = {"status": "statuses", "version": "versions", "assignee": "users"}
API = openproject.API
Op = Callable[[], openproject.Client]
Confirm = github_actions.Confirm
Gh = github_actions.Gh


class Conflicted(Exception):
    """Args:
        The JSON text of {key, base, now, fields: [{field, yours, theirs}]}
        the page shows side by side.
    """


def allowed(argv: list[str]) -> bool:
    """Returns:
        True for `api <endpoint>`, `api --method <M> <endpoint> --input -`
        with (M, endpoint) one of ENDPOINTS, or `pr ready <n> --repo
        <owner/name>` with an optional trailing --undo; every other argv is
        refused.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        return False
    if argv[:2] == ["pr", "ready"]:
        rest = argv[2:]
        return len(rest) in (3, 4) and re.fullmatch(NUMBER, rest[0]) is not None and rest[1] == "--repo" and re.fullmatch(REPO, rest[2]) is not None and rest[3:] in ([], ["--undo"])
    if argv[:1] != ["api"]:
        return False
    if len(argv) == 2:
        method, endpoint, rest = "GET", argv[1], []
    elif len(argv) == 6 and argv[1] == "--method":
        method, endpoint, rest = argv[2], argv[3], argv[4:]
    else:
        return False
    return rest == ([] if method == "GET" else ["--input", "-"]) and any(method == known and pattern.fullmatch(endpoint) for known, pattern in ENDPOINTS)


def gh_call(gh: Gh, argv: list[str], document: dict | None) -> object:
    """Returns:
        The parsed answer of one allowed gh call, None for an empty one.

    Raises:
        signing.Refused for an argv allowed() refuses, which never runs;
        openproject.ApiError with gh's error line when gh fails.
    """
    if not allowed(argv):
        raise signing.Refused(f"refused: {' '.join(argv[:4])[:200]} is no allow-listed gh call")
    code, out, err = gh(argv, None if document is None else json.dumps(document))
    if code != 0:
        raise openproject.ApiError(f"gh {' '.join(argv[:4])}: {github_actions.first_line(err) or github_actions.first_line(out) or f'exit {code}'}")
    try:
        return json.loads(out) if out.strip() else None
    except (ValueError, RecursionError):
        return None


def issue_of(gh: Gh, target: dict) -> dict:
    found = gh_call(gh, ["api", f"repos/{target['repo']}/issues/{target['number']}"], None)
    if not isinstance(found, dict):
        raise openproject.ApiError(f"repos/{target['repo']}/issues/{target['number']}: no object")
    return found


def patch_issue(gh: Gh, target: dict, document: dict) -> None:
    gh_call(gh, ["api", "--method", "PATCH", f"repos/{target['repo']}/issues/{target['number']}", "--input", "-"], document)


def github_values(found: dict) -> dict:
    """Returns:
        The fields of GITHUB_EDIT as an issue or PR read gives them.
    """
    milestone = found.get("milestone")
    return {
        "title": found.get("title") or "", "body": found.get("body") or "", "state": found.get("state") or "",
        "labels": [label.get("name") for label in found.get("labels") or [] if isinstance(label, dict)],
        "assignees": [person.get("login") for person in found.get("assignees") or [] if isinstance(person, dict)],
        "milestone": milestone.get("title") if isinstance(milestone, dict) else None,
    }


def conflict(key: str, base: str, now: str, changes: dict, current: dict) -> Conflicted:
    fields = [{"field": field, "yours": value, "theirs": current.get(field)} for field, value in changes.items()]
    return Conflicted(json.dumps({"key": key, "base": base, "now": now, "fields": fields}, sort_keys=True, ensure_ascii=False))


def milestone_number(gh: Gh, repo: str, title: str | None) -> int | None:
    """Raises:
        signing.Refused when the repository holds no milestone of that title.
    """
    if title is None:
        return None
    found = gh_call(gh, ["api", f"repos/{repo}/milestones?state=all&per_page=100"], None)
    number = next((entry.get("number") for entry in found or [] if isinstance(entry, dict) and entry.get("title") == title), None)
    if number is None:
        raise signing.Refused(f"refused: {repo} holds no milestone {title!r}; nothing was sent")
    return number


def github_document(gh: Gh, repo: str, changes: dict) -> dict:
    document = {key: value for key, value in changes.items() if key != "milestone"}
    return {**document, "milestone": milestone_number(gh, repo, changes["milestone"])} if "milestone" in changes else document


def github_edit(gh: Gh, item: dict) -> str:
    target = item["target"]
    current = issue_of(gh, target)
    now = str(current.get("updated_at") or "")
    if now != item["base"]:
        raise conflict(source_items.key_of("github", target), item["base"], now, item["changes"], github_values(current))
    patch_issue(gh, target, github_document(gh, target["repo"], item["changes"]))
    return f"saved {target['repo']}#{target['number']}: {', '.join(item['changes'])}"


def github_status(gh: Gh, item: dict) -> str:
    target, changes = item["target"], item["changes"]
    shown = f"{target['repo']}#{target['number']}"
    if "state" in changes:
        if issue_of(gh, target).get("state") == changes["state"]:
            return f"{shown} is {changes['state']} already"
        patch_issue(gh, target, {"state": changes["state"]})
        return f"{'closed' if changes['state'] == 'closed' else 'reopened'} {shown}"
    pull = gh_call(gh, ["api", f"repos/{target['repo']}/pulls/{target['number']}"], None)
    draft = pull.get("draft") is True if isinstance(pull, dict) else None
    if isinstance(pull, dict) and pull.get("state") != "open":
        raise signing.Refused(f"refused: {shown} is {pull.get('state')}, not open; nothing was sent")
    if draft == changes["draft"]:
        return f"{shown} is {'a draft' if draft else 'ready for review'} already"
    gh_call(gh, ["pr", "ready", str(target["number"]), "--repo", target["repo"], *(["--undo"] if changes["draft"] else [])], None)
    return f"{shown} {'back to draft' if changes['draft'] else 'ready for review'}"


def github_create(gh: Gh, item: dict) -> str:
    repo = item["target"]["repo"]
    found = gh_call(gh, ["api", "--method", "POST", f"repos/{repo}/issues", "--input", "-"], item["changes"])
    return f"created {repo}#{found.get('number') if isinstance(found, dict) else '?'}"


def github_comment(gh: Gh, item: dict) -> str:
    target = item["target"]
    gh_call(gh, ["api", "--method", "POST", f"repos/{target['repo']}/issues/{target['number']}/comments", "--input", "-"], {"body": item["changes"]["body"]})
    return f"commented on {target['repo']}#{target['number']}"


def op_path(target: dict) -> str:
    return f"/work_packages/{target['id']}"


def op_values(raw: dict) -> dict:
    """Returns:
        The edit fields of a work package as the API gives it: plain values
        and the titles of its links, custom fields included.
    """
    own = openproject.links(raw)
    description = raw.get("description")
    values = {"subject": raw.get("subject"), "description": description.get("raw") if isinstance(description, dict) else "", "start": raw.get("startDate") or "", "due": raw.get("dueDate") or ""}
    values.update({name: openproject.link_id(own.get(name)) for name in OP_LINKS})
    values.update({key: (own[key].get("title") if isinstance(own.get(key), dict) else raw.get(key)) for key in {*raw, *own} if source_items.CUSTOM.fullmatch(key)})
    return values


def op_href(kind: str, ident: int | None) -> dict:
    return {"href": None if ident is None else f"{API}/{kind}/{ident}"}


def allowed_href(schema: dict, key: str, title: object) -> dict | None:
    """Returns:
        {"href"} of the allowed value of a link field whose title is title,
        {"href": None} to clear it; None for a plain field the schema lists
        no allowed values for.

    Raises:
        signing.Refused for a title the field does not allow.
    """
    entry = schema.get(key) if isinstance(schema.get(key), dict) else {}
    allowed_values = [*openproject.embedded(entry, "allowedValues"), *(link for link in openproject.links(entry).get("allowedValues") or [] if isinstance(link, dict))]
    if not allowed_values and not str(entry.get("type", "")).startswith(("CustomOption", "User", "Version", "[]")):
        return None
    if title is None:
        return {"href": None}
    for value in allowed_values:
        href = value.get("href") or openproject.links(value).get("self", {}).get("href")
        name = value.get("title") or value.get("name") or value.get("value")
        if name == title and isinstance(href, str):
            return {"href": href}
    raise signing.Refused(f"refused: {key} does not allow {title!r}; nothing was sent")


def op_body(op: openproject.Client, raw: dict, changes: dict) -> dict:
    """Returns:
        The PATCH body of a work package edit with its lockVersion: plain
        fields, the description as raw text, status, version and assignee
        by id and every custom field, a link field by the href of its
        allowed value of that title, read from the work package's schema.
    """
    body: dict = {"lockVersion": raw.get("lockVersion")}
    links: dict = {}
    custom = [key for key in changes if source_items.CUSTOM.fullmatch(key)]
    schema_href = openproject.links(raw).get("schema", {}).get("href") if custom else None
    schema = op.request("GET", schema_href.removeprefix(API)) if isinstance(schema_href, str) and schema_href.startswith(f"{API}/") else {}
    for key, value in changes.items():
        if key in OP_FIELDS:
            body[OP_FIELDS[key]] = value or None
        elif key == "description":
            body["description"] = {"raw": value}
        elif key in OP_LINKS:
            links[key] = op_href(OP_LINKS[key], value)
        else:
            href = allowed_href(schema, key, value)
            if href is None:
                body[key] = value
            else:
                links[key] = href
    return {**body, "_links": links} if links else body


def op_edit(op: openproject.Client, item: dict) -> str:
    target = item["target"]
    raw = op.request("GET", op_path(target))
    now = str(raw.get("lockVersion"))
    if now != item["base"]:
        raise conflict(source_items.key_of("openproject", target), item["base"], now, item["changes"], op_values(raw))
    op.request("PATCH", op_path(target), None, op_body(op, raw, item["changes"]))
    return f"saved OP#{target['id']}: {', '.join(item['changes'])}"


def op_status(op: openproject.Client, item: dict) -> str:
    target, status = item["target"], item["changes"]["status"]
    raw = op.request("GET", op_path(target))
    if openproject.link_id(openproject.links(raw).get("status")) == status:
        return f"OP#{target['id']} holds status {status} already"
    op.request("PATCH", op_path(target), None, {"lockVersion": raw.get("lockVersion"), "_links": {"status": op_href("statuses", status)}})
    return f"OP#{target['id']} set to status {status}"


def op_create(op: openproject.Client, item: dict) -> str:
    changes = item["changes"]
    body = {"subject": changes["subject"], **({"description": {"raw": changes["description"]}} if changes.get("description") else {})}
    found = op.request("POST", f"/projects/{item['target']['project']}/work_packages", None, body)
    return f"created OP#{found.get('id')}"


def op_comment(op: openproject.Client, item: dict) -> str:
    target = item["target"]
    op.request("POST", f"{op_path(target)}/activities", None, {"comment": {"raw": item["changes"]["body"]}})
    return f"commented on OP#{target['id']}"


def op_delete(op: openproject.Client, item: dict) -> str:
    op.request("DELETE", op_path(item["target"]))
    return f"deleted OP#{item['target']['id']}"


def rewritten(old: str, token: str, adding: bool) -> str:
    return source_items.insert_ref(old, token) if adding else source_items.remove_ref(old, token)


def write_ref(gh: Gh, op: Op, source: str, target: dict, token: str, adding: bool) -> str:
    """Returns:
        What one side of a link did: the text read now with token inserted
        or removed and written back only when it changed, every other byte
        as it was; a work package keeps its lockVersion.
    """
    if source == "github":
        old = issue_of(gh, target).get("body") or ""
        new = rewritten(old, token, adding)
        if new != old:
            patch_issue(gh, target, {"body": new})
        return f"{target['repo']}#{target['number']}: {token} {('added' if adding else 'removed') if new != old else 'unchanged'}"
    client = op()
    raw = client.request("GET", op_path(target))
    description = raw.get("description")
    old = (description.get("raw") if isinstance(description, dict) else "") or ""
    new = rewritten(old, token, adding)
    if new != old:
        client.request("PATCH", op_path(target), None, {"lockVersion": raw.get("lockVersion"), "description": {"raw": new}})
    return f"OP#{target['id']}: {token} {('added' if adding else 'removed') if new != old else 'unchanged'}"


def link(gh: Gh, op: Op, item: dict) -> str:
    adding = item["action"] == "link"
    return "; ".join(write_ref(gh, op, source, target, token, adding) for source, target, token in source_items.reference(item))


GITHUB = {"edit": github_edit, "status": github_status, "create": github_create, "comment": github_comment}
OPENPROJECT = {"edit": op_edit, "status": op_status, "create": op_create, "comment": op_comment, "delete": op_delete}


def confirm_text(item: dict, title: str) -> str:
    target, words = item["target"], {"delete": "Delete", "unlink": "Unlink"}.get(item["action"], "Close")
    shown = f"{target['repo']}#{target['number']}" if item["source"] == "github" else f"OP#{target['id']}"
    other = item["changes"].get("other") if item["action"] == "unlink" else None
    partner = "" if other is None else f" from {'OP#' + str(other['id']) if 'id' in other else other['repo'] + '#' + str(other['number'])}"
    return f'{words} {shown}{partner}\n"{github_actions.shown(title)}"'


def result(output: str, code: int | None, refused: bool) -> dict:
    return {"output": output[:OUTPUT_LIMIT], "code": code, "refused": refused}


def act(item: dict, gh: Gh, op: Op, confirm: Confirm, title: str) -> dict:
    """Args:
        item: a source_items.checked() item whose signature the runner verified.
        gh: the gh call.
        op: makes the OpenProject client with the keyring token; called
            only when the item writes to OpenProject.
        confirm: the host confirmation of github_actions.notifier().
        title: the sampled title of the target, for the notification.

    Returns:
        {"output", "code", "refused"}: refused and nothing written when the
        host Allow of source_items.needs_allow() is not given or a
        precondition fails; refused with CONFLICT and the JSON of both
        versions when an edit's source moved past its base; code 1 with the
        error once a write fails, never retried; code 0 once done.
    """
    if source_items.needs_allow(item):
        given, why = confirm(confirm_text(item, title))
        if not given:
            return result(why or f"{github_actions.ON_HOST}: not confirmed; nothing was sent", None, True)
    try:
        if item["action"] in ("link", "unlink"):
            return result(link(gh, op, item), 0, False)
        if item["source"] == "github":
            return result(GITHUB[item["action"]](gh, item), 0, False)
        return result(OPENPROJECT[item["action"]](op(), item), 0, False)
    except Conflicted as found:
        return result(f"{CONFLICT}{found}", None, True)
    except signing.Refused as error:
        return result(str(error), None, True)
    except openproject.ApiError as error:
        return result(f"failed: {error}", 1, False)


def sampled_wp(found: dict, ident: int) -> dict | None:
    return next((row for row in found.get("work_packages") or [] if isinstance(row, dict) and row.get("id") == ident), None)


def side_problem(source: str, target: dict, creating: bool, github: tuple[dict, dict], op_sample: dict) -> str | None:
    """Args:
        github: (host sources file, github.json) of the GitHub sampler.
        op_sample: the OpenProject sampler's openproject.json.

    Returns:
        Why one side lies outside the configured sources: a repository
        github_actions.source_problem() refuses, a PR or issue the sample
        lacks, a work package the OpenProject sample lacks or a project
        none of its work packages or ticked projects names.
    """
    if source == "github":
        probe = {"repo": target["repo"], "number": target["number"]}
        outside = github_actions.source_problem(probe, github[0], github[1])
        if outside or creating:
            return outside
        rows = github_actions.sampled_rows(github[1])
        known = any(str(row.get("repo")).lower() == target["repo"].lower() and row.get("number") == target["number"] for row in rows)
        return None if known else f"{target['repo']}#{target['number']} is not in the GitHub sample"
    if creating:
        config = op_sample.get("config") if isinstance(op_sample.get("config"), dict) else {}
        projects = {row["project"].get("id") for row in op_sample.get("work_packages") or [] if isinstance(row, dict) and isinstance(row.get("project"), dict)}
        return None if target["project"] in {*projects, *(config.get("projects") or [])} else f"project {target['project']} is none of the ticked OpenProject sources"
    return None if sampled_wp(op_sample, target["id"]) else f"OP#{target['id']} is not in the OpenProject sample"


def scope_problem(item: dict, github: tuple[dict, dict], op_sample: dict) -> str | None:
    """Returns:
        side_problem() of the target and, for a link, of its partner.
    """
    sides = [(item["source"], item["target"], item["action"] == "create")]
    if item["action"] in ("link", "unlink"):
        other = item["changes"]["other"]
        sides.append(("openproject" if "id" in other else "github", other, False))
    return next(filter(None, (side_problem(source, target, creating, github, op_sample) for source, target, creating in sides)), None)


def comment_rows(rows: object, author: Callable[[dict], str], body: Callable[[dict], str], created: str) -> list[dict]:
    listed = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    shaped = [{"author": author(row)[:100], "body": body(row)[:COMMENT_TEXT], "created": str(row.get(created) or "")[:40]} for row in listed]
    return [row for row in shaped if row["body"]][-COMMENTS_LIMIT:]


def details(key: str, gh: Gh, op: Op) -> dict:
    """Args:
        key: source_items.key_of() of a sampled PR, issue or work package.

    Returns:
        {key, version, values, comments}: the base a Save sends, the edit
        fields as the source holds them now and the last COMMENTS_LIMIT
        comments {author, body, created}, oldest first; {key, error} when
        a read fails.
    """
    try:
        if key.startswith("github:"):
            repo, number = key.removeprefix("github:").rsplit("#", 1)
            target = {"repo": repo, "number": int(number)}
            found = issue_of(gh, target)
            thread = gh_call(gh, ["api", f"repos/{repo}/issues/{number}/comments?per_page=100"], None)
            comments = comment_rows(thread, lambda row: str((row.get("user") or {}).get("login") or ""), lambda row: str(row.get("body") or ""), "created_at")
            return {"key": key, "version": str(found.get("updated_at") or ""), "values": github_values(found), "comments": comments}
        client = op()
        ident = int(key.removeprefix("openproject:"))
        raw = client.request("GET", f"/work_packages/{ident}")
        activities = openproject.embedded(client.request("GET", f"/work_packages/{ident}/activities"), "elements")
        comments = comment_rows(activities, lambda row: str((openproject.links(row).get("user") or {}).get("title") or ""), lambda row: str((row.get("comment") or {}).get("raw") or ""), "createdAt")
        return {"key": key, "version": str(raw.get("lockVersion")), "values": op_values(raw), "comments": comments}
    except (openproject.ApiError, signing.Refused, ValueError) as error:
        return {"key": key, "error": str(error)[:300]}
