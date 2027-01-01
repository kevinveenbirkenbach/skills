from __future__ import annotations

import hashlib
import re
import shlex

from .errors import Conflict, ToolError
from .fields import decode
from .foldreasons import PAYLOAD_REASONS
from .signed import client_module, opscripts, segments, signing, verifier

commandpaths = client_module("commandpaths", {})
filemarks = client_module("filemarks", {})
sandbox_paths = client_module("sandbox_paths", {})
shown_files = client_module("shown_files", {"commandpaths": commandpaths, "filemarks": filemarks, "opscripts": opscripts, "sandbox_paths": sandbox_paths, "shell_segments": segments, "signing": signing, "verifier": verifier})

SHAPE = {"path": str, "state": str, "reason": str, "why": str, "mark": str, "size": int, "content": str}
MARK = re.compile(r"absent|folder|device|unreadable|pipe|closed|(?:sha256|inode) [0-9a-f]{64}")


def words_of(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def agrees(entry: dict) -> bool:
    """Returns:
        Whether an entry of the SHAPE holds together: a read file the digest
        of its content, a refused one a reason and no content, and any other
        a path without a file.
    """
    if entry["state"] == shown_files.READ:
        data = entry["content"].encode("utf-8", "surrogatepass")
        return len(data) <= shown_files.PAYLOAD_LIMIT and entry["mark"] == filemarks.CONTENT + hashlib.sha256(data).hexdigest() and not entry["reason"] + entry["why"]
    if entry["state"] == shown_files.REFUSED:
        return entry["why"] in PAYLOAD_REASONS and bool(entry["reason"]) and not entry["content"]
    return entry["state"] == shown_files.QUIET and entry["mark"] in filemarks.NOTHING and not entry["reason"] + entry["why"] + entry["content"]


def shaped(entry: object) -> bool:
    return isinstance(entry, dict) and {key: type(value) for key, value in entry.items()} == SHAPE


def fits(entry: dict) -> bool:
    return entry["path"].startswith("/") and MARK.fullmatch(entry["mark"]) is not None and agrees(entry)


def awaited_in(snapshot: dict) -> bool:
    """Returns:
        Whether a card's snapshot was taken before the runner told its files;
        one an older hub took says so only by holding no preview.
    """
    return snapshot["awaited"] if "awaited" in snapshot else not snapshot.get("previewed")


def valid_listing(files: object) -> list[dict]:
    """Args:
        files: shown_files.listed() as the runner posts it.

    Raises:
        ToolError for an entry of another shape, one that does not hold
        together, a path listed twice or more contents than a card shows.
    """
    if not isinstance(files, list) or not all(map(shaped, files)):
        raise ToolError(f"files must be a list of objects with {', '.join(SHAPE)}")
    if not all(map(fits, files)):
        raise ToolError("files holds an entry whose state, mark and content do not fit")
    if len({entry["path"] for entry in files}) != len(files) or sum(entry["state"] == shown_files.READ for entry in files) > shown_files.PAYLOAD_FILES:
        raise ToolError("files lists a path twice or too many contents")
    return files


def drawn(files: list[dict]) -> list[dict]:
    """Returns:
        The listed files a card draws: each read or refused one, with the
        sha256 of a content it shows.
    """
    return [{**{key: entry[key] for key in ("path", "state", "reason", "why", "size", "content")}, "sha256": entry["mark"].removeprefix(filemarks.CONTENT) if entry["state"] == shown_files.READ else ""}
            for entry in files if entry["state"] != shown_files.QUIET]


def listing_hash(row: dict, files: list[dict]) -> str:
    return shown_files.payload_hash(row["command"], row["directory"], shown_files.bound(files))


def claimable(job: dict | None, body: bytes) -> None:
    """Args:
        body: {"shown": true} from a runner that compares the files a card
            listed with those it finds.

    Raises:
        Conflict for a job whose card listed files, claimed by an older
        runner that would start it uncompared; the job stays queued.
    """
    if decode(body).get("shown") is not True and job is not None and job.get("shown"):
        raise Conflict({"id": job["id"], "status": job["status"]})
