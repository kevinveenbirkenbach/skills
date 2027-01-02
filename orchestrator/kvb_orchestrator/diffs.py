from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from .errors import Missing, ToolError
from .records import read_json, write_atomic
from .signed import limits, signing

DIFF_LIMIT = limits.DIFF_LIMIT
DIFF_BODY_LIMIT = limits.DIFF_BODY_LIMIT
SEALED_LIMIT = limits.SEALED_LIMIT
FILES_LIMIT = limits.FILES_LIMIT
FILE_CAP = limits.FILE_CAP
PATH_LIMIT = limits.PATH_LIMIT
STATUSES = ("A", "M", "D", "R", "B")
DIFF_KEYS = ("path", "status", "mode", "additions", "deletions", "patch", "note")
MOVED = "from"
MOVED_STATUSES = ("R", "B")
PROVENANCE = "provenance"
PROVENANCES = ("parent", "moved")
HIDDEN = (limits.WITHHELD, limits.MASKED)
NOTES = ("", *HIDDEN, *limits.UNSHOWN, limits.GITLINK_NOTE)
MODE = re.compile(r"[0-7]{6}(?: => [0-7]{6})?")
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
BRANCH_LIMIT = 200
BRANCH = re.compile(rf"[A-Za-z0-9._/+-]{{1,{BRANCH_LIMIT}}}")
DIFF_SUFFIX = {"review": ".review-diff.json", "ask": ".ask-diff.json"}
SEALED_SUFFIX = {"review": ".review-sealed.json", "ask": ".ask-sealed.json"}
FILES_SUFFIX = {"review": ".review-files.json", "ask": ".ask-files.json", "decision": ".decision-files.json"}
IMAGES_SUFFIX = {"review": ".review-images.json", "ask": ".ask-images.json"}
DROPPED_SUFFIXES = {**{kind_name: (SEALED_SUFFIX[kind_name], FILES_SUFFIX[kind_name], IMAGES_SUFFIX[kind_name]) for kind_name in SEALED_SUFFIX}, "decision": (FILES_SUFFIX["decision"],)}
DOCUMENT_CAP = 12
DOCUMENT_SUFFIX = ".md"
SALT_BYTES = 32
ASK_PARTS = ("salt", "rules_sha256", "files_sha256", "parent", "branch", "message")


def counted(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def entry_shape(entry: object) -> dict:
    """Returns:
        entry when it is an object with exactly DIFF_KEYS, beside them MOVED
        (moved_from() checks it) and PROVENANCE only as one of PROVENANCES.
    """
    if not isinstance(entry, dict) or set(entry) - {MOVED, PROVENANCE} != set(DIFF_KEYS) or (PROVENANCE in entry and entry[PROVENANCE] not in PROVENANCES):
        raise ToolError(f"every diff entry must be an object with exactly {', '.join(DIFF_KEYS)}, a moved one with {MOVED} too, and {PROVENANCE} one of {', '.join(PROVENANCES)} when it has one")
    return entry


def entry_place(entry: dict) -> None:
    path, mode = entry["path"], entry["mode"]
    if not isinstance(path, str) or not 0 < len(path) <= PATH_LIMIT or entry["status"] not in STATUSES:
        raise ToolError(f"a diff path must be 1 to {PATH_LIMIT} characters and its status one of {', '.join(STATUSES)}")
    if not isinstance(mode, str) or not MODE.fullmatch(mode):
        raise ToolError("mode must be a git file mode, or old => new for a changed one")


def entry_counts(entry: dict) -> None:
    if not counted(entry["additions"]) or not counted(entry["deletions"]) or not isinstance(entry["patch"], str) or (entry["status"] == "B" and entry["patch"]):
        raise ToolError("additions and deletions must be counts, patch text, empty for a binary file")


def entry_note(entry: dict, never: list[str]) -> None:
    """Args:
        never: as diff_entry() takes it.
    """
    note, binary_status = entry["note"], entry["status"] == "B"
    if binary_status and (entry["mode"] != limits.OPAQUE_MODE or not limits.never_listed(entry["path"], never)):
        raise ToolError(f"only a file of mode {limits.OPAQUE_MODE} on the never-diff list of Controls › Diffs may ship as binary")
    binary = binary_status and isinstance(note, str) and limits.BINARY.fullmatch(note)
    if not (binary or note in NOTES) or (note in (limits.WITHHELD, *limits.UNSHOWN) and entry["patch"]):
        raise ToolError(f"note must be empty, {limits.MASKED!r}, {limits.WITHHELD!r}, {limits.GITLINK_NOTE!r}, one of {limits.UNSHOWN!r}, all but the masked and the gitlink with an empty patch, or a binary file's size and sha256")


def moved_from(entry: dict) -> dict:
    """Returns:
        {MOVED: the path a renamed entry (status R) or a moved binary one
        came from}, {} for an entry without; ToolError for an R entry
        without it, or one that names its own path or stands beside
        another status.
    """
    if MOVED not in entry:
        if entry["status"] == "R":
            raise ToolError(f"a renamed entry names the path it moved {MOVED}")
        return {}
    old = entry[MOVED]
    if entry["status"] not in MOVED_STATUSES or not isinstance(old, str) or not 0 < len(old) <= PATH_LIMIT or old == entry["path"]:
        raise ToolError(f"{MOVED} must be a path of 1 to {PATH_LIMIT} characters other than the entry's own, beside status {' or '.join(MOVED_STATUSES)}")
    return {MOVED: old}


def diff_entry(entry: object, never: list[str]) -> dict:
    """Args:
        never: the never-diff list in force (settings diffs.never); only a
            path it lists may ship as binary.

    Returns:
        The entry's DIFF_KEYS, its PROVENANCE when it carries one of
        PROVENANCES, and its MOVED path (moved_from()).
    """
    checked = entry_shape(entry)
    entry_place(checked)
    entry_counts(checked)
    entry_note(checked, never)
    return {**{key: checked[key] for key in (*DIFF_KEYS, PROVENANCE) if key in checked}, **moved_from(checked)}


def valid_diff(value: object, never: list[str]) -> list[dict]:
    """Args:
        never: as diff_entry() takes it.

    Returns:
        The review diff of requirement 003, checked: at most FILE_CAP
        entries, each path once, and at most DIFF_LIMIT bytes of
        JSON-encoded patch text in all, the bound the requesting script
        keeps.
    """
    if not isinstance(value, list) or len(value) > FILE_CAP:
        raise ToolError(f"diff must be a list of at most {FILE_CAP} files")
    entries = [diff_entry(entry, never) for entry in value]
    paths = [entry[key] for entry in entries for key in ("path", MOVED) if key in entry]
    if len(set(paths)) != len(paths):
        raise ToolError(f"a diff must list each path once, a moved entry's {MOVED} path too")
    if sum(len(json.dumps(entry["patch"], ensure_ascii=False).encode("utf-8")) for entry in entries) > DIFF_LIMIT:
        raise ToolError(f"the patches of a diff must stay within {DIFF_LIMIT} bytes")
    return entries


def valid_sealed(value: object, diff: list[dict] | None) -> dict[str, str]:
    """Returns:
        The clear patches a request seals apart from its diff, checked: an
        object from the path of a masked or withheld file of diff to its
        patch text, at most SEALED_LIMIT bytes of JSON-encoded text in all;
        none without a diff.
    """
    hidden = {entry["path"] for entry in diff or [] if entry["note"] in HIDDEN}
    if not isinstance(value, dict) or not all(isinstance(patch, str) for patch in value.values()) or not set(value) <= hidden:
        raise ToolError("sealed must map the path of a masked or withheld file of the diff to its patch text")
    if sum(len(json.dumps(patch, ensure_ascii=False).encode("utf-8")) for patch in value.values()) > SEALED_LIMIT:
        raise ToolError(f"the sealed patches must stay within {SEALED_LIMIT} bytes")
    return dict(value)


def valid_files(value: object, diff: list[dict] | None) -> dict[str, dict]:
    """Returns:
        The whole files a request carries for the File mode, checked: an
        object from the path of a diff file that is neither binary nor
        withheld to {"old", "new"}, each its text or None, old None exactly
        for an added file and new None exactly for a deleted one, at most
        FILES_LIMIT bytes of JSON-encoded text in all; none without a diff.
    """
    statuses = {entry["path"]: entry["status"] for entry in diff or [] if entry["status"] != "B" and entry["note"] != limits.WITHHELD}
    if not isinstance(value, dict) or not set(value) <= set(statuses):
        raise ToolError("files must map the path of a diff file that is neither binary nor withheld to its old and new text")
    for path, sides in value.items():
        if not isinstance(sides, dict) or set(sides) != {"old", "new"} or not all(text is None or isinstance(text, str) for text in sides.values()):
            raise ToolError("every whole file must be an object with exactly old and new, each text or null")
        if (sides["old"] is None) != (statuses[path] == "A") or (sides["new"] is None) != (statuses[path] == "D"):
            raise ToolError("old must be null exactly for an added file and new exactly for a deleted one")
    if sum(len(json.dumps(text, ensure_ascii=False).encode("utf-8")) for sides in value.values() for text in sides.values() if text is not None) > FILES_LIMIT:
        raise ToolError(f"the whole files must stay within {FILES_LIMIT} bytes")
    return {path: {"old": sides["old"], "new": sides["new"]} for path, sides in value.items()}


def valid_documents(value: object) -> dict[str, dict]:
    """Returns:
        The Markdown documents a decision carries for the operator to read
        on its card (210), checked: a list of at most DOCUMENT_CAP distinct
        {path, text}, each path a relative .md path of at most PATH_LIMIT
        characters, at most FILES_LIMIT bytes of JSON-encoded text in all;
        as whole files, old None and new the text.
    """
    if not isinstance(value, list) or len(value) > DOCUMENT_CAP or not all(isinstance(entry, dict) and set(entry) == {"path", "text"} for entry in value):
        raise ToolError(f"documents must be a list of at most {DOCUMENT_CAP} objects with exactly path and text")
    paths = [entry["path"] for entry in value]
    if len(set(paths)) != len(paths) or not all(isinstance(path, str) and 0 < len(path) <= PATH_LIMIT and path.endswith(DOCUMENT_SUFFIX) and not path.startswith("/") and ".." not in path.split("/") for path in paths):
        raise ToolError(f"every document path must be a distinct relative {DOCUMENT_SUFFIX} path of at most {PATH_LIMIT} characters")
    if not all(isinstance(entry["text"], str) for entry in value) or sum(len(json.dumps(entry["text"], ensure_ascii=False).encode("utf-8")) for entry in value) > FILES_LIMIT:
        raise ToolError(f"every document text must be a string, all within {FILES_LIMIT} bytes")
    return {entry["path"]: {"old": None, "new": entry["text"]} for entry in value}


def files_file(folder: Path, kind_name: str, item_id: str) -> Path:
    return folder / f"{item_id}{FILES_SUFFIX[kind_name]}"


def files_bytes(files: dict[str, dict]) -> bytes:
    return json.dumps({"files": files}, ensure_ascii=False).encode("utf-8")


def store_files(folder: Path, kind_name: str, item_id: str, files: dict[str, dict]) -> None:
    write_atomic(files_file(folder, kind_name, item_id), files_bytes(files))


def stored_files(folder: Path, kind_name: str, item_id: str) -> dict[str, dict]:
    data = read_json(files_file(folder, kind_name, item_id)) if kind_name in FILES_SUFFIX else None
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise Missing(item_id)
    return data["files"]


def diff_bytes(diff: list[dict]) -> bytes:
    return json.dumps({"diff": diff}, ensure_ascii=False).encode("utf-8")


def sealed_bytes(sealed: dict[str, str]) -> bytes:
    return json.dumps({"sealed": sealed}, ensure_ascii=False).encode("utf-8")


def sealed_file(folder: Path, kind_name: str, item_id: str) -> Path:
    return folder / f"{item_id}{SEALED_SUFFIX[kind_name]}"


def drop_sealed(folder: Path, kind_name: str, item_id: str) -> None:
    """Args:
        kind_name: review or ask; its sealed clear patches, its whole files
            and its pictures, each of DROPPED_SUFFIXES, are deleted together.
    """
    for suffix in DROPPED_SUFFIXES[kind_name]:
        (folder / f"{item_id}{suffix}").unlink(missing_ok=True)


def store_sealed(folder: Path, kind_name: str, item_id: str, sealed: dict[str, str]) -> None:
    write_atomic(sealed_file(folder, kind_name, item_id), sealed_bytes(sealed))


def stored_sealed(folder: Path, kind_name: str, item_id: str) -> dict[str, str]:
    data = read_json(sealed_file(folder, kind_name, item_id))
    if not isinstance(data, dict) or not isinstance(data.get("sealed"), dict):
        raise Missing(item_id)
    return data["sealed"]


def store_diff(folder: Path, kind_name: str, item_id: str, diff: list[dict]) -> None:
    write_atomic(folder / f"{item_id}{DIFF_SUFFIX[kind_name]}", diff_bytes(diff))


def stored_diff(folder: Path, kind_name: str, item_id: str) -> dict:
    data = read_json(folder / f"{item_id}{DIFF_SUFFIX[kind_name]}") if kind_name in DIFF_SUFFIX else None
    if not isinstance(data, dict) or not isinstance(data.get("diff"), list):
        raise Missing(item_id)
    return {"kind": kind_name, "id": item_id, "diff": data["diff"]}


def bound_diff(folder: Path, review: dict) -> dict:
    """Args:
        folder: the hub's page folder the review's diff is stored in.
        review: the review record, with the diff_sha256, sealed_sha256 and
            files_sha256 its request or first preview stored.

    Returns:
        stored_diff() of the review; Missing when signing.bound_digest() of
        the stored diff and the record's part digests is not diff_sha256, so
        the page never shows a diff other than the one the operator's
        signature binds (signing.review_item()).
    """
    found = stored_diff(folder, "review", review["id"])
    if not bound(found["diff"], review):
        raise Missing(review["id"])
    return found


def bound(diff: list[dict] | None, review: dict) -> bool:
    return diff is not None and signing.bound_digest(diff, review.get("sealed_sha256", ""), review.get("files_sha256", ""), review.get("rules_sha256", ""), review.get("message", ""), review.get("parent", ""), review.get("view", ""), review.get("upstream", "")) == review.get("diff_sha256", "")


def upstream_of(arguments: dict, view: str) -> str:
    """Returns:
        The upstream a review request names (signing.UPSTREAM: "<github
        https URL> <head>", or "<github https URL> <branch> <head>" for a
        branch other than its default HEAD), "" for none; only beside a
        resolution or upstream view and never missing beside a
        signing.UPSTREAM_VIEW, ToolError otherwise.
    """
    upstream = arguments.get("upstream", "")
    if upstream and (not isinstance(upstream, str) or not signing.UPSTREAM.fullmatch(upstream) or not view):
        raise ToolError("upstream must be '<https://github.com/owner/repo> [<branch>] <head commit id>' beside a resolution or upstream view")
    if view == signing.UPSTREAM_VIEW and not upstream:
        raise ToolError("an upstream view names the upstream its second parent is in")
    return upstream


def view_of(arguments: dict, diff: list[dict] | None, parent: str) -> str:
    """Returns:
        The view a review request names (signing.VIEWS), "" for none: a
        signing.RESOLUTION view only for a shipped diff of a merge of
        exactly two parents, which the runner preview never draws;
        ToolError otherwise.
    """
    view = arguments.get("view", "")
    if view not in signing.VIEWS:
        raise ToolError(f"view must be one of {', '.join(map(repr, signing.VIEWS))}")
    if view and (diff is None or len(parent.split(" ")) != 2):
        raise ToolError("a resolution view ships its diff and names exactly two parents")
    return view


def parent_of(arguments: dict) -> str:
    """Returns:
        The parents a review request or commit ask names: the full object id
        of the commit its diff is drawn against and the commit gets as its
        first parent, then for a merge each merged commit, space-joined; ""
        for none.
    """
    named = arguments.get("parent", "")
    parts = named.split(" ") if isinstance(named, str) and named else []
    if not isinstance(named, str) or not all(OBJECT_ID.fullmatch(one) for one in parts) or len(set(parts)) != len(parts):
        raise ToolError("parent must be full commit ids, space-joined, none repeated")
    return named


def branch_of(arguments: dict) -> str:
    """Returns:
        The branch a commit ask names, without refs/heads/: the branch its
        granted commit lands on, which the ask digest binds
        (signing.ask_digest()); "" for none.
    """
    named = arguments.get("branch", "")
    if not isinstance(named, str) or not (named == "" or BRANCH.fullmatch(named)):
        raise ToolError(f"branch must be a branch name of at most {BRANCH_LIMIT} characters")
    return named


def ask_message_of(arguments: dict) -> str:
    """Returns:
        The commit message a commit ask names whose command reads it from a
        -F file (staged_diff.message_text()), at most
        limits.COMMIT_MESSAGE_LIMIT bytes of UTF-8 with no hidden character
        on any line, which the ask digest binds (signing.ask_digest()) and
        its cards show; "" for one whose command holds its message.
    """
    named = arguments.get("message", "")
    if not isinstance(named, str) or len(named.encode("utf-8", "surrogatepass")) > limits.COMMIT_MESSAGE_LIMIT:
        raise ToolError(f"message must be text of at most {limits.COMMIT_MESSAGE_LIMIT} bytes of UTF-8")
    hidden = signing.hidden_problem([{"message": line} for line in named.split("\n")], "message")
    if hidden:
        raise ToolError(hidden)
    return named


def rules_of(arguments: dict) -> str:
    """Returns:
        The rules_sha256 a review request or runner preview names, the
        staged_diff.rules_digest() of the MEDUSA rules its diff was masked
        with, which the card shows and approval.py verify recomputes; ""
        when it names none, which verify never matches.
    """
    named = arguments.get("rules_sha256", "")
    if not isinstance(named, str) or not (named == "" or signing.HASH.fullmatch(named)):
        raise ToolError("rules_sha256 must be a sha256 hex digest")
    return named


def salt_of(arguments: dict) -> str:
    """Returns:
        The salt a review request names, 64 hex digits its requester drew
        (approval.py request_review), or one the hub draws for a request
        without.
    """
    if "salt" not in arguments:
        return secrets.token_hex(SALT_BYTES)
    salt = arguments["salt"]
    if not isinstance(salt, str) or not signing.HASH.fullmatch(salt):
        raise ToolError(f"salt must be {SALT_BYTES} bytes in lowercase hex")
    return salt


def part_of(arguments: dict, part: str, value: dict | None, salt: str) -> str:
    """Args:
        arguments: a review request's or runner preview's fields.
        part: sealed or files.
        value: the checked part they ship, None for none.
        salt: the review's salt.

    Returns:
        The part's signing.part_digest(): of value when shipped, else the
        <part>_sha256 they name for a part left out of the body, else of
        {}; ToolError when value and <part>_sha256 disagree.
    """
    named = arguments.get(f"{part}_sha256")
    if named is not None and (not isinstance(named, str) or not signing.HASH.fullmatch(named)):
        raise ToolError(f"{part}_sha256 must be a sha256 hex digest")
    own = signing.part_digest({} if value is None else value, salt)
    if value is not None and named is not None and named != own:
        raise ToolError(f"{part}_sha256 is not the digest of the {part} shipped")
    return named if value is None and named is not None else own


def shipped_diff(payload: dict, never: list[str]) -> tuple[list[dict] | None, dict[str, str], dict[str, dict]]:
    """Args:
        payload: the hook's ask; its diff, sealed and files are popped.
        never: as diff_entry() takes it.

    Returns:
        The diff (valid_diff()), sealed patches (valid_sealed()) and whole
        files (valid_files()) the ask ships; None, {} and {} for what it
        leaves out.
    """
    diff = valid_diff(payload.pop("diff"), never) if "diff" in payload else None
    sealed = valid_sealed(payload.pop("sealed"), diff) if "sealed" in payload else {}
    files = valid_files(payload.pop("files"), diff) if "files" in payload else {}
    return diff, sealed, files


def ask_digests(payload: dict, shipped: tuple[list[dict] | None, dict[str, str], dict[str, dict]]) -> dict:
    """Args:
        payload: the hook's ask; its ASK_PARTS are popped.
        shipped: shipped_diff() of the ask.

    Returns:
        For an ask with a diff its part digests (part_of(), rules_of(),
        parent_of(), branch_of(), ask_message_of()) and as diff_sha256 the
        signing.ask_digest() the hook bound them with; {} for an ask
        without, ToolError when it names a part all the same.
    """
    diff, sealed, files = shipped
    bound_parts = {name: payload.pop(name) for name in ASK_PARTS if name in payload}
    if diff is None and bound_parts:
        raise ToolError("salt, rules_sha256, files_sha256, parent, branch and message bind the parts of a shipped diff; an ask without diff names none")
    salt = salt_of(bound_parts)
    parts = {"sealed_sha256": part_of({}, "sealed", sealed, salt), "files_sha256": part_of(bound_parts, "files", files or None, salt), "rules_sha256": rules_of(bound_parts), "parent": parent_of(bound_parts),
             "branch": branch_of(bound_parts), "message": ask_message_of(bound_parts)}
    return {} if diff is None else {**parts, "diff_sha256": signing.ask_digest(diff, parts)}


def raw_digests(raw: bool, tool: str, diff: list[dict] | None, digests: dict) -> dict:
    """Args:
        raw: the raw flag of an ask (flag_of()).
        tool: its tool.
        diff: its shipped diff, None for none.
        digests: ask_digests() of it.

    Returns:
        digests; for a raw ask {"diff_sha256": signing.raw_digest()}, and
        ToolError for one that is no Bash ask without a diff.
    """
    if not raw:
        return digests
    if diff is not None or tool != "Bash":
        raise ToolError("only a Bash ask without a diff goes raw")
    return {"diff_sha256": signing.raw_digest()}


def store_shipped(folder: Path, ask_id: str, shipped: tuple[list[dict] | None, dict[str, str], dict[str, dict]]) -> None:
    """Args:
        folder: the hub's page folder.
        ask_id: the id of the ask.
        shipped: shipped_diff() of the ask; what it ships is stored under
            the id, nothing of what it leaves out.
    """
    diff, sealed, files = shipped
    if diff is not None:
        store_diff(folder, "ask", ask_id, diff)
    if sealed:
        store_sealed(folder, "ask", ask_id, sealed)
    if files:
        store_files(folder, "ask", ask_id, files)


def bound_part(review: dict, part: str, value: dict) -> dict:
    """Args:
        part: sealed or files.
        value: the review's stored sealed patches or whole files.

    Returns:
        value while signing.part_digest() of it is the record's
        <part>_sha256; Missing otherwise.
    """
    if signing.part_digest(value, review.get("salt", "")) != review.get(f"{part}_sha256", ""):
        raise Missing(review["id"])
    return value


def bound_documents(decision: dict, documents: dict) -> dict:
    """Returns:
        documents, a decision's stored documents (210), while
        signing.documents_digest() of them and its pictures (483) is the
        documents_sha256 its record holds and its choice item signs; Missing
        otherwise.
    """
    if signing.documents_digest({**documents, **signing.pictures_shown(decision.get("pictures", []))}) != decision.get("documents_sha256", ""):
        raise Missing(decision["id"])
    return documents
