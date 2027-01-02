from __future__ import annotations

import contextlib
import datetime
import json
import re
import threading
from collections.abc import Callable
from pathlib import Path

from .accountuse import ACCOUNT_USE, key_of, reader, reset_in, served, unread, use_of
from .calibration import CALIBRATION, Calibrations, estimate, last_reset, valid_share
from .errors import Missing, ToolError
from .fields import FIELDS, decode, visible
from .frozen import frozen
from .ledger import Ledger
from .notecover import NoteCover
from .records import read_json, read_jsonl, write_atomic
from .resources import HOUR, RESOURCES, TOKENS, rows_between
from .settings import flag, section

ACCOUNTS = "accounts.json"
ACCOUNT_PIN = "account-pin.json"
PIN_KIND = "account-pin"
SESSION_ACCOUNTS = "session-accounts.jsonl"
KEYS = ("provider", "email", "reset", "resubscribe", "autorenew", "limit", "note")
RETIRED = ("renewal",)
MOMENT = ("day", "time")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}")
TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PROVIDER = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,40}")
NOTE_LIMIT = 200
LIMIT_CAP = 10**15
RECENT = 8 * 24 * HOUR
COUNTS = ("input", "output", "cache_read", "cache_write")
NOTHING = {"total": 0, "hours": []}


def moment(value: object, name: str) -> dict:
    """Returns:
        {day, time}: day 0 for Sunday to 6 for Saturday as Date.getDay()
        counts, time HH:MM local; anything else raises ToolError.
    """
    data = section(value, name, MOMENT)
    day, time = data["day"], data["time"]
    if isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 6:
        raise ToolError(f"{name}.day must be a weekday from 0 (Sunday) to 6 (Saturday)")
    if not isinstance(time, str) or not TIME.fullmatch(time):
        raise ToolError(f"{name}.time must be a time HH:MM")
    return {"day": day, "time": time}


def resubscribe(value: object) -> str:
    if value == "":
        return ""
    if isinstance(value, str) and DATE.fullmatch(value):
        with contextlib.suppress(ValueError):
            return datetime.date.fromisoformat(value).isoformat()
    raise ToolError("resubscribe must be a date YYYY-MM-DD or empty")


def valid_account(raw: object) -> dict:
    """Args:
        raw: the account as the page sent it, every key of KEYS.

    Returns:
        The account; a missing or unknown key, a bad email, weekday, time or
        date, or a negative limit raises ToolError.
    """
    data = section(raw, "account", KEYS)
    if not isinstance(data["provider"], str) or not PROVIDER.fullmatch(data["provider"]):
        raise ToolError("provider must be one line of 1 to 40 characters")
    if not isinstance(data["email"], str) or not EMAIL.fullmatch(data["email"]):
        raise ToolError("email must be an address like name@example.org")
    limit = data["limit"]
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= LIMIT_CAP):
        raise ToolError(f"limit must be empty or a whole number of tokens from 0 to {LIMIT_CAP}")
    if not isinstance(data["note"], str) or len(data["note"]) > NOTE_LIMIT:
        raise ToolError(f"note must be text of at most {NOTE_LIMIT} characters")
    account = {
        "provider": data["provider"].strip(),
        "email": data["email"],
        "reset": moment(data["reset"], "reset"),
        "resubscribe": resubscribe(data["resubscribe"]),
        "autorenew": flag(data["autorenew"], "autorenew"),
        "limit": limit,
        "note": data["note"].strip(),
    }
    visible({"provider": account["provider"], "note": account["note"]})
    return account


def mapping(file: Path) -> dict[str, str]:
    """Returns:
        Each session's email, the last line the SessionStart hook wrote for
        it winning, in the order the sessions first appear.
    """
    found: dict[str, str] = {}
    for row in read_jsonl(file):
        session, email = row.get("session"), row.get("email")
        if isinstance(session, str) and isinstance(email, str) and EMAIL.fullmatch(email):
            found[session] = email
    return found


def active(file: Path) -> str | None:
    """Returns:
        The email of the newest mapping line: the account the host's
        Claude Code logged in with at the last session start.
    """
    emails = [row.get("email") for row in read_jsonl(file)]
    valid = [email for email in emails if isinstance(email, str) and EMAIL.fullmatch(email)]
    return valid[-1] if valid else None


def signed_in(hooked: str | None, started: float, host: dict) -> str:
    """Args:
        hooked: active(): the email of the newest session start, or None.
        started: epoch seconds of the last line that hook wrote.
        host: served(): the last look of account_use.py on the host.

    Returns:
        key_of() the account Claude Code on the host is signed in with by the
        newer of both signs, "" while it is signed out or nobody knows.
    """
    if host["checked"] is not None and host["checked"] > started:
        return host["account"]
    return "" if hooked is None else key_of(hooked)


def pin_item(account_id: str) -> dict:
    """Args:
        account_id: the account to pin as active, "" to unpin.

    Returns:
        The item a passkey signs to change the pin; its hash equals no item
        an executor approves.
    """
    return {"kind": PIN_KIND, "id": account_id}


def resolve(listed: list[dict], hooked: str | None, pinned: str | None) -> str | None:
    """Args:
        listed: the stored accounts.
        hooked: signed_in(): the email Claude Code is signed in with, or None.
        pinned: the id of the pinned account, or None.

    Returns:
        The email of the active account: the pinned one while it is still
        stored, else the hooked one.
    """
    found = [account["email"] for account in listed if pinned is not None and account["id"] == pinned]
    return found[0] if found else hooked


def usage(rows: list[dict], now: float) -> dict[str, dict]:
    """Args:
        rows: token rows {t, agent, model, input, output, cache_read,
            cache_write, account?, width?}.
        now: the epoch seconds the recent hours end at.

    Returns:
        Per account email, "" for rows of no mapped session: {total, hours},
        total the tokens of every row, hours [t, tokens] per hourly row of
        the last 8 days in time order, for the page to sum from the local
        weekly reset and midnight.
    """
    found: dict[str, dict] = {}
    for row in rows:
        account = row.get("account") if isinstance(row.get("account"), str) else ""
        tokens = sum(value for value in (row.get(name) for name in COUNTS) if isinstance(value, int) and not isinstance(value, bool) and value > 0)
        entry = found.setdefault(account, {"total": 0, "hours": {}})
        entry["total"] += tokens
        t = row.get("t")
        if "width" not in row and isinstance(t, int | float) and now - RECENT <= t <= now:
            entry["hours"][int(t)] = entry["hours"].get(int(t), 0) + tokens
    return {account: {"total": entry["total"], "hours": sorted(entry["hours"].items())} for account, entry in found.items()}


class AccountLedger(Ledger):
    def __init__(self, file: Path) -> None:
        super().__init__(file)
        self.items = {
            item_id: frozen({name: value for name, value in record.items() if name not in RETIRED})
            for item_id, record in self.items.items()
        }


def estimates(current: dict[str, dict], hours: dict[str, list], begun: dict[str, float]) -> dict[str, dict]:
    """Args:
        current: the {share, at} set since the last reset, per account id.
        hours: [t, tokens] per hour, per account id.
        begun: when the week of each account without a limit began.

    Returns:
        estimate() of each of those that has one.
    """
    found = {key: estimate(current[key], hours[key], last) for key, last in begun.items() if key in current}
    return {key: limit for key, limit in found.items() if limit is not None}


class Accounts:
    def __init__(self, state: Path, kept: Path, council: Path, cover: NoteCover) -> None:
        self.cover = cover
        self.ledger = AccountLedger(state / ACCOUNTS)
        self.calibrations = Calibrations(state / CALIBRATION)
        self.tokens = kept / RESOURCES / TOKENS
        self.read_use = kept / RESOURCES / ACCOUNT_USE
        self.sessions = council / SESSION_ACCOUNTS
        self.pin_file = state / ACCOUNT_PIN
        self.pin_lock = threading.Lock()

    def signed(self) -> str:
        """Returns:
            signed_in() by the files as they are now.
        """
        started = self.sessions.stat().st_mtime if self.sessions.is_file() else 0
        return signed_in(active(self.sessions), started, served(self.read_use))

    def standing(self, listed: list[dict]) -> tuple[str | None, str | None]:
        """Returns:
            The email of signed() when it is known, else None, and the id the
            stored pin names while that account is still listed. A look of
            the host that finds another account than when the pin was set ends
            the pin for good; being signed out does not, nor does the list of
            the session starts, as every agent here can write into it.
        """
        with self.pin_lock:
            signed, hooked, data = self.signed(), active(self.sessions), read_json(self.pin_file)
            if isinstance(data, dict) and served(self.read_use)["account"] not in {"", data.get("over")}:
                self.pin_file.unlink(missing_ok=True)
                data = None
        known = [account["email"] for account in listed] + ([] if hooked is None else [hooked])
        email = next((email for email in known if key_of(email) == signed), None)
        if not isinstance(data, dict):
            return email, None
        return email, next((account["id"] for account in listed if account["id"] == data.get("id")), None)

    def pin_target(self, value: object) -> str:
        """Returns:
            "" to unpin, else the id of a stored account; Missing for an
            unknown id, ToolError for anything else.
        """
        if value == "":
            return ""
        account_id = self.known({"id": value})
        if self.ledger.get(account_id) is None:
            raise Missing("no such account")
        return account_id

    def sign_pin(self, body: bytes, challenge: Callable[[list[dict]], dict]) -> dict:
        """Args:
            body: {id}: the account to pin, "" to unpin.
            challenge: the hub's challenge_for().

        Returns:
            The challenge over pin_item() of the target.
        """
        data = section(decode(body), "body", ("id",))
        return challenge([pin_item(self.pin_target(data["id"]))])

    def pin(self, body: bytes, proven: Callable[[object, dict], object], now: float) -> dict:
        """Args:
            body: {id, proof}: the account to pin, "" to unpin, and the
                passkey proof over pin_item() of exactly that id.
            proven: the hub's operator_proven(); it raises ToolError for a
                proof no pinned key signed, which stores nothing.
            now: epoch seconds of the change.

        Returns:
            view() after the change.
        """
        data = section(decode(body), "body", ("id", "proof"))
        target = self.pin_target(data["id"])
        proven(data["proof"], pin_item(target))
        self.pin_file.parent.mkdir(parents=True, exist_ok=True)
        with self.pin_lock:
            write_atomic(self.pin_file, json.dumps({"id": target, "at": now, "over": served(self.read_use)["account"]}).encode("utf-8"))
        return self.view(now)

    def view(self, now: float) -> dict:
        """Returns:
            {accounts, active, hooked, pinned, usage, calibrations,
            estimates, use, reader}: the stored accounts, each key in a
            note covered, the active
            account's email (resolve(): the pin over the sign-in) or None,
            the email of the sign-in or None and the pinned account's id or
            None (standing()), usage() of every token row, per
            account id the {share, at} set since its last reset, per account
            id without a limit the limit estimate() derives from that
            calibration, where there is one, per account id its use_of(),
            and reader(), how the last run on the host went.
        """
        listed = self.ledger.listed()
        used = usage(rows_between(self.tokens, 0, now, 0), now)
        host = served(self.read_use)
        read = {account["id"]: unread(host, account) for account in listed}
        weekly = {account["id"]: reset_in(read[account["id"]]) or account["reset"] for account in listed}
        current = self.calibrations.current([{"id": key, "reset": reset} for key, reset in weekly.items()], now)
        hours = {account["id"]: used.get(account["email"], NOTHING)["hours"] for account in listed}
        begun = {account["id"]: last_reset(weekly[account["id"]], now) for account in listed if account["limit"] is None}
        hooked, pinned = self.standing(listed)
        return {
            "accounts": list(map(self.cover.served, listed)), "active": resolve(listed, hooked, pinned), "hooked": hooked, "pinned": pinned, "usage": used,
            "calibrations": {key: {"share": entry["share"], "at": entry["at"]} for key, entry in current.items()}, "estimates": estimates(current, hours, begun),
            "use": {
                account["id"]: use_of({**read[account["id"]], "hand": current.get(account["id"]), "hours": hours[account["id"]], "limit": account["limit"]}, weekly[account["id"]], now)
                for account in listed
            },
            "reader": reader(host, listed),
        }

    def calibrate(self, account_id: str, body: bytes, now: float) -> dict:
        """Args:
            body: {share}: the percent of the limit the provider shows now.

        Returns:
            {share, at}: the stored calibration; an unknown id raises
            Missing, a share outside 0 to 100 ToolError.
        """
        if self.ledger.get(account_id) is None:
            raise Missing("no such account")
        return self.calibrations.put(account_id, valid_share(body), now)

    def save(self, body: bytes) -> dict:
        """Args:
            body: {account, id}: id "" adds the account, else it replaces
                the account of that id.
        """
        data = section(decode(body), "body", ("account", "id"))
        with self.ledger.changed:
            if data["id"] == "":
                return self.cover.served(self.ledger.add(valid_account(self.restored(data["account"], None))))
            account_id = self.known(data)
            stored = self.ledger.get(account_id)
            if stored is None:
                raise Missing("no such account")
            return self.cover.served(self.ledger.change(account_id, valid_account(self.restored(data["account"], stored["note"]))))

    def restored(self, raw: object, note: str | None) -> object:
        """Args:
            raw: the account as the page sent it, its note perhaps covered.
            note: the stored plain note, None for a new account.
        """
        return {**raw, "note": self.cover.kept(raw["note"], note)} if isinstance(raw, dict) and "note" in raw else raw

    def drop(self, account_id: str) -> dict:
        if not self.ledger.remove(account_id):
            raise Missing("no such account")
        return {"removed": account_id}

    @staticmethod
    def known(data: dict) -> str:
        pattern, hint = FIELDS["id"]
        if not isinstance(data["id"], str) or not pattern.fullmatch(data["id"]):
            raise ToolError(f"id must be empty or {hint}")
        return data["id"]
