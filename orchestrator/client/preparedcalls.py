"""The calls a script prepares for the hub: written, checked, sent once, then deleted."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from hub_limits import DIFF_BODY_LIMIT

PREFIX = "kvb-call-"
PREPARED_TOOL = "call_prepared"
PREPARED_TOOLS = ("review_request", "operator_message", "credential_leak_report", "credential_rotated", "credential_leak_list")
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
MISUSED = "call_prepared takes exactly path and sha256 (64 lower-case hex digits)"
OUT_OF_SCOPE = f"a prepared call must be one JSON-RPC tools/call of {', '.join(PREPARED_TOOLS)}"


def parsed(body: bytes) -> dict:
    try:
        answer = json.loads(body)
    except (ValueError, RecursionError):
        return {}
    return answer if isinstance(answer, dict) else {}


def prepared(body: bytes) -> dict:
    """Args:
        body: one JSON-RPC tools/call of a PREPARED_TOOLS tool, as a script
            would have posted it to the hub.

    Returns:
        {"call", "path", "sha256"}: the file (mode 0600, in the temporary
        folder) holding body and its sha256, what the agent hands the local
        tool call_prepared, which relays body signed by its session key.
    """
    descriptor, path = tempfile.mkstemp(prefix=PREFIX, suffix=".json")
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(body)
    return {"call": PREPARED_TOOL, "path": path, "sha256": hashlib.sha256(body).hexdigest()}


def named(arguments: object) -> tuple[str, str]:
    """Returns:
        The path and the sha256 of call_prepared's arguments; ValueError for
        anything but these two.
    """
    if not isinstance(arguments, dict) or set(arguments) != {"path", "sha256"}:
        raise ValueError(MISUSED)
    path, digest = arguments["path"], arguments["sha256"]
    if not isinstance(path, str) or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise ValueError(MISUSED)
    return path, digest


def own_file(path: str) -> bytes:
    """Returns:
        At most one byte more than DIFF_BODY_LIMIT of a regular file of this
        account, read without following a link and without blocking on a pipe;
        ValueError for any other.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except (OSError, ValueError) as error:
        raise ValueError(NOT_PREPARED) from error
    try:
        found = os.fstat(descriptor)
        if not stat.S_ISREG(found.st_mode) or found.st_uid != os.getuid():
            raise ValueError(NOT_PREPARED)
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read(DIFF_BODY_LIMIT + 1)
    except OSError as error:
        raise ValueError(NOT_PREPARED) from error
    finally:
        os.close(descriptor)


def relayable(request: dict) -> bool:
    if request.get("jsonrpc") != "2.0" or request.get("method") != "tools/call" or "id" not in request:
        return False
    params = request.get("params")
    return isinstance(params, dict) and params.get("name") in PREPARED_TOOLS


def prepared_body(arguments: object) -> bytes:
    """Args:
        arguments: call_prepared's {path, sha256}.

    Returns:
        The exact bytes of the own_file() at path when they are at most
        DIFF_BODY_LIMIT, have that sha256 and hold one tools/call of a
        PREPARED_TOOLS tool; ValueError naming nothing of the file otherwise,
        so the unsandboxed proxy tells a sandboxed agent nothing about a file
        it may not read.
    """
    path, digest = named(arguments)
    body = own_file(path)
    if not body or len(body) > DIFF_BODY_LIMIT or not hmac.compare_digest(hashlib.sha256(body).hexdigest(), digest):
        raise ValueError(NOT_PREPARED)
    if not relayable(parsed(body)):
        raise ValueError(OUT_OF_SCOPE)
    return body


def spent(arguments: dict) -> None:
    """Args:
        arguments: call_prepared's {path, sha256} of a call the hub took; the
            file goes only when prepared() named it and it still holds that
            call, so the unsandboxed relay deletes nothing else a caller
            names.
    """
    if Path(arguments["path"]).name.startswith(PREFIX):
        with contextlib.suppress(OSError, ValueError):
            prepared_body(arguments)
            os.unlink(arguments["path"])


def listed(answer: dict) -> bytes | None:
    """Returns:
        The hub's tools/list answer with call_prepared added, None for an
        answer that lists no tools.
    """
    result = answer.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        return None
    more = {**result, "tools": [*result["tools"], PREPARED_SPEC]}
    return json.dumps({**answer, "result": more}).encode()
