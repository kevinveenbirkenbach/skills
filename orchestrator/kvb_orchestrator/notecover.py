from __future__ import annotations

import itertools
import re
from pathlib import Path

from .assisting import masked_spans
from .clientload import limits
from .errors import Missing, ToolError, Unsigned
from .fields import decode
from .leaks import LEAKS_SCRIPT
from .sections import section
from .skill_scripts import script_module

NOTE_KIND = "account-note"
NOTE_ROUTE = "/api/accounts/note"
NOTE_SIGN_ROUTE = "/api/accounts/note/sign"
NOTE_ACTIONS = {NOTE_ROUTE: "show_account_note", NOTE_SIGN_ROUTE: "sign_account_note"}
NOTE_AUDIT = "account.note-shown"
EDGE = re.compile(r"[\s:='\"`(<,;]")
LONG = re.compile(r"(?<!\S)(?!https?://)(?![^\s@:]+@[\w.,;-]+(?:\s|$))\S{20,}")
GAP = r"(?:[^:=,;\n]|:(?=//)){0,60}"
NAMED = re.compile(
    r"(?i)(?:passw|passphrase|kennwort|schl\u00fcssel|secret(?!ar)|bearer|(?:api|access|private)key"
    r"|(?:token|(?<![^\W_])(?:pass|pwd|pw|pin|puk|keys?|seed))(?![^\W\d_])(?!\s+(?:account|budget|count|limit|usage)))" + GAP +
    r"(?:(?<!\d)[:=](?!//)|(?<=\d)[:=](?!\d\d(?!\d)))\s*((?!https?://)\S{20,}|\S[^\n]*)"
)
HALF_COVERED = (
    f"note not saved: {limits.MASK} covers a key, and the words around it are not those of the stored note; "
    f"load the page again, then write the whole note anew, with the key itself or without {limits.MASK}"
)


def note_item(account_id: str) -> dict:
    """Returns:
        The item the operator's passkey signs to read the plain note of
        exactly that account once.
    """
    return {"kind": NOTE_KIND, "id": account_id}


def widened(text: str, span: tuple[int, int]) -> range:
    """Returns:
        The places of the whole word around span: left to a space or an EDGE,
        right to a space, so no rest of a key stays beside its cover.
    """
    begin, end = span
    while begin > 0 and not EDGE.match(text[begin - 1]):
        begin -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    return range(begin, end)


class NoteCover:
    """Args:
        skills: the installed skills directory, whose leaks.py names the
            shapes of a key.
    """

    def __init__(self, skills: Path) -> None:
        self.skills = skills

    def spans(self, text: str) -> list[tuple[int, int]]:
        """Returns:
            What secret_spans() of the installed leaks.py and the hub's own
            masked_spans() find, each LONG word and what follows a NAMED one;
            all of text while that script does not load, as the hub shows no
            note it cannot check.
        """
        found = getattr(script_module(self.skills / LEAKS_SCRIPT), "secret_spans", None)
        if not callable(found):
            return [(0, len(text))]
        return [*found(text), *masked_spans(text), *(word.span() for word in LONG.finditer(text)), *(word.span(1) for word in NAMED.finditer(text))]

    def covered(self, text: str) -> str:
        """Returns:
            text with limits.MASK in place of each key, the words around it
            unchanged.
        """
        hidden: set[int] = set()
        for begin, end in sorted(self.spans(text)):
            if begin not in hidden or end - 1 not in hidden:
                hidden.update(widened(text, (begin, end)))
        runs = itertools.groupby(range(len(text)), hidden.__contains__)
        return "".join(limits.MASK if inside else "".join(text[place] for place in run) for inside, run in runs)

    def served(self, account: dict) -> dict:
        return {**account, "note": self.covered(account["note"])}

    def kept(self, note: object, stored: str | None) -> object:
        """Args:
            note: the note as a page or a file sent it.
            stored: the plain note of that account, None for a new account.

        Returns:
            stored when note is its covered text, else note.

        Raises:
            ToolError HALF_COVERED for a cover, or what is left of one, with
            no stored note to it, as saving it would lose the key.
        """
        if not isinstance(note, str) or limits.MASK[0] not in note:
            return note
        shown = "" if stored is None else self.covered(stored)
        if stored is not None and note.strip() == shown:
            return stored
        if limits.MASK in note or limits.MASK in shown:
            raise ToolError(HALF_COVERED)
        return note


class AccountNotes:
    def noted(self, data: dict) -> dict:
        account = self.accounts.ledger.get(self.accounts.known(data))
        if account is None:
            raise Missing("no such account")
        return account

    def sign_account_note(self, body: bytes) -> dict:
        """Args:
            body: {id}: the account whose note the operator wants to read.
        """
        return self.challenge_for([note_item(self.noted(section(decode(body), "body", ("id",)))["id"])])

    def show_account_note(self, body: bytes) -> dict:
        """Args:
            body: {id, proof}: the account and the passkey proof over
                note_item() of exactly that id.

        Returns:
            {id, note}, the one answer of the hub that holds a plain note,
            once the audit log holds the account and the time.

        Raises:
            Unsigned for a proof no pinned key signed, one for another
            account and one used before.
        """
        data = section(decode(body), "body", ("id", "proof"))
        account = self.noted(data)
        try:
            self.operator_proven(data["proof"], note_item(account["id"]))
        except ToolError as error:
            raise Unsigned(str(error)) from None
        self.audit.append(NOTE_AUDIT, "operator", f"account:{account['id']}", {"account": account["email"]})
        return {"id": account["id"], "note": account["note"]}
