"""Returns:
    How a runner calls the hub (call()). A hub linked to this computer
    refuses an unsigned POST with 403; DOOR then reads the host client's key
    from the Secret Service and call() sends the POST again, signed. A
    computer that is not linked never asks the Secret Service.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

import hostkey
import hub_api

REFUSED = 403
LOOK_SECONDS = 10.0
PAUSE = 5.0
PATIENCE = hostkey.WINDOW + 30.0
NO_KEY = "the hub takes signed calls only and this computer's key is not in the Secret Service"
SHUT = "the hub refuses this runner's signed calls; the runner ends and starts again"


class Door:
    """Returns:
        The host client's key once the hub asked for it, and since when the
        hub refuses every POST of this runner.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.secret_tool: str | None = None
        self.key: hostkey.HostKey | None = None
        self.looked: float | None = None
        self.refused: float | None = None
        self.told = ""

    def renewed(self) -> hostkey.HostKey | None:
        """Returns:
            The key as the Secret Service holds it now, read again at most
            every LOOK_SECONDS; None without one, with the reason printed
            once.
        """
        with self.lock:
            if self.secret_tool is None or (self.looked is not None and time.monotonic() - self.looked < LOOK_SECONDS):
                return self.key
            self.looked = time.monotonic()
            try:
                self.key = hostkey.signer(self.secret_tool)
                problem = "" if self.key else NO_KEY
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                problem = f"this computer's key cannot be read: {type(error).__name__}"
            if problem and problem != self.told:
                print(f"runner: {problem}; unlock the Secret Service, or link this computer again in the hub if the key must be new", file=sys.stderr)
            self.told = problem
            return self.key

    def answered(self, taken: bool) -> None:
        self.refused = None if taken else self.refused or time.monotonic()

    def shut(self) -> bool:
        since = self.refused
        return since is not None and time.monotonic() - since >= PATIENCE


DOOR = Door()


class Steps:
    """Returns:
        The steps of a runner's loop, each with the fault it ended with last.
    """

    def __init__(self) -> None:
        self.told: dict[str, str] = {}

    def run(self, lost: str, step: Callable[[], object]) -> None:
        """Args:
            lost: what a fault of the step leaves undone.
            step: one step of the loop; its fault ends no other step and is
                printed once, again only after it changed or the step ended
                well in between.
        """
        try:
            step()
        except (OSError, ValueError, KeyError, TypeError) as error:
            fault = f"{type(error).__name__}: {error}"
            if fault != self.told.get(lost):
                print(f"runner: {lost}: {fault}; the next cycle tries it again, see the log of the hub if this stays", file=sys.stderr)
            self.told[lost] = fault
        else:
            self.told.pop(lost, None)


def sent(base: str, path: str, payload: dict | None, key: hostkey.HostKey | None) -> dict:
    if payload is not None and key is not None:
        request = hostkey.signed_request(base, key, "POST", path, payload, time.time())
    else:
        data = None if payload is None else json.dumps(payload).encode()
        kind = {} if payload is None else {"Content-Type": "application/json"}
        request = urllib.request.Request(f"{base}{path}", data=data, headers={**hub_api.GUARD, **kind}, method="GET" if payload is None else "POST")
    return hub_api.call(request, hub_api.SLACK)


def call(base: str, path: str, payload: dict | None) -> dict:
    """Args:
        payload: the JSON body of a POST, None for a GET, which is never
            signed.
    """
    if payload is None:
        return sent(base, path, None, None)
    try:
        found = sent(base, path, payload, DOOR.key)
    except urllib.error.HTTPError as error:
        key = DOOR.renewed() if error.code == REFUSED else None
        if key is None:
            DOOR.answered(error.code != REFUSED)
            raise
        found = again(base, path, payload, key)
    DOOR.answered(True)
    return found


def again(base: str, path: str, payload: dict, key: hostkey.HostKey) -> dict:
    try:
        return sent(base, path, payload, key)
    except urllib.error.HTTPError as error:
        DOOR.answered(error.code != REFUSED)
        raise


def patient(send: Callable[[], dict]) -> dict:
    """Args:
        send: a call that must not get lost: a hub that restarts answers
            nobody, then refuses every signed request in its first
            hostkey.WINDOW seconds.

    Returns:
        What send answers, tried again every PAUSE seconds for PATIENCE
        seconds while the hub refuses it or cannot be reached.
    """
    until = time.monotonic() + PATIENCE
    while True:
        try:
            return send()
        except OSError as error:
            answer = isinstance(error, urllib.error.HTTPError) and error.code != REFUSED
            if answer or time.monotonic() >= until:
                raise
        time.sleep(PAUSE)
