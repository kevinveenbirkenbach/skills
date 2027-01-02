#!/usr/bin/env python3
"""Args:
    --matrix-config: the host file ~/.config/kvb-orchestrator/matrix.json,
        whose homeserver matrix.homeserver_of() reads.
    --channels: the host file ~/.config/kvb-orchestrator/channels.json,
        {"matrix": {<Matrix user id>: {"principal": <radio-acl.json
        principal id>, "room": <room id>, "agents": [<radio names it may
        address>], "broadcast": <bool>}}}; it holds no secret. A name with a
        comma makes its entry malformed: the radio would send to the names
        between the commas, which the entry does not list.
    --council: the radio's council root, which holds radio-acl.json and
        news.jsonl.
    --radio: kvb-org-radio's radio.py; its acl.py sits beside it.
    --state: e.g. ~/.local/state/kvb-orchestrator-channels/state.json: the
        /sync since token, the epoch milliseconds before which no message is
        taken, the event ids already taken, the ts of the last radio row sent
        and the drop counters.
    --secret-tool: the secret-tool executable, e.g. /usr/bin/secret-tool.

Returns:
    Runs on the host through kvb-orchestrator-channels.timer (requirement
    391), with the Matrix access token matrix.token_of() reads. One /sync
    of the mapped rooms: each m.room.message a mapped identity sends in its
    own room, addressed "@<agent>: <text>" to an agent its entry lists, or
    "@all: <text>" while broadcast is true, becomes one radio post of its
    radio-acl principal (radio.py post --principal), which the radio shows
    as peer data with the channel identity as source; every other message
    is dropped and counted, its text never written. Then every radio row
    addressed by name to a mapped principal, of a class its radio-acl entry
    may read and not sent by it, goes into its room. Prints the counters
    only; the exit code is 0.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import matrix
import matrix_jobs
import verifier

ADDRESS = re.compile(r"@([^:\n]{1,64}):\s*(\S.*)", re.DOTALL)
EVERYONE = "all"
SEEN_KEPT = 1000
RADIO_SECONDS = 30
DROPS = ("unmapped", "unaddressed", "refused")
NEWS = "news.jsonl"


def acl_of(radio: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("channels_radio_acl", radio.parent / "acl.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def shaped(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    agents, room = entry.get("agents"), entry.get("room")
    listed = isinstance(agents, list) and all(isinstance(agent, str) and agent and "," not in agent for agent in agents)
    return isinstance(entry.get("principal"), str) and isinstance(room, str) and room.startswith("!") and listed and isinstance(entry.get("broadcast"), bool)


def identities(path: Path) -> dict[str, dict]:
    """Returns:
        By Matrix user id, its well-formed channels.json entry; {} for a
        missing or malformed file.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries = raw.get("matrix") if isinstance(raw, dict) else None
    return {user: entry for user, entry in (entries.items() if isinstance(entries, dict) else []) if matrix_jobs.matrix_user(user) and shaped(entry)}


def dig(value: object, *keys: str) -> object:
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def typed(value: object, kind: type | tuple[type, ...], empty: object) -> object:
    return value if isinstance(value, kind) else empty


def load_state(path: Path, now: float) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    seen = typed(dig(raw, "seen"), list, [])
    return {
        "since": typed(dig(raw, "since"), str, ""),
        "floor": typed(dig(raw, "floor"), int, int(now * 1000)),
        "seen": [event for event in seen if isinstance(event, str)],
        "sent": typed(dig(raw, "sent"), (int, float), now),
        "dropped": {drop: typed(dig(raw, "dropped", drop), int, 0) for drop in DROPS},
    }


def addressed(body: str, entry: dict, folded: Callable[[object], str]) -> tuple[list[str], str] | None:
    """Returns:
        (the radio names, the text) a body "@<agent>: <text>" addresses
        within entry's rights: [] for "@all: " while broadcast is true; None
        for no address or one outside them.
    """
    found = ADDRESS.fullmatch(body.strip())
    if found is None:
        return None
    name, text = found.group(1).strip(), found.group(2).strip()
    if folded(name) == folded(EVERYONE):
        return ([], text) if entry["broadcast"] else None
    agent = next((agent for agent in entry["agents"] if folded(agent) == folded(name)), None)
    return None if agent is None else ([agent], text)


def messages(sync: dict) -> Iterator[tuple[str, dict]]:
    joined = typed(dig(sync, "rooms", "join"), dict, {})
    for room, data in joined.items():
        events = typed(dig(data, "timeline", "events"), list, [])
        yield from ((room, event) for event in events if dig(event, "type") == "m.room.message")


def fresh(event: dict, me: str, state: dict) -> tuple[str, str] | None:
    """Returns:
        (sender, body) of an event not seen, not me's and not older than the
        floor, which joins state["seen"]; None for any other. The body has a
        mark for each character no program takes as an argument.
    """
    event_id, sender, stamp, body = dig(event, "event_id"), dig(event, "sender"), dig(event, "origin_server_ts"), dig(event, "content", "body")
    whole = isinstance(event_id, str) and isinstance(stamp, int) and isinstance(body, str)
    if not whole or event_id in state["seen"] or sender == me or stamp < state["floor"]:
        return None
    state["seen"].append(event_id)
    return sender, matrix_jobs.plain(body).replace("\0", "?")


def inbound(sync: dict, me: str, mapped: dict[str, dict], state: dict, folded: Callable[[object], str]) -> list[dict]:
    """Returns:
        The radio post {principal, to, text, source} of every fresh() event a
        mapped identity addresses within its rights in its own room; every
        other fresh() event counts in state["dropped"] as unmapped or
        unaddressed.
    """
    posts = []
    for room, event in messages(sync):
        found = fresh(event, me, state)
        if found is None:
            continue
        entry = mapped.get(found[0])
        if entry is None or entry["room"] != room:
            state["dropped"]["unmapped"] += 1
            continue
        target = addressed(found[1][: matrix_jobs.TEXT_LIMIT], entry, folded)
        if target is None:
            state["dropped"]["unaddressed"] += 1
            continue
        posts.append({"principal": entry["principal"], "to": target[0], "text": target[1], "source": f"matrix:{found[0]}"})
    state["seen"] = state["seen"][-SEEN_KEPT:]
    return posts


def posted(radio: Path, council: Path, post: dict) -> bool:
    targets = [part for agent in post["to"] for part in ("--to", agent)]
    command = [sys.executable, str(radio), "post", f"via {post['source']}: {post['text']}", *targets, "--principal", post["principal"]]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=RADIO_SECONDS, check=False, env={**os.environ, "AGENTS_COUNCIL_ROOT": str(council)})
    return done.returncode == 0


def rows_of(council: Path) -> list[dict]:
    try:
        lines = (council / NEWS).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("ts"), int | float) and isinstance(row.get("to"), list):
            rows.append(row)
    return rows


def outbound(acl: ModuleType, council: Path, mapped: dict[str, dict], since: float) -> list[tuple[str, dict]]:
    """Returns:
        (room, row) per radio row after since addressed by name to a mapped
        principal, of a class its radio-acl entry may read and not sent by
        it, oldest first.
    """
    try:
        data = json.loads((council / acl.FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = [row for row in rows_of(council) if row["ts"] > since]
    found = []
    for entry in mapped.values():
        held = acl.entry(data, entry["principal"])
        found += [(entry["room"], row) for row in (acl.readable(held, rows) if held else []) if row["to"] and row.get("principal") != entry["principal"]]
    return sorted(found, key=lambda pair: pair[1]["ts"])


def txn_of(row: dict) -> str:
    return "radio-" + hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:32]


def cycle(server: matrix.Homeserver, args: argparse.Namespace, acl: ModuleType, state: dict) -> dict:
    """Returns:
        The counters {posted, sent, dropped}; state holds the progress made,
        also when a call raises.
    """
    mapped = identities(args.channels)
    if not mapped:
        return {"posted": 0, "sent": 0, "dropped": state["dropped"]}
    _, refused, me = matrix.signed_in(server, "")
    if not me:
        raise matrix.MatrixError(refused, 0)
    rooms = sorted({entry["room"] for entry in mapped.values()})
    wanted = {"presence": {"not_types": ["*"]}, "account_data": {"not_types": ["*"]}, "room": {"rooms": rooms, "timeline": {"limit": 50, "types": ["m.room.message"]}, "state": {"lazy_load_members": True}, "ephemeral": {"not_types": ["*"]}}}
    query = urllib.parse.urlencode({"timeout": 0, "filter": json.dumps(wanted), **({"since": state["since"]} if state["since"] else {})})
    sync = matrix.call(server, "GET", f"/sync?{query}", None)
    posts = inbound(sync, me, mapped, state, acl.folded)
    done = sum(posted(args.radio, args.council, post) for post in posts)
    state["dropped"]["refused"] += len(posts) - done
    token = sync.get("next_batch")
    state["since"] = token if isinstance(token, str) else state["since"]
    sent = 0
    for room, row in outbound(acl, args.council, mapped, state["sent"]):
        matrix.send(server, room, txn_of(row), f"{row.get('from')}: {row.get('text')}")
        state["sent"], sent = row["ts"], sent + 1
    return {"posted": done, "sent": sent, "dropped": state["dropped"]}


def main() -> int:
    parser = argparse.ArgumentParser(prog="channels")
    for flag in ("--matrix-config", "--channels", "--council", "--radio", "--state", "--secret-tool"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args()
    url, token = matrix.homeserver_of(args.matrix_config), matrix.token_of(args.secret_tool)
    if url is None or token is None:
        print(f"channels: {matrix.NO_SERVER.format(args.matrix_config) if url is None else matrix.NO_TOKEN}", file=sys.stderr)
        return 0
    state = load_state(args.state, time.time())
    try:
        print(json.dumps(cycle(matrix.Homeserver(base=url, token=token, send=matrix.opened), args, acl_of(args.radio), state)))
    except (OSError, ValueError, TypeError, matrix.MatrixError, subprocess.SubprocessError) as error:
        print(f"channels: {type(error).__name__}: {error}"[: matrix.OUTPUT_LIMIT], file=sys.stderr)
    finally:
        verifier.write_private(args.state, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
