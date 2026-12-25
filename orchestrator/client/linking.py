"""Args:
    --port: the hub's loopback port.
    --secret-tool: the Secret Service client.

Returns:
    The operator's guided step behind Link this computer in the account
    popup (requirement 422), started by connect.py accounts: it shows the
    pairing code and the fingerprint of this computer's key, opens the
    popup and waits until the operator's passkey paired that key; then it
    opens the set up of each service that is not connected yet and goes on
    once the hub reports it connected. Enter asks for a new code or skips a
    service, q ends the step. No secret passes through here: the page seals
    each one to this computer's key and the connections timer stores it.
    A hub that is away or restarts is waited for. Exit code 0 once every
    service is connected or skipped; INTERRUPTED after q, Ctrl+C and the end
    of the input, so operator.py keeps the row open; 1 when the hub refuses
    or the Secret Service fails.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import math
import select
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.client import HTTPException

import connections
import hostkey
import hub_api
import signing

VIEW_ROUTE = "/api/connections"
SERVICES = (("matrix", "Matrix"), ("openproject", "OpenProject"), ("github", "GitHub"))
EVERY_SERVICE = "services"
EVERY = 3.0
QUIT = "q"
AGAIN = "l"
INTERRUPTED = 128 + signal.SIGINT
WORDS_LIMIT = 500
LINKED = f"1. This computer is linked. Enter goes on. Does the hub still ask you to link it? Type {AGAIN} and Enter: every browser needs that once."
NEWER_KEY = "   This computer has a newer key now, so its old link no longer works. Finish this step to link it again."
AWAY = "   The hub does not answer. This waits until it is back, q ends."
STARTING = "   The hub has just started and takes no code yet. Wait, yours comes within two minutes."
SIGN_IN = "This hub asks for a sign-in, so this step cannot see your services. Set them up in your browser: each one says what to do next."
STOPPED = "Stopped. The card stays open: run it again any time, it goes on where you left."
DONE = "Done. Click your picture in the hub to see every service."


class Stopped(Exception):
    pass


def say(text: str) -> None:
    print(text, flush=True)


def told(error: Exception) -> str:
    """Returns:
        The error on one line, with the hub's own words for a request it
        refused.
    """
    words = error.read().decode("utf-8", "replace") if isinstance(error, urllib.error.HTTPError) else str(error)
    return " ".join(f"{type(error).__name__}: {words}".split())[:WORDS_LIMIT]


def read(base: str, route: str) -> dict:
    address = f"{base}{route}"
    return hub_api.call(urllib.request.Request(address, headers=dict(hub_api.GUARD)), hub_api.SLACK)


def is_linked(base: str, key: hostkey.HostKey, slot: int | None) -> bool:
    """Args:
        slot: the pairing slot of the hub before this step, None to take any
            pairing of key.
    """
    host = read(base, connections.HOST_ROUTE)
    return hostkey.pairing_problem(key, host) is None and host["after"] != slot


def is_connected(base: str, service: str) -> bool:
    return read(base, VIEW_ROUTE)["services"][service]["connected"] is True


def opened(port: int, place: str) -> None:
    """Args:
        place: a service, whose set up the account popup then shows, or
            EVERY_SERVICE for its list.
    """
    page = f"{signing.origin_of(port)}/#home?open=account:{place}"
    say(f"   Opens in your browser: {page}")
    webbrowser.open(page)


def typed(seconds: float) -> str | None:
    """Returns:
        The line the operator typed within seconds, None for none; Stopped
        for q and at the end of the input.
    """
    ready, _, _ = select.select([sys.stdin], [], [], seconds)
    if not ready:
        return None
    line = sys.stdin.readline()
    if not line or line.strip().lower() == QUIT:
        raise Stopped
    return line.strip().lower()


def answered[T](ask: Callable[[], T], patience: float) -> T:
    """Args:
        ask: one request to the hub, sent again every EVERY seconds while
            the hub does not answer, as during its restart.
        patience: the seconds it is also sent again while the hub forbids
            it, counted anew once the hub is back.

    Returns:
        What ask() returns; any other refusal is raised.
    """
    end = time.monotonic() + patience
    said = ""
    while True:
        try:
            return ask()
        except urllib.error.HTTPError as error:
            if error.code != HTTPStatus.FORBIDDEN or time.monotonic() >= end:
                raise
            error.close()
            notice = STARTING
        except (OSError, HTTPException):
            end = time.monotonic() + patience
            notice = AWAY
        if notice != said:
            say(notice)
        said = notice
        typed(EVERY)


def reached(goal: Callable[[], bool], seconds: float) -> bool:
    """Returns:
        True once goal() holds, asked every EVERY seconds; a hub that does
        not answer, as during its restart, counts as not yet. False after
        Enter and after seconds.
    """
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with contextlib.suppress(OSError, HTTPException):
            if goal():
                return True
        if typed(EVERY) is not None:
            return False
    return False


def fresh_code(base: str, key: hostkey.HostKey) -> str:
    """Returns:
        The code of a fresh offer. A hub refuses every signed request of its
        first hostkey.WINDOW seconds, so a forbidden offer gets twice that.
    """
    return answered(lambda: connections.offered_code(base, key, time.time()), 2 * hostkey.WINDOW)


def link(base: str, port: int, secret_tool: str) -> None:
    """Returns:
        Once the hub holds the pairing of this computer's key. A pairing it
        holds already is made again only after AGAIN: each browser trusts
        only the key it paired itself. A code lives hostkey.OFFER_SECONDS,
        then the next one shows; the page opens once.
    """
    key = hostkey.loaded(secret_tool)
    old = hostkey.public_of(key) if answered(functools.partial(is_linked, base, key, None), 0) else None
    if old:
        say(LINKED)
        if typed(hostkey.OFFER_SECONDS) != AGAIN:
            return
    key = hostkey.renewed(secret_tool)
    public = hostkey.public_of(key)
    host = answered(functools.partial(read, base, connections.HOST_ROUTE), 0)
    linked = functools.partial(is_linked, base, key, host["after"])
    say("1. Link this computer to the hub")
    if old and old != public:
        say(NEWER_KEY)
    say(f"   Fingerprint: {hostkey.fingerprint(public['sign'], public['seal'])}")
    say(f"   Code:        {fresh_code(base, key)}")
    opened(port, EVERY_SERVICE)
    say("   Type the code there, then confirm with your passkey: the fingerprint must be the same as here.")
    say("   Enter shows a new code, q ends.")
    while not reached(linked, hostkey.OFFER_SECONDS):
        say(f"   Code:        {fresh_code(base, key)}")
    say("   Linked.")


def walk(base: str, port: int) -> None:
    for number, (service, label) in enumerate(SERVICES, start=2):
        connected = functools.partial(is_connected, base, service)
        if answered(connected, 0):
            say(f"{number}. {label} is connected.")
            continue
        say(f"{number}. Connect {label}")
        opened(port, service)
        say("   Follow the short steps there. This goes on by itself within a minute after; Enter skips it, q ends.")
        say(f"   {label} is connected." if reached(connected, math.inf) else f"   {label} skipped.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="linking")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--secret-tool", required=True)
    args = parser.parse_args(argv)
    base = hub_api.base_url(args.port)
    try:
        link(base, args.port, args.secret_tool)
        try:
            walk(base, args.port)
        except urllib.error.HTTPError as error:
            if error.code != HTTPStatus.UNAUTHORIZED:
                raise
            error.close()
            say(SIGN_IN)
    except (Stopped, KeyboardInterrupt):
        say(STOPPED)
        return INTERRUPTED
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"linking: {told(error)}. Press Link this computer in the hub to try again.", file=sys.stderr)
        return 1
    say(DONE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
