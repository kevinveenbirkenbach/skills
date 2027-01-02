from __future__ import annotations

import argparse
import json
import os
import re
import stat
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path
from types import ModuleType

FILE = "radio-acl.json"
CLAIM = "claim.json"
OFFICE = re.compile(r"[a-z0-9][a-z0-9._-]*")
CLAIM_LIMIT = 65536
NOTE = re.compile(r"(\S.*?)(?<!\s)\s+\([^()]*\)")
SESSION = " session"
SUBAGENT = "subagent"
SEPARATOR = re.compile(r"[\s._-]+")
DIGIT = re.compile(r"\d")
CONFUSABLE = str.maketrans({"0": "o", "1": "l", "i": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b"})
PAIRS = (("rn", "m"), ("vv", "w"))
AUTHORITY = ("operator", "human", "system", "chair", "claude", "assistant", "admin", "orchestrator", "maintainer", "anthropic", "everyone", "supervisor", "coordinator", "moderator",
             "superuser", "security", "kvb")
WORDS = ("hub", "root", "all", "to", "via", "for")
MARK = "[principal] "
PRINCIPAL_NAME = "the name reads as an external principal's, which sends with --principal only"
MARKED = "a plain sender's name may not start with the principal mark"
NO_ACCESS = "the principal holds no radio access"
NOT_POSTED = "the principal may not send this class"
HELD = "a live agent's claim holds the principal's name"


def folded(name: object) -> str:
    """Returns:
        name in its NFKC form without the note and session suffix the
        Orchestrator's council.agent() drops, each run of white space one
        space, case-folded and NFKC again; "" for no text.
    """
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKC", name).strip()
    noted = NOTE.fullmatch(text)
    if noted and not text.lower().startswith(SUBAGENT):
        text = noted.group(1)
    if text.lower().endswith(SESSION):
        text = text[: -len(SESSION)].strip()
    return unicodedata.normalize("NFKC", " ".join(text.split()).casefold())


def skeleton(name: object, digits: bool = True) -> str:
    """Args:
        digits: False to drop every digit before the stand-ins apply.

    Returns:
        folded(name) without white space, dots, underscores and hyphens,
        each CONFUSABLE character and PAIRS sequence as its stand-in.
    """
    text = SEPARATOR.sub("", folded(name))
    text = (text if digits else DIGIT.sub("", text)).translate(CONFUSABLE)
    for pair, single in PAIRS:
        text = text.replace(pair, single)
    return text


def collision(name: object, others: Iterable[object]) -> object | None:
    """Returns:
        The first of others whose skeleton(), with digits or without, is
        name's, starts it, starts with it or is that of a run of name's
        whole words; None for none.
    """
    words = SEPARATOR.split(folded(name))
    runs = {skeleton(" ".join(words[start:end]), digits) for start in range(len(words)) for end in range(start + 1, len(words) + 1) for digits in (True, False)} - {""}
    own = (skeleton(name), skeleton(name, False))
    for other in others:
        theirs = (skeleton(other), skeleton(other, False))
        if runs & set(theirs) or any(mine and their and (mine.startswith(their) or their.startswith(mine)) for mine, their in zip(own, theirs, strict=True)):
            return other
    return None


def alike(name: object, others: Iterable[object]) -> object | None:
    """Returns:
        The first of others whose skeleton() is name's; None for none and
        for a name without one.
    """
    own = skeleton(name)
    return next((other for other in others if own and skeleton(other) == own), None)


def apart(value: str) -> list[str]:
    return [name for part in value.split(",") if (name := part.strip())]


def named(value: str) -> list[str]:
    """Args:
        value: one --to, a name or several with commas between them.

    Returns:
        The value as it is, for addressed().

    Raises:
        argparse.ArgumentTypeError: it holds no name, so a post never turns
            into a newsletter to all.
    """
    if not apart(value):
        raise argparse.ArgumentTypeError("names nobody")
    return [value]


def addressed(values: list[str], root: Path, council: ModuleType, data: object) -> list[str]:
    """Args:
        values: each --to as named() took it.
        council: kvb-org-organize's council.py.
        data: what FILE holds.

    Returns:
        The names they hold. A value with a comma is one name while a live
        session or claim bears it whole and no live session, claim, ended or
        not, principal or authority bears a part of it, so a window title
        with a comma takes no mail of the ones it lists.
    """
    held: set[str] = set()
    others = [*names(data), *AUTHORITY, *WORDS]
    if any("," in value for value in values):
        held.update(*present(root, council.live_sessions(), council.is_stale))
        others += [*held, *(found["name"] for found in claims(root))]

    def whole(value: str) -> bool:
        return value.strip() in held and not any(alike(part, others) for part in apart(value))

    return [name for value in values for name in ([value.strip()] if whole(value) else apart(value))]


def authority(name: object) -> bool:
    """Returns:
        Whether name reads as an authority: its skeleton(), with digits or
        without, starts with SUBAGENT's or holds one of AUTHORITY's
        anywhere, or that of the whole name or of one of its words, with
        digits or without, is one of WORDS'.
    """
    forms = (skeleton(name), skeleton(name, False))
    words = {skeleton(word, digits) for word in SEPARATOR.split(folded(name)) for digits in (True, False)} | set(forms)
    nouns = [skeleton(noun) for noun in AUTHORITY]
    return any(form.startswith(skeleton(SUBAGENT)) or any(noun in form for noun in nouns) for form in forms) or bool(words & {skeleton(word) for word in WORDS})


def mark(row: dict) -> str:
    """Returns:
        MARK for a radio row or silence an external principal sent, else "".
    """
    return MARK if row.get("principal") else ""


def document(entries: dict[str, dict]) -> dict:
    """Args:
        entries: by principal id, its radio name and the channels it may
            read and send.
    """
    return {"principals": {principal: {"name": entry["name"], "read": list(entry["read"]), "post": list(entry["post"])} for principal, entry in entries.items()}}


def entry(data: object, principal: str) -> dict | None:
    """Returns:
        The principal's {name, read, post} in data, None for none and for a
        malformed one.
    """
    entries = data.get("principals") if isinstance(data, dict) else None
    found = entries.get(principal) if isinstance(entries, dict) else None
    if not isinstance(found, dict) or not folded(found.get("name")):
        return None
    groups = [found.get(name) for name in ("read", "post")]
    if not all(isinstance(group, list) and all(isinstance(cls, str) for cls in group) for group in groups):
        return None
    return {"name": found["name"], "read": list(groups[0]), "post": list(groups[1])}


def names(data: object) -> list[str]:
    """Returns:
        The name of every principal of data.
    """
    entries = data.get("principals") if isinstance(data, dict) else None
    return [found["name"] for principal in entries if (found := entry(data, principal))] if isinstance(entries, dict) else []


def claim(path: Path) -> dict | None:
    """Returns:
        The claim at path, opened without following a link, once it is a
        regular file whose first CLAIM_LIMIT bytes hold a session, runtime
        and name of text and a beat that is a number; None otherwise.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        with os.fdopen(handle, "rb") as file:
            data = json.loads(file.read(CLAIM_LIMIT)) if stat.S_ISREG(os.fstat(file.fileno()).st_mode) else None
    except (OSError, ValueError, RecursionError):
        return None
    shaped = isinstance(data, dict) and all(isinstance(data.get(key), kind) for key, kind in (("session", str), ("runtime", str), ("name", str), ("beat", int | float)))
    return data if shaped else None


def claims(root: Path) -> list[dict]:
    """Returns:
        claim() of every CLAIM in the office tree below root: folders whose
        every name is an OFFICE, at any depth, reached through no link.
    """
    found = []
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if OFFICE.fullmatch(name)]
        if CLAIM in files and folder != str(root) and (read := claim(Path(folder) / CLAIM)):
            found.append(read)
    return found


def also(root: Path, sid: str, live: dict, stale: Callable[[dict, dict], bool]) -> list[str]:
    """Args:
        live: by session id, the name of every live session, None for one
            without.
        stale: kvb-org-organize's council.is_stale().

    Returns:
        The names the claims() of the session carry beside its own; one that
        another live session or a claim of another session stale() holds live
        carries is not among them, for a call to it is not for this one.
    """
    held = [found for found in claims(root) if found["session"] == sid or not stale(found, live)]
    others = {*(name for other, name in live.items() if other != sid), *(found["name"] for found in held if found["session"] != sid)}
    return sorted({found["name"] for found in held if found["session"] == sid} - others - {live.get(sid)})


def present(root: Path, live: dict, stale: Callable[[dict, dict], bool]) -> tuple[list[str], list[str]]:
    """Args:
        live: by session id, the name of every live session, None for one
            without.
        stale: kvb-org-organize's council.is_stale().

    Returns:
        (the names of the claims() below root stale() holds live, the names
        of the live sessions).
    """
    return [found["name"] for found in claims(root) if not stale(found, live)], [name for name in live.values() if isinstance(name, str) and name]


def posting(data: object, principal: str | None, sender: str, cls: str, claimed: list[str], titles: list[str]) -> tuple[str | None, str]:
    """Args:
        principal: the id the sender claims with --principal, None for a
            plain sender.
        sender: the sender's name as the radio resolves it.
        claimed: present(): the names of the live claims.
        titles: present(): the names of the live sessions.

    Returns:
        (why the radio refuses the row, or None to store it: MARKED for a
        plain sender whose skeleton() starts with MARK's; PRINCIPAL_NAME
        and the principal's name for one alike() a principal's while it is
        alike() none of claimed; NO_ACCESS; HELD for a principal whose name
        is alike() one of claimed or titles; NOT_POSTED; the name the row
        carries as from: a principal's own name, else sender).
    """
    if principal is None:
        if skeleton(sender).startswith(skeleton(MARK)):
            return MARKED, sender
        other = None if alike(sender, claimed) is not None else alike(sender, names(data))
        return (None if other is None else f"{PRINCIPAL_NAME}: {other}"), sender
    found = entry(data, principal)
    if found is None:
        return NO_ACCESS, sender
    if alike(found["name"], [*claimed, *titles]) is not None:
        return HELD, found["name"]
    if cls not in found["post"]:
        return NOT_POSTED, found["name"]
    return None, found["name"]


def readable(found: dict, rows: list[dict]) -> list[dict]:
    """Args:
        found: the entry() of the reading principal.
        rows: radio rows {from, to, class, ...}, to a list of names.

    Returns:
        The rows of a class the principal may read that reach it: to all,
        or addressed to a name that folds like its own.
    """
    own = folded(found["name"])
    return [row for row in rows if row.get("class") in found["read"] and isinstance(row.get("to"), list) and (not row["to"] or own in {folded(name) for name in row["to"]})]
