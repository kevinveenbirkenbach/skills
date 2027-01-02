#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1; the signature's
        origin is http://localhost:<port>.
    --config: the host file ~/.config/kvb-orchestrator/matrix.json,
        {"homeserver": "https://matrix.example.org"}; it holds no secret.
    --approvers: the pinned passkeys, e.g. ~/.config/kvb-orchestrator/approvers.json.
    --replay: the client's own replay store, outside the hub's reach, e.g.
        ~/.local/state/kvb-orchestrator-approvals/matrix.json.
    --state: its sync state, e.g. ~/.local/state/kvb-orchestrator-matrix/state.json:
        the /sync since token and the epoch milliseconds before which no
        reply is taken.
    --secret-tool: the secret-tool executable, e.g. /usr/bin/secret-tool.

Environment:
    The access token lives in the operator's keyring (libsecret) under the
    attributes KEYRING: `secret-tool store --label "Orchestrator
    Matrix" service kvb-orchestrator account matrix` stores it. It is read
    on every run with `secret-tool lookup service kvb-orchestrator account
    matrix`, sent only in the Authorization header to the homeserver and
    never written, printed or posted to the hub.

Returns:
    Runs on the host through kvb-orchestrator-matrix.timer. Every call of
    the hub is signed by the paired host client key (client/hostkey.py);
    without one it asks and posts nothing. Posts the hub whether Matrix is set up
    (/api/matrix/status). Without a token or a
    homeserver it refuses every queued message with that reason. Otherwise
    it claims every queued message the hub holds, sends it only when
    matrix_jobs.matrix_problem() accepts its item and a pinned passkey
    signed exactly that item (verifier.check() with its own replay store),
    to the person's direct room (m.direct, created and recorded once), and
    reports sent, failed or refused. Then it posts the members of every
    room the operator signed for a circle, runs one /sync since the last token and posts
    every m.room.message a person sent in their direct room after the first
    run to /api/matrix/replies, with the events it answers, and the read
    receipts of these rooms to /api/matrix/receipts. The exit code is 0.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import hostkey
import hub_api
import matrix_jobs
import matrix_rooms
import signing
import verifier

MatrixError = matrix_rooms.MatrixError
KEYRING = ("service", "kvb-orchestrator", "account", "matrix")
API = "/_matrix/client/v3"
HTTP_SECONDS = 30.0
BODY_LIMIT = 8 << 20
TOKEN_LIMIT = 4096
SECRET_SECONDS = 15
OUTPUT_LIMIT = 300
REPLIES_LIMIT = 200
THREAD_FIELD = "world.veen.thread"
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
FILTER = {"presence": {"not_types": ["*"]}, "account_data": {"types": ["m.direct"]}, "room": {"timeline": {"limit": 50, "types": ["m.room.message"]}, "state": {"lazy_load_members": True}, "ephemeral": {"types": ["m.receipt"]}}}
NO_TOKEN = "Matrix is not set up: no access token in the keyring; store one with secret-tool store --label 'Orchestrator Matrix' service kvb-orchestrator account matrix"
NO_SERVER = "Matrix is not set up: no https homeserver in {0}"
REFUSED = "refused: no valid operator signature for this Matrix message"
NO_HOST_KEY = "no host client key in the Secret Service yet: kvb-orchestrator-connections makes one and the operator pairs it in the account popup; the hub takes Matrix reports signed by it only"


class Homeserver(NamedTuple):
    """Args:
        base: the homeserver URL without a trailing slash.
        token: the access token, sent in the Authorization header only.
        send: opens a request and returns its status and body.
    """

    base: str
    token: str
    send: Callable[[urllib.request.Request, float], tuple[int, bytes]]


class Account(NamedTuple):
    """Args:
        server: the homeserver, None when Matrix is not set up.
        reason: why it is not set up, "" when it is.
        me: the operator's Matrix id there, "" when it is not set up.
    """

    server: Homeserver | None
    reason: str
    me: str


@dataclass(frozen=True, slots=True)
class Hub:
    """Args:
        base: the hub's base URL.
        key: the paired host client key kvb-orchestrator-connections keeps
            in the Secret Service; it signs every call, so the hub gives its
            jobs to this host only and takes claims and reports from it alone.
    """

    base: str
    key: hostkey.HostKey


OPENER = urllib.request.build_opener(hub_api.NoRedirect)


def opened(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return response.status, response.read(BODY_LIMIT + 1)
    except urllib.error.HTTPError as error:
        return error.code, error.read(BODY_LIMIT + 1)


def token_of(secret_tool: Path) -> str | None:
    """Returns:
        The access token secret-tool finds under KEYRING, None when it finds
        none, fails or the token is no single printable ASCII word; nothing
        of the output is ever shown.
    """
    try:
        done = subprocess.run([str(secret_tool), "lookup", *KEYRING], capture_output=True, timeout=SECRET_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    token = done.stdout[: TOKEN_LIMIT + 1].decode("ascii", "replace").strip()
    plain = token.isascii() and token.isprintable() and not any(char.isspace() for char in token)
    return token if done.returncode == 0 and token and len(token) <= TOKEN_LIMIT and plain else None


def token_safe(parts: urllib.parse.SplitResult) -> bool:
    """Returns:
        Whether the access token may go to the URL: https, or http on a
        loopback host only, with a host and without query, fragment and user
        name.
    """
    sealed = parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK)
    return sealed and bool(parts.hostname) and not (parts.query or parts.fragment or parts.username)


def homeserver_of(config: Path) -> str | None:
    """Returns:
        The homeserver URL of the config file: https, or http on a loopback
        host only, so the token never crosses the network in clear; None
        when the file is missing or names none.
    """
    try:
        raw = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    url = raw.get("homeserver") if isinstance(raw, dict) else None
    if not isinstance(url, str):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    return url.rstrip("/") if token_safe(parts) else None


def quoted(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def call(server: Homeserver, method: str, path: str, body: dict | None) -> dict:
    """Returns:
        The homeserver's JSON object.

    Raises:
        MatrixError naming the method, the path and the Matrix errcode,
        never the token.
    """
    data = None if body is None else json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {server.token}", "Accept": "application/json", **({} if body is None else {"Content-Type": "application/json"})}
    request = urllib.request.Request(f"{server.base}{API}{path}", data=data, headers=headers, method=method)
    shown = path.partition("?")[0]
    try:
        status, raw = server.send(request, HTTP_SECONDS)
    except (OSError, ValueError) as error:
        raise MatrixError(f"{method} {shown}: {type(error).__name__}", 0) from None
    try:
        answer = json.loads(raw[:BODY_LIMIT]) if len(raw) <= BODY_LIMIT else None
    except ValueError:
        answer = None
    if status != 200 or not isinstance(answer, dict):
        raise MatrixError(f"{method} {shown}: HTTP {status} {matrix_rooms.errcode_of(answer)}", status)
    return answer


def whoami(server: Homeserver) -> str:
    user = call(server, "GET", "/account/whoami", None).get("user_id")
    if not matrix_jobs.matrix_user(user):
        raise MatrixError("GET /account/whoami: no user id", 200)
    return user


def direct_rooms(server: Homeserver, me: str) -> dict[str, list[str]]:
    """Returns:
        The m.direct account data of me, {user: [room ids]}, {} when it is
        not set yet.
    """
    try:
        found = call(server, "GET", f"/user/{quoted(me)}/account_data/m.direct", None)
    except MatrixError as error:
        if "M_NOT_FOUND" in str(error):
            return {}
        raise
    return direct_map(found)


def direct_map(raw: object) -> dict[str, list[str]]:
    rows = raw.items() if isinstance(raw, dict) else []
    return {user: [room for room in rooms if isinstance(room, str)] for user, rooms in rows if isinstance(user, str) and isinstance(rooms, list)}


def room_for(server: Homeserver, me: str, user: str, direct: dict[str, list[str]]) -> str:
    """Returns:
        The direct room of user: the first m.direct lists, else a new
        trusted private chat that invites user, recorded in m.direct (the
        map is updated in place) so the next message finds it.
    """
    if direct.get(user):
        return direct[user][0]
    room = call(server, "POST", "/createRoom", {"is_direct": True, "invite": [user], "preset": "trusted_private_chat"}).get("room_id")
    if not isinstance(room, str) or not room.startswith("!"):
        raise MatrixError("POST /createRoom: no room id", 200)
    direct[user] = [room, *direct.get(user, [])]
    call(server, "PUT", f"/user/{quoted(me)}/account_data/m.direct", direct)
    return room


def send(server: Homeserver, room: str, txn: str, text: str, thread: str = "") -> str:
    """Args:
        txn: the hub's job id; the homeserver sends one event per
            transaction id, so a retried job never posts twice.
        thread: the thread the message belongs to, which the event names.

    Returns:
        The event id of the m.text message.

    Raises:
        MatrixError: matrix_rooms.unsent().
    """
    try:
        event = call(server, "PUT", f"/rooms/{quoted(room)}/send/m.room.message/{quoted(txn)}", {"msgtype": "m.text", "body": text, **({THREAD_FIELD: thread} if thread else {})}).get("event_id")
    except MatrixError as error:
        raise matrix_rooms.unsent(error) from None
    if not isinstance(event, str):
        raise matrix_rooms.unsent(MatrixError("PUT /rooms/send: no event id", 200))
    return event


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Returns:
        Why the claimed job must not be sent, or None once its item is a
        valid matrix_jobs.matrix_item() a pinned key signed, used here for
        the first time.
    """
    item = job.get("item")
    problem = matrix_jobs.matrix_problem(item)
    if problem:
        return f"{REFUSED}: {problem}"
    try:
        verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def timeline_of(data: object) -> list:
    """Returns:
        The timeline events of one joined room of a /sync answer.
    """
    events = (data.get("timeline") or {}).get("events") if isinstance(data, dict) else None
    return events if isinstance(events, list) else []


def messages(sync: dict) -> Iterator[tuple[str, dict]]:
    """Returns:
        (room id, event) of each m.room.message of the joined rooms.
    """
    joined = ((sync.get("rooms") or {}).get("join") or {}) if isinstance(sync, dict) else {}
    for room, data in joined.items() if isinstance(joined, dict) else []:
        for event in timeline_of(data):
            if isinstance(event, dict) and event.get("type") == "m.room.message":
                yield room, event


def answered_by(content: dict) -> list[str]:
    """Returns:
        The events a message answers: the root of its Matrix thread, then
        the message it replies to.
    """
    relation = content.get("m.relates_to")
    relation = relation if isinstance(relation, dict) else {}
    within = relation.get("m.in_reply_to")
    named = [relation.get("event_id") if relation.get("rel_type") == "m.thread" else None, within.get("event_id") if isinstance(within, dict) else None]
    return [event for event in named if isinstance(event, str)]


def reply_of(room: str, event: dict, floor: int) -> dict | None:
    """Returns:
        {user, room, event, text, ts} of a message, with the events it
        answers under answers when it names some; None for one without a
        text, an id or a time from floor on.
    """
    content, stamp = event.get("content"), event.get("origin_server_ts")
    body = content.get("body") if isinstance(content, dict) else None
    if not isinstance(body, str) or not body.strip() or not matrix_rooms.moment(stamp) or stamp < floor or not isinstance(event.get("event_id"), str):
        return None
    answers = answered_by(content)
    return {"user": event["sender"], "room": room, "event": event["event_id"], "text": matrix_jobs.plain(body)[: matrix_jobs.TEXT_LIMIT], "ts": stamp / 1000, **({"answers": answers} if answers else {})}


def replies(sync: dict, me: str, people: set[str], direct: dict[str, list[str]], floor: int) -> list[dict]:
    """Args:
        sync: the /sync answer.
        me: the operator's Matrix id; its own events are no replies.
        people: the Matrix ids of the hub's person records.
        direct: m.direct; a reply counts only in a direct room of its sender.
        floor: epoch milliseconds; older events were there before the
            client's first run.

    Returns:
        {user, room, event, text, ts} per m.text message, ts in epoch
        seconds, at most REPLIES_LIMIT.
    """
    found = []
    for room, event in messages(sync):
        sender = event.get("sender")
        if sender == me or sender not in people or room not in direct.get(sender, []):
            continue
        reply = reply_of(room, event, floor)
        if reply is not None:
            found.append(reply)
    return found[:REPLIES_LIMIT]


def looked_into(server: Homeserver, room: str) -> dict:
    try:
        joined = matrix_rooms.fields(call(server, "GET", f"/rooms/{quoted(room)}/joined_members", None), "joined")
    except MatrixError as error:
        return {"problem": matrix_rooms.unread(error)}
    return {"members": matrix_rooms.members(joined)}


def mirror(hub: Hub, server: Homeserver, rooms: dict[str, str]) -> None:
    for room, problem in rooms.items():
        try:
            hub_call(hub, "/api/matrix/members", {"room": room, **({"problem": problem} if problem else looked_into(server, room))})
        except (OSError, ValueError) as error:
            print(f"matrix: no members of {room}: {error}"[:OUTPUT_LIMIT], file=sys.stderr)


def synced_direct(sync: dict, direct: dict[str, list[str]]) -> dict[str, list[str]]:
    events = ((sync.get("account_data") or {}).get("events")) if isinstance(sync, dict) else None
    latest = next((event.get("content") for event in reversed(events) if isinstance(event, dict) and event.get("type") == "m.direct"), None) if isinstance(events, list) else None
    return direct if latest is None else direct_map(latest)


def load_state(path: Path, now: float) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    since = raw.get("since") if isinstance(raw, dict) else None
    floor = raw.get("floor") if isinstance(raw, dict) else None
    return {"since": since if isinstance(since, str) else "", "floor": floor if isinstance(floor, int) else int(now * 1000)}


def hub_call(hub: Hub, path: str, payload: dict | None) -> dict:
    """Args:
        hub: the hub and the key each call is signed with.
        path: the route, from its first slash.
        payload: the JSON body, None for a GET.
    """
    method = "GET" if payload is None else "POST"
    return hub_api.call(hostkey.signed_request(hub.base, hub.key, method, path, payload, time.time()), hub_api.SLACK)


def report(hub: Hub, job_id: str, status: str, output: str, event: str = "") -> None:
    try:
        hub_call(hub, f"/api/matrix/{job_id}/report", {"status": status, "output": output[:OUTPUT_LIMIT], **({"event": event} if event else {})})
    except (OSError, ValueError, TypeError) as error:
        print(f"matrix: no report for {job_id}: {type(error).__name__}", file=sys.stderr)


def claimed(hub: Hub, job_id: str) -> dict | None:
    try:
        return hub_call(hub, f"/api/matrix/{job_id}/claim", {})
    except urllib.error.HTTPError:
        return None


def deliver(hub: Hub, account: Account, trust: verifier.Trust, jobs: list[dict]) -> dict[str, list[str]]:
    """Returns:
        m.direct of the account after every queued job got claimed and
        reported; {} without a homeserver, whose jobs are refused with the
        account's reason.
    """
    server, reason, me = account
    direct = {} if server is None else direct_rooms(server, me)
    for job in jobs:
        claim = claimed(hub, job["id"])
        if claim is None:
            continue
        refused = reason or refusal(claim, trust, time.time())
        if refused:
            report(hub, claim["id"], "refused", refused)
            continue
        try:
            event = send(server, room_for(server, me, claim["item"]["user"], direct), claim["id"], claim["item"]["text"], claim["item"].get("thread", ""))
        except MatrixError as error:
            report(hub, claim["id"], "failed", str(error))
            continue
        report(hub, claim["id"], "sent", f"sent as {event}", event)
    return direct


def signed_in(server: Homeserver | None, reason: str) -> Account:
    """Returns:
        The server and the operator's Matrix id once the homeserver accepts
        the token; no server and why when it does not.
    """
    if server is None:
        return Account(server=None, reason=reason, me="")
    try:
        return Account(server=server, reason="", me=whoami(server))
    except MatrixError as error:
        return Account(server=None, reason=f"Matrix is not set up: the homeserver refused the keyring token ({error})", me="")


def cycle(hub: Hub, server: Homeserver | None, reason: str, trust: verifier.Trust, state: Path) -> None:
    """Args:
        hub: the hub whose jobs are sent.
        server: the homeserver, None when Matrix is not set up.
        reason: why it is not set up, "" when it is.
        trust: the pinned keys, the client's replay store and the origin.
        state: the sync state file.
    """
    account = signed_in(server, reason)
    hub_call(hub, "/api/matrix/status", {"ready": account.server is not None, "reason": account.reason})
    listed = hub_call(hub, "/api/matrix/jobs", None)
    direct = deliver(hub, account, trust, listed.get("jobs", []))
    if account.server is None:
        return
    mirror(hub, account.server, matrix_rooms.mirrored(listed, state.with_name("rooms.json"), trust, time.time()))
    kept = load_state(state, time.time())
    query = urllib.parse.urlencode({"timeout": 0, "filter": json.dumps(FILTER), **({"since": kept["since"]} if kept["since"] else {})})
    sync = call(account.server, "GET", f"/sync?{query}", None)
    direct = synced_direct(sync, direct)
    people = {row.get("user") for row in listed.get("people", []) if isinstance(row, dict)}
    found = replies(sync, account.me, people, direct, kept["floor"])
    hub_api.handed_on(found, lambda rows: hub_call(hub, "/api/matrix/replies", {"replies": rows}), matrix_rooms.left_out)
    hub_api.handed_on(matrix_rooms.receipts(sync, people, direct), lambda rows: hub_call(hub, "/api/matrix/receipts", {"receipts": rows}), matrix_rooms.left_out)
    token = sync.get("next_batch")
    verifier.write_private(state, {"since": token if isinstance(token, str) else kept["since"], "floor": kept["floor"]})


def main() -> int:
    parser = argparse.ArgumentParser(prog="matrix")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--approvers", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--secret-tool", type=Path, required=True)
    args = parser.parse_args()
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    url, token = homeserver_of(args.config), token_of(args.secret_tool)
    reason = NO_SERVER.format(args.config) if url is None else NO_TOKEN if token is None else ""
    server = None if reason else Homeserver(base=url, token=token, send=opened)
    try:
        key = hostkey.signer(str(args.secret_tool))
        if key is None:
            print(f"matrix: {NO_HOST_KEY}", file=sys.stderr)
            return 0
        cycle(Hub(base=hub_api.base_url(args.port), key=key), server, reason, trust, args.state)
    except (OSError, ValueError, TypeError, MatrixError) as error:
        print(f"matrix: {type(error).__name__}: {error}"[:OUTPUT_LIMIT], file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
