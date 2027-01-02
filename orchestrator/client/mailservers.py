"""The two mail servers of client/mail.py and the account that signs in there."""

from __future__ import annotations

import contextlib
import imaplib
import json
import smtplib
import ssl
import subprocess
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import channelitems
import openproject

KEYRING = ("service", "kvb-orchestrator", "account", "mail")
SECONDS = 30.0
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
TLS = {"smtps": True, "smtp": False, "imaps": True, "imap": False}
SMTP, IMAP = ("smtps", "smtp"), ("imaps", "imap")
NO_CONFIG = 'Mail is not set up: write {} like {{"address": "hub@example.org", "user": "hub", "smtp": "smtps://mail.example.org:465", "imap": "imaps://mail.example.org:993"}}'
NO_SECRET = "Mail is not set up: no password in the keyring; store one with secret-tool store --label 'Orchestrator Mail' service kvb-orchestrator account mail"
WAITS = "Mail waits: the {} server did not answer or did not let the account in ({})"
MAIL_ERRORS = (OSError, smtplib.SMTPException, imaplib.IMAP4.error)


class Server(NamedTuple):
    """Args:
        host: the name of the server, which its certificate must show.
        port: its port.
        sealed: whether it speaks TLS from the first byte; one that does not
            must offer STARTTLS, except on the loopback of this computer.
    """

    host: str
    port: int
    sealed: bool


class Account(NamedTuple):
    """Args:
        address: the sender's address.
        user: the name that signs in.
        smtp: where mails go out.
        imap: where answers come in.
        password: what the keyring holds; never shown.
    """

    address: str
    user: str
    smtp: Server
    imap: Server
    password: str


def server_of(raw: object, schemes: tuple[str, str]) -> Server | None:
    """Args:
        raw: a server as the config names it.
        schemes: SMTP or IMAP, the two words it may start with.
    """
    try:
        parts = urllib.parse.urlsplit(raw) if isinstance(raw, str) else None
        if parts is None or parts.scheme not in schemes or not parts.hostname or not parts.port:
            return None
    except ValueError:
        return None
    if any((parts.path, parts.query, parts.fragment, parts.username)):
        return None
    return Server(parts.hostname, parts.port, TLS[parts.scheme])


def secret_of(secret_tool: Path) -> str:
    """Returns:
        The password the keyring holds under KEYRING, "" for none or one no
        mail server takes.
    """
    try:
        found = openproject.looked_up([str(secret_tool), "lookup", *KEYRING])
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return found if found.isascii() and found.isprintable() else ""


def configured(config: Path) -> tuple[str, str, Server, Server] | None:
    try:
        raw = json.loads(config.read_text(encoding="utf-8"))
        address, user = raw["address"], raw["user"]
        smtp, imap = server_of(raw["smtp"], SMTP), server_of(raw["imap"], IMAP)
    except (OSError, ValueError, LookupError, TypeError):
        return None
    named = isinstance(address, str) and isinstance(user, str) and bool(user) and channelitems.ADDRESS.fullmatch(address) is not None
    return (address, user, smtp, imap) if named and smtp and imap else None


def account_of(config: Path, password: str) -> tuple[Account | None, str]:
    """Returns:
        The account, and why there is none, "" when there is one.
    """
    found = configured(config)
    if found is None:
        return None, NO_CONFIG.format(config)
    return (Account(*found, password), "") if password else (None, NO_SECRET)


@contextlib.contextmanager
def outgoing(account: Account) -> Iterator[smtplib.SMTP]:
    """Returns:
        The signed-in way out, over TLS with the certificate checked unless
        the server runs on this computer. How the server says goodbye changes
        nothing of what it took.
    """
    server, context = account.smtp, ssl.create_default_context()
    link = smtplib.SMTP_SSL(server.host, server.port, timeout=SECONDS, context=context) if server.sealed else smtplib.SMTP(server.host, server.port, timeout=SECONDS)
    try:
        if not server.sealed and server.host not in LOOPBACK:
            link.starttls(context=context)
        link.login(account.user, account.password)
        yield link
    finally:
        with contextlib.suppress(*MAIL_ERRORS):
            link.quit()
        link.close()


@contextlib.contextmanager
def incoming(account: Account) -> Iterator[imaplib.IMAP4]:
    """Returns:
        The signed-in inbox, opened for reading only.
    """
    server, context = account.imap, ssl.create_default_context()
    link = imaplib.IMAP4_SSL(server.host, server.port, ssl_context=context, timeout=SECONDS) if server.sealed else imaplib.IMAP4(server.host, server.port, timeout=SECONDS)
    with link:
        if not server.sealed and server.host not in LOOPBACK:
            link.starttls(context)
        link.login(account.user, account.password)
        link.select("INBOX", readonly=True)
        yield link


def waits(account: Account | None, way: Callable[[Account], contextlib.AbstractContextManager], name: str) -> str:
    """Args:
        account: None when mail is not set up.
        way: outgoing or incoming.
        name: what the operator calls its server.

    Returns:
        Why this server does not let the account in now, "" when it does or
        there is none to try.
    """
    if account is None:
        return ""
    try:
        with way(account):
            return ""
    except MAIL_ERRORS as error:
        return WAITS.format(name, type(error).__name__)
