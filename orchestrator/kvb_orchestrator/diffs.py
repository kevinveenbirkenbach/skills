from __future__ import annotations

import json
import re
from pathlib import Path

from .errors import Missing, ToolError
from .records import read_json, write_atomic
from .signed import limits

DIFF_LIMIT = limits.DIFF_LIMIT
DIFF_BODY_LIMIT = limits.DIFF_BODY_LIMIT
SEALED_LIMIT = limits.SEALED_LIMIT
FILES_LIMIT = limits.FILES_LIMIT
FILE_CAP = limits.FILE_CAP
PATH_LIMIT = limits.PATH_LIMIT
STATUSES = ("A", "M", "D", "R", "B")
DIFF_KEYS = ("path", "status", "mode", "additions", "deletions", "patch", "note")
HIDDEN = (limits.WITHHELD, limits.MASKED)
NOTES = ("", *HIDDEN)
MODE = re.compile(r"[0-7]{6}(?: => [0-7]{6})?")
DIFF_SUFFIX = {"review": ".review-diff.json", "ask": ".ask-diff.json"}
SEALED_SUFFIX = {"review": ".review-sealed.json", "ask": ".ask-sealed.json"}
FILES_SUFFIX = {"review": ".review-files.json", "ask": ".ask-files.json"}
DROPPED_SUFFIXES = {kind_name: (SEALED_SUFFIX[kind_name], FILES_SUFFIX[kind_name]) for kind_name in SEALED_SUFFIX}


def counted(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def diff_entry(entry: object) -> dict:
    if not isinstance(entry, dict) or set(entry) != set(DIFF_KEYS):
        raise ToolError(f"every diff entry must be an object with exactly {', '.join(DIFF_KEYS)}")
    path, patch, mode = entry["path"], entry["patch"], entry["mode"]
    if not isinstance(path, str) or not 0 < len(path) <= PATH_LIMIT or entry["status"] not in STATUSES:
        raise ToolError(f"a diff path must be 1 to {PATH_LIMIT} characters and its status one of {', '.join(STATUSES)}")
    if not isinstance(mode, str) or not MODE.fullmatch(mode):
        raise ToolError("mode must be a git file mode, or old => new for a changed one")
    if not counted(entry["additions"]) or not counted(entry["deletions"]) or not isinstance(patch, str) or (entry["status"] == "B" and patch):
        raise ToolError("additions and deletions must be counts, patch text, empty for a binary file")
    if entry["note"] not in NOTES or (entry["note"] == limits.WITHHELD and patch):
        raise ToolError(f"note must be empty, {limits.MASKED!r} or {limits.WITHHELD!r}, the latter with an empty patch")
    return {key: entry[key] for key in DIFF_KEYS}


def valid_diff(value: object) -> list[dict]:
    """Returns:
        The review diff of requirement 003, checked: at most FILE_CAP
        entries, and at most DIFF_LIMIT bytes of JSON-encoded patch text in
        all, the bound the requesting script keeps.
    """
    if not isinstance(value, list) or len(value) > FILE_CAP:
        raise ToolError(f"diff must be a list of at most {FILE_CAP} files")
    entries = [diff_entry(entry) for entry in value]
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
        kind_name: review or ask; its sealed clear patches and its whole
            files, each of DROPPED_SUFFIXES, are deleted together.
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
