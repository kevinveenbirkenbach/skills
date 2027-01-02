from __future__ import annotations

import http.client
import io
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

SLACK = 15.0
AWAY = 120.0
KNOCK = 0.5
SENT = "sent"
BATCH_BYTES = 900_000
NOT_TAKEN = (400, 413)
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


def batches(rows: list[dict]) -> Iterator[list[dict]]:
    """Returns:
        rows in their order, as many at a time as BATCH_BYTES of JSON hold, a
        larger one alone.
    """
    batch: list[dict] = []
    weight = 0
    for row in rows:
        size = len(json.dumps(row))
        if batch and weight + size > BATCH_BYTES:
            yield batch
            batch, weight = [], 0
        batch.append(row)
        weight += size
    if batch:
        yield batch


def handed_on(rows: list[dict], post: Callable[[list[dict]], object], left_out: Callable[[dict, int], None]) -> None:
    """Args:
        rows: what came in, the oldest first.
        post: gives a batch of them to the hub.
        left_out: names a row the hub does not take, with the status it
            answered; the rows behind it still reach the hub.

    Raises:
        What post raises for any other reason than the rows themselves, such
        as a hub that is away or a key it does not know.
    """
    for batch in batches(rows):
        try:
            post(batch)
        except urllib.error.HTTPError as error:
            if error.code not in NOT_TAKEN:
                raise
            if len(batch) == 1:
                left_out(batch[0], error.code)
            else:
                for row in batch:
                    handed_on([row], post, left_out)


def left(deadline: float) -> float:
    return max(deadline - time.monotonic(), 0.0)


def awaited(send: Callable[[float], dict], deadline: float) -> dict:
    """Args:
        send: makes one request anew and returns its answer; it gets the
            seconds waited before it, 0.0 the first time. A hub that broke off
            in the middle may have taken it, so what it stores carries an id
            of its own that every try repeats.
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


def posted(url: str, fields: dict, timeout: float) -> dict:
    """Args:
        fields: what a card needs beside its timeout.
        timeout: the seconds the hook waits for its answer; the card gets
            those left once a hub that was away takes it.

    Returns:
        The hub's answer, waited for as long as the card's and at least
        SLACK seconds. A hub from before SENT refuses that field; it gets
        the card once more without it.
    """
    kept = dict(fields)

    def send(waited: float) -> dict:
        left = max(timeout - waited, 0.0)
        data = json.dumps({**kept, "timeout": left}).encode()
        request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **GUARD}, method="POST")
        try:
            return call(request, max(left, SLACK))
        except urllib.error.HTTPError as error:
            said = error.read()
            if SENT not in kept or f"unknown argument {SENT}".encode() not in said:
                raise urllib.error.HTTPError(url, error.code, error.reason, error.headers, io.BytesIO(said)) from error
        del kept[SENT]
        return send(waited)

    return awaited(send, time.monotonic() + timeout)
