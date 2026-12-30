from __future__ import annotations

import json
import re
import time
import unicodedata
from collections.abc import Callable
from http import HTTPStatus
from urllib.parse import urlsplit

from . import agentaccess as access
from . import agentkeys
from .agentaccess import SCALAR, SCHEMA
from .council import CLASSES, NEWS
from .errors import (
    Conflict,
    EngineError,
    Held,
    Missing,
    RpcError,
    ToolError,
    Unavailable,
    Unsigned,
)
from .externalagents import RASCI_REFUSED
from .fields import decode, expect, field, message_text
from .mcp import rpc_error, text_property, tool
from .messaging import DIRECT, EVERYONE, TO_ALL, chosen, stored_ts
from .people import EXTERNAL
from .pictures import asked_pictures, without_pictures
from .principals import ACT_LIMIT, ACT_WINDOW, DETAIL_LIMIT
from .records import epoch, read_regular
from .register import REGISTER, read_register
from .sharedrows import message_window, read_rows
from .skill_scripts import RADIO, RASCI
from .skillindex import SKILLS_INDEX, served
from .tasks import editable

ROUTE = re.compile(r"/principal/(?:mcp|api/(?P<name>[a-z_]{1,32}))")
REFUSED = "unauthorized: the request carries no valid principal token and signature"
REFUSED_AUDIT = "principal.refused"
POSTED_AUDIT = "principal.post"
UNKNOWN_TO = "to names only the operator, other principals, live claims and the sessions of a fresh host snapshot"
UNKNOWN = "unknown"
NO_TOKEN = "no token, or not the one the operator signed for this principal"
NO_ACCESS = "the principal holds no signed access"
SCOPE_CHANGED = "the principal's scope changed since its access was signed"
SHARED_TOOLS = ("decision_request", "decision_wait")
DECISION_FIELDS = ("question", "options", "recommended")
DECISION_DESCRIPTIONS = {
    "decision_request": "Ask the operator to pick one of several options; needs the rasci write scope. Returns the decision id and its status.",
    "decision_wait": "Wait until the operator picks an option of your decision or the timeout passes, then return its status (pending, decided), the chosen label "
                     "or the operator's one-line answer and, for a click, the id and text of the operator's signed radio answer; needs the rasci read scope.",
}
UNPRINTABLE = "a text holds a control character other than tab and line feed, or a lone surrogate"
PROMPTS_GET = "prompts/get"
DISCOVERED = "discovery"
NEEDS = {
    "task_claim": ("rasci", "write"),
    "memory_read": ("memory", "read"),
    "decision_request": ("rasci", "write"),
    "decision_wait": ("rasci", "read"),
}
PROMPTS_NEED = ("repos", "read")
TO_LIMIT = 16
ROWS_LIMIT = 200
READ_WINDOW = 86400
PROMPT_LIMIT = 65536
SKILL_FILE = "SKILL.md"
SKILL_DIR = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
RADIO_REFUSED = "radio.py refused the row"
SERVER_ERROR = -32000
CAPABILITIES = {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}
ROW = {"ts": SCALAR, "from": SCALAR, "to": [SCALAR], "class": SCALAR, "text": SCALAR, "principal": SCALAR}
OUTPUTS = {
    "radio_post": {"class": SCALAR, "to": [SCALAR], "ts": SCALAR},
    "radio_read": {"statement": SCALAR, "rows": [ROW]},
    "task_claim": {"task": SCALAR, "worker": SCALAR, "status": SCALAR},
    "memory_read": {"scope": SCALAR, "learnings": [{"id": SCALAR, "text": SCALAR, "label": SCALAR}]},
    "decision_request": {"id": SCALAR, "status": SCALAR},
    "decision_wait": {"id": SCALAR, "status": SCALAR, "choice": SCALAR, "decided": SCALAR, "message": SCALAR, "answer": SCALAR},
}
METHODS = {
    "initialize": (lambda hub, _, params: {**hub.initialize(params), "capabilities": CAPABILITIES},
                   {"protocolVersion": SCALAR, "capabilities": {area: {"listChanged": SCALAR} for area in CAPABILITIES}, "serverInfo": {"name": SCALAR, "version": SCALAR}}, DISCOVERED),
    "ping": (lambda *_: {}, {}, None),
    "tools/list": (lambda hub, *_: {"tools": hub.principal_tools()}, {"tools": [{"name": SCALAR, "description": SCALAR, "inputSchema": SCHEMA}]}, DISCOVERED),
    "tools/call": (lambda hub, caller, params: hub.principal_tool_call(caller, params), None, None),
    "prompts/list": (lambda hub, caller, _: {"prompts": hub.principal_prompts(caller)}, {"prompts": [{"name": SCALAR, "description": SCALAR}]}, DISCOVERED),
    PROMPTS_GET: (lambda hub, caller, params: hub.principal_prompt(caller, params), {"description": SCALAR, "messages": [{"role": SCALAR, "content": {"type": SCALAR, "text": SCALAR}}]}, PROMPTS_GET),
}
FAILURES = (
    (ToolError, HTTPStatus.BAD_REQUEST, ""),
    (Missing, HTTPStatus.NOT_FOUND, "not found"),
    (Unsigned, HTTPStatus.FORBIDDEN, ""),
    (Conflict, HTTPStatus.CONFLICT, "conflict"),
    (Unavailable, HTTPStatus.SERVICE_UNAVAILABLE, ""),
    (Held, HTTPStatus.SERVICE_UNAVAILABLE, ""),
    (EngineError, HTTPStatus.BAD_GATEWAY, ""),
    (OSError, HTTPStatus.INTERNAL_SERVER_ERROR, "storage failed"),
    (ValueError, HTTPStatus.BAD_REQUEST, "the input does not fit"),
)
FAILURE_KINDS = tuple(kind for kind, _, _ in FAILURES)


def receiver(handler: object) -> Callable[[bytes], None] | None:
    """Args:
        handler: the request's Handler, past the host and session guards.

    Returns:
        What answers a principal's MCP or REST call: no browser origin and
        JSON only; None once a guard answered.
    """
    if handler.headers.get_all("Origin") is not None:
        handler.send_text(HTTPStatus.FORBIDDEN, "forbidden: a principal calls with no origin")
        return None
    if handler.headers.get_content_type() != "application/json":
        handler.send_text(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "use application/json")
        return None
    return lambda body: answer(handler, body)


def answer(handler: object, body: bytes) -> None:
    """Args:
        body: the exact bytes received; the signature covers them.
    """
    hub = handler.server.hub
    headers = {name: handler.headers.get_all(name) for name in agentkeys.HEADERS}
    try:
        caller = hub.principal_caller(handler.command, handler.path, headers, body)
    except Unavailable as error:
        handler.send_text(HTTPStatus.SERVICE_UNAVAILABLE, str(error))
        return
    if caller is None:
        handler.send_text(HTTPStatus.UNAUTHORIZED, REFUSED)
        return
    name = ROUTE.fullmatch(urlsplit(handler.path).path).group("name")
    if name is not None:
        status, reply = hub.principal_rest(caller, name, body)
        (handler.send_json if status == HTTPStatus.OK else handler.send_text)(status, reply)
        return
    status, reply = hub.principal_rpc(caller, body)
    handler.send_body(status, json.dumps(reply).encode() if reply is not None else b"")


def failure(error: Exception) -> tuple[HTTPStatus, str]:
    """Returns:
        (status, text) of the one error mapping REST and MCP share: a fixed
        text or the error's own, clipped to DETAIL_LIMIT; never a payload.
    """
    status, fixed = next((status, text) for kind, status, text in FAILURES if isinstance(error, kind))
    return status, fixed or str(error)[:DETAIL_LIMIT]


def call_shape(name: object) -> dict:
    return {"content": [{"type": SCALAR, "text": SCALAR}], "structuredContent": OUTPUTS.get(name, {}) if isinstance(name, str) else {}, "isError": SCALAR}


def tool_result(payload: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "structuredContent": payload, "isError": False}


def tool_error(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def unprintable(value: object) -> bool:
    """Returns:
        Whether a key or text anywhere in value holds a lone surrogate or a
        control character other than tab and line feed.
    """
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str) and any(unicodedata.category(char) in ("Cc", "Cs") and char not in "\t\n" for char in item):
            return True
        stack.extend([*item.keys(), *item.values()] if isinstance(item, dict) else item if isinstance(item, list) else [])
    return False


class PrincipalCalls:
    def principal_caller(self, method: str, target: str, headers: dict, body: bytes) -> dict | None:
        """Args:
            target: the request target as received.
            headers: agentkeys.HEADERS by name, each the list received.

        Returns:
            {id, name, scope, access} of the principal the request proves:
            its bearer token matches the digest the operator signed, its
            Ed25519 signature verifies over the exact request within
            agentkeys.WINDOW, stamped more than agentkeys.WINDOW seconds
            after the hub's start, for the first time. None once the
            refusal is counted in the audit log.

        Raises:
            Unavailable with agentkeys.BEFORE_START for a validly signed
            request stamped too close to the hub's start.
        """
        principal = agentkeys.single(headers, agentkeys.PRINCIPAL_HEADER)
        known = principal if principal and access.PRINCIPAL.fullmatch(principal) else None
        parts = self.access_records().get(known, {}) if known else {}
        held, token = parts.get("access"), parts.get("token")
        record = self.humans.get(known) if known else None
        if not agentkeys.token_matches(agentkeys.bearer(headers), token["token"] if token else ""):
            reason = NO_TOKEN
        elif record is None or held is None:
            reason = NO_ACCESS
        elif (record["scope"] == EXTERNAL) != (held["kind"] == access.EXTERNAL_KIND):
            reason = SCOPE_CHANGED
        else:
            now = time.time()
            problem, nonce = agentkeys.signature_problem(headers, (method, target, known, body), agentkeys.raw_key(held["key"]), now, self.access_desk.started)
            reason = problem or self.access_desk.fresh(known, nonce, now)
        if reason:
            self.principal_refused(known if record is not None else UNKNOWN, reason, target)
            if reason == agentkeys.BEFORE_START:
                raise Unavailable(reason)
            return None
        return {"id": known, "name": held["name"], "scope": record["scope"], "access": held}

    def principal_refused(self, who: str, reason: str, target: str) -> None:
        """Args:
            who: the registered principal the request named, else UNKNOWN.

        Returns:
            Nothing; the refusal is counted by AccessDesk.refusal(), which
            names the refusals that write an audit row with their counts.
        """
        counts = self.access_desk.refusal((who, reason), time.time())
        if counts is not None:
            self.audit.append(REFUSED_AUDIT, "hub", f"refused:{who}", {"reason": reason, "route": urlsplit(target).path[:DETAIL_LIMIT], **counts})

    def principal_functions(self) -> dict[str, Callable[[dict, dict], dict]]:
        return {
            "radio_post": self.principal_post,
            "radio_read": self.principal_read,
            "task_claim": self.principal_claim,
            "memory_read": self.principal_memory,
            "decision_request": self.principal_decision,
            "decision_wait": self.principal_wait,
        }

    def principal_tools(self) -> list[dict]:
        """Returns:
            The MCP tools of a principal, each the twin of a REST route
            /principal/api/<name>; the decision tools hold the operator
            MCP's input schema with DECISION_FIELDS only, options without
            pictures, and their DECISION_DESCRIPTIONS.
        """
        shared = {entry["name"]: {**entry, "description": DECISION_DESCRIPTIONS[entry["name"]]} for entry in self.tools() if entry["name"] in SHARED_TOOLS}
        asked = shared["decision_request"]["inputSchema"]
        options, option = asked["properties"]["options"], asked["properties"]["options"]["items"]
        plain = {**options, "items": {**option, "properties": without_pictures(option["properties"])}}
        decision = {**shared["decision_request"], "inputSchema": {**asked, "properties": {**{key: value for key, value in asked["properties"].items() if key in DECISION_FIELDS}, "options": plain},
                                                                   "required": [name for name in asked["required"] if name in DECISION_FIELDS]}}
        return [
            tool("radio_post", "Send on the radio within your channel ACL under your own name: post and call need to, every other class goes to all. Returns the class, the addressees and the row's ts.",
                 {"class": {"type": "string", "enum": list(CLASSES), "description": "The radio class."}, "text": text_property("The message, plain text."),
                  "to": {"type": "array", "maxItems": TO_LIMIT, "items": {"type": "string"}, "description": "The addressees' names, for post and call only."}}, optional=("to",)),
            tool("radio_read", "Read the radio rows of the last day on the channels your ACL lets you read: those to all and those addressed to you; principal marks a row an external principal sent.",
                 {"since": {"type": "number", "minimum": 0, "description": "Epoch seconds; only rows from then on."}}, optional=("since",)),
            tool("task_claim", "Claim an open task of the RASCI register as its worker; needs the rasci write scope.", {"task": text_property("The task id.")}),
            tool("memory_read", "Read the shared learnings, the only ones that leave the host; needs the memory read scope.",
                 {"scope": {"type": "string", "enum": [access.LEAVING], "description": "The label to read."}}),
            decision,
            shared["decision_wait"],
        ]

    def principal_function(self, caller: dict, name: str, arguments: dict) -> tuple[HTTPStatus, dict | str]:
        """Returns:
            (status, answer): on OK the function's answer with only the keys
            OUTPUTS names for it, else the text of failure(); every call
            counts against metered().
        """
        functions = self.principal_functions()
        try:
            if name not in functions:
                raise Missing(name)
            self.metered(caller, name)
            if unprintable(arguments):
                raise ToolError(UNPRINTABLE)
            if name in NEEDS:
                self.needs(caller, *NEEDS[name])
            return HTTPStatus.OK, access.allowed(functions[name](caller, arguments), OUTPUTS[name])
        except FAILURE_KINDS as error:
            return failure(error)

    def metered(self, caller: dict, name: str) -> None:
        """Raises:
            Unavailable once the principal called name principals.ACT_LIMIT
            times within ACT_WINDOW seconds.
        """
        if not self.principal_desk.admit(caller["id"], name, time.time()):
            raise Unavailable(f"rate limit: at most {ACT_LIMIT} {name} calls of {caller['name']} in {ACT_WINDOW // 60} minutes")

    def principal_rest(self, caller: dict, name: str, body: bytes) -> tuple[HTTPStatus, dict | str]:
        try:
            arguments = decode(body)
        except ToolError as error:
            return failure(error)
        return self.principal_function(caller, name, arguments)

    def principal_tool_call(self, caller: dict, params: dict) -> dict:
        """Returns:
            The tools/call result: structuredContent is exactly what the
            REST twin answers, an error the text it answers with.
        """
        name, arguments = params.get("name"), params.get("arguments")
        arguments = {} if arguments is None else arguments
        if not isinstance(name, str) or name not in self.principal_functions() or not isinstance(arguments, dict):
            raise RpcError(-32602, "name must be one of the principal tools and arguments an object")
        status, result = self.principal_function(caller, name, arguments)
        return tool_result(result) if status == HTTPStatus.OK else tool_error(result)

    def principal_rpc(self, caller: dict, body: bytes) -> tuple[HTTPStatus, dict | None]:
        """Returns:
            (status, reply) of one JSON-RPC message of the principal's MCP
            endpoint: one of METHODS, (run, shape, key), runs once metered()
            took key, when it holds one, and its result keeps only the keys
            shape names, call_shape() for tools/call; None for a
            notification.
        """
        try:
            message = json.loads(body)
        except (ValueError, RecursionError):
            return HTTPStatus.BAD_REQUEST, rpc_error(None, -32700, "parse error")
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return HTTPStatus.BAD_REQUEST, rpc_error(None, -32600, "invalid request")
        if "method" not in message or "id" not in message:
            return HTTPStatus.ACCEPTED, None
        request_id, method, params = message["id"], message["method"], message.get("params")
        params = {} if params is None else params
        if isinstance(request_id, bool) or not isinstance(request_id, str | int) or not isinstance(method, str) or not isinstance(params, dict):
            return HTTPStatus.BAD_REQUEST, rpc_error(None, -32600, "invalid request")
        try:
            if method not in METHODS:
                raise RpcError(-32601, f"method not found: {method[:DETAIL_LIMIT]}")
            run, shape, key = METHODS[method]
            if key:
                self.metered(caller, key)
            return HTTPStatus.OK, {"jsonrpc": "2.0", "id": request_id, "result": access.allowed(run(self, caller, params), call_shape(params.get("name")) if shape is None else shape)}
        except RpcError as error:
            return HTTPStatus.OK, rpc_error(request_id, error.code, str(error)[:DETAIL_LIMIT])
        except FAILURE_KINDS as error:
            return HTTPStatus.OK, rpc_error(request_id, SERVER_ERROR, failure(error)[1])

    def principal_prompts(self, caller: dict) -> list[dict]:
        """Returns:
            The skills of the hub's index as MCP prompts, {name,
            description}, one per name a skill folder can carry; needs the
            repos read scope.
        """
        self.needs(caller, *PROMPTS_NEED)
        rows = served(self.tree.file.with_name(SKILLS_INDEX))["skills"]
        named = {row["name"]: row["description"] for row in rows if SKILL_DIR.fullmatch(row["name"])}
        return [{"name": name, "description": description} for name, description in named.items()]

    def principal_prompt(self, caller: dict, params: dict) -> dict:
        name = params.get("name")
        listed = {prompt["name"]: prompt["description"] for prompt in self.principal_prompts(caller)}
        if not isinstance(name, str) or name not in listed:
            raise RpcError(-32602, "name must be one of prompts/list")
        try:
            text = read_regular(self.scripts.skills / name / SKILL_FILE, PROMPT_LIMIT)
        except (OSError, ValueError):
            raise RpcError(-32603, f"{name} is not installed on the hub") from None
        return {"description": listed[name], "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    def needs(self, caller: dict, area: str, level: str) -> None:
        if not access.allows(caller["access"]["scopes"], area, level):
            raise Unsigned(f"forbidden: {caller['name']} holds no {area} {level} scope")

    def principal_post(self, caller: dict, arguments: dict) -> dict:
        """Returns:
            {class, to, ts} of the row radio.py stored: to holds, for each
            name sent, the known_names() one of a fresh snapshot it is
            acl.alike(); a name alike() none is refused unechoed. Each stored
            row writes a POSTED_AUDIT row of the principal and the row's ts.
        """
        expect(arguments, ("class", "text", *(("to",) if "to" in arguments else ())))
        command = chosen(arguments, {**DIRECT, **TO_ALL})
        cls = arguments["class"]
        if cls not in caller["access"]["post"]:
            raise Unsigned(f"forbidden: {caller['name']} may not send {cls}")
        acl = self.radio_names()
        live = self.live_claims(acl)
        if held := self.hold(acl, caller["id"], caller["name"], live):
            self.sync_radio_acl()
            raise Unsigned(f"forbidden: {held}")
        text = message_text(arguments, "text")
        to = arguments.get("to", [])
        if not isinstance(to, list) or len(to) > TO_LIMIT or (cls in DIRECT) != bool(to):
            raise ToolError(f"to lists 1 to {TO_LIMIT} names for {' and '.join(DIRECT)}, none for every other class")
        known = self.known_names(caller["id"], live, True)
        names = [acl.alike(field({"to": name}, "to"), known) for name in to]
        if None in names:
            raise ToolError(UNKNOWN_TO)
        if any(EVERYONE in name for name in names):
            raise ToolError(f"to names agents, never {EVERYONE}")
        silence = ["--no-silence"] if cls == "mayday" else []
        run = self.scripts.run(RADIO, [*command, *(f"--to={name}" for name in names), "--session", caller["id"], "--principal", caller["id"], *silence, "--", text])
        if run["code"] != 0:
            raise ToolError(RADIO_REFUSED)
        ts = stored_ts(run["stdout"])
        self.audit.append(POSTED_AUDIT, caller["name"], f"post:{caller['id']}", {"principal": caller["id"], "class": cls, "ts": ts})
        return {"class": cls, "to": names, "ts": ts}

    def principal_read(self, caller: dict, arguments: dict) -> dict:
        """Returns:
            {statement, rows}: the radio's ROW_STATEMENT and the
            acl.readable() rows of the last READ_WINDOW seconds, every field
            escaped and cut to the radio's limit; while the principal's name
            has a hold(), no row addressed to it; principal tells whether an
            external principal sent the row.
        """
        expect(arguments, tuple(name for name in ("since",) if name in arguments))
        since = epoch(arguments.get("since", 0))
        if since is None:
            raise ToolError("since must be epoch seconds")
        acl = self.radio_names()
        held = bool(self.hold(acl, caller["id"], caller["name"], self.live_claims(acl)))
        now = time.time()
        rows = message_window(read_rows(self.council / NEWS), max(since, now - READ_WINDOW), now)
        entry = {"name": caller["name"], "read": caller["access"]["read"], "post": caller["access"]["post"]}
        untrusted = self.radio_untrusted()
        shown = [{key: value if key in ("ts", "principal") else [untrusted.text(part) for part in value] if isinstance(value, list) else untrusted.text(value) for key, value in row.items()}
                 for row in ({**row, "to": [caller["name"]] if row["to"] else [], "principal": "principal" in row} for row in acl.readable(entry, rows) if not (held and row["to"]))][-ROWS_LIMIT:]
        return {"statement": untrusted.ROW_STATEMENT, "rows": shown}

    def principal_claim(self, caller: dict, arguments: dict) -> dict:
        expect(arguments, ("task",))
        task = arguments["task"]
        row = read_register(self.council / REGISTER).get(task) if isinstance(task, str) else None
        if row is None or not editable(task, row):
            raise ToolError("task must name an open task of the register")
        acl = self.radio_names()
        if acl.folded(row.get("worker")) not in ("", "-", acl.folded(caller["name"])):
            raise ToolError(f"{task} has another worker")
        if self.scripts.run(RASCI, ["set", task, f"--worker={caller['name']}", "--status", "running"])["code"] != 0:
            raise ToolError(RASCI_REFUSED)
        return {"task": task, "worker": caller["name"], "status": "running"}

    def principal_memory(self, caller: dict, arguments: dict) -> dict:
        expect(arguments, ("scope",))
        label = arguments["scope"]
        if label not in access.LABELS:
            raise ToolError(f"scope must be one of {', '.join(access.LABELS)}")
        if label != access.LEAVING:
            raise Unsigned(f"forbidden: only {access.LEAVING} learnings leave the host")
        return {"scope": label, "learnings": access.leaving(self.learning_rows())}

    def principal_decision(self, caller: dict, arguments: dict) -> dict:
        """Args:
            arguments: exactly DECISION_FIELDS; the hub adds the
                principal's name as agent and its id.
        """
        expect(arguments, DECISION_FIELDS)
        if asked_pictures(arguments):
            raise ToolError("a principal shows no pictures: describe them in the options")
        return self.decision_request({**arguments, "agent": caller["name"]}, caller["id"])

    def principal_wait(self, caller: dict, arguments: dict) -> dict:
        expect(arguments, ("id", "timeout_seconds"))
        record = self.decisions.get(field(arguments, "id"))
        if record is None or record.get("principal") != caller["id"]:
            raise Missing(arguments["id"])
        return self.decision_wait(arguments)
