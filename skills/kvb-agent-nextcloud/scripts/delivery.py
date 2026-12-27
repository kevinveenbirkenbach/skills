from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from davclient import Cloud, Entry
from localcopy import bare
from pathrules import Refused, sensitive

USER_SHARE = 0
READ = 1


@dataclass(frozen=True)
class Wanted:
    fileid: str
    sha256: str


def ignore(_block: bytes) -> None:
    return None


def own(entry: Entry | None, folder: bool) -> Entry:
    """Returns:
        The entry when it is of that kind and belongs to the account itself.
        Who else sees a mounted place is known only to its owner.
    """
    if entry is None or entry.folder != folder:
        raise Refused("the folder does not exist" if folder else "the file does not exist")
    if entry.foreign:
        raise Refused("the place is shared by somebody else or mounted, so its audience cannot be checked")
    return entry


def direct(share: dict, receiver: str | None) -> bool:
    return receiver is not None and (share.get("share_type"), share.get("share_with"), share.get("permissions")) == (USER_SHARE, receiver, READ)


def audience(cloud: Cloud, names: tuple[str, ...], receiver: str | None) -> list[dict]:
    """Args:
        names: the place; it and every folder above it are checked.
        receiver: the one account that may read there, None for nobody.

    Returns:
        The shares on the place itself.
    """
    found: list[dict] = []
    for depth in range(1, len(names) + 1):
        answer = cloud.ocs("GET", "shares", {"path": "/" + "/".join(names[:depth]), "reshares": "true"})
        if not isinstance(answer, list):
            raise Refused("the list of shares is not readable")
        found = answer
        if not all(direct(share, receiver) for share in found):
            raise Refused(f"level {depth} of the path has a share that is not read-only for the receiver alone; nothing was removed")
    return found


def upload(cloud: Cloud, source: Path, names: tuple[str, ...], receiver: str | None, etag: str | None) -> dict:
    """Args:
        etag: the version that may be replaced; None creates only.
    """
    if sensitive(source.name) or sensitive(source.resolve().name):
        raise Refused("the source looks like a credential")
    own(cloud.one("/".join(names[:-1])), True)
    audience(cloud, names[:-1], receiver)
    path = "/".join(names)
    present = cloud.one(path)
    if present is not None:
        own(present, False)
        audience(cloud, names, receiver)
    with source.open("rb") as handle:
        sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
        size = os.fstat(handle.fileno()).st_size
        handle.seek(0)
        outcome = "already there"
        if present is None or present.size != size or cloud.fetch(present, ignore) != sha256:
            cloud.put(path, handle, {"Content-Length": str(size), **condition(present, etag)})
            outcome = "uploaded"
    stored = own(cloud.one(path), False)
    if cloud.fetch(stored, ignore) != sha256:
        raise Refused("the file on the server differs from the source")
    audience(cloud, names, receiver)
    return {"outcome": outcome, "file_id": stored.fileid, "etag": stored.etag, "sha256": sha256, "size": size}


def condition(present: Entry | None, etag: str | None) -> dict[str, str]:
    if present is None and etag is None:
        return {"If-None-Match": "*"}
    if present is None or etag is None:
        raise Refused("another file is there; --replace-etag names the version to replace" if present else "the version to replace does not exist")
    if bare(present.etag) != bare(etag):
        raise Refused("the file on the server is not the version of --replace-etag")
    return {"If-Match": present.etag}


def known(cloud: Cloud, receiver: str) -> None:
    answer = cloud.ocs("GET", "sharees", {"search": receiver, "itemType": "file", "perPage": "50", "lookup": "false"})
    try:
        users = [*answer["exact"]["users"], *answer["users"]]
        names = {user["value"]["shareWith"] for user in users}
    except (KeyError, TypeError):
        raise Refused("the search for the receiver gave no readable answer") from None
    if receiver not in names:
        raise Refused("the receiver has no account with exactly this name")


def share(cloud: Cloud, names: tuple[str, ...], wanted: Wanted, receiver: str) -> dict:
    if receiver == cloud.user:
        raise Refused("the receiver is the account itself")
    path = "/".join(names)
    entry = own(cloud.one(path), False)
    if entry.fileid != wanted.fileid or cloud.fetch(entry, ignore) != wanted.sha256:
        raise Refused("the file on the server is not the one of --file-id and --sha256")
    known(cloud, receiver)
    found, outcome = audience(cloud, names, receiver), "already shared"
    if not found:
        cloud.ocs("POST", "shares", {"path": f"/{path}", "shareType": str(USER_SHARE), "shareWith": receiver, "permissions": str(READ)})
        found, outcome = audience(cloud, names, receiver), "shared"
    if [str(row.get("file_source")) for row in found] != [wanted.fileid]:
        raise Refused("the share does not read back as one share of this file")
    if cloud.one(path) != entry:
        raise Refused("the file changed while it was shared; look at it before you send the link")
    return {
        "outcome": outcome,
        "share_id": str(found[0].get("id")),
        "file_id": entry.fileid,
        "receiver": receiver,
        "expires": found[0].get("expiration"),
        "link": f"{cloud.server}/index.php/f/{entry.fileid}",
    }
