"""What client/mail.py reads in the inbox: answers of whom it wrote to, no other mail."""

from __future__ import annotations

import email
import email.errors
import email.policy
import email.utils
import imaplib
import json
import sys
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path

import channelitems
import hub_api
import matrix_jobs
import verifier

REFERENCES_LIMIT = 50
LINE_LIMIT = 998
MAIL_BYTES = 1 << 20
BATCH = 3
UNREADABLE = (LookupError, ValueError, TypeError, AttributeError, AssertionError, RecursionError, email.errors.MessageError)
NO_PLAIN = "This answer holds no plain text; read it in your mailbox."
NO_ID = "the mail has no Message-ID"
LEFT_OUT = "the hub did not take mail {} of the inbox (HTTP {}), it is left out; read it in your mailbox"
RENUMBERED = "the mail server numbered its inbox anew; answers since the last run are not read, look for them in your mailbox"


def say(message: str) -> None:
    sys.stderr.write(f"mail: {message}\n")


def place_of(state: Path) -> dict:
    """Args:
        state: the client's own file, which the hub cannot reach.

    Returns:
        {"uid", "validity", "written"}: the last mail a run looked at, None
        before the first one, in which life of the inbox, and the addresses
        this client sent a signed mail to, in lower case.
    """
    try:
        raw = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    raw = raw if isinstance(raw, dict) else {}
    uid, validity, written = raw.get("uid"), raw.get("validity"), raw.get("written")
    known = isinstance(uid, int) and isinstance(validity, str)
    return {"uid": uid if known else None, "validity": validity if known else "", "written": [address for address in written if isinstance(address, str)] if isinstance(written, list) else []}


def wrote_to(state: Path, address: str) -> None:
    """Args:
        address: where a mail goes that a pinned key signed; from now on its
            answers are read.
    """
    kept = place_of(state)
    verifier.write_private(state, {**kept, "written": sorted({*kept["written"], address.lower()})})


def automatic(mail: EmailMessage) -> bool:
    """Returns:
        Whether a program wrote the mail, such as an out-of-office answer:
        its Auto-Submitted (RFC 3834) says anything but no.
    """
    said = mail["Auto-Submitted"]
    return said is not None and str(said).partition(";")[0].strip().lower() != "no"


def references(mail: EmailMessage) -> list[str]:
    """Returns:
        The Message-IDs of this hub among those a mail answers, its
        In-Reply-To last.
    """
    return [word for name in ("References", "In-Reply-To") for word in str(mail.get(name, "")).split() if channelitems.CARRIER.fullmatch(word)][-REFERENCES_LIMIT:]


def written_at(mail: EmailMessage, now: float) -> float:
    try:
        written = email.utils.parsedate_to_datetime(str(mail["Date"])).timestamp()
    except (TypeError, ValueError, OverflowError):
        return now
    return written if 0 <= written < now else now


def reply_of(raw: bytes, addresses: set[str], now: float) -> dict | None:
    """Args:
        raw: one mail as the inbox holds it.
        addresses: whose answers are read, in lower case.

    Returns:
        {address, message, references, text, ts, automatic} of it, None for
        one from anybody else. The text of one without a plain text is
        NO_PLAIN.

    Raises:
        One of UNREADABLE for a mail nobody can read, such as one in a
        character set there is none of or without a Message-ID.
    """
    mail = email.message_from_bytes(raw, policy=email.policy.default)
    address = email.utils.parseaddr(str(mail.get("From", "")))[1]
    if address.lower() not in addresses:
        return None
    message = matrix_jobs.plain(str(mail.get("Message-ID", "")).strip())[:LINE_LIMIT]
    if not message:
        raise ValueError(NO_ID)
    body = mail.get_body(("plain",))
    text = "" if body is None else matrix_jobs.plain(body.get_content().strip()[: matrix_jobs.TEXT_LIMIT])
    return {"address": address, "message": message, "references": references(mail), "text": text or NO_PLAIN, "ts": written_at(mail, now), "automatic": automatic(mail)}


def numbers(link: imaplib.IMAP4, *criteria: str) -> list[int]:
    listed = link.uid("SEARCH", None, *criteria)[1]
    return [int(uid) for uid in (listed[0] or b"").split()]


def answer(link: imaplib.IMAP4, uid: int, addresses: set[str], now: float) -> dict | None:
    """Returns:
        reply_of() the mail, None for one that is gone or cannot be read: it
        must not hold up the ones behind it.
    """
    try:
        for part in link.uid("FETCH", str(uid), f"(BODY.PEEK[]<0.{MAIL_BYTES}>)")[1]:
            if isinstance(part, tuple):
                return reply_of(part[1], addresses, now)
    except UNREADABLE as error:
        say(f"one mail in the inbox cannot be read and is left out: {type(error).__name__}; look for it in your mailbox")
    return None


def unread(link: imaplib.IMAP4, last: int, newest: int, addresses: set[str]) -> list[int]:
    """Returns:
        The mails of these addresses after the one called last, oldest first.
        A server answers an empty span with the newest mail it holds.
    """
    found = (uid for address in sorted(addresses) for uid in numbers(link, "UID", f"{last + 1}:*", "FROM", f'"{address}"'))
    return sorted({uid for uid in found if last < uid <= newest})


def told(found: dict[int, dict], post: Callable[[list[dict]], object]) -> None:
    """Args:
        found: reply_of() each mail, by its number in the inbox, which is all
            the log names of one the hub does not take.
    """
    def left_out(reply: dict, status: int) -> None:
        say(LEFT_OUT.format(next(uid for uid, held in found.items() if held is reply), status))

    hub_api.handed_on(list(found.values()), post, left_out)


def hand_on(link: imaplib.IMAP4, addresses: set[str], state: Path, now: float, post: Callable[[list[dict]], object]) -> None:
    """Args:
        link: mailservers.incoming().
        addresses: the people the hub knows, in lower case; only answers of
            those this client wrote to are read, and one the hub knows no
            more is forgotten here too.
        state: the file of place_of(). It moves on once post() took the
            answers before it or refused one of them for good, which the log
            names, so a run that breaks off loses none. The first run takes
            none of the mails that lie there.
        post: called with at most BATCH answers at a time.
    """
    validity = b"".join(filter(None, link.response("UIDVALIDITY")[1])).decode("ascii", "replace")
    before = place_of(state)
    mine = addresses & set(before["written"])
    kept = {**before, "written": sorted(mine)}
    newest = max([0, *numbers(link, "UID", "*")])
    if kept["uid"] is not None and kept["validity"] != validity:
        say(RENUMBERED)
    elif kept["uid"] is not None:
        uids = unread(link, kept["uid"], newest, mine)
        for batch in (uids[at : at + BATCH] for at in range(0, len(uids), BATCH)):
            told({uid: reply for uid in batch if (reply := answer(link, uid, mine, now))}, post)
            verifier.write_private(state, {**kept, "uid": batch[-1]})
    verifier.write_private(state, {**kept, "uid": newest, "validity": validity})
