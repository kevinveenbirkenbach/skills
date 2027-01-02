#!/usr/bin/env python3
"""Reach other agents: the radio is immediate, the post waits until a turn ends; one shared store.

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves, shared by every agent on the
        host. Rows live in <root>/news.jsonl under
        <root>/news.lock, the store the old news.py reads and writes too.
    AGENTS_COUNCIL_CONFIG: config file; its "notify" argv tells the operator
        of a mayday, its "never_block" and "mayday_allow" regexes name the
        Bash commands a mayday lets through, its "wake" names by runtime the
        command that wakes a session: {"<runtime>": ["/<program>", ...]}
        with {session} and {text} in its words, none unless set;
        ~/.claude/agents-council/config.json unless set.
    CLAUDE_CODE_SESSION_ID: the calling session; hooks read the payload's
        session_id first, other runtimes pass --session.
    PATH: filtered to the directories the kvb-org-organize parts/hookpath.py
        trusts before the notify argv runs.

Args:
    send <class> "<text>" [--to <name>[,<name>] ...] [--wake] [--sid <id>]
        [--no-silence] [--once-since <ts>] [--session <id>] [--principal <id>]: the radio,
        delivered at the addressee's next tool step and waking it.
        --principal sends for an external principal (requirement 318) within
        the post list of its <root>/radio-acl.json entry, under its name.
        call needs --to; broadcast, security, pan-pan and mayday go to all
        and take no --to. direct is the old alias: with --wake a call,
        without it a post. mayday also sets radio silence
        (<root>/radio-silence.json) for two hours, unless --no-silence or
        while the silence of another sender holds, which it never replaces;
        --no-silence goes with mayday only; a mayday that sets no silence
        tells the operator through the notify argv at once. Prints `ts: <ts>`, the
        stored row's ts, flushed right after it is stored, then in one
        untrusted.framed() frame `sent ...` and `wake: SendMessage to <name>`
        for every addressee without a live listener. A call from a sender
        that is no live session (Operator, the hub) also enters each such
        addressee in <root>/radio-wake.json (to, session, since, row: the
        row's ts, principal) for the hooks of the live agents to relay. A
        call whose addressee's runtime has a command under "wake" enters it
        whoever sends, prints no wake line and waits for the program wake
        (program: waits). --sid pins a call
        with a single --to to that session as in feedback send; a text
        untrusted.refused() exits 2, unstored. --once-since stores and wakes
        nothing when the same text of the same sender to the same addressees
        is stored since <ts>, and prints `sent before to ...`.
    post "<text>" [--to <name>[,<name>] ...] [--order <id>] [--once-since <ts>] [--session <id>] [--principal <id>]: the post, delivered
        when the addressee's turn ends, never waking it: post with --to,
        newsletter without; prints `ts: <ts>` and refuses a long text as send does.
        --order names the message of the operator the post belongs to, the id
        in [kvb-orchestrator msg <id>]: it then arrives at the addressee's
        next tool step, once the hub says the operator signed that message
        for its sender or its addressee within a day; else as any post.
    wake: wake the sessions whose calls wait for a program, each by the
        command of its runtime with untrusted.WOKEN as the text; the host's
        runner starts it. A command that ends with a fault within
        waking.SECONDS hands its calls to the agents.
    clear [--force] [--session <id>]: end radio silence; its sender may,
        anyone else only with --force.
    assist [--session <id>]: join the active mayday as a helper, whom the
        block lets through like its sender.
    hook: UserPromptSubmit hook; prints the active silence and the
        undelivered radio rows, mayday first, then the call receipts while
        no other mail waits, as capped() gives them; rows the frame has no
        room for stay unseen for the next delivery. Never fails.
    tool: PostToolBatch hook; adds the undelivered radio rows, the post of
        a signed order and the wake lines relay() takes as additionalContext.
        Never fails.
    mailbox: Stop hook; prints the undelivered post, newsletters and call
        receipts to stderr and the wake lines relay() takes, and exits 2 so
        the agent reads them before it idles; receipts alone exit 0 and wait
        for the next prompt. A receipt reads "read by <name> HH:MM" without
        the call's text. Never fails. Both take, in the frame's room left,
        the due wake-list entries not addressed to their session under
        radio-wake.lock, oldest first, one agent asked once per entry, as
        untrusted.wake_line(); one that waits for the program is due only
        once that failed, never came within wakelist.GRACE seconds or left no
        receipt within wakelist.AGAIN. The addressee's receipt of the call
        removes it. Entries leave the list after WINDOW. At the end of a turn
        mail alone started and filled, mailbox adds one to its UTC day in
        <root>/radio-turns.json.
    listen: Stop hook, and SessionStart hook of a resumed session, with
        asyncRewake; polls every POLL_SECONDS until a radio row reaches this
        session, prints it to stderr and exits 2. Every poll renews the mtime
        of radio-listen/<session>.pid as its heartbeat (kvb-org-organize
        listeners.py judges it, never the pid); a pid file that vanished or
        names a listener without heartbeat is rewritten, and it exits 0 only
        once the file names another listener with a heartbeat or its session
        ended. After LISTEN_RENEW seconds, before the hook timeout of
        enable-plugins.js kills it, it exits 2 with a renewal line, so the
        turn it wakes ends and the next Stop starts a fresh listener. Its
        start, every pid file renewal, every error and its exit with the
        reason are appended to radio-listen/<session>.log; LISTEN_RETRIES
        errors in a row exit 2 naming the error.
    block: PreToolUse hook; while a mayday holds, exits 2 for Edit, Write,
        MultiEdit, NotebookEdit and every Bash command but a plain call of
        this radio.py by absolute or ~/ path and a command a never_block or
        mayday_allow regex matches from its start; a shell operator, double
        quote or backslash outside single quotes, or any parse error, blocks.
        The mayday's sender and its helpers pass. Never fails.
    show [--all] [--since <n>s|m|h|d] [--full] [--session <id>]: print
        the active silence, the undelivered rows and, once, the missed()
        calls, or with --all one line per class and sender with the count
        and the newest row, receipts left out; --full prints every row
        instead; --since keeps the rows of that last span, all in one
        untrusted.framed() frame. A row for this session it printed whole
        within the first readmarks.PRINTED characters counts as read, for
        this session alone, and no hook hands it over again. --summary is
        accepted and changes nothing.
    feedback set post|call [--session <id>]: store the channel feedback
        send uses for the session, in <root>/radio-feedback.json; post unless
        set. operator.py does not use it: a row's stored session gets a call
        unless feedback.py's setting for the outcome is off.
    feedback show [--session <id>]: print the session's channel.
    feedback send "<text>" --to <name>[,<name>] ... [--sid <id>] [--session <id>]: send
        text to each name as a call when the session --sid names, else the
        name, set call, else as a post. --sid, with a single --to, pins that
        session: the row keeps the name in `to` and the id in `to_sessions`
        and reaches both, the session under any later name and whoever holds
        the name, with no liveness check; its wake line adds `(session <id>)`.

    Delivering a call stores a receipt in the caller's post.

Exit codes:
    0 done, 2 usage error (listen and mailbox: wake the session; block:
    refuse the tool call), 3 radio silence held by another session.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import itertools
import json
import math
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, TracebackType
from typing import NamedTuple

# Every agent on the host must agree on one council directory and one config without being told.
CONFIG = Path(
    os.environ.get("AGENTS_COUNCIL_CONFIG", str(Path.home() / ".claude" / "agents-council" / "config.json"))
)
ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
SELF = Path(__file__).resolve()
RADIO = ("mayday", "pan-pan", "security", "call", "broadcast")
MAIL = ("post", "newsletter", "receipt")
ALARMS = ("mayday", "pan-pan", "security")
ADDRESSED = ("call", "post", "receipt")
VERSION = 2
STORED = "ts: "
BEFORE = "sent before to "
WRITERS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
TEXT_TOOLS = re.compile(r"\b(?:radio|operator)\.py\b")
WINDOW = 86400
SKEW = 300
HUMAN = "Operator"
SHOWN = 5
BRIEF = 200
SESSION_WAIT = 2
KEPT = 500
SILENCE_SECONDS = 7200
NOTIFY_SECONDS = 10
LISTEN_RENEW = 21000
LISTEN_RETRIES = 5
LISTEN_LOG_LIMIT = 65536
NEVER = 0.0
HOOKS = ("hook", "tool", "mailbox", "listen", "block")


def fail(message: str) -> None:
    print(f"radio: {message}", file=sys.stderr)
    sys.exit(2)


@functools.cache
def loaded(folder: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_radio_{name}", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


organize = functools.partial(loaded, ORGANIZE)
sibling = functools.partial(loaded, SELF.parent)
untrusted, wakelist, waking, readmarks, mailturns, orders, shellwords = map(sibling, ("untrusted", "wakelist", "waking", "readmarks", "mailturns", "orders", "shellwords"))
clip, clock = untrusted.text, untrusted.clock
ROOT = organize("councilroot").root()
NEWS = ROOT / "news.jsonl"
LOCK = ROOT / "news.lock"
SEEN = ROOT / "news-seen"
STATE = ROOT / "radio-seen"
LISTEN = ROOT / organize("listeners").FOLDER
SILENCE = ROOT / "radio-silence.json"
NOTIFIED = ROOT / "radio-notified"
FEEDBACK = ROOT / "radio-feedback.json"
WAKE = ROOT / "radio-wake.json"
WAKE_LOCK = ROOT / "radio-wake.lock"
TURNS = ROOT / mailturns.FILE
POLL_SECONDS = organize("listeners").POLL_SECONDS


def council() -> ModuleType:
    return organize("council")


def name_of(sid: str) -> str:
    return council().live_sessions().get(sid) or sid


def names_of(sid: str) -> list[str]:
    """Returns:
        Every name a call reaches the session under: name_of(), its id and
        acl.also(), the names of its claims.
    """
    live = council().live_sessions()
    return [live.get(sid) or sid, sid, *sibling("acl").also(ROOT, sid, live, council().is_stale)]


def items() -> list[dict]:
    nofollow = organize("nofollow")
    try:
        lines = nofollow.read_tail(ROOT, NEWS, nofollow.READ_LIMIT).splitlines()
    except OSError:
        return []
    rows, latest = [], time.time() + SKEW
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and untrusted.moment(row.get("ts")) and row["ts"] <= latest:
            rows.append(row)
    return rows


def kind(row: dict) -> str:
    cls = row.get("class")
    if row.get("v") == VERSION and cls in RADIO + MAIL:
        return cls
    if cls in ALARMS:
        return cls
    if cls == "direct" or (cls != "broadcast" and targets(row)):
        return "call" if row.get("wake") else "post"
    return "newsletter"


def channel(row: dict) -> str:
    return "radio" if kind(row) in RADIO else "mail"


def rank(row: dict) -> int:
    return RADIO.index(kind(row)) if channel(row) == "radio" else len(RADIO)


def ordered(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: (rank(row), row["ts"]))


def line(row: dict) -> str:
    if kind(row) == "receipt":
        call = row.get("call")
        sent = f" (your call of {clock(call)})" if isinstance(call, int | float) else ""
        return f"MAIL CALL read by {untrusted.name(row.get('from'))} {clock(row['ts'])}{sent}"
    target = f" to {untrusted.listing(targets(row))}" if targets(row) else ""
    return (
        f"{channel(row).upper()} {kind(row).upper()} {clock(row['ts'])} "
        f"{sibling('acl').mark(row)}{untrusted.name(row.get('from'))}{target}: {clip(row.get('text'))}"
    )


def whole(row: dict) -> bool:
    """Returns:
        True for a call, a row to named peers, an alarm, a receipt or a row
        from HUMAN, the rows capped() shows uncut.
    """
    return bool(targets(row)) or kind(row) in (*ALARMS, "call", "receipt") or row.get("from") == HUMAN


def kept(rows: list[dict], room: int) -> list[dict]:
    """Returns:
        rows in time order up to, not including, the first one past room
        rows or past SHOWN rows that are not whole().
    """
    timed = sorted(rows, key=lambda row: row["ts"])
    return [row for row, cut in zip(timed, itertools.accumulate(not whole(row) for row in timed), strict=True) if cut <= SHOWN][:max(0, room)]


def marked(state: dict, family: str, rows: list[dict], room: int) -> tuple[list[dict], int]:
    """Returns:
        kept(rows, room) and how many of rows it leaves out; state's mark of
        family moves to the newest kept row.
    """
    shown = kept(rows, room)
    if shown:
        state[family] = max(row["ts"] for row in shown)
    return shown, len(rows) - len(shown)


def capped(rows: list[dict], left: int, head: list[str], wakes: list[str], family: str) -> list[str]:
    """Returns:
        untrusted.delivery() of a delivery's kept() rows in radio order, those
        not whole() cut to BRIEF, and of its silence head and wake lines.
    """
    return untrusted.delivery(head, ordered(rows), lambda row: line(row) if whole(row) else untrusted.brief(line(row), BRIEF), wakes, left, family.upper())


def targets(row: dict) -> list:
    return row["to"] if isinstance(row.get("to"), list) else []


def sessions_of(row: dict) -> list[str]:
    return listed(row.get("to_sessions"))


def for_me(row: dict, name: str, sid: str) -> bool:
    return row.get("from") != name and (not targets(row) or name in targets(row) or sid in sessions_of(row))


def reaches(row: dict, names: list[str], sid: str) -> bool:
    """Args:
        names: names_of() the session.

    Returns:
        Whether the row is for the session under one of its names and not
        one it sent.
    """
    return row.get("from") != names[0] and any(for_me(row, name, sid) for name in names)


def read_json(path: Path) -> dict:
    try:
        data = json.loads(organize("nofollow").read_text(ROOT, path))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def config() -> dict:
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def listed(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def write_atomic(path: Path, text: str) -> None:
    organize("nofollow").replace(ROOT, path, text, 0o600)


def prompt_mark(sid: str) -> float:
    try:
        return float(organize("nofollow").read_text(ROOT, SEEN / sid))
    except (OSError, ValueError):
        return NEVER


def mark(state: dict, key: str) -> float:
    value = state.get(key)
    return value if isinstance(value, int | float) else NEVER


def news_mtime() -> float | None:
    try:
        return NEWS.stat().st_mtime
    except FileNotFoundError:
        return None


@contextlib.contextmanager
def session(sid: str) -> Iterator[dict]:
    with organize("nofollow").locked(ROOT, STATE / f"{sid}.lock", 0o600, SESSION_WAIT):
        yield read_json(STATE / f"{sid}.json")


def save(sid: str, state: dict) -> None:
    write_atomic(STATE / f"{sid}.json", json.dumps(state))


def heard() -> tuple[str | None, dict]:
    """Returns:
        The session a hook runs for, None in a subagent, and what the runtime
        handed the hook.
    """
    payload = json.load(sys.stdin)
    return None if payload.get("agent_id") else payload.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID"), payload


def turn(sid: str, change: Callable[[dict], bool]) -> bool:
    """Args:
        change: what happens to the session's state; whether it did anything.
    """
    with session(sid) as state:
        changed = change(state)
        if changed:
            save(sid, state)
    return changed


def turn_ended(sid: str) -> None:
    if turn(sid, lambda state: mailturns.mark(state, False)):
        with contextlib.suppress(OSError), organize("nofollow").locked(ROOT, ROOT / mailturns.LOCK, 0o600, SESSION_WAIT):
            write_atomic(TURNS, json.dumps(mailturns.counted(read_json(TURNS), time.time()), sort_keys=True))


def silence() -> dict | None:
    state = read_json(SILENCE)
    until = state.get("until")
    return state if isinstance(until, int | float) and until > time.time() else None


def responders(active: dict) -> list[str]:
    return [active.get("by"), *listed(active.get("helpers"))]


def notify_once(active: dict | None) -> None:
    if active is None or not organize("popups").allowed(ROOT, "mayday", time.time()):
        return
    try:
        argv = config()["notify"]
        marker = NOTIFIED / str(active["since"])
        os.close(organize("nofollow").open_below(ROOT, marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        subprocess.run(
            [*argv, f"Agents radio MAYDAY by {sibling('acl').mark(active)}{untrusted.name(active['by'])}: {clip(active['text'])}"],
            capture_output=True,
            timeout=NOTIFY_SECONDS,
            check=False,
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return


def listening(sid: str) -> bool:
    return organize("listeners").fresh(LISTEN / f"{sid}.pid", time.time())


def unreached(cls: str, to: list[str], live: dict, sender: str, sessions: list[str]) -> list[str]:
    """Args:
        live: council().live_sessions().

    Returns:
        Each addressee no live listener of its name or of the row's sessions
        takes the row for.
    """
    if cls in ADDRESSED:
        targets = [(name, [*sessions, *(sid for sid, label in live.items() if name in (label, sid) or name in sibling("acl").also(ROOT, sid, live, council().is_stale))]) for name in to]
    else:
        targets = [(name or sid, [sid]) for sid, name in live.items() if sid != sender]
    return [name for name, sids in targets if not any(map(listening, sids))]


@contextlib.contextmanager
def wake_list() -> Iterator[list[dict]]:
    """Yields:
        The entries of radio-wake.json younger than WINDOW, under its lock;
        the list as the block leaves it is written back.
    """
    with organize("nofollow").locked(ROOT, WAKE_LOCK, 0o600, SESSION_WAIT):
        cutoff = time.time() - WINDOW
        entries = [entry for entry in wakelist.entries_of(read_json(WAKE)) if isinstance(entry.get("since"), int | float) and entry["since"] >= cutoff]
        yield entries
        write_atomic(WAKE, json.dumps({"entries": entries}))


def relay(sid: str, room: int) -> list[str]:
    """Returns:
        The untrusted.wake_line() of the room oldest due entries this session
        took, each marked taken by it, under the acl.present() name its to is
        acl.alike(), its session only while live, an external principal's
        marked; an entry whose to is alike() none leaves the list. A taken
        entry is due for no other agent, and its addressee's receipt clears
        it. Nothing while the list's lock stays held.
    """
    seen_now = wakelist.entries_of(read_json(WAKE)) if room > 0 else []
    if not seen_now:
        return []
    names, now = names_of(sid), time.time()
    if not any(wakelist.due(entry, names, now) for entry in seen_now):
        return []
    known = list(itertools.chain(*sibling("acl").present(ROOT, live := council().live_sessions(), council().is_stale)))
    try:
        with wake_list() as entries:
            entries[:] = [entry for entry in entries if sibling("acl").alike(entry.get("to"), known) is not None]
            taken = sorted((entry for entry in entries if wakelist.due(entry, names, now)), key=lambda entry: entry["since"])[:room]
            for entry in taken:
                entry.update(taken=now, by=sid)
    except OSError:
        return []
    return [untrusted.wake_line(sibling("acl").alike(entry["to"], known), next((one for one in live if one == entry.get("session")), None), sibling("acl").mark(entry)) for entry in taken]


def unwake(sid: str, calls: list[dict]) -> None:
    rows = {row["ts"] for row in calls}
    if not any(wakelist.row_of(entry) in rows for entry in wakelist.entries_of(read_json(WAKE))):
        return
    me = set(names_of(sid))
    with wake_list() as entries:
        entries[:] = [entry for entry in entries if wakelist.row_of(entry) not in rows or not me & wakelist.addressees(entry)]


def store(entries: list[dict]) -> float:
    rows = items()
    ts = time.time()
    if rows:
        ts = max(ts, math.nextafter(max(row["ts"] for row in rows), math.inf))
    for entry in entries:
        entry["ts"] = ts
        ts = math.nextafter(ts, math.inf)
    stay, leave = sibling("shares").spared(rows, entries, KEPT, time.time() - WINDOW)
    if leave:
        archive = ROOT / "archive" / f"news-{time.strftime('%Y-%m-%d')}.jsonl"
        organize("nofollow").append(ROOT, archive, "".join(json.dumps(row) + "\n" for row in leave), 0o600)
    write_atomic(NEWS, "".join(json.dumps(row) + "\n" for row in [*stay, *entries]))
    return entries[-1]["ts"]


def sent_before(sender: str, to: list[str], text: str, since: float) -> bool:
    return any((row.get("from"), row.get("to"), row.get("text")) == (sender, to, text) and row["ts"] >= since for row in items())


class Message(NamedTuple):
    """Args:
        cls: the class of the row.
        to: the names of its addressees.
        text: its words.
        sessions: the session ids of the addressees, kept under
            `to_sessions` beside their names; none keeps the row as before.
        once_since: a time from which on the log must not hold this text of
            this sender to these addressees yet; it is not sent again when it
            does. None sends it in any case.
        marks: what the row carries besides: under orders.KEY the id of the operator's signed message, under thread that of its thread.
    """

    cls: str
    to: list[str]
    text: str
    sessions: list[str]
    once_since: float | None = None
    marks: tuple[tuple[str, str | None], ...] = ()


def transmit(message: Message, caller: str | None, silencing: bool, principal: str | None) -> int:
    """Args:
        silencing: whether a mayday sets radio silence; it never replaces
            the active silence of another sender, and renewing its own keeps
            its helpers. A mayday that sets no silence runs the notify argv
            itself, since no silence brings it to the hooks.
        principal: the external principal acl.posting() admits the row for,
            None for a plain sender; its row, silence and wake entries carry it.
    """
    cls, to, text, sessions, once_since, marks = message
    if cls in ADDRESSED and not to:
        fail(f"{cls} needs --to")
    if cls not in ADDRESSED and to:
        fail(f"{cls} goes to all; drop --to")
    text = " ".join(text.split())
    if refused := untrusted.refused(cls, text):
        fail(refused)
    sid, _ = council().caller(caller)
    claimed, titles = sibling("acl").present(ROOT, live := council().live_sessions(), council().is_stale)
    refusal, sender = sibling("acl").posting(read_json(ROOT / sibling("acl").FILE), principal, name_of(sid), cls, claimed, titles)
    if refusal:
        fail(refusal)
    own = {"principal": principal} if principal else {}
    ROOT.mkdir(parents=True, exist_ok=True)
    with organize("nofollow").locked(ROOT, LOCK, 0o600, None):
        if once_since is not None and sent_before(sender, to, text, once_since):
            print(f"{BEFORE}{', '.join(map(untrusted.name, to))}")
            return 0
        ts = store([{"from": sender, "to": to, "text": text, "class": cls, "v": VERSION, **({"to_sessions": sessions} if sessions else {}), **{key: mark for key, mark in marks if mark}, **own}])
        print(f"{STORED}{ts!r}", flush=True)
        active = (silence() or {}) if cls == "mayday" else {}
        silenced = silencing and active.get("by", sender) == sender
        if cls == "mayday" and silenced:
            write_atomic(
                SILENCE,
                json.dumps({**active, "since": ts, "until": ts + SILENCE_SECONDS, "by": sender, "text": text, **own}),
            )
    if cls == "mayday" and not silenced:
        notify_once({"since": ts, "by": sender, "text": text, **own})
    missed = unreached(cls, to, live, sid, sessions) if cls in RADIO else []
    waits = {name: found for name in missed if (found := woken_by(name, sessions, live))} if cls == "call" else {}
    pinned = f" (session {', '.join(sessions)})" if sessions else ""
    print("\n".join(untrusted.framed([f"sent {cls} to {', '.join(map(untrusted.name, to)) or 'all'}", *(f"wake: SendMessage to {untrusted.name(f'{name}{pinned}')}" for name in missed if name not in waits)])))
    if cls == "call" and (listed_now := [name for name in missed if name in waits or sid not in live]):
        session = sessions[0] if sessions else None
        try:
            with wake_list() as entries:
                entries.extend({"to": name, **({"session": waits[name], wakelist.KEY: wakelist.WAITS} if name in waits else {"session": session}), "since": time.time(), "row": ts, **own} for name in listed_now)
        except OSError as error:
            print(f"radio: the wake list missed the call: {error}", file=sys.stderr)
    return 0


def command_of(sid: str) -> list[str] | None:
    return waking.way(config(), waking.runtime_of(sid, council().live_sessions(), sibling("acl").claims(ROOT)))


def folder_of(sid: str) -> Path:
    """Returns:
        The folder the session of Claude Code runs in, where it is found
        again; the home for one that names none.
    """
    folder = Path(str(council().sessions().get(sid, {}).get("cwd")))
    return folder if folder.is_absolute() and folder.is_dir() else Path.home()


def woken_by(name: str, sessions: list[str], live: dict) -> str | None:
    """Returns:
        The session of a missed addressee that a program can wake, by the
        command the config names for its runtime; None where only an agent
        can ask it to.
    """
    held = [*sessions, *(sid for sid, label in live.items() if sibling("acl").alike(name, [label, sid]) is not None), *(claim["session"] for claim in sibling("acl").claims(ROOT) if claim["name"] == name)]
    return next((sid for sid in held if command_of(sid)), None)


def cmd_wake(_: argparse.Namespace) -> int:
    for sid, reached in waking.run(wake_list, wakelist, lambda sid: waking.filled(command_of(sid), sid, untrusted.WOKEN), folder_of, lambda sid: organize("nofollow").locked(ROOT, ROOT / waking.TURNS / f"{sid}.lock", 0o600, 0)).items():
        print(f"{'woke' if reached else 'an agent is asked to wake'} {untrusted.name(sid)}")
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    cls = args.cls
    if cls == "direct":
        cls = "call" if args.wake else "post"
    elif args.wake:
        fail("--wake only with direct; a call always wakes")
    if args.sid and (cls != "call" or len(args.to or []) != 1):
        fail("--sid takes a call with a single --to")
    if args.no_silence and cls != "mayday":
        fail("--no-silence goes with mayday only")
    return transmit(Message(cls, args.to or [], args.text, [args.sid] if args.sid else [], args.once_since, (("thread", args.thread),)), args.session, not args.no_silence, args.principal)


def cmd_post(args: argparse.Namespace) -> int:
    if refusal := orders.refused(args.order, args.to or []):
        fail(refusal)
    return transmit(Message("post" if args.to else "newsletter", args.to or [], args.text, [], args.once_since, ((orders.KEY, args.order), ("thread", args.thread))), args.session, False, args.principal)


def cmd_clear(args: argparse.Namespace) -> int:
    sid, _ = council().caller(args.session)
    me = name_of(sid)
    ROOT.mkdir(parents=True, exist_ok=True)
    with organize("nofollow").locked(ROOT, LOCK, 0o600, None):
        active = silence()
        if active is None:
            print("no radio silence active")
            return 0
        if active.get("by") != me and not args.force:
            print("\n".join(untrusted.framed([f"radio silence held by {untrusted.name(active.get('by'))}; only they clear it, anyone else with --force"])))
            return 3
        SILENCE.unlink(missing_ok=True)
    forced = f", forced by {untrusted.name(me)}" if active.get("by") != me else ""
    print("\n".join(untrusted.framed([f"cleared radio silence by {untrusted.name(active.get('by'))}{forced}"])))
    return 0


def cmd_assist(args: argparse.Namespace) -> int:
    sid, _ = council().caller(args.session)
    me = name_of(sid)
    ROOT.mkdir(parents=True, exist_ok=True)
    with organize("nofollow").locked(ROOT, LOCK, 0o600, None):
        active = silence()
        if active is None:
            print("no radio silence active")
            return 0
        if me not in responders(active):
            active["helpers"] = [*listed(active.get("helpers")), me]
            write_atomic(SILENCE, json.dumps(active))
    print("assisting the MAYDAY")
    return 0


def seen(row: dict, name: str, sid: str, prompt: float, state: dict, since: float) -> bool:
    """Args:
        row: a news.jsonl row with a numeric ts.
        name, sid: the session; a row pinned to sid is for it under any name.
        prompt: the session's prompt_mark().
        state: its radio-seen state: per channel the newest ts it took, and
            the rows it read one by one (readmarks).
        since: rows at or before it count as taken; NEVER for the marks alone.

    Returns:
        Whether the row is for the session and the session has taken it.
    """
    return for_me(row, name, sid) and (row["ts"] in readmarks.taken(state) or not row["ts"] > max(prompt, since, mark(state, channel(row))))


def pending(sid: str, names: list[str], state: dict, family: str) -> list[dict]:
    prompt, since = prompt_mark(sid), time.time() - WINDOW
    return [row for row in items() if channel(row) == family and reaches(row, names, sid) and not any(seen(row, name, sid, prompt, state, since) for name in names)]


def missed(sid: str, names: list[str], state: dict) -> list[dict]:
    """Returns:
        The newest SHOWN calls a hook took since show last ran, none that
        show printed: the turn the hook spoke into may have been over.
    """
    prompt, since = prompt_mark(sid), max(time.time() - WINDOW, mark(state, "shown"))
    return [row for row in items() if kind(row) == "call" and row["ts"] > since and row["ts"] not in readmarks.taken(state) and reaches(row, names, sid) and any(seen(row, name, sid, prompt, state, NEVER) for name in names)][-SHOWN:]


def take(sid: str, family: str, wanted: Callable[[list[dict]], bool], room: int) -> tuple[list[dict], int]:
    """Args:
        sid: the session.
        family: radio or mail.
        wanted: whether the pending rows of the family are taken now.
        room: how many rows the delivery has room for.

    Returns:
        marked(): the rows taken, and how many it left out; a row left out
        unseen comes with the next delivery.
    """
    names = names_of(sid)
    with session(sid) as state:
        rows = pending(sid, names, state, family)
        if not wanted(rows):
            return [], 0
        taken = marked(state, family, rows, room)
        save(sid, state)
    return taken


def ordered_mail(sid: str, names: list[str], state: dict, room: int) -> list[dict]:
    """Returns:
        The pending post, room rows at most, of an order the operator signed
        for its sender or for this session; state keeps it as read.
    """
    ask = orders.asker(organize("parts/sessiondoor"), names[0])
    rows = orders.urgent(state, pending(sid, names, state, "mail"), room, ask, lambda to, row: orders.concerns(to, [row.get("from"), *names], sibling("acl").alike))
    readmarks.add(state, rows, time.time() - WINDOW)
    return rows


def letters(rows: list[dict]) -> bool:
    return any(kind(row) != "receipt" for row in rows)


def receipts_only(rows: list[dict]) -> bool:
    return bool(rows) and not letters(rows)


def acknowledge(sid: str, rows: list[dict]) -> None:
    calls = [row for row in rows if kind(row) == "call" and isinstance(row.get("from"), str) and isinstance(row.get("text"), str)]
    if not calls:
        return
    me = name_of(sid)
    receipts = [{"from": me, "to": [row["from"]], "text": row["text"], "class": "receipt", "v": VERSION, "call": row["ts"]} for row in calls]
    with contextlib.suppress(OSError):
        unwake(sid, calls)
    with contextlib.suppress(OSError), organize("nofollow").locked(ROOT, LOCK, 0o600, SESSION_WAIT):
        store(receipts)


class Unheard(contextlib.AbstractContextManager):
    """Returns:
        A block of a hook whose Exception ends the block alone, so the hook
        never holds a session up; failed says so afterwards, and stderr names
        the fault, which the runtime keeps in its log of the hooks. A lock
        held too long is none: its holder reads the rows of this session.
    """

    failed = False

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> bool:
        self.failed = isinstance(error, Exception)
        if self.failed and not isinstance(error, TimeoutError):
            print(f"kvb-org-radio: this session hears no message now: {error!r}; run radio.py show to read them", file=sys.stderr)
        return self.failed


def cmd_hook(_: argparse.Namespace) -> int:
    with Unheard():
        sid, payload = heard()
        if not sid:
            return 0
        turn(sid, lambda state: mailturns.mark(state, untrusted.WOKEN in str(payload.get("prompt"))))
        active = silence()
        head = [untrusted.silence_line(active, sibling("acl").mark(active))] if active else []
        rows, left = take(sid, "radio", bool, untrusted.ROWS - len(head))
        receipts, later = take(sid, "mail", receipts_only, untrusted.ROWS - len(head) - len(rows))
        out = capped(rows + receipts, left + later, head, [], "radio")
        if out:
            print("\n".join(out))
        notify_once(active)
        acknowledge(sid, rows)
    return 0


def cmd_tool(_: argparse.Namespace) -> int:
    with Unheard():
        sid, payload = heard()
        if not sid:
            return 0
        rows, left = [], 0
        with session(sid) as state:
            mtime, worked = news_mtime(), mailturns.worked(state, payload.get("tool_calls"), lambda command: shellwords.calls(command, SELF))
            if mtime is not None and mtime > mark(state, "mtime"):
                names = names_of(sid)
                found = pending(sid, names, state, "radio")
                rows, left = marked(state, "radio", found, untrusted.ROWS)
                rows += ordered_mail(sid, names, state, untrusted.ROWS - len(rows))
                if len(rows) < untrusted.ROWS and not any(row["ts"] > mark(state, "radio") for row in found):
                    state["mtime"] = mtime
            if worked or rows or mark(state, "mtime") == mtime:
                save(sid, state)
        out = capped(rows, left, [], relay(sid, untrusted.ROWS - len(rows)), "radio")
        if out:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolBatch", "additionalContext": "\n".join(out)}}))
        if rows:
            if any(kind(row) == "mayday" for row in rows):
                notify_once(silence())
            acknowledge(sid, rows)
    return 0


def cmd_mailbox(_: argparse.Namespace) -> int:
    out = []
    with Unheard():
        sid, _payload = heard()
        if sid:
            turn_ended(sid)
        rows, left = take(sid, "mail", letters, untrusted.ROWS) if sid else ([], 0)
        out = capped(rows, left, [], relay(sid, untrusted.ROWS - len(rows)) if sid else [], "mail")
        if out:
            turn(sid, lambda state: mailturns.mark(state, True))
    if not out:
        return 0
    print("\n".join(out), file=sys.stderr)
    return 2


def listen_note(sid: str, text: str) -> None:
    """Args:
        sid: the listening session; its log is radio-listen/<sid>.log,
            started over past LISTEN_LOG_LIMIT bytes.
        text: a start, renewal, exit or error, written as one line with the
            time and this listener's pid; never fails.
    """
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} pid {os.getpid()} {' '.join(text.split())}\n"
    try:
        fd = organize("nofollow").open_below(ROOT, LISTEN / f"{sid}.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with open(fd, "a", encoding="utf-8") as handle:
            if os.fstat(fd).st_size > LISTEN_LOG_LIMIT:
                os.ftruncate(fd, 0)
            handle.write(line)
    except OSError:
        return


def listen_ended(sid: str, code: int, reason: str) -> int:
    listen_note(sid, f"exit {code}: {reason}")
    if code:
        with contextlib.suppress(OSError):
            turn(sid, lambda state: mailturns.mark(state, True))
    return code


def heartbeat(pidfile: Path, mine: str) -> str:
    """Returns:
        The pid the pid file names; when it names this listener, its mtime
        is renewed as the heartbeat listeners.fresh() judges.

    Raises:
        FileNotFoundError: the pid file vanished.
    """
    with open(organize("nofollow").open_below(ROOT, pidfile, os.O_RDONLY, 0), "rb") as handle:
        owner = handle.read(BRIEF).decode("utf-8", errors="replace")
        if owner == mine:
            os.utime(handle.fileno())
    return owner


def cmd_listen(_: argparse.Namespace) -> int:
    with Unheard() as start:
        sid, _payload = heard()
        if not sid:
            return 0
        pidfile = LISTEN / f"{sid}.pid"
        mine = str(os.getpid())
        write_atomic(pidfile, mine)
    if start.failed:
        return 0
    listen_note(sid, "start")
    parent = os.getppid()
    deadline = time.monotonic() + LISTEN_RENEW
    known: float | None = None
    failures = 0
    while True:
        try:
            if os.getppid() != parent:
                return listen_ended(sid, 0, "its session ended")
            try:
                owner = heartbeat(pidfile, mine)
            except FileNotFoundError:
                owner = ""
            if owner != mine:
                if owner and organize("listeners").fresh(pidfile, time.time()):
                    return listen_ended(sid, 0, f"listener {owner} took over")
                write_atomic(pidfile, mine)
                listen_note(sid, f"renewal: rewrote the pid file, which {f'named the silent listener {owner}' if owner else 'had vanished'}")
            mtime = news_mtime()
            if mtime != known:
                rows, left = take(sid, "radio", bool, untrusted.ROWS)
                known = mtime
                if rows:
                    print("\n".join(capped(rows, left, [], [], "radio")), file=sys.stderr)
                    notify_once(silence())
                    acknowledge(sid, rows)
                    return listen_ended(sid, 2, f"woke on {len(rows)} radio rows")
            failures = 0
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; the listener counts and notes every error and keeps listening
            failures += 1
            listen_note(sid, f"error {type(error).__name__}: {error}")
            if failures >= LISTEN_RETRIES:
                print(f"radio: the listener failed {failures} times in a row ({type(error).__name__}); see {LISTEN / f'{sid}.log'}. End the turn; the next one starts a new listener.", file=sys.stderr)
                return listen_ended(sid, 2, f"failed {failures} times in a row")
        if time.monotonic() >= deadline:
            print("radio: listener renewal, nothing arrived. End the turn without a reply; the next listener starts with it.", file=sys.stderr)
            return listen_ended(sid, 2, "renewal before the hook timeout")
        time.sleep(POLL_SECONDS)


def passes(command: str) -> bool:
    try:
        cfg = config()
        return shellwords.simple(command) and (any(re.match(pattern, command) for key in ("never_block", "mayday_allow") for pattern in listed(cfg.get(key))) or shellwords.calls(command, SELF))
    except re.error:
        return False


def cmd_block(_: argparse.Namespace) -> int:
    active = None
    try:
        payload = json.load(sys.stdin)
        command = str((payload.get("tool_input") or {}).get("command") or "")
        if payload.get("tool_name") == "Bash" and TEXT_TOOLS.search(command) and shellwords.substitutes(command):
            print(
                "kvb-org-radio: free text for radio.py or operator.py holds a backtick or $( the shell would run "
                "before the tool sees it; quote it in single quotes, or pass the text as - and feed it on stdin "
                "from a file (radio.py post --to X - < file).",
                file=sys.stderr,
            )
            return 2
        active = silence()
        tool = payload.get("tool_name") if active else None
        if tool == "Bash" and passes(str((payload.get("tool_input") or {}).get("command") or "")):
            return 0
        if tool != "Bash" and tool not in WRITERS:
            return 0
        sid = payload.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID")
        if sid and name_of(sid) in responders(active):
            return 0
        reason = untrusted.held(active, sibling("acl").mark(active))
    except Exception:  # noqa: BLE001
        if active is None:
            return 0
        reason = untrusted.HELD
    print(reason, file=sys.stderr)
    return 2


def guarded(args: argparse.Namespace) -> int:
    os.environ["PATH"] = organize("parts/hookpath").trusted(os.environ.get("PATH", ""))
    if (refused := organize("councilroot").guard(ROOT, hook=args.command in HOOKS)) is not None:
        return refused
    args.to = sibling("acl").addressed(args.to, ROOT, council(), read_json(ROOT / sibling("acl").FILE)) if getattr(args, "to", None) else None
    return args.func(args)


def main() -> int:
    hooks = dict(zip(HOOKS, (cmd_hook, cmd_tool, cmd_mailbox, cmd_listen, cmd_block), strict=True))
    if len(sys.argv) == 2 and sys.argv[1] in hooks:
        return guarded(argparse.Namespace(command=sys.argv[1], func=hooks[sys.argv[1]]))
    args = sibling("options").parsed(__doc__.splitlines()[0], hooks, {
        "send": cmd_send, "post": cmd_post, "clear": cmd_clear, "assist": cmd_assist, "wake": cmd_wake,
        **{name: functools.partial(run, sys.modules[__name__]) for part in ("showing", "feedback") for name, run in sibling(part).COMMANDS.items()},
    }, sibling("acl").named)
    if getattr(args, "text", None) == "-":
        args.text = sys.stdin.read().strip()
    return guarded(args)


if __name__ == "__main__":
    sys.exit(main())
