#!/usr/bin/env python3
"""Args:
    argv: the hub's MCP url on loopback, such as http://127.0.0.1:8484/mcp.

Returns:
    The stdio MCP server the runtime starts for each session (325): it reads
    one JSON-RPC message per line on stdin, relays each to the hub signed by
    an Ed25519 session key that lives only in this process's memory, and
    writes the hub's answer as one line on stdout. No part of the private key
    reaches a file, the environment, a log, an argument or the hub, which
    holds only the public half; a subagent of the session calls through the
    same process and so under the same key. When the hub no longer holds the
    key (24 h passed, the operator unbound it, the hub restarted) the proxy
    starts over with a new key and asks again for the name the session asked
    for before; the operator signs that binding anew.

    Scripts reach the hub only through this session key (325 decision 16):
    a script writes its tools/call to a file (prepared()) and the agent hands
    path and sha256 to the local tool call_prepared, which relays exactly
    those bytes signed, for PREPARED_TOOLS only; a hook of the session asks
    the Door, a Unix socket that answers only processes descending from the
    runtime that started this proxy, and only the DOOR_SCOPE waiver re-read.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import resource
import secrets
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from hub_limits import DIFF_BODY_LIMIT

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
except ImportError:
    ed25519 = None

CALLER_HEADER = "X-Kvb-Caller"
TIME_HEADER = "X-Kvb-Principal-Time"
NONCE_HEADER = "X-Kvb-Principal-Nonce"
SIGNATURE_HEADER = "X-Kvb-Principal-Signature"
SESSION_HEADER = "Mcp-Session-Id"
UNKNOWN_KEY = -32001
STARTING = -32004
UNREACHABLE = -32000
REFUSED = -32003
BIND_TOOL = "caller_bind"
PREPARED_TOOL = "call_prepared"
PREPARED_TOOLS = ("review_request", "operator_message", "credential_leak_report", "credential_rotated", "credential_leak_list")
DOOR_SCOPE = {"operator_message": ("purpose", "waived")}
DOOR_FOLDER = "kvb-mcp-proxy"
DOOR_LIMIT = 1 << 16
ANCESTRY_LIMIT = 64
DIGEST = re.compile(r"[0-9a-f]{64}")
PREPARED_SPEC = {
    "name": PREPARED_TOOL,
    "description": ("Send a call a script prepared (approval.py request, kvb-check-leaks leaks.py) to the hub, signed by this session: "
                    "path and sha256 exactly as the script printed them. Only " + ", ".join(PREPARED_TOOLS) + " are relayed; "
                    "the hub answers as that tool does."),
    "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}},
                    "required": ["path", "sha256"], "additionalProperties": False},
}
NOT_PREPARED = "no call is prepared at that path with that sha256: run the script again and pass the path and sha256 it printed"
OUT_OF_SCOPE = f"a prepared call must be one JSON-RPC tools/call of {', '.join(PREPARED_TOOLS)}"
NOT_SESSION = "this socket answers only processes of the agent session that started this proxy"
OUT_OF_DOOR = "this socket relays only the operator_message waiver re-read (purpose waived)"
WINDOW = 60
TIMEOUT = 120
BIND_WAIT = 600
LOOPBACK = ("127.0.0.1", "localhost", "::1")
OPENING = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "kvb-mcp-proxy", "version": "1"}}
NO_LIBRARY = "the stdio proxy needs python-cryptography for its session key; run it with the hub's client-venv python"
NOT_LOOPBACK = "the hub url must be http://127.0.0.1:<port>/mcp (or localhost, [::1]): a session key signs for the local hub only"

Sender = Callable[[str, bytes, dict], tuple[int, dict, bytes]]


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generated() -> object:
    """Returns:
        A fresh Ed25519 private key, held in this process's memory only;
        OSError without python-cryptography.
    """
    if ed25519 is None:
        raise OSError(NO_LIBRARY)
    return ed25519.Ed25519PrivateKey.generate()


def public_text(key: object) -> str:
    return b64(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def request_data(method: str, target: str, caller: str, stamp: str, nonce: str, body: bytes) -> bytes:
    """Returns:
        What the session key signs for one request, as the hub's
        agentkeys.request_data() rebuilds it: method, target, the public key,
        time and nonce, one per line, then the body itself.
    """
    return f"{method}\n{target}\n{caller}\n{stamp}\n{nonce}\n".encode("ascii") + body


def signed_headers(key: object, method: str, target: str, body: bytes, now: float) -> dict[str, str]:
    caller, stamp, nonce = public_text(key), str(int(now)), secrets.token_urlsafe(16)
    signature = key.sign(request_data(method, target, caller, stamp, nonce, body))
    return {CALLER_HEADER: caller, TIME_HEADER: stamp, NONCE_HEADER: nonce, SIGNATURE_HEADER: b64(signature)}


def hub_url(text: str) -> str:
    """Returns:
        text when it names the hub's /mcp on loopback over http, with no
        query, fragment or user; ValueError for any other.
    """
    parts = urlsplit(text)
    if parts.scheme != "http" or parts.hostname not in LOOPBACK or parts.path != "/mcp" or parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError(NOT_LOOPBACK)
    return text


def posted(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
    """Returns:
        (status, headers by lower-case name, body) of one POST, sent
        straight to the hub: no proxy of the environment ever sees it; the
        answer may take BIND_WAIT seconds more, while the hub holds a call
        of a key that waits for its binding.
    """
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with opener.open(request, timeout=TIMEOUT + BIND_WAIT) as response:
            return response.status, {name.lower(): value for name, value in response.getheaders()}, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {name.lower(): value for name, value in error.headers.items()}, error.read()


def parsed(body: bytes) -> dict:
    try:
        answer = json.loads(body)
    except (ValueError, RecursionError):
        return {}
    return answer if isinstance(answer, dict) else {}


def error_code(answer: dict) -> object:
    error = answer.get("error")
    return error.get("code") if isinstance(error, dict) else None


def failure(request_id: object, text: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "error": {"code": UNREACHABLE, "message": text[:500]}}).encode()


def tool_error(request_id: object, text: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": {"content": [{"type": "text", "text": text[:500]}], "isError": True}}).encode()


def refusal(text: str) -> dict:
    return {"jsonrpc": "2.0", "id": None, "error": {"code": REFUSED, "message": text}}


def prepared(body: bytes) -> dict:
    """Args:
        body: one JSON-RPC tools/call of a PREPARED_TOOLS tool, as a script
            would have posted it to the hub.

    Returns:
        {"call", "path", "sha256"}: the file (mode 0600, in the temporary
        folder) holding body and its sha256, what the agent hands the local
        tool call_prepared, which relays body signed by its session key.
    """
    descriptor, path = tempfile.mkstemp(prefix="kvb-call-", suffix=".json")
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(body)
    return {"call": PREPARED_TOOL, "path": path, "sha256": hashlib.sha256(body).hexdigest()}


def prepared_body(arguments: object) -> bytes:
    """Args:
        arguments: call_prepared's {path, sha256}.

    Returns:
        The exact bytes of the file at path, read without following a link
        and without blocking on a pipe, when it is a regular file of this
        account of at most DIFF_BODY_LIMIT bytes whose sha256 is sha256 and
        which holds one tools/call of a PREPARED_TOOLS tool; ValueError
        naming nothing of the file otherwise, so the unsandboxed proxy tells
        a sandboxed agent nothing about a file it may not read.
    """
    if not isinstance(arguments, dict) or set(arguments) != {"path", "sha256"} or not isinstance(arguments["path"], str) or not isinstance(arguments["sha256"], str) or not DIGEST.fullmatch(arguments["sha256"]):
        raise ValueError("call_prepared takes exactly path and sha256 (64 lower-case hex digits)")
    try:
        descriptor = os.open(arguments["path"], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except (OSError, ValueError) as error:
        raise ValueError(NOT_PREPARED) from error
    try:
        found = os.fstat(descriptor)
        if not stat.S_ISREG(found.st_mode) or found.st_uid != os.getuid():
            raise ValueError(NOT_PREPARED)
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            body = handle.read(DIFF_BODY_LIMIT + 1)
    except OSError as error:
        raise ValueError(NOT_PREPARED) from error
    finally:
        os.close(descriptor)
    if not body or len(body) > DIFF_BODY_LIMIT or not hmac.compare_digest(hashlib.sha256(body).hexdigest(), arguments["sha256"]):
        raise ValueError(NOT_PREPARED)
    request = parsed(body)
    params = request.get("params")
    if request.get("jsonrpc") != "2.0" or request.get("method") != "tools/call" or "id" not in request or not isinstance(params, dict) or params.get("name") not in PREPARED_TOOLS:
        raise ValueError(OUT_OF_SCOPE)
    return body


def listed(answer: dict) -> bytes | None:
    """Returns:
        The hub's tools/list answer with call_prepared added, None for an
        answer that lists no tools.
    """
    result = answer.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        return None
    return json.dumps({**answer, "result": {**result, "tools": [*result["tools"], PREPARED_SPEC]}}).encode()


def door_folder() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / DOOR_FOLDER


def parent_of(pid: int) -> int:
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return 0
    fields = text.rsplit(")", 1)[-1].split()
    return int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0


def ancestry(pid: int) -> list[int]:
    """Returns:
        pid, its parent, and so on up to but not including pid 1, at most
        ANCESTRY_LIMIT of them.
    """
    chain: list[int] = []
    while pid > 1 and pid not in chain and len(chain) < ANCESTRY_LIMIT:
        chain.append(pid)
        pid = parent_of(pid)
    return chain


def in_door(request: dict) -> bool:
    tool, arguments = request.get("tool"), request.get("arguments")
    scope = DOOR_SCOPE.get(tool) if isinstance(tool, str) else None
    return scope is not None and isinstance(arguments, dict) and arguments.get(scope[0]) == scope[1]


class Proxy:
    """Args:
        url: hub_url() of the hub.
        send: what posts one request, posted() unless a test hands its own.
        clock: the epoch seconds each signature carries.
        sleep: what waits while the hub refuses requests stamped too close to
            its start.
    """

    def __init__(self, url: str, send: Sender | None = None, clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> None:
        self.url = hub_url(url)
        self.target = urlsplit(url).path
        self.send = send or posted
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.rekeying = threading.Lock()
        self.key = generated()
        self.session = ""
        self.opening: object = None
        self.asked = ""

    def public(self) -> str:
        with self.lock:
            return public_text(self.key)

    def signed_post(self, body: bytes) -> tuple[object, int, dict, bytes]:
        with self.lock:
            key, session = self.key, self.session
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **signed_headers(key, "POST", self.target, body, self.clock())}
        status, received, answer = self.send(self.url, body, {**headers, **({SESSION_HEADER: session} if session else {})})
        return key, status, received, answer

    def post(self, body: bytes) -> tuple[object, int, dict, bytes]:
        """Returns:
            (the key that signed, status, headers, body); a request stamped
            too close to the hub's start is signed and sent once more after
            WINDOW seconds.
        """
        sent = self.signed_post(body)
        if error_code(parsed(sent[3])) != STARTING:
            return sent
        self.sleep(WINDOW + 1)
        return self.signed_post(body)

    def opened(self, received: dict) -> None:
        if received.get("mcp-session-id"):
            with self.lock:
                self.session = received["mcp-session-id"]

    def again(self, stale: object, body: bytes, answer: bytes) -> bytes:
        """Args:
            stale: the key the hub refused as unknown.
            body: the tools/call it signed.
            answer: the hub's refusal.

        Returns:
            The hub's answer to body signed once more by the new key rekey()
            made, which the hub holds until the operator signs the binding the
            proxy asked for again (requirement 385: the call waits for it);
            answer itself when the session never asked for a name, since an
            unbound key is refused at once.
        """
        self.rekey(stale)
        return self.post(body)[3] if self.asked else answer

    def unknown(self, key: object, line: bytes, body: bytes, request: dict) -> bytes:
        """Args:
            key: the key the hub refused as unknown.
            line: the message it signed.
            body: the hub's refusal.
            request: line parsed.

        Returns:
            The hub's answer after a tools/call other than BIND_TOOL is
            signed again (again()), body itself otherwise; every method but
            initialize rekeys.
        """
        method = request.get("method")
        params = request.get("params")
        if method == "tools/call" and (params.get("name") if isinstance(params, dict) else None) != BIND_TOOL:
            return self.again(key, line, body)
        if method != "initialize":
            self.rekey(key)
        return body

    def rekey(self, stale: object) -> None:
        """Args:
            stale: the key the hub refused; nothing happens when another
                thread replaced it already.
        """
        with self.rekeying:
            with self.lock:
                if self.key is not stale:
                    return
                self.key, self.session = generated(), ""
            opening = {"jsonrpc": "2.0", "id": "kvb-proxy-open", "method": "initialize", "params": self.opening if isinstance(self.opening, dict) else OPENING}
            try:
                self.opened(self.post(json.dumps(opening).encode())[2])
                if self.asked:
                    ask = {"jsonrpc": "2.0", "id": "kvb-proxy-bind", "method": "tools/call", "params": {"name": BIND_TOOL, "arguments": {"agent": self.asked}}}
                    self.post(json.dumps(ask).encode())
            except OSError:
                return

    def exchange(self, body: bytes) -> dict:
        """Returns:
            The hub's parsed answer to one tools/call this proxy signs; a key
            the hub no longer holds is replaced as relay() replaces it;
            OSError when the hub is not reachable.
        """
        key, _, _, answer = self.post(body)
        if error_code(parsed(answer)) == UNKNOWN_KEY:
            answer = self.again(key, body, answer)
        return parsed(answer) or json.loads(failure(None, answer.decode("utf-8", "replace")))

    def tool_call(self, name: str, arguments: dict) -> dict:
        body = {"jsonrpc": "2.0", "id": "kvb-proxy-door", "method": "tools/call", "params": {"name": name, "arguments": arguments}}
        try:
            return self.exchange(json.dumps(body).encode())
        except OSError as error:
            return json.loads(failure(None, f"the hub is not reachable: {error}"))

    def prepared_call(self, request_id: object, arguments: object) -> bytes:
        """Returns:
            call_prepared's answer: the hub's result of the prepared call as
            this tool's result, or an error result naming why nothing was sent.
        """
        try:
            answer = self.exchange(prepared_body(arguments))
        except ValueError as error:
            return tool_error(request_id, str(error))
        except OSError as error:
            return tool_error(request_id, f"the hub is not reachable: {error}")
        if isinstance(answer.get("result"), dict):
            return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": answer["result"]}).encode()
        error = answer.get("error")
        return tool_error(request_id, str(error.get("message")) if isinstance(error, dict) else "the hub gave no answer")

    def relay(self, line: bytes) -> bytes | None:
        """Args:
            line: one JSON-RPC message from the runtime, relayed byte for
                byte, since the signature covers the exact body.

        Returns:
            The hub's answer, None for a notification; call_prepared is
            answered here, and tools/list gains it.
        """
        request = parsed(line)
        method, request_id = request.get("method"), request.get("id")
        local = request.get("params") if isinstance(request.get("params"), dict) else {}
        if method == "tools/call" and local.get("name") == PREPARED_TOOL:
            return None if request_id is None else self.prepared_call(request_id, local.get("arguments"))
        if method == "initialize":
            self.opening = request.get("params")
        try:
            key, _, received, body = self.post(line)
            if error_code(parsed(body)) == UNKNOWN_KEY:
                body = self.unknown(key, line, body, request)
        except OSError as error:
            return None if request_id is None else failure(request_id, f"the hub is not reachable: {error}")
        answer = parsed(body)
        if method == "initialize":
            self.opened(received)
        params = request.get("params") if isinstance(request.get("params"), dict) else {}
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        result = answer.get("result")
        if method == "tools/call" and params.get("name") == BIND_TOOL and isinstance(result, dict) and result.get("isError") is False and isinstance(arguments.get("agent"), str):
            self.asked = arguments["agent"]
        if request_id is None:
            return None
        if method == "tools/list":
            body = listed(answer) or body
        return body if answer else failure(request_id, body.decode("utf-8", "replace"))


def door_reply(proxy: Proxy, runtime: int, peer: tuple[int, int], line: bytes) -> dict:
    """Args:
        runtime: the pid of the runtime that started the proxy.
        peer: (pid, uid) the kernel names for the connection.
        line: its one request, {"tool", "arguments"}.

    Returns:
        The hub's answer to that tool signed by the session key, or a refusal
        for a peer of another account or outside the runtime's descendants,
        or a call outside DOOR_SCOPE, which sends nothing.
    """
    if peer[1] != os.getuid() or runtime not in ancestry(peer[0]):
        return refusal(NOT_SESSION)
    request = parsed(line)
    if not in_door(request):
        return refusal(OUT_OF_DOOR)
    return proxy.tool_call(request["tool"], request["arguments"])


class Door:
    """Args:
        proxy: the session's Proxy, whose key signs every call the door
            relays.
        runtime: the pid of the runtime that started the proxy; only a
            process of this account descending from it is answered, which
            a sandboxed command cannot even reach, since its sandbox has no
            Unix sockets.
        folder: door_folder() outside tests; made private to this account,
            the socket is <runtime>.sock in it.
    """

    def __init__(self, proxy: Proxy, runtime: int, folder: Path) -> None:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        found = folder.lstat()
        if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid() or found.st_mode & 0o077:
            raise OSError(f"{folder} is no folder of this account alone")
        self.proxy, self.runtime = proxy, runtime
        self.path = folder / f"{runtime}.sock"
        self.path.unlink(missing_ok=True)
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.path))
        self.path.chmod(0o600)
        self.inode = self.path.stat().st_ino
        self.server.listen(16)

    def answer(self, connection: socket.socket) -> None:
        with connection:
            connection.settimeout(TIMEOUT)
            try:
                pid, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
                line = connection.makefile("rb").readline(DOOR_LIMIT)
                connection.sendall(json.dumps(door_reply(self.proxy, self.runtime, (pid, uid), line)).encode() + b"\n")
            except OSError:
                return

    def serve(self) -> None:
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self.answer, args=(connection,), daemon=True).start()

    def close(self) -> None:
        self.server.close()
        try:
            if self.path.stat().st_ino == self.inode:
                self.path.unlink()
        except OSError:
            return


def serve(proxy: Proxy, stdin: object, stdout: object) -> None:
    """Args:
        stdin: the runtime's binary stream, one message per line.
        stdout: the binary stream the answers go to, one per line; each
            message is relayed on its own thread, so a long wait blocks no
            other call.
    """
    lock = threading.Lock()
    threads = []

    def answer(line: bytes) -> None:
        reply = proxy.relay(line)
        if reply:
            with lock:
                stdout.write(reply.rstrip(b"\r\n") + b"\n")
                stdout.flush()

    for line in stdin:
        if line.strip():
            thread = threading.Thread(target=answer, args=(line.rstrip(b"\r\n"),), daemon=True)
            thread.start()
            threads.append(thread)
    for thread in threads:
        thread.join(TIMEOUT * 2)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: mcp_proxy.py http://127.0.0.1:<port>/mcp", file=sys.stderr)
        return 2
    try:
        hub_url(args[0])
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        proxy = Proxy(args[0])
    except (ValueError, OSError) as error:
        print(f"mcp_proxy: {error}", file=sys.stderr)
        return 2
    try:
        door = Door(proxy, os.getppid(), door_folder())
    except OSError as error:
        door = None
        print(f"mcp_proxy: no session socket for hooks, a waiver re-read from a hook is refused: {error}", file=sys.stderr)
    if door is not None:
        threading.Thread(target=door.serve, daemon=True).start()
    try:
        serve(proxy, sys.stdin.buffer, sys.stdout.buffer)
    finally:
        if door is not None:
            door.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
