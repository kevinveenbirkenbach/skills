"""Args:
    The pictures of requirement 190: what the host client avatars.py is asked
    to fetch for the operator, every person and every unmapped participant,
    and the cached files the hub serves from its own origin.

Returns:
    avatar_entry(), participant_avatar() and the HumanPictures mixin of the
    hub.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import json
import os
import stat
from pathlib import Path

from .clientfacts import AVATAR_LIMIT, LOGIN, OPERATOR_KEY, PARTICIPANT_KEY, image_type
from .errors import Missing
from .github import GITHUB, GITHUB_FILE
from .humans import GRAVATAR_KEY, sample
from .people import elsewhere, folded, identity_key
from .records import READ_FLAGS

PEOPLE = "people"
PICTURE_SOURCES = ("openproject", "github")
PICTURES_CACHED = 512


def avatar_name(login: str) -> str:
    return f"github-{login.lower()}"


def first_of(record: dict, kind: str) -> str:
    return next((identity["value"] for identity in record.get("identities", []) if identity["kind"] == kind), "")


def avatar_entry(key: str, email: str, openproject: str, github: str) -> dict | None:
    """Args:
        key: a person record's id, OPERATOR_KEY or a participant's PARTICIPANT_KEY key.
        email: the e-mail Gravatar is asked for, "" for none.
        openproject: the OpenProject user id, "" for none.
        github: the GitHub login, "" for none.

    Returns:
        What the host client avatars.py fetches, in this order, until one
        source has a picture: gravatar (the sha256 of the trimmed, lower
        case e-mail, asked with d=404), openproject, github; name is the
        file it writes (AVATAR_FILE), bound to these sources, so a changed
        mapping gets a fresh picture at once. None when no source is known.
    """
    gravatar = hashlib.sha256(folded(email).encode("utf-8")).hexdigest() if email else ""
    if not (gravatar or openproject or github):
        return None
    digest = hashlib.sha256(json.dumps([gravatar, openproject, github.lower()]).encode("utf-8")).hexdigest()[:16]
    return {"key": key, "name": f"person-{key}-{digest}", "gravatar": gravatar, "openproject": openproject, "github": github}


def participant_avatar(row: dict) -> dict | None:
    """Args:
        row: one of humans.participants().

    Returns:
        avatar_entry() of an unmapped participant whose identity is a public handle of PICTURE_SOURCES, that handle
        the one source (an OpenProject user asks OpenProject, a login GitHub), keyed PARTICIPANT_KEY and the first 16
        hex of the sha256 of its kind and folded value; None for a mapped participant, drawn as its person, and for any
        other kind: no e-mail of an unmapped participant leaves the host, so it keeps its initials.
    """
    if row["person"] or row["kind"] not in PICTURE_SOURCES or elsewhere(row):
        return None
    digest = hashlib.sha256(f"{row['kind']}:{identity_key(row['kind'], row['value'])}".encode()).hexdigest()[:16]
    handle = {kind: row["value"] if kind == row["kind"] else "" for kind in PICTURE_SOURCES}
    return avatar_entry(f"{PARTICIPANT_KEY}{digest}", "", handle["openproject"], handle["github"])


def read_bytes(path: Path) -> bytes:
    """Returns:
        The regular file's bytes, at most AVATAR_LIMIT; a link, FIFO or
        larger file raises OSError.
    """
    fd = os.open(path, READ_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        with open(fd, "rb", closefd=False) as handle:
            data = handle.read(AVATAR_LIMIT + 1)
    finally:
        os.close(fd)
    if len(data) > AVATAR_LIMIT:
        raise OSError(errno.EFBIG, f"larger than {AVATAR_LIMIT} bytes", str(path))
    return data


@functools.lru_cache(maxsize=PICTURES_CACHED)
def cached_picture(path: str, mtime_ns: int, size: int) -> bool:
    try:
        return image_type(read_bytes(Path(path))) is not None
    except OSError:
        return False


def picture_kept(path: Path) -> bool:
    """Returns:
        Whether path is a regular file of at most AVATAR_LIMIT bytes holding a picture, read once per change of its
        mtime and size, so every state poll knows the pictures of the participants without reading them again.
    """
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size <= AVATAR_LIMIT and cached_picture(str(path), info.st_mtime_ns, info.st_size)


def participant_files(row: dict) -> tuple[str, list[str]]:
    """Returns:
        (key, names): participant_avatar()'s key and the files its picture
        may be kept in, the host client's first, then the GitHub picture an
        older client kept for a login; ("", []) without a source.
    """
    entry = participant_avatar(row)
    if entry is None:
        return "", []
    return entry["key"], [entry["name"], *([avatar_name(entry["github"])] if entry["github"] else [])]


class HumanPictures:
    def person_avatar(self, record: dict) -> dict | None:
        return avatar_entry(record["id"], first_of(record, "git_email"), first_of(record, "openproject"), first_of(record, "github"))

    def operator_avatar(self) -> dict | None:
        """Returns:
            avatar_entry() of the operator: the Gravatar e-mail of the
            account popup, then the viewer login of the GitHub sample.
        """
        github = sample(self.kept / GITHUB / GITHUB_FILE)
        viewer = github.get("viewer") if isinstance(github, dict) else None
        return avatar_entry(OPERATOR_KEY, self.humans.profile(GRAVATAR_KEY), "", viewer if isinstance(viewer, str) and LOGIN.fullmatch(viewer) else "")

    def kept_named(self, names: list[str]) -> bytes | None:
        """Returns:
            The first of the files names in kept/people that is a picture;
            None when none is.
        """
        for name in names:
            try:
                data = read_bytes(self.kept / PEOPLE / name)
            except OSError:
                continue
            if image_type(data):
                return data
        return None

    def kept_picture(self, entry: dict | None, login: str) -> bytes | None:
        """Returns:
            The picture the host client cached for entry, else the GitHub
            picture an older client kept for login; None when neither is a
            picture.
        """
        return self.kept_named(([entry["name"]] if entry else []) + ([avatar_name(login)] if login else []))

    def kept_avatar(self, record: dict) -> bytes | None:
        return self.kept_picture(self.person_avatar(record), record["github"])

    def participant_rows(self, records: list[dict]) -> list[dict]:
        """Returns:
            sampled_participants(), each with avatar: the key of the cached
            picture of an unmapped participant, "" while none is kept.
        """
        rows = []
        for row in self.sampled_participants(records):
            key, names = participant_files(row)
            rows.append({**row, "avatar": key if any(picture_kept(self.kept / PEOPLE / name) for name in names) else ""})
        return rows

    def participant_picture(self, key: str) -> bytes | None:
        """Returns:
            The cached picture of the unmapped participant whose
            participant_avatar() is keyed key; None for no such participant
            or no picture.
        """
        for row in self.sampled_participants(self.person_records()):
            found, names = participant_files(row)
            if found == key:
                return self.kept_named(names)
        return None

    def human_avatar(self, record_id: str) -> tuple[str, bytes]:
        """Returns:
            (content type, bytes) of the cached picture of the operator, a
            person or an unmapped participant, read from disk only: the
            request never waits for an upstream; Missing while none is
            cached.
        """
        if record_id == OPERATOR_KEY:
            data = self.kept_picture(self.operator_avatar(), "")
        elif record_id.startswith(PARTICIPANT_KEY):
            data = self.participant_picture(record_id)
        else:
            record = self.humans.get(record_id)
            data = None if record is None else self.kept_avatar(record)
        if data is None:
            raise Missing(record_id)
        return image_type(data), data

    def human_wanted(self) -> dict:
        """Returns:
            {avatars}: avatar_entry() of the operator, of every person with a
            source and of every unmapped participant with one, in that order,
            which the host client avatars.py fetches: at most WANTED_LIMIT of
            them, failing loudly with the count it left out.
        """
        records = self.person_records()
        entries = [self.operator_avatar(), *(self.person_avatar(record) for record in records), *(participant_avatar(row) for row in self.sampled_participants(records))]
        return {"avatars": [entry for entry in entries if entry is not None]}
