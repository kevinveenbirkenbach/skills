from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable

SLACK = 15.0
AWAY = 120.0
KNOCK = 0.5
GUARD = {"X-Kvb-Orchestrator": "1"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def base_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def load(request: urllib.request.Request, timeout: float) -> object:
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return json.loads(response.read())
    except http.client.HTTPException as error:
        raise ConnectionError("the hub stopped in the middle of its answer") from error


def call(request: urllib.request.Request, timeout: float) -> dict:
    data = load(request, timeout)
    if not isinstance(data, dict):
        raise TypeError("the hub answered no object")
    return data


def left(deadline: float) -> float:
    return max(deadline - time.monotonic(), 0.0)


def awaited(send: Callable[[float], dict], deadline: float) -> dict:
    """Args:
        send: makes one request anew and returns its answer; it gets the
            seconds waited before it, 0.0 the first time. A hub that broke off
            in the middle may have taken it, then it takes it twice.
        deadline: the time.monotonic() the caller waits until.

    Returns:
        The first answer. While nothing takes the connection, as during a
        restart of the hub, it knocks again until AWAY seconds went by or the
        deadline comes, then raises what the last try raised; a refusal and
        an answer that takes too long raise at once.
    """
    started, waited = time.monotonic(), 0.0
    given_up = min(deadline, started + AWAY)
    while True:
        try:
            return send(waited)
        except urllib.error.HTTPError:
            raise
        except (ConnectionError, urllib.error.URLError) as error:
            if isinstance(getattr(error, "reason", None), TimeoutError) or time.monotonic() + KNOCK >= given_up:
                raise
        time.sleep(KNOCK)
        waited = time.monotonic() - started
