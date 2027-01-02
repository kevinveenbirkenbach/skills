#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1; the origin of a signature
        is http://localhost:<port>.
    --config: ~/.config/kvb-orchestrator/mail.json, {"address", "user",
        "smtp", "imap"}: the sender's address, the name that signs in, and the
        servers as smtps://host:465 or smtp://host:587 and imaps://host:993
        or imap://host:143; it holds no secret.
    --approvers: the passkeys pinned on this computer.
    --replay: this client's replay store, out of the hub's reach.
    --state: what this client keeps for itself, mailinbox.place_of().
    --secret-tool: the secret-tool executable.

Environment:
    The password lies in the keyring (libsecret) under mailservers.KEYRING,
    where `secret-tool store --label "Orchestrator Mail" service
    kvb-orchestrator account mail` puts it. It goes to the two servers over
    TLS only and is never written, printed or posted to the hub.

Returns:
    Runs on the host through kvb-orchestrator-mail.timer and signs every call
    with the paired host client key (client/hostkey.py); without one it asks
    and posts nothing. It tells the hub whether mail is set up and refuses every
    waiting mail when it is not. Else it sends each one a pinned passkey
    signed as channelitems.mail_item(): plain text to one address, no picture,
    no HTML and nothing added. While the server does not answer they wait.
    Then it posts the answers of the people it wrote to and marks none of
    them as read. The exit code is 0.
"""

from __future__ import annotations

import argparse
import base64
import email.policy
import email.utils
import re
import smtplib
import time
import urllib.error
from email.message import EmailMessage
from pathlib import Path
from typing import NamedTuple

import channelitems
import hostkey
import hub_api
import mailinbox
import mailservers
import signing
import verifier

OUTPUT_LIMIT = 300
RECIPIENT = "the recipient"
HIDDEN = "••••"
NO_LOGIN = "the mail server refused the login"
REFUSED = "refused: no valid operator signature for this mail"
NO_REFERENCE = "refused: the hub gave this mail no reference; install the hub again and send the message anew"
NO_HOST_KEY ="no host client key in the Secret Service yet: kvb-orchestrator-connections makes one and the operator pairs it in the account popup; the hub takes mail reports signed by it only"
LOST = "the mail server went away while it took this mail; it may have gone out: ask its recipient before you send it again"
STOPPED = "this run stopped ({}); the next one goes on where it stopped, within two minutes"


class Hub(NamedTuple):
    """Args:
        base: the hub's base URL.
        key: the paired host client key that signs every call.
    """

    base: str
    key: hostkey.HostKey

    def post(self, path: str, payload: dict) -> dict:
        return hub_api.call(hostkey.signed_request(self.base, self.key, "POST", path, payload, time.time()), hub_api.SLACK)

    def get(self, path: str) -> dict:
        return hub_api.call(hostkey.signed_request(self.base, self.key, "GET", path, None, time.time()), hub_api.SLACK)


def message_of(account: mailservers.Account, item: dict, reference: str, now: float) -> EmailMessage:
    """Args:
        item: the signed channelitems.mail_item().
        reference: what the hub calls this one mail; with the thread it makes
            the Message-ID.

    Returns:
        The mail: its text as it was signed and nothing else, no part that
        loads a picture or tells that it was read.
    """
    mail = EmailMessage(policy=email.policy.SMTP)
    mail["From"], mail["To"], mail["Subject"] = account.address, item["address"], item["subject"]
    mail["Date"] = email.utils.formatdate(now)
    mail["Message-ID"] = f"<{item['thread']}-{reference}@{account.address.partition('@')[2]}>"
    mail.set_content(item["text"])
    return mail


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Returns:
        Why the claimed mail must not go out, or None once its item is a mail
        a pinned key signed, used here for the first time, and the hub named
        its reference.
    """
    item = job.get("item")
    problem = channelitems.problem(item)
    if problem is None and item["kind"] != channelitems.MAIL_KIND:
        problem = "the item is no mail"
    if problem:
        return f"{REFUSED}: {problem}"
    try:
        verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None if channelitems.a_reference(job.get("reference")) else NO_REFERENCE


def answered(account: mailservers.Account, code: int, words: bytes | str) -> str:
    """Returns:
        The code and the words of the mail server without the password,
        plain or as a login sends it, should the server repeat it.
    """
    said = words.decode("utf-8", "replace") if isinstance(words, bytes) else words
    logins = [base64.b64encode(login.encode()).decode() for login in (f"\0{account.user}\0{account.password}", account.password)]
    for secret in (*logins, account.password):
        said = said.replace(secret, HIDDEN)
    return f"{code} {said}"


def sent(account: mailservers.Account, item: dict, reference: str) -> tuple[str, str]:
    """Returns:
        (status, output) of the mail: sent once the server took it for its
        recipient, failed with the server's own word otherwise, or with LOST
        when it went away before it answered.
    """
    try:
        with mailservers.outgoing(account) as link:
            try:
                link.send_message(message_of(account, item, reference, time.time()), account.address, [item["address"]])
            except smtplib.SMTPServerDisconnected:
                return "failed", LOST
    except smtplib.SMTPRecipientsRefused as error:
        return "failed", answered(account, *error.recipients[item["address"]])
    except smtplib.SMTPAuthenticationError as error:
        return "failed", f"{error.smtp_code} {NO_LOGIN}"
    except smtplib.SMTPResponseException as error:
        return "failed", answered(account, error.smtp_code, error.smtp_error)
    except mailservers.MAIL_ERRORS as error:
        return "failed", type(error).__name__
    return "sent", "the mail server took it"


def deliver(hub: Hub, account: mailservers.Account | None, reason: str, trust: verifier.Trust, state: Path) -> None:
    """Args:
        state: the file that keeps whom a mail went to; the rest is cycle()'s.
            What the server says reaches the hub without the address
            and without the password.
    """
    for job in hub.get("/api/mail/jobs")["jobs"]:
        try:
            claim = hub.post(f"/api/mail/{job['id']}/claim", {})
        except urllib.error.HTTPError:
            continue
        status, output = "refused", reason or refusal(claim, trust, time.time())
        if not output:
            address = claim["item"]["address"]
            mailinbox.wrote_to(state, address)
            status, output = sent(account, claim["item"], claim["reference"])
            output = re.sub(re.escape(address), RECIPIENT, output, flags=re.IGNORECASE)
        hub.post(f"/api/mail/{job['id']}/report", {"status": status, "output": output[:OUTPUT_LIMIT]})


def cycle(hub: Hub, account: mailservers.Account | None, reason: str, trust: verifier.Trust, state: Path) -> None:
    """Args:
        account: None when mail is not set up.
        reason: why it is not, "" when it is.
        trust: the pinned keys, the client's replay store and the origin.
        state: the file of mailinbox.place_of().
    """
    out, back = mailservers.waits(account, mailservers.outgoing, "SMTP"), mailservers.waits(account, mailservers.incoming, "IMAP")
    told = reason or out or back
    hub.post("/api/mail/status", {"ready": not told, "reason": told})
    if not out:
        deliver(hub, account, reason, trust, state)
    if account is not None and not back:
        addresses = {address.lower() for address in hub.get("/api/mail/jobs")["addresses"]}
        with mailservers.incoming(account) as link:
            mailinbox.hand_on(link, addresses, state, time.time(), lambda found: hub.post("/api/mail/replies", {"replies": found}))


def main() -> int:
    parser = argparse.ArgumentParser(prog="mail")
    parser.add_argument("--port", type=int, required=True)
    for flag in ("--config", "--approvers", "--replay", "--state", "--secret-tool"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args()
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    account, reason = mailservers.account_of(args.config, mailservers.secret_of(args.secret_tool))
    try:
        key = hostkey.signer(str(args.secret_tool))
        if key is None:
            mailinbox.say(NO_HOST_KEY)
            return 0
        cycle(Hub(hub_api.base_url(args.port), key), account, reason, trust, args.state)
    except (*mailservers.MAIL_ERRORS, ValueError, TypeError) as error:
        mailinbox.say(STOPPED.format(type(error).__name__))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
