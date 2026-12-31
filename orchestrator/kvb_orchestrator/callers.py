from __future__ import annotations

import collections
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import agentkeys
from .callerwait import BIND_WAIT, condition_wait, enlist, hold, unbound_waited, verdict
from .callerwait import cancel as cancel_wait
from .council import agent as radio_name
from .errors import RpcError, ToolError
from .fields import LINE, decode, expect, visible
from .hostpair import BEFORE_START, first_time
from .messaging import EVERYONE
from .nameholds import NameHolds
from .principals import DETAIL_LIMIT
from .rebinding import (
    ALONE,
    CALLER_SECONDS,
    Rebinding,
    alike,
    batch_alone,
    bound_line,
    caller_item,
    proven_alone,
    replacing,
    shown,
    signed_asks,
)

CALLER_HEADER = "X-Kvb-Caller"
HEADERS = (CALLER_HEADER, *agentkeys.SIGNED_HEADERS)
BIND_SIGN = "/api/callers/bind/sign"
BIND_ROUTE = "/api/callers/bind"
UNBIND_ROUTE = "/api/callers/unbind"
CALLER_ACTIONS = {BIND_SIGN: "sign_callers", BIND_ROUTE: "confirm_callers", UNBIND_ROUTE: "unbind_caller"}
BIND_TOOL = "caller_bind"
HANDSHAKE = ("initialize", "ping", "tools/list")
CANCELLED = "notifications/cancelled"
SELF_NAMING = {"operator_message": "to", "decision_request": "agent", "decision_withdraw": "agent", "review_request": "agent", "review_withdraw": "agent", "rule_request": "agent", "principal_bind": "agent"}
KEYS_LIMIT = 256
RETIRED_LIMIT = 4096
SEEN_LIMIT = 1024
BINDINGS_LIMIT = 64
UNKNOWN_KEY = -32001
REFUSED = -32003
STARTING = -32004
NAME_HELD = -32005
CALL_AUDIT = "mcp.call"
BIND_AUDIT = "caller.bind"
SIGNED, UNSIGNED, REFUSED_STATE = "signed", "unsigned", "refused"
AGENT = re.compile(r"(?!name:|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z|[^\n]*,)" + LINE.format(200))
NOT_ISSUED = ("the hub holds no live session key like this one (never issued, older than 24 h, unbound, or from before a hub restart): "
              "the stdio proxy starts over with a new key and asks for a new binding")
RETIRED = "this session key expired or was unbound and is never taken again: the stdio proxy starts over with a new key"
REPLACED = (f"the operator handed the name {{0}} to another session with the passkey, so this session key is never taken again: do not ask "
            f"for a name unless the operator tells you to, then call {BIND_TOOL}; the stdio proxy asks for none by itself")
KEPT = (f"the operator kept the name {{0}} with the session that holds it, so this session key is never taken again: do not ask "
        f"for a name unless the operator tells you to, then call {BIND_TOOL}; the stdio proxy asks for none by itself")
FULL = f"the hub holds {KEYS_LIMIT} bound session keys: the operator unbinds stale ones in the hub first"
UNSIGNED_CALL = ("unsigned: this MCP call carries no session signature, so only initialize, ping and tools/list are answered; "
                 "register the hub's MCP server as the stdio proxy (make orchestrator-install) and restart this session")
UNBOUND_CALL = f"this session is bound to no agent name yet: call {BIND_TOOL} with your agent name and wait until the operator signs it in the hub"
BOUND_ONCE = "this session is bound to {0} already; a session key binds once"
BAD_NAME ="agent must be your agent name as the radio knows it: one line of 1 to 200 characters, without *, a comma, a session note, name: in front, and no session id"
MISMATCH = "{0} names {1!r}, but this session is bound to {2!r}: leave {0} out or name your bound name; nothing changed"
STALE = "a binding shown is no longer pending as shown: reload the hub and sign again"
TWICE = "two of the bindings name one agent: sign one of them"


def refused(reason: str, code: int, fingerprint: str) -> dict:
    return {"state": REFUSED_STATE, "key": "", "fingerprint": fingerprint, "agent": "", "reason": reason[:DETAIL_LIMIT], "code": code}


def named(tool_name: object, arguments: dict, bound: str) -> dict:
    """Args:
        tool_name: the tool a tools/call names.
        arguments: its arguments.
        bound: the agent name the caller's session key is bound to.

    Returns:
        The arguments with the tool's SELF_NAMING argument set to bound;
        RpcError REFUSED when the call named another name, or when no name is
        bound, so nothing runs under a declared name.
    """
    name_field = SELF_NAMING.get(tool_name) if isinstance(tool_name, str) else None
    if name_field is None:
        return arguments
    if not bound:
        raise RpcError(REFUSED, UNBOUND_CALL)
    if name_field in arguments and arguments[name_field] != bound:
        raise RpcError(REFUSED, MISMATCH.format(name_field, str(arguments[name_field])[:200], bound))
    return {**arguments, name_field: bound}


@dataclass
class CallerDesk:
    """Args:
        lock: guards every field.
        keys: per session key the hub issued (the stdio proxy's Ed25519 public
            key, 43 base64url characters), oldest first, at most KEYS_LIMIT:
            issued, agent (the name the operator bound it to, "" before),
            since, asked (the name it asks for, "" for none), asked_at and
            the nonces of its signed calls. In memory only: a restart of the
            hub ends every key.
        retired: the keys that expired or were unbound, never issued again,
            at most RETIRED_LIMIT.
        holds: why the calls of a key whose name went to or stayed with
            another session the operator signed are refused (REPLACED, KEPT;
            409), kept across restarts until its binding would have ended.
        alarms: the (name, holder, asker) fingerprints the operator was told
            of, each once.
        started: the whole second the hub started in.
        bind_wait: seconds a call of a key that asks for a name waits for the
            operator's signature (await_bound()).
        clock: the epoch seconds the wait reads.
        pause: what waits on changed for at most the given seconds.
        waiters: the tickets of the calls waiting now, oldest first
            ({key, request, name, gone}; gone says why one stops, "" while it waits).
        changed: notified, under lock, whenever a key binds, leaves the desk
            or makes room, and whenever a ticket ends.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    keys: collections.OrderedDict = field(default_factory=collections.OrderedDict)
    retired: collections.OrderedDict = field(default_factory=collections.OrderedDict)
    holds: NameHolds = field(default_factory=NameHolds)
    alarms: set = field(default_factory=set)
    started: int = field(default_factory=lambda: int(time.time()))
    bind_wait: float = BIND_WAIT
    clock: Callable[[], float] = field(default_factory=lambda: time.time)
    pause: Callable[[threading.Condition, float], None] = field(default_factory=lambda: condition_wait)
    waiters: list = field(default_factory=list)
    changed: threading.Condition = field(init=False)

    def __post_init__(self) -> None:
        self.changed = threading.Condition(self.lock)

    def retire(self, key: str) -> None:
        self.keys.pop(key, None)
        self.retired[key] = True
        while len(self.retired) > RETIRED_LIMIT:
            self.retired.popitem(last=False)

    def await_bound(self, key: str, request: object = None, alive: Callable[[], bool] | None = None) -> tuple[str, str]:
        """Args:
            key: the session key of the call.
            request: its JSON-RPC id, which a notifications/cancelled of the
                same key names to end the wait (cancel()).
            alive: whether the caller still holds its connection, asked every
                ALIVE_EVERY seconds and once more after the binding; None
                for a caller that cannot hang up.

        Returns:
            (the name key is bound to, "" when the call must not run; why
            not, "" when it asked for no name): a key asking for a name waits
            until the operator signs that binding, the key leaves the desk,
            bind_wait seconds pass, its caller hangs up or cancels, or a newer
            call takes its place (callerwait.enlist()). Waiting binds nothing:
            only confirm_callers() does, after the passkey.
        """
        with self.changed:
            record = self.keys.get(key)
            if record is None or record["agent"] or not record["asked"]:
                return (record["agent"] if record else ""), ""
            asked, deadline = record["asked"], self.clock() + self.bind_wait
            ticket = enlist(self, key, request, alike(asked), asked)
            return verdict(hold(self, ticket, deadline, alive), ticket, alive, unbound_waited(shown(key), asked))

    def cancel(self, key: str, request: object) -> None:
        """Args:
            key: the session key a signed notifications/cancelled came with.
            request: the id it cancels; only a waiting call of that key and id
                ends, as never run.
        """
        with self.changed:
            cancel_wait(self, key, request)

    def drop_old(self, now: float) -> None:
        """Args:
            now: the current epoch.

        Returns:
            Nothing; retires every key CALLER_SECONDS after the operator bound
            it, and every key never bound CALLER_SECONDS after it was issued.
        """
        old = [key for key, record in self.keys.items() if now - (record["issued"] if record["since"] is None else record["since"]) >= CALLER_SECONDS]
        for key in old:
            self.retire(key)
        if old:
            self.changed.notify_all()

    def holder(self, name: str, but: str) -> str:
        return next((key for key, record in self.keys.items() if key != but and record["agent"] and alike(record["agent"]) == alike(name)), "")

    def issue(self, key: str, now: float) -> str:
        """Returns:
            Why key is not issued, "" once it is or already was; a full desk
            drops its oldest unbound key, never a bound one.
        """
        with self.lock:
            self.drop_old(now)
            if key in self.retired or self.holds.why(key, now):
                return RETIRED
            if key in self.keys:
                return ""
            if len(self.keys) >= KEYS_LIMIT:
                spare = next((held for held, record in self.keys.items() if not record["agent"]), None)
                if spare is None:
                    return FULL
                self.retire(spare)
                self.changed.notify_all()
            self.keys[key] = {"issued": now, "agent": "", "since": None, "asked": "", "asked_at": None, "seen": {}}
            return ""

    def held(self, key: str, now: float) -> dict | None:
        with self.lock:
            self.drop_old(now)
            record = self.keys.get(key)
            return {name: value for name, value in record.items() if name != "seen"} if record else None

    def gone(self, key: str) -> tuple[str, int]:
        """Returns:
            (why a key the desk does not hold is refused, the JSON-RPC code):
            NAME_HELD with the reason retired keeps, which the stdio proxy
            never answers by asking for a name itself (409); UNKNOWN_KEY for
            any other key, which it replaces with a new one.
        """
        why = self.holds.why(key, self.clock())
        if why:
            return why, NAME_HELD
        with self.lock:
            return (RETIRED if key in self.retired else NOT_ISSUED), UNKNOWN_KEY

    def fresh(self, key: str, nonce: str, now: float) -> str | None:
        with self.lock:
            record = self.keys.get(key)
            return first_time(record["seen"], nonce, now, SEEN_LIMIT, agentkeys.WINDOW) if record else NOT_ISSUED

    def ask(self, key: str, name: str, now: float) -> tuple[str, str]:
        """Returns:
            (why the key may not ask for name, "" once it asks; the live key
            holding a name alike() name, "" for none): an ask for a held name
            is a rebind (409), which only a signature over both fingerprints
            retires (bind()).
        """
        with self.lock:
            self.drop_old(now)
            record = self.keys.get(key)
            if record is None:
                return NOT_ISSUED, ""
            if record["agent"]:
                return BOUND_ONCE.format(record["agent"]), ""
            record.update({"asked": name, "asked_at": now})
            return "", self.holder(name, key)

    def listed(self, now: float, bound: bool) -> list[dict]:
        """Returns:
            The bound keys or the pending asks, each without its nonces; an
            ask's replaces is the live key holding a name alike() it now, ""
            for none, so a rebind whose holder left lists as a plain binding.
        """
        with self.lock:
            self.drop_old(now)
            rows = [{"key": key, **{name: value for name, value in record.items() if name != "seen"}, "replaces": self.holder(record["asked"], key) if record["asked"] else ""}
                    for key, record in self.keys.items()]
        return [row for row in rows if bool(row["agent"]) == bound and (bound or row["asked"])]

    def bind(self, wanted: list[tuple[str, str, str]], now: float) -> str:
        """Args:
            wanted: (key, name, replaced) triples, each a pending ask the
                operator signed; replaced is the bound key a rebind retires,
                "" for a plain binding.

        Returns:
            Why none is bound, "" once all are: each key still asks for
            exactly that name and replaced still holds it (STALE otherwise,
            also once it left), and no two triples share a name alike() it.
            Each replaced key is retired under the same hold of the lock that
            binds its successor, so no moment shows two keys or none holding
            the name, and its calls are refused as REPLACED.
        """
        with self.lock:
            self.drop_old(now)
            folded = [alike(name) for _, name, _ in wanted]
            if len(set(folded)) != len(folded):
                return TWICE
            for key, name, replaced in wanted:
                record = self.keys.get(key)
                if record is None or record["agent"] or record["asked"] != name or self.holder(name, key) != replaced:
                    return STALE
            for key, name, replaced in wanted:
                if replaced:
                    self.holds.hold(replaced, REPLACED.format(name), self.keys[replaced]["since"] + CALLER_SECONDS, now)
                    self.retire(replaced)
                self.keys[key].update({"agent": name, "since": now, "asked": "", "asked_at": None})
            self.changed.notify_all()
            return ""

    def unbind(self, fingerprint: str) -> list[dict]:
        """Returns:
            {key, agent} per key of that fingerprint, each retired; one that
            asked for a name another live key holds is refused as KEPT, so
            its proxy asks for no name by itself.
        """
        with self.lock:
            gone = [{"key": key, "agent": record["agent"] or record["asked"], "kept": self.holder(record["asked"], key) if record["asked"] else "",
                     "until": record["issued"] + CALLER_SECONDS} for key, record in self.keys.items() if shown(key) == fingerprint]
            for row in gone:
                if row["kept"]:
                    self.holds.hold(row["key"], KEPT.format(row["agent"]), row["until"], self.clock())
                self.retire(row["key"])
            self.changed.notify_all()
        return gone

    def alarm(self, name: str, holder: str, asker: str) -> bool:
        with self.lock:
            seen = (alike(name), holder, asker) in self.alarms
            self.alarms.add((alike(name), holder, asker))
        return not seen


class Callers(Rebinding):
    def mcp_caller(self, request: tuple[str, str, dict, object] | None, body: bytes, method: str) -> dict:
        """Args:
            request: (HTTP method, target, HEADERS by name each the list
                received, the alive check rpc_session() keeps), None for a message no HTTP request carried.
            body: the exact bytes received; the signature covers them.
            method: the JSON-RPC method.

        Returns:
            {state, key, fingerprint, agent, reason, code}: unsigned for a
            message without any caller header; refused with the reason and
            the JSON-RPC code for a malformed or forged signature, an old
            nonce or a key the hub does not hold; signed with the bound name
            in agent ("" before the operator signed it). An initialize signed
            by a new key issues that key.
        """
        http_method, target, headers, _ = request if request is not None else ("", "", {}, None)
        if all(headers.get(name) is None for name in HEADERS):
            return {"state": UNSIGNED, "key": "", "fingerprint": "", "agent": "", "reason": "", "code": 0}
        key = agentkeys.single(headers, CALLER_HEADER)
        raw = agentkeys.raw_key(key)
        if raw is None:
            return refused(agentkeys.MALFORMED, REFUSED, "")
        now, fingerprint = time.time(), agentkeys.fingerprint(raw)
        problem, nonce = agentkeys.signature_problem(headers, (http_method, target, key, body), raw, now, self.caller_desk.started)
        if problem:
            return refused(problem, STARTING if problem == BEFORE_START else REFUSED, fingerprint)
        issued = self.caller_desk.issue(key, now) if method == "initialize" else ""
        if issued and issued != RETIRED:
            return refused(issued, REFUSED, fingerprint)
        record = self.caller_desk.held(key, now)
        if record is None:
            return refused(*self.caller_desk.gone(key), fingerprint)
        taken = self.caller_desk.fresh(key, nonce, now)
        if taken:
            return refused(taken, REFUSED, fingerprint)
        return {"state": SIGNED, "key": key, "fingerprint": fingerprint, "agent": record["agent"], "reason": "", "code": 0}

    def caller_gate(self, caller: dict, method: str, params: dict) -> dict:
        """Returns:
            The params the call runs with: unsigned, only HANDSHAKE methods and
            the binding request pass, signed by an unbound key also
            BIND_TOOL, and a bound key every tool with its SELF_NAMING
            argument set to the bound name. A key that asked for a name waits
            for the operator's signature (CallerDesk.await_bound()) and then
            runs as that bound name, which caller["agent"] takes, unless its
            caller["alive"] hung up or its caller["request"] was cancelled
            meanwhile. RpcError REFUSED for any other, and for a call that may
            not run after the wait.
        """
        if method != "tools/call":
            return params
        name = params.get("name")
        if name == BIND_TOOL:
            return params
        if caller["state"] != SIGNED:
            raise RpcError(REFUSED, UNSIGNED_CALL)
        if not caller["agent"]:
            caller["agent"], why = self.caller_desk.await_bound(caller["key"], caller.get("request"), caller.get("alive"))
            if not caller["agent"]:
                raise RpcError(REFUSED, why or UNBOUND_CALL)
        arguments = {} if params.get("arguments") is None else params.get("arguments")
        return {**params, "arguments": named(name, arguments, caller["agent"])} if isinstance(arguments, dict) else params

    def caller_audit(self, caller: dict, method: str, params: dict, outcome: str, reason: str) -> None:
        """Args:
            outcome: answered, error or refused.

        Returns:
            Nothing; one CALL_AUDIT row names the bound name, the key's
            fingerprint, the method and the tool, never an argument or a key.
        """
        known = {tool["name"] for tool in self.tools()}
        tool = params.get("name") if isinstance(params, dict) and params.get("name") in known else ""
        actor = caller["agent"] or caller["state"]
        shown_method = method if method in (*HANDSHAKE, "tools/call") else "other"
        self.audit.append(CALL_AUDIT, actor, f"caller:{caller['fingerprint'] or UNSIGNED}",
                          {"method": shown_method, "tool": tool, "fingerprint": caller["fingerprint"], "outcome": outcome, "reason": reason[:DETAIL_LIMIT]})

    def caller_bind(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: {"agent"}: the name the session asks to act under.
            caller: mcp_caller() of the call.

        Returns:
            {status: pending, agent, fingerprint, url}, for a name a live
            session holds also replaces, that session's fingerprint: the
            operator compares them and signs the binding in the hub, which
            retires that session's key (409), and is told of it once.
        """
        if caller is None or caller["state"] != SIGNED:
            raise ToolError(UNSIGNED_CALL)
        expect(arguments, ("agent",))
        name = arguments["agent"]
        if not isinstance(name, str) or not AGENT.fullmatch(name) or name != radio_name(name) or EVERYONE in name:
            raise ToolError(BAD_NAME)
        visible({"agent": name})
        problem, holder = self.caller_desk.ask(caller["key"], name, time.time())
        if holder:
            self.caller_conflict(name, shown(holder), caller["fingerprint"])
        if problem:
            raise ToolError(problem)
        self.audit.append(BIND_AUDIT, name, f"caller:{caller['fingerprint']}", {"fingerprint": caller["fingerprint"], **replacing(holder), "outcome": "pending"})
        return {"status": "pending", "agent": name, "fingerprint": caller["fingerprint"], **replacing(holder), "url": self.url()}

    def binding_items(self, payload: dict) -> tuple[list[tuple[str, str, str]], list[dict]]:
        """Returns:
            (key, name, replaced) per binding the page showed and its
            caller_item(); ToolError for a list that no longer shows the
            pending asks as they stand, or that signs a rebind or a contested
            ask beside any other binding, since neither rides along a batch
            (batch_alone(), 409).
        """
        rows = payload["bindings"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= BINDINGS_LIMIT:
            raise ToolError(f"bindings must list 1 to {BINDINGS_LIMIT} pending bindings as shown")
        asks = self.caller_desk.listed(time.time(), False)
        wanted = signed_asks(rows, asks)
        if wanted is None:
            raise ToolError(STALE)
        if batch_alone(wanted, asks):
            raise ToolError(ALONE)
        if len({alike(name) for _, name, _ in wanted}) != len(wanted):
            raise ToolError(TWICE)
        return wanted, [caller_item(*ask) for ask in wanted]

    def sign_callers(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("bindings",))
        return self.challenge_for(self.binding_items(payload)[1])

    def confirm_callers(self, body: bytes) -> dict:
        """Args:
            body: {"bindings": [{agent, fingerprint, and replaces per
                rebind}], "proof"}: one passkey assertion over caller_item()
                of every binding shown.

        Returns:
            {bound: the bindings as signed}: every session key named acts
            under its name from now on and every key a rebind replaces is
            retired, or nothing changes.
        """
        payload = decode(body)
        expect(payload, ("bindings", "proof"))
        wanted, items = self.binding_items(payload)
        for item in items:
            self.operator_proven(payload["proof"], item)
        proven_alone(wanted, payload["proof"])
        problem = self.caller_desk.bind(wanted, time.time())
        if problem:
            raise ToolError(f"bind: {problem}")
        bound = [{name: value for name, value in item.items() if name != "kind"} for item in items]
        self.log.add({"kind": "approval", "title": f"Sessions bound: {', '.join(row['agent'] for row in bound)}",
                      "text": "; ".join(bound_line(row) for row in bound), "ref": {"callers": [row["fingerprint"] for row in bound]}})
        self.tell_bound(bound)
        return {"bound": bound}

    def unbind_caller(self, body: bytes) -> dict:
        """Args:
            body: {"fingerprint"} of a session key.

        Returns:
            {"unbound": [agent]}: the key is never taken again; no signature
            is needed, since unbinding only takes rights away.
        """
        payload = decode(body)
        expect(payload, ("fingerprint",))
        wanted = payload["fingerprint"]
        if not isinstance(wanted, str) or not re.fullmatch(r"[0-9a-f]{4}(?: [0-9a-f]{4}){7}", wanted):
            raise ToolError("fingerprint must be the grouped fingerprint of a session key")
        gone = self.caller_desk.unbind(wanted)
        for row in gone:
            self.log.add({"kind": "approval", "title": f"Session unbound: {row['agent'] or 'unnamed'}", "text": f"session key {wanted}", "ref": {"caller": wanted}})
        return {"unbound": [row["agent"] for row in gone]}
